import hashlib
import json
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

import auth
import preset_routes
from session_service import cookie_policy, create_browser_session
from test_printer_presets import ORIGIN, fixture_candidate, vault


@pytest.fixture
def client(vault, monkeypatch):
    monkeypatch.setattr(auth, "engine", vault.engine)
    monkeypatch.setattr(preset_routes, "engine", vault.engine)
    monkeypatch.setenv("CORS_ORIGINS", ORIGIN)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.router.routes.extend(preset_routes.router.routes)
    created = create_browser_session(vault.engine, user_id=vault.principal.user_id,
                                     client_address=None, user_agent=None)
    with TestClient(app, base_url=ORIGIN) as client:
        client.cookies.set(cookie_policy().session_name, created.secret)
        client.headers.update({"Origin": ORIGIN, "X-CSRF-Token": created.csrf_token})
        yield client


def claimed(client):
    response = client.post("/preset-imports", json={"adapter_id": "bambu"})
    assert response.status_code == 201, response.text
    assert response.headers["cache-control"] == "private, no-store"
    request = response.json()
    launch = urlsplit(request["launch_url"])
    assert (launch.scheme, launch.netloc, launch.path) == ("makersvault-open", "import-presets", "")
    cap = parse_qs(urlsplit(request["launch_url"]).query)["capability"][0]
    path = "/preset-imports/" + request["id"]
    verifier = "c" * 64
    scoped = {"Authorization": "Bearer " + cap, "X-MakersVault-Origin": ORIGIN,
              "X-MakersVault-Verifier": verifier}
    response = client.post(path + "/claim", headers=scoped,
        json={"schema_version": 1, "adapter_id": "bambu", "challenge": hashlib.sha256(verifier.encode()).hexdigest()})
    assert response.status_code == 200, response.text
    return path, scoped, response.json()["matching_code"]


def test_http_two_consents_and_redacted_scoped_status(client, vault):
    path, scoped, code = claimed(client)
    payload = {"schema_version": 1, "presets": [fixture_candidate()]}
    assert client.post(path + "/submit", headers=scoped, json=payload).status_code == 409
    assert client.post(path + "/approve", json={"matching_code": code}).status_code == 200
    submitted = client.post(path + "/submit", headers=scoped, json=payload)
    assert submitted.status_code == 200
    preview = client.get(path)
    assert preview.json()["preview"] == payload
    assert "launch_url" not in preview.json()
    status = client.get(path + "/bridge-status", headers=scoped)
    assert status.status_code == 200
    assert "preview" not in status.json() and "capability" not in status.text
    committed = client.post(path + "/commit", json={
        "preview_digest": submitted.json()["preview_digest"], "selections": [{
            "index": 0, "machine_id": vault.machine_id, "label": "HTTP fixture", "preset_id": None,
            "expected_version": None, "overrides": {}}]})
    assert committed.status_code == 200, committed.text
    assert len(client.get("/printer-presets").json()["items"]) == 1


@pytest.mark.parametrize("fault", ["csrf", "origin", "viewer", "anonymous", "unknown", "http"])
def test_http_creation_authority(client, vault, fault):
    body = {"adapter_id": "bambu"}
    if fault == "csrf": client.headers.pop("X-CSRF-Token")
    elif fault == "origin": client.headers["Origin"] = "https://other.example.test"
    elif fault == "viewer":
        with vault.engine.begin() as connection:
            connection.exec_driver_sql("UPDATE useraccount SET role='viewer'")
    elif fault == "anonymous": client.cookies.clear()
    elif fault == "unknown": body["path"] = "/private/not-allowed"
    else: client.headers["Origin"] = "http://vault.example.test"
    assert client.post("/preset-imports", json=body).status_code in {401, 403, 422}


@pytest.mark.parametrize("body,expected", [('{"adapter_id":"bambu","adapter_id":"orca"}', 422),
    ('{"adapter_id":NaN}', 422), ('[]', 422), ('[' * 2000, 422), (' ' * 4097, 413)])
def test_http_json_budget_and_ambiguity(client, body, expected):
    assert client.post("/preset-imports", content=body,
        headers={"Content-Type": "application/json"}).status_code == expected


def test_scoped_secret_alone_never_grants_session_authority(client):
    path, scoped, _ = claimed(client)
    client.cookies.clear()
    assert client.get("/printer-presets", headers=scoped).status_code == 401
    assert client.get(path, headers=scoped).status_code == 401
    assert client.post(path + "/commit", headers=scoped, json={}).status_code == 401
    assert client.get(path + "/bridge-status", headers=scoped).status_code == 200
    scoped["X-MakersVault-Verifier"] = "d" * 64
    assert client.get(path + "/bridge-status", headers=scoped).status_code == 401


def test_unauthorized_submission_rejected_before_body_decode(client):
    path, scoped, _ = claimed(client)
    scoped["Authorization"] = "Bearer " + "e" * 64
    response = client.post(path + "/submit", headers={**scoped, "Content-Type": "application/json"}, content=b" " * (2 * 1024 * 1024 + 1))
    assert response.status_code == 401
    assert "e" * 64 not in response.text
