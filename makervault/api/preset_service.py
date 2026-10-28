"""One-operation preset consent and immutable snapshots (ADR 0020)."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import hmac
import json
import re
import secrets
import time
from urllib.parse import urlencode

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from models import BrowserSession, UserAccount, MachineProfile, PrinterPreset, PrinterPresetSnapshot, PresetImportRequest
from preset_contract import canonical, digest, exact, label, candidate, effective, snapshot, geometry_batch_budget


TTL = 300
ACTIVE_STATES = ("pending", "claimed", "approved", "staged")


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def fail(status, message):
    raise HTTPException(status_code=status, detail=message)


@contextmanager
def transaction(engine):
    # Database-level serialization protects claim/commit races across processes,
    # not just threads in this server. Exceptions roll back the entire operation.
    with Session(engine) as session:
        session.connection().exec_driver_sql("BEGIN IMMEDIATE")
        try:
            yield session
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            fail(409, "Preset name or version conflicts with an existing record")


def _live_owner(session, user_id, session_id, now):
    account, browser = session.get(UserAccount, user_id), session.get(BrowserSession, session_id)
    if (account is None or browser is None or browser.user_id != user_id or not account.enabled
        or account.password_change_required or account.role not in {"member", "administrator"}
        or browser.revoked_at is not None or min(browser.idle_expires_at, browser.absolute_expires_at) <= now):
        fail(403, "Preset import authorization is no longer valid")
    return account


def _request(session, request_id, now):
    row = session.get(PresetImportRequest, request_id)
    if row is None:
        fail(404, "Preset import not found")
    if row.expires_at <= now or row.state == "cancelled":
        fail(410, "Preset import expired or cancelled; start again")
    _live_owner(session, row.user_id, row.session_id, now)
    return row


def _owned(session, request_id, principal, now):
    row = _request(session, request_id, now)
    if (row.user_id, row.session_id) != (principal.user_id, principal.session_id):
        fail(404, "Preset import not found")
    return row


def _hash_secret(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        fail(401, "Invalid preset import authorization")
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def _scoped(session, request_id, capability, origin, now, verifier=None):
    row = _request(session, request_id, now)
    if not hmac.compare_digest(_hash_secret(capability), row.capability_digest) or origin != row.origin:
        fail(401, "Invalid preset import authorization")
    if verifier is not None and (row.challenge_digest is None or not hmac.compare_digest(_hash_secret(verifier), row.challenge_digest)):
        fail(401, "Invalid preset import verifier")
    return row


def matching_code(row):
    if row.challenge_digest is None:
        return None
    code = hashlib.sha256((row.id + "\0" + row.challenge_digest).encode("ascii")).hexdigest()[:12].upper()
    return "-".join(code[i:i+4] for i in range(0, 12, 4))


def _status(row, *, browser=False):
    result = {"id": row.id, "state": row.state, "adapter_id": row.adapter_id,
              "origin": row.origin, "expires_at": row.expires_at, "matching_code": matching_code(row)}
    if browser:
        result.update(preview=json.loads(row.preview_json) if row.preview_json else None,
                      preview_digest=row.preview_digest,
                      receipt=json.loads(row.receipt_json) if row.receipt_json else None)
    return result


def create_request(engine, principal, origin, adapter_id):
    if adapter_id not in {"bambu", "orca", "prusa"}:
        fail(422, "Unsupported preset adapter")
    if not isinstance(origin, str) or not origin.startswith("https://"):
        fail(422, "Preset transfer requires a configured HTTPS origin")
    now, capability = int(time.time()), secrets.token_hex(32)
    with transaction(engine) as session:
        _live_owner(session, principal.user_id, principal.session_id, now)
        # At most 100 rows are live; expired staging data is never portable content.
        for expired in session.exec(select(PresetImportRequest).where(PresetImportRequest.expires_at <= now)):
            session.delete(expired)
        rows = list(session.exec(select(PresetImportRequest).where(PresetImportRequest.state.in_(ACTIVE_STATES))))
        if len(rows) >= 100 or sum(row.user_id == principal.user_id for row in rows) >= 5:
            fail(429, "Too many pending preset imports; cancel one or wait for expiry")
        row = PresetImportRequest(user_id=principal.user_id, session_id=principal.session_id,
            origin=origin, adapter_id=adapter_id, capability_digest=_hash_secret(capability),
            created_at=now, expires_at=now+TTL)
        session.add(row)
        result = _status(row, browser=True)
        # Only this response carries the claim secret; never status, logs or audit.
        result["launch_url"] = "makersvault-open://import-presets?" + urlencode({
            "v": "1", "endpoint": origin + "/api/preset-imports/" + row.id,
            "capability": capability, "adapter": adapter_id})
    return result


def browser_status(engine, principal, request_id):
    with transaction(engine) as session:
        return _status(_owned(session, request_id, principal, int(time.time())), browser=True)


def claim(engine, request_id, capability, origin, body):
    exact(body, {"schema_version", "adapter_id", "challenge"})
    if type(body["schema_version"]) is not int or body["schema_version"] != 1 or not isinstance(body["challenge"], str) or not re.fullmatch(r"[0-9a-f]{64}", body["challenge"]):
        fail(422, "Invalid preset claim contract")
    conflict = False
    with transaction(engine) as session:
        row = _scoped(session, request_id, capability, origin, int(time.time()))
        if body["adapter_id"] != row.adapter_id:
            fail(401, "Preset adapter does not match this operation")
        if row.state == "pending":
            row.challenge_digest, row.state = body["challenge"], "claimed"
        elif row.state == "committed":
            fail(409, "Preset claim has already committed")
        elif row.challenge_digest != body["challenge"]:
            row.state, row.preview_json = "cancelled", None
            conflict = True
        elif row.state != "claimed":
            fail(409, "Preset claim has already progressed")
        session.add(row)
        result = _status(row)
    if conflict:
        fail(409, "Competing preset claim cancelled this operation; start again")
    return result


def scoped_status(engine, request_id, capability, origin, verifier):
    with transaction(engine) as session:
        return _status(_scoped(session, request_id, capability, origin, int(time.time()), verifier))


def claim_authority(engine, request_id, capability, origin):
    with transaction(engine) as session:
        _scoped(session, request_id, capability, origin, int(time.time()))


def approve(engine, principal, request_id, body):
    exact(body, {"matching_code"})
    with transaction(engine) as session:
        row = _owned(session, request_id, principal, int(time.time()))
        if row.state != "claimed" or body["matching_code"] != matching_code(row):
            fail(409, "Confirm the matching code of the current claimed request")
        row.state = "approved"
        session.add(row)
        return _status(row, browser=True)


def cancel(engine, principal, request_id):
    with transaction(engine) as session:
        row = _owned(session, request_id, principal, int(time.time()))
        if row.state == "committed":
            fail(409, "This preset import has already committed")
        row.state, row.preview_json = "cancelled", None
        session.add(row)
        return {"cancelled": True}


def submit(engine, request_id, capability, origin, verifier, body):
    exact(body, {"schema_version", "presets"})
    if type(body["schema_version"]) is not int or body["schema_version"] != 1 or not isinstance(body["presets"], list) or not 1 <= len(body["presets"]) <= 100:
        fail(422, "Select between 1 and 100 printer presets")
    geometry_batch_budget(body["presets"])
    for item in body["presets"]:
        candidate(item)
    encoded, checksum = canonical(body), digest(body)
    with transaction(engine) as session:
        row = _scoped(session, request_id, capability, origin, int(time.time()), verifier)
        if any(item["adapter_id"] != row.adapter_id for item in body["presets"]):
            fail(422, "Preset adapter mismatch")
        if row.state in {"staged", "committed"}:
            if row.preview_digest != checksum:
                fail(409, "Different preset submission replay rejected")
        elif row.state != "approved":
            fail(409, "Approve this workstation request in MakersVault first")
        else:
            row.preview_json, row.preview_digest, row.state = encoded, checksum, "staged"
            session.add(row)
        return {"id": row.id, "state": row.state, "preview_digest": row.preview_digest}


def preset_out(session, row):
    current = session.exec(select(PrinterPresetSnapshot).where(
        PrinterPresetSnapshot.preset_id == row.id, PrinterPresetSnapshot.version == row.current_version)).first()
    if current is None:
        fail(409, "Preset snapshot is unavailable")
    content = snapshot(json.loads(current.content_json))
    if digest(content) != current.sha256:
        fail(409, "Preset snapshot failed integrity verification")
    machine = session.get(MachineProfile, row.machine_id) if row.machine_id else None
    return {"id": row.id, "machine_id": row.machine_id, "label": row.label,
            "current_version": row.current_version, "archived_at": row.archived_at,
            "machine_available": bool(machine and not machine.archived_at and machine.category == "fdm_printer"),
            "snapshot": {"id": current.id, "version": current.version, "sha256": current.sha256, "content": content}}


def list_presets(engine, machine_id=None, include_archived=False, offset=0, limit=100):
    with Session(engine) as session:
        statement = select(PrinterPreset)
        if machine_id is not None:
            statement = statement.where(PrinterPreset.machine_id == machine_id)
        if not include_archived:
            statement = statement.where(PrinterPreset.archived_at.is_(None))
        rows = session.exec(statement.order_by(PrinterPreset.label, PrinterPreset.id).offset(offset).limit(limit+1)).all()
        return {"items": [preset_out(session, row) for row in rows[:limit]], "has_more": len(rows) > limit}


def commit(engine, principal, request_id, body):
    exact(body, {"preview_digest", "selections"})
    if not isinstance(body["selections"], list) or not 1 <= len(body["selections"]) <= 100:
        fail(422, "Select between 1 and 100 reviewed presets")
    geometry_batch_budget([item.get("overrides") if isinstance(item, dict) else None for item in body["selections"]])
    checksum, now = digest(body), int(time.time())
    with transaction(engine) as session:
        row = _owned(session, request_id, principal, now)
        if row.state == "committed":
            if row.commit_digest != checksum:
                fail(409, "Different preset commit replay rejected")
            return json.loads(row.receipt_json)
        if row.state != "staged" or body["preview_digest"] != row.preview_digest:
            fail(409, "Preset review is missing or stale")
        candidates = json.loads(row.preview_json)["presets"]
        seen, updated, outputs = set(), set(), []
        for item in body["selections"]:
            exact(item, {"index", "machine_id", "label", "preset_id", "expected_version", "overrides"})
            index = item["index"]
            if type(index) is not int or not 0 <= index < len(candidates) or index in seen:
                fail(422, "Invalid or repeated preset selection")
            seen.add(index)
            label(item["label"])
            if not isinstance(item["machine_id"], str):
                fail(422, "Choose an active FDM Machine")
            machine = session.get(MachineProfile, item["machine_id"])
            if machine is None or machine.archived_at or machine.category != "fdm_printer":
                fail(409, "Choose an active FDM Machine")
            captured = timestamp()
            content = {"schema_version": 1, "imported": candidates[index], "overrides": item["overrides"],
                "effective": effective(candidates[index], item["overrides"]),
                "override_actor": principal.username[:200] if item["overrides"] else None, "captured_at": captured}
            snapshot(content)
            if item["preset_id"] is None:
                if item["expected_version"] is not None:
                    fail(422, "New presets have no expected version")
                preset = PrinterPreset(machine_id=machine.id, label=item["label"].strip(), created_at=captured, updated_at=captured)
            else:
                if not isinstance(item["preset_id"], str) or type(item["expected_version"]) is not int or item["preset_id"] in updated:
                    fail(422, "Invalid or repeated refresh target")
                preset = session.get(PrinterPreset, item["preset_id"])
                if preset is None or preset.archived_at or preset.machine_id != machine.id or preset.current_version != item["expected_version"]:
                    fail(409, "Preset changed or is unavailable; review it again")
                updated.add(preset.id)
                preset.current_version += 1
                preset.label, preset.updated_at = item["label"].strip(), captured
            session.add(preset)
            session.flush()
            stored = PrinterPresetSnapshot(preset_id=preset.id, version=preset.current_version,
                content_json=canonical(content), sha256=digest(content), created_at=captured)
            session.add(stored)
            session.flush()
            outputs.append({"preset_id": preset.id, "snapshot_id": stored.id, "version": stored.version})
        receipt = {"id": row.id, "presets": outputs}
        row.state, row.commit_digest, row.receipt_json = "committed", checksum, canonical(receipt)
        session.add(row)
        return receipt


def archive_preset(engine, preset_id, archived):
    with transaction(engine) as session:
        preset = session.get(PrinterPreset, preset_id)
        if preset is None:
            fail(404, "Printer preset not found")
        if not archived:
            machine = session.get(MachineProfile, preset.machine_id) if preset.machine_id else None
            if machine is None or machine.archived_at or machine.category != "fdm_printer":
                fail(409, "Restore the active FDM Machine first")
        preset.archived_at = timestamp() if archived else None
        preset.updated_at = timestamp()
        session.add(preset)
        return preset_out(session, preset)


def delete_preset(engine, preset_id, body):
    exact(body, {"confirmation"})
    if body["confirmation"] != "PERMANENTLY DELETE PRESET":
        fail(400, "Type PERMANENTLY DELETE PRESET")
    with transaction(engine) as session:
        preset = session.get(PrinterPreset, preset_id)
        if preset is None or not preset.archived_at:
            fail(404, "Archived printer preset not found")
        # Recipes added in MP-2 retain embedded snapshots, not cached model bytes.
        for old in session.exec(select(PrinterPresetSnapshot).where(PrinterPresetSnapshot.preset_id == preset_id)):
            session.delete(old)
        session.delete(preset)
        return {"deleted": True}
