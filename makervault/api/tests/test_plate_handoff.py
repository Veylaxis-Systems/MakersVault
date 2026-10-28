import hashlib
import threading
import time
import uuid

from fastapi import HTTPException
import jwt
import pytest

import auth
import plate_handoff as handoff
import plate_export_service
from plate_export import EXPORTER, export_identity
from test_plate_export_service import export_vault, body
from test_plate_http import client, http_app
from test_plate_service import planning_vault, mutate, call
from test_plate_persistence import plate_vault
from test_printer_presets import vault


def payload():
    now = int(time.time())
    recipe_sha = "a"*64
    artifact = export_identity(recipe_sha)
    return {"iss": auth.HANDOFF_ISSUER, "aud": auth.HANDOFF_AUDIENCE, "typ": handoff.PURPOSE,
        "sub": "recipe", "version_id": "version", "recipe_sha256": recipe_sha, "exporter": EXPORTER,
        "file_id": artifact, "sha256": "b"*64, "size": 1024, "filename": "plate-"+artifact+".3mf",
        "tool": "open", "adapter_id": "bambu", "content_role": handoff.ROLE, "user_id": "user", "session_id": "session",
        "jti": str(uuid.uuid4()), "iat": now, "nbf": now, "exp": now+90}


def encoded(value):
    return jwt.encode(value, handoff.signing_key(), algorithm="HS256")


def headers(grant, adapter="bambu"):
    return {"Authorization": "MakerVault-Handoff "+grant, "X-MakerVault-Handoff-Tool": "open",
            "X-MakerVault-Handoff-Role": handoff.ROLE, "X-MakerVault-Handoff-Adapter": adapter}


def issue(client, v, adapter="bambu"):
    return client.post("/plate-recipes/"+v.export_saved["id"]+"/handoff", json={**body(v), "adapter_id": adapter})


@pytest.mark.parametrize("adapter", ["bambu", "orca", "prusa"])
@pytest.mark.parametrize("role", ["administrator", "member", "viewer"])
def test_exact_scoped_grant_redeems_without_cookie_and_cannot_write(client, export_vault, monkeypatch, adapter, role):
    v = export_vault; mutate(v, "UPDATE useraccount SET role=?", (role,))
    artifacts = []; real = handoff.generate
    def observe(*a, **k):
        artifact = real(*a, **k); artifacts.append(artifact); return artifact
    monkeypatch.setattr(handoff, "generate", observe)
    issued = issue(client, v, adapter)
    assert issued.status_code == 200, issued.text
    value = issued.json(); decoded = handoff.decode(value["grant"])
    assert value["content_role"] == handoff.ROLE and value["adapter_id"] == adapter
    assert set(decoded) == handoff.FIELDS and value["expires_in"] == 90
    assert decoded["version_id"] == v.export_saved["version_id"]
    assert decoded["recipe_sha256"] == v.export_saved["sha256"]
    assert artifacts[0].stream.closed
    assert str(v.storage) not in issued.text
    client.cookies.clear()
    downloaded = client.get(value["redeem_url"], headers=headers(value["grant"], adapter))
    assert downloaded.status_code == 200, downloaded.text
    assert hashlib.sha256(downloaded.content).hexdigest() == value["sha256"]
    assert len(downloaded.content) == value["size"]
    assert downloaded.headers["x-makersvault-plate-identity"] == value["artifact_id"]
    assert downloaded.headers["cache-control"] == "private, no-store"
    assert artifacts[1].stream.closed and v.export_path.read_bytes() == v.export_bytes
    # Short-lived reuse is deliberate, but it grants no session/write authority.
    assert client.get(value["redeem_url"], headers=headers(value["grant"], adapter)).content == downloaded.content
    assert client.post("/plate-recipes/"+v.export_saved["id"]+"/archive", headers=headers(value["grant"], adapter)).status_code == 401


@pytest.mark.parametrize("patch", [
    {"typ": "handoff"}, {"tool": "slicer"}, {"content_role": "prepared"}, {"adapter_id": "cura"}, {"adapter_id": []},
    {"size": True}, {"size": 0}, {"size": 268435457}, {"sha256": "bad"}, {"file_id": "c"*64},
    {"filename": "../plate.3mf"}, {"exporter": "future-v2"}, {"jti": "nonce"}, {"user_id": "../private"},
    {"iat": True}, {"nbf": 1}, {"exp": 1}, {"write": True}, {"aud": "import"}, {"iss": "wrong"},
])
def test_signed_but_wrong_scope_shape_or_identity_is_rejected(patch):
    value = payload(); value.update(patch)
    with pytest.raises(HTTPException) as error: handoff.decode(encoded(value))
    assert error.value.status_code == 401 and "Invalid or expired" in error.value.detail


def test_missing_fields_wrong_key_expired_and_cross_purpose_grants_rejected():
    value = payload()
    assert handoff.decode(encoded(value)) == value
    for name in handoff.FIELDS:
        missing = {key: item for key, item in value.items() if key != name}
        with pytest.raises(HTTPException): handoff.decode(encoded(missing))
    with pytest.raises(HTTPException):
        handoff.decode(jwt.encode(value, auth._handoff_signing_key(), algorithm="HS256"))
    with pytest.raises(HTTPException): auth.decode_handoff_token(encoded(value))
    expired = {**value, "iat": value["iat"]-100, "nbf": value["nbf"]-100, "exp": value["exp"]-100}
    with pytest.raises(HTTPException): handoff.decode(encoded(expired))
    for token in ("", "a"*4097, None, "not.a.jwt"):
        with pytest.raises(HTTPException): handoff.decode(token)


@pytest.mark.parametrize("fault", ["csrf", "origin", "anonymous", "extra", "adapter", "duplicate"])
def test_creation_denied_before_generation(client, export_vault, monkeypatch, fault):
    v = export_vault
    request = {**body(v), "adapter_id": "bambu"}
    if fault == "csrf": client.headers.pop("X-CSRF-Token")
    elif fault == "origin": client.headers["Origin"] = "https://wrong.example.test"
    elif fault == "anonymous": client.cookies.clear()
    elif fault == "extra": request["file_path"] = "/private"
    elif fault == "adapter": request["adapter_id"] = "cura"
    monkeypatch.setattr(handoff, "generate", lambda *a, **k: pytest.fail("denied grant generated bytes"))
    path = "/plate-recipes/"+v.export_saved["id"]+"/handoff"
    response = (client.post(path, content='{"adapter_id":"bambu","adapter_id":"orca"}', headers={"Content-Type":"application/json"})
                if fault == "duplicate" else client.post(path, json=request))
    assert response.status_code in {401, 403, 422}


@pytest.mark.parametrize("fault", ["authorization", "tool", "role", "adapter"])
def test_redemption_denied_before_generation(client, export_vault, monkeypatch, fault):
    value = issue(client, export_vault).json(); request_headers = headers(value["grant"])
    key = {"authorization": "Authorization", "tool": "X-MakerVault-Handoff-Tool", "role": "X-MakerVault-Handoff-Role", "adapter": "X-MakerVault-Handoff-Adapter"}[fault]
    request_headers[key] = "wrong"
    monkeypatch.setattr(handoff, "generate", lambda *a, **k: pytest.fail("denied grant generated bytes"))
    assert client.get(value["redeem_url"], headers=request_headers).status_code in {401, 403}


@pytest.mark.parametrize("sql", [
    "UPDATE useraccount SET enabled=0", "UPDATE useraccount SET password_change_required=1",
    "UPDATE browsersession SET revoked_at=1", "UPDATE browsersession SET idle_expires_at=0",
    "UPDATE asset SET deleted_at='now' WHERE id='export-asset'", "UPDATE project SET deleted_at='now'",
    "UPDATE platerecipe SET archived_at='now'", "DELETE FROM printerpreset", "DELETE FROM artifactrevision WHERE id='export-revision'",
])
def test_lifecycle_and_issuing_authority_rechecked_on_every_redemption(client, export_vault, monkeypatch, sql):
    v = export_vault; value = issue(client, v).json()
    mutate(v, sql)
    monkeypatch.setattr(plate_export_service, "open_regular", lambda *a: pytest.fail("unavailable authority opened source"))
    client.cookies.clear()
    assert client.get(value["redeem_url"], headers=headers(value["grant"])).status_code in {403, 404, 409}


def test_source_mutation_between_issue_and_redemption_is_not_cached(client, export_vault):
    v = export_vault; value = issue(client, v).json()
    changed = bytearray(v.export_bytes); changed[0] ^= 1; v.export_path.write_bytes(changed)
    assert client.get(value["redeem_url"], headers=headers(value["grant"])).status_code == 409


@pytest.mark.parametrize("field,value", [("sha256", "c"*64), ("size", 1), ("exp", 1)])
def test_redemption_exact_identity_and_expiry_checked_again_and_artifacts_closed(export_vault, monkeypatch, field, value):
    v = export_vault
    issued = call(v, handoff.create, v.export_saved["id"], {**body(v), "adapter_id": "bambu"})
    claims = handoff.decode(issued["grant"]); claims[field] = value
    artifacts = []; real = handoff.generate
    def observed(*a, **k):
        result = real(*a, **k); artifacts.append(result); return result
    monkeypatch.setattr(handoff, "generate", observed)
    with pytest.raises(HTTPException):
        handoff.redeem(v.engine, claims, cancelled=threading.Event(), deadline=time.monotonic()+10)
    assert all(item.stream.closed for item in artifacts)
