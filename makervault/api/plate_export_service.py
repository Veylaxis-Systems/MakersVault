"""Ephemeral exact-version export; regenerate after rechecking live authority.

At most two anonymous 256-MiB outputs per API process, including slow downloads.
No durable derived-file cache, new schema, source copies or cleanup directory.
"""
from contextlib import ExitStack
from dataclasses import dataclass, field
import hashlib
import json
import os
import tempfile
import threading
import time

from sqlmodel import Session

from authorization import Permission, Role, role_allows
from models import (ArtifactRevision, Asset, BrowserSession, MachineProfile, PlateRecipeInstance,
                    PlateRecipeVersion, PrinterPreset, PrinterPresetSnapshot, UserAccount)
from plate_contract import checksum, identity, recipe_content
from plate_export_supervisor import export_descriptors
from plate_geometry import PlateError
from plate_service import fail, require_recipe
from plate_sources import checkpoint, open_regular
from preset_contract import canonical, digest


_OUTPUTS = threading.BoundedSemaphore(2)


@dataclass
class GeneratedPlate:
    stream: object
    metadata: dict
    recipe_id: str
    version_id: str
    recipe_sha256: str
    _release: object
    _closed: bool = False
    _lock: object = field(default_factory=threading.Lock)

    @property
    def filename(self):
        return "plate-" + self.metadata["identity"] + ".3mf"

    def close(self):
        with self._lock:
            if not self._closed:
                self._closed = True
                try:
                    self.stream.close()
                finally:
                    self._release()


def live_exporter(session, principal, permission=Permission.CONTENT_EXPORT):
    account = session.get(UserAccount, principal.user_id)
    browser = session.get(BrowserSession, principal.session_id)
    if (account is None or browser is None or browser.user_id != principal.user_id or not account.enabled
        or account.password_change_required or browser.revoked_at is not None
        or min(browser.idle_expires_at, browser.absolute_expires_at) <= int(time.time())):
        fail(403, "Plate export authorization is no longer valid")
    try:
        allowed = role_allows(Role(account.role), permission)
    except ValueError:
        allowed = False
    if not allowed:
        fail(403, "Plate export authorization is no longer valid")


def prepare(session, principal, recipe_id, version_id, expected_sha, permission=Permission.CONTENT_EXPORT):
    live_exporter(session, principal, permission)
    recipe = require_recipe(session, recipe_id)
    version = session.get(PlateRecipeVersion, identity(version_id))
    if version is None or version.recipe_id != recipe.id or version.sha256 != checksum(expected_sha):
        fail(409, "Saved plate version changed or is unavailable; reload and review")
    content = recipe_content(json.loads(version.content_json), check_layout=False)
    if digest(content) != expected_sha or content["project_id"] != recipe.project_id:
        fail(409, "Saved plate identity is inconsistent")
    target = content["preset"]
    if (version.preset_id != target["id"] or version.preset_snapshot_id != target["snapshot_id"]
        or version.machine_id != target["machine"]["id"]):
        fail(409, "Plate target was deleted; choose and save an active target")
    preset = session.get(PrinterPreset, version.preset_id)
    snapshot = session.get(PrinterPresetSnapshot, version.preset_snapshot_id)
    machine = session.get(MachineProfile, version.machine_id)
    if (preset is None or snapshot is None or machine is None or snapshot.preset_id != preset.id
        or snapshot.sha256 != target["sha256"] or snapshot.version != target["version"]
        or digest(json.loads(snapshot.content_json)) != target["sha256"]):
        fail(409, "Saved plate target snapshot is unavailable or changed")
    revisions, facts = {}, []
    for instance in content["instances"]:
        source = instance["source"]
        link = session.get(PlateRecipeInstance, (version.id, instance["id"]))
        if link is None or link.asset_id != source["asset_id"] or link.revision_id != source["revision_id"]:
            fail(409, "Plate source was deleted; restore or replace the source in a new version")
        if source["revision_id"] in revisions:
            continue
        revision = session.get(ArtifactRevision, link.revision_id)
        asset = session.get(Asset, link.asset_id)
        if (asset is None or asset.deleted_at or revision is None or revision.asset_id != asset.id
            or revision.sha256 != source["sha256"] or revision.size != source["bytes"] or revision.content_state != "ready"):
            fail(409, "Exact plate sources are unavailable or changed; restore or review them")
        revisions[revision.id] = revision.model_copy(deep=True)
        facts.append({key: getattr(revision, key) for key in ("id", "asset_id", "sha256", "size", "storage_path", "source_path", "content_state")})
    # Existing recipes retain detached Project sources and archived targets;
    # neither creates new membership or reconnects a deleted/tombstoned identity.
    guard = canonical({"version_id": version.id, "sha256": version.sha256, "sources": facts,
        "preset_archived": preset.archived_at, "machine_archived": machine.archived_at})
    return content, revisions, guard


def generate(engine, principal, recipe_id, version_id, expected_sha, *, cancelled, deadline,
             permission=Permission.CONTENT_EXPORT):
    checkpoint(cancelled, deadline)
    with Session(engine) as session:
        content, revisions, guard = prepare(session, principal, recipe_id, version_id, expected_sha, permission)
    if not _OUTPUTS.acquire(blocking=False):
        raise PlateError("plate_exports_busy")
    output, owned = None, None
    try:
        checkpoint(cancelled, deadline)
        output = tempfile.TemporaryFile(mode="w+b")
        with ExitStack() as stack:
            from revision_workflow import resolve_revision_content_path
            descriptors = {}
            for revision_id, revision in revisions.items():
                checkpoint(cancelled, deadline)
                path = resolve_revision_content_path(revision)
                if path is None:
                    raise PlateError("stl_source_unavailable")
                descriptor = open_regular(path)
                stack.callback(os.close, descriptor)
                descriptors[revision_id] = descriptor
            metadata = export_descriptors(output, descriptors, content, expected_sha, cancelled=cancelled, deadline=deadline)
        # Verify exact generated bytes independently before granting or streaming.
        hasher = hashlib.sha256(); size = 0
        while chunk := output.read(65536):
            checkpoint(cancelled, deadline); hasher.update(chunk); size += len(chunk)
        if hasher.hexdigest() != metadata["sha256"] or size != metadata["bytes"]:
            raise PlateError("plate_worker_response_invalid")
        output.seek(0)
        with Session(engine) as session:
            _, _, current = prepare(session, principal, recipe_id, version_id, expected_sha, permission)
            if guard != current:
                fail(409, "Plate sources or target changed during generation; review again")
        checkpoint(cancelled, deadline)
        owned = GeneratedPlate(output, metadata, recipe_id, version_id, expected_sha, _OUTPUTS.release)
        return owned
    except OSError as exc:
        raise PlateError("plate_export_storage_unavailable") from exc
    finally:
        if owned is None:
            try:
                if output is not None:
                    output.close()
            finally:
                _OUTPUTS.release()
