import asyncio
import json
import threading

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

import auth
import plate_jobs
import plate_routes
import plate_service
from plate_geometry import PlateError
from preset_routes import bounded_json
from session_service import cookie_policy, create_browser_session
from test_plate_service import planning_vault, core, mutate, version_count
from test_plate_persistence import plate_vault
from test_printer_presets import ORIGIN, vault


@pytest.fixture
def http_app(planning_vault, monkeypatch):
    monkeypatch.setattr(auth, "engine", planning_vault.engine)
    monkeypatch.setattr(plate_routes, "engine", planning_vault.engine)
    monkeypatch.setenv("CORS_ORIGINS", ORIGIN)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.router.routes.extend(plate_routes.router.routes)
    return app


@pytest.fixture
def client(http_app, planning_vault):
    created = create_browser_session(planning_vault.engine, user_id=planning_vault.principal.user_id,
                                     client_address=None, user_agent=None)
    with TestClient(http_app, base_url=ORIGIN) as client:
        client.cookies.set(cookie_policy().session_name, created.secret)
        client.headers.update({"Origin": ORIGIN, "X-CSRF-Token": created.csrf_token})
        yield client


def test_http_real_analysis_arrange_create_version_read_and_archive(client, planning_vault):
    v = planning_vault
    analyzed = client.post("/project/fixture-project/plate-analysis", json={"revision_ids": ["fixture-revision"]})
    assert analyzed.status_code == 200, analyzed.text
    assert analyzed.json()["requires_dimension_confirmation"]
    body = core(v)
    layout = client.post("/project/fixture-project/plate-layout", json={**body, "recipe_id": None, "operation": "arrange"})
    assert layout.status_code == 200, layout.text
    assert layout.json()["can_generate"]
    body["instances"][0]["transform"] = layout.json()["content"]["instances"][0]["transform"]
    created = client.post("/project/fixture-project/plates", json={**body, "name": "HTTP plate", "expected_version": None})
    assert created.status_code == 201, created.text
    assert created.headers["Cache-Control"] == "private, no-store"
    saved = created.json(); path = "/plate-recipes/"+saved["id"]
    body.update(base_version_id=saved["version_id"], preset=None)
    next_version = client.post(path+"/versions", json={**body, "name": "HTTP plate v2", "expected_version": 1})
    assert next_version.status_code == 201 and next_version.json()["version"] == 2
    assert client.get(path).json()["current_version"] == 2
    assert client.get(path+"/versions/1").json()["version"]["sha256"] == saved["sha256"]
    assert len(client.get(path+"/versions").json()["items"]) == 2
    assert len(client.get("/project/fixture-project/plates").json()["items"]) == 2
    assert client.post(path+"/archive").status_code == 200
    assert len(client.get("/project/fixture-project/plates").json()["items"]) == 1
    assert client.post(path+"/restore").status_code == 200
    assert str(v.storage) not in json.dumps([analyzed.json(), layout.json(), client.get(path).json()])


@pytest.mark.parametrize("fault", ["csrf", "origin", "viewer", "anonymous", "password"])
def test_unauthorized_write_never_enters_source_worker(client, planning_vault, monkeypatch, fault):
    if fault == "csrf": client.headers.pop("X-CSRF-Token")
    elif fault == "origin": client.headers["Origin"] = "https://wrong.example.test"
    elif fault == "viewer": mutate(planning_vault, "UPDATE useraccount SET role='viewer'")
    elif fault == "anonymous": client.cookies.clear()
    else: mutate(planning_vault, "UPDATE useraccount SET password_change_required=1")
    monkeypatch.setattr(plate_service, "analyze", lambda *a, **k: pytest.fail("unauthorized source worker"))
    response = client.post("/project/fixture-project/plate-analysis", json={"revision_ids": ["fixture-revision"]})
    assert response.status_code in {401, 403}
    assert version_count(planning_vault) == 1


def test_viewer_reads_history_but_cannot_plan_or_mutate(client, planning_vault):
    mutate(planning_vault, "UPDATE useraccount SET role='viewer'")
    for path in ("/project/fixture-project/plates", "/plate-recipes/fixture-recipe", "/plate-recipes/fixture-recipe/versions", "/plate-recipes/fixture-recipe/versions/1"):
        response = client.get(path)
        assert response.status_code == 200 and response.headers["Cache-Control"] == "private, no-store"
    for path in ("/project/fixture-project/plates", "/project/fixture-project/plate-layout", "/plate-recipes/fixture-recipe/versions", "/plate-recipes/fixture-recipe/archive", "/plate-recipes/fixture-recipe/restore", "/plate-recipes/fixture-recipe/permanent"):
        assert client.post(path, json={}).status_code == 403


@pytest.mark.parametrize("body,status", [('{"revision_ids":[],"revision_ids":[]}', 422), ('{"revision_ids":NaN}', 422),
    ('[]', 422), ('['*2000, 422), (' '*16385, 413)])
def test_bounded_json_refuses_duplicate_nonfinite_deep_or_oversized_body(client, body, status):
    assert client.post("/project/fixture-project/plate-analysis", content=body,
                       headers={"Content-Type": "application/json"}).status_code == status


def test_media_type_missing_fields_and_pagination_rejected(client):
    assert client.post("/project/fixture-project/plate-analysis", content=b"{}").status_code == 415
    assert client.post("/project/fixture-project/plate-layout", json={}).status_code == 422
    assert client.get("/project/fixture-project/plates?limit=201").status_code == 422
    assert client.get("/plate-recipes/fixture-recipe/versions?offset=-1").status_code == 422
    assert client.get("/plate-recipes/fixture-recipe/versions/0").status_code == 422


@pytest.mark.parametrize("code,status", [("plate_jobs_busy", 429), ("plate_deadline", 408), ("plate_cancelled", 499),
    ("stl_source_changed", 409), ("plate_worker_failed", 503), ("/private/path/secret.stl", 422)])
def test_public_error_mapping_never_reflects_worker_data(client, monkeypatch, code, status):
    def failed(*args, **kwargs): raise PlateError(code)
    monkeypatch.setattr(plate_service, "analyze", failed)
    result = client.post("/project/fixture-project/plate-analysis", json={"revision_ids": ["fixture-revision"]})
    assert result.status_code == status
    assert code not in result.text
    if status == 429: assert result.headers["Retry-After"] == "2"


def test_permanent_deletion_requires_current_admin_recent_auth_and_confirmation(client, planning_vault):
    v = planning_vault; path = "/plate-recipes/fixture-recipe"
    assert client.post(path+"/archive").status_code == 200
    confirmation = {"confirmation": "PERMANENTLY DELETE PLATE"}
    mutate(v, "UPDATE browsersession SET reauthenticated_at=0")
    assert client.post(path+"/permanent", json=confirmation).status_code == 403
    mutate(v, "UPDATE browsersession SET reauthenticated_at=strftime('%s','now')")
    mutate(v, "UPDATE useraccount SET role='member'")
    assert client.post(path+"/permanent", json=confirmation).status_code == 403
    mutate(v, "UPDATE useraccount SET role='administrator'")
    assert client.post(path+"/permanent", json={"confirmation": "wrong"}).status_code == 400
    assert client.post(path+"/permanent", json=confirmation).status_code == 200
    assert client.get(path).status_code == 404
    assert v.source_path.is_file()


def test_actual_asgi_disconnect_cancels_owned_job_after_bounded_body(http_app, planning_vault, monkeypatch):
    created = create_browser_session(planning_vault.engine, user_id=planning_vault.principal.user_id,
                                     client_address=None, user_agent=None)
    started, finished = threading.Event(), threading.Event()
    def work(*args, cancelled, deadline):
        started.set()
        try: assert cancelled.wait(2)
        finally: finished.set()
        raise PlateError("plate_cancelled")
    monkeypatch.setattr(plate_service, "analyze", work)
    monkeypatch.setattr(plate_jobs, "_JOBS", threading.BoundedSemaphore(1))
    scope = {"type": "http", "http_version": "1.1", "method": "POST", "scheme": "https", "path": "/project/fixture-project/plate-analysis",
             "query_string": b"", "root_path": "", "server": ("vault.example.test", 443), "client": ("127.0.0.1", 12345),
             "headers": [(b"content-type", b"application/json"), (b"origin", ORIGIN.encode()), (b"x-csrf-token", created.csrf_token.encode()),
                         (b"cookie", f"{cookie_policy().session_name}={created.secret}".encode())]}
    async def run():
        sent, consumed = [], False
        async def receive():
            nonlocal consumed
            if not consumed:
                consumed = True
                return {"type": "http.request", "body": b'{"revision_ids":["fixture-revision"]}', "more_body": False}
            if started.is_set(): return {"type": "http.disconnect"}
            await asyncio.sleep(.01)
            return {"type": "http.request", "body": b"", "more_body": False}
        async def send(message): sent.append(message)
        await asyncio.wait_for(http_app(scope, receive, send), 3)
        assert await asyncio.to_thread(finished.wait, 2)
        assert sent[0]["status"] == 499
    asyncio.run(run())
    assert version_count(planning_vault) == 1


@pytest.mark.parametrize("length", ["-1", "9"*5000, "١٢"])
def test_body_length_is_bounded_before_integer_conversion(length):
    class Request:
        headers = {"content-type": "application/json", "content-length": length}
        async def stream(self):
            pytest.fail("invalid length must fail before reading")
            yield b""
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as error: asyncio.run(bounded_json(Request(), 100))
    assert error.value.status_code == 400
