import asyncio
import copy
import hashlib
import io
import json
import os
import threading
import time
from types import SimpleNamespace
import zipfile

from fastapi import HTTPException
import pytest
from sqlmodel import Session

from models import ArtifactRevision, Asset, ProjectMembership
import plate_export_service as service
import plate_jobs
import plate_routes
import plate_service
from plate_geometry import PlateError
from test_plate_export import export_fixture, export
from test_plate_http import client, http_app
from test_plate_service import planning_vault, mutate, call
from test_plate_persistence import plate_vault
from test_printer_presets import vault


@pytest.fixture
def export_vault(planning_vault):
    v = planning_vault
    content, data = export_fixture(copies=2)
    source = content["instances"][0]["source"]
    key = "export-source/original.stl"
    path = v.storage / key; path.parent.mkdir(); path.write_bytes(data)
    with Session(v.engine) as session:
        session.add(Asset(id="export-asset", name="Export fixture", filename="fixture.stl", mime="model/stl", size=len(data), storage_path=key))
        session.commit()
        session.add(ArtifactRevision(id="export-revision", asset_id="export-asset", revision_number=1, created_at=content["captured_at"],
            filename="fixture.stl", mime="model/stl", size=len(data), sha256=source["sha256"], content_state="ready", storage_path=key))
        session.add(ProjectMembership(project_id="fixture-project", asset_id="export-asset", created_at=content["captured_at"]))
        session.commit()
    body = {"base_version_id": None, "preset": {"id": "fixture-preset", "version": 1}, "spacing_mm": 2, "clearance_mm": 1,
        "instances": [{"id": value["id"], "revision_id": "export-revision", "sha256": source["sha256"], "units": value["units"],
            "units_confirmed": True, "transform": value["transform"]} for value in content["instances"]], "name": "Export fixture", "expected_version": None}
    saved = call(v, plate_service.save, "fixture-project", None, body)
    v.export_saved, v.export_path, v.export_bytes, v.export_body = saved, path, data, body
    return v


def generated(v):
    saved = v.export_saved
    return call(v, service.generate, saved["id"], saved["version_id"], saved["sha256"])


def body(v):
    return {key: v.export_saved[key] for key in ("version_id", "sha256")}


def url(v):
    return "/plate-recipes/"+v.export_saved["id"]+"/export"


def test_export_is_exact_ephemeral_repeatable_and_does_not_create_new_recipe_or_source(export_vault, open_descriptors):
    v = export_vault
    before = open_descriptors()
    artifact = generated(v)
    try:
        actual = artifact.stream.read()
        content = plate_service.recipe_detail(v.engine, v.export_saved["id"])["version"]["content"]
        assert (actual, artifact.metadata) == export(content, v.export_bytes)
        assert artifact.filename.endswith(".3mf") and artifact.recipe_sha256 == v.export_saved["sha256"]
        assert os.fstat(artifact.stream.fileno()).st_nlink == 0
    finally:
        artifact.close(); artifact.close()
    assert artifact.stream.closed
    assert open_descriptors() <= before
    assert v.export_path.read_bytes() == v.export_bytes
    assert len(plate_service.list_versions(v.engine, v.export_saved["id"])) == 1


def test_viewer_can_export_saved_version_but_not_write_it(export_vault):
    v = export_vault; mutate(v, "UPDATE useraccount SET role='viewer'")
    generated(v).close()
    with pytest.raises(HTTPException) as error:
        call(v, plate_service.save, "fixture-project", None, v.export_body)
    assert error.value.status_code == 403


@pytest.mark.parametrize("change", ["trashed", "revision_deleted", "target_deleted", "project_trashed", "recipe_archived", "disabled", "revoked", "expired", "password"])
def test_unavailable_authority_or_lifecycle_refused_before_reading(export_vault, monkeypatch, change):
    v = export_vault
    statements = {
        "trashed": "UPDATE asset SET deleted_at='now' WHERE id='export-asset'",
        "revision_deleted": "DELETE FROM artifactrevision WHERE id='export-revision'",
        "target_deleted": "DELETE FROM printerpreset WHERE id='fixture-preset'",
        "project_trashed": "UPDATE project SET deleted_at='now'",
        "recipe_archived": "UPDATE platerecipe SET archived_at='now'",
        "disabled": "UPDATE useraccount SET enabled=0",
        "revoked": "UPDATE browsersession SET revoked_at=1",
        "expired": "UPDATE browsersession SET idle_expires_at=0",
        "password": "UPDATE useraccount SET password_change_required=1",
    }
    mutate(v, statements[change])
    monkeypatch.setattr(service, "open_regular", lambda *a: pytest.fail("Unavailable source/authority opened a file"))
    with pytest.raises(HTTPException):
        generated(v)


@pytest.mark.parametrize("change", ["source_trashed", "project_trashed", "recipe_archived", "disabled", "revoked", "expired", "target_archived", "target_deleted", "storage_path"])
def test_live_state_rechecked_after_worker_and_output_closed_on_race(export_vault, monkeypatch, change):
    v = export_vault; real = service.export_descriptors; streams = []
    statements = {
        "source_trashed": "UPDATE asset SET deleted_at='now' WHERE id='export-asset'",
        "project_trashed": "UPDATE project SET deleted_at='now'",
        "recipe_archived": "UPDATE platerecipe SET archived_at='now'",
        "disabled": "UPDATE useraccount SET enabled=0", "revoked": "UPDATE browsersession SET revoked_at=1",
        "expired": "UPDATE browsersession SET idle_expires_at=0",
        "target_archived": "UPDATE printerpreset SET archived_at='now'", "target_deleted": "DELETE FROM printerpreset",
        "storage_path": "UPDATE artifactrevision SET storage_path='changed/path.stl' WHERE id='export-revision'",
    }
    def changed(output, *args, **kwargs):
        streams.append(output)
        result = real(output, *args, **kwargs)
        mutate(v, statements[change])
        return result
    monkeypatch.setattr(service, "export_descriptors", changed)
    with pytest.raises(HTTPException):
        generated(v)
    assert len(streams) == 1 and streams[0].closed


def test_archived_targets_detached_sources_and_old_exact_version_remain_explicitly_exportable(export_vault):
    v = export_vault
    old = v.export_saved
    next_body = {**copy.deepcopy(v.export_body), "base_version_id": old["version_id"], "preset": None, "expected_version": 1}
    next_body["instances"][0]["transform"] = None
    updated = call(v, plate_service.save_version, old["id"], next_body)
    assert not updated["validation"]["valid"]
    mutate(v, "UPDATE printerpreset SET archived_at='now'")
    mutate(v, "UPDATE machineprofile SET archived_at='now'")
    mutate(v, "DELETE FROM projectmembership")
    generated(v).close()  # old valid immutable version, not latest invalid draft
    with pytest.raises(PlateError, match="layout_invalid"):
        call(v, service.generate, old["id"], updated["version_id"], updated["sha256"])


def test_source_change_or_missing_file_is_not_hidden_by_saved_geometry(export_vault):
    v = export_vault
    modified = bytearray(v.export_bytes); modified[0] ^= 1
    v.export_path.write_bytes(modified)
    with pytest.raises(PlateError, match="source_changed"):
        generated(v)
    v.export_path.unlink()
    with pytest.raises(PlateError, match="source_unavailable"):
        generated(v)


def test_wrong_version_or_digest_cannot_select_another_recipe(export_vault):
    v = export_vault
    for version_id, sha in (("fixture-version", v.export_saved["sha256"]), (v.export_saved["version_id"], "0"*64)):
        with pytest.raises(HTTPException) as error:
            call(v, service.generate, v.export_saved["id"], version_id, sha)
        assert error.value.status_code == 409


def test_output_capacity_is_held_until_download_closes_and_freed_on_generation_error(export_vault, monkeypatch):
    v = export_vault
    monkeypatch.setattr(service, "_OUTPUTS", threading.BoundedSemaphore(1))
    first = generated(v)
    with pytest.raises(PlateError, match="exports_busy"):
        generated(v)
    first.close()
    def invalid(*a, **k): raise PlateError("plate_deadline")
    real = service.export_descriptors
    monkeypatch.setattr(service, "export_descriptors", invalid)
    with pytest.raises(PlateError, match="deadline"):
        generated(v)
    monkeypatch.setattr(service, "export_descriptors", real)
    generated(v).close()


def test_disk_full_is_redacted_and_releases_slot(export_vault, monkeypatch):
    import errno
    def unavailable(*a, **k): raise OSError(errno.ENOSPC, "PRIVATE_PATH")
    monkeypatch.setattr(service.tempfile, "TemporaryFile", unavailable)
    monkeypatch.setattr(service, "_OUTPUTS", threading.BoundedSemaphore(1))
    with pytest.raises(PlateError, match="storage_unavailable") as error:
        generated(export_vault)
    assert "PRIVATE" not in str(error.value) and service._OUTPUTS.acquire(False)
    service._OUTPUTS.release()


def test_generated_digest_is_recomputed_by_parent_not_just_trusted(export_vault, monkeypatch):
    real = service.export_descriptors
    def corrupted(output, *args, **kwargs):
        result = real(output, *args, **kwargs)
        output.write(b"X"); output.seek(0)
        return result
    monkeypatch.setattr(service, "export_descriptors", corrupted)
    with pytest.raises(PlateError, match="response_invalid"):
        generated(export_vault)


def test_http_viewer_exact_download_private_headers_and_resources_closed(client, export_vault, monkeypatch):
    v = export_vault; mutate(v, "UPDATE useraccount SET role='viewer'")
    artifacts = []; real = service.generate
    def observed(*a, **k):
        value = real(*a, **k); artifacts.append(value); return value
    monkeypatch.setattr(service, "generate", observed)
    response = client.post(url(v), json=body(v))
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "model/3mf"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-makersvault-content-sha256"] == hashlib.sha256(response.content).hexdigest()
    assert int(response.headers["content-length"]) == len(response.content)
    assert len(zipfile.ZipFile(io.BytesIO(response.content)).namelist()) == 3
    assert artifacts[0].stream.closed and v.export_path.read_bytes() == v.export_bytes


@pytest.mark.parametrize("fault", ["csrf", "origin", "anonymous", "disabled", "extra_body", "duplicate_body"])
def test_http_denial_before_generation(client, export_vault, monkeypatch, fault):
    v = export_vault; request = body(v)
    if fault == "csrf": client.headers.pop("X-CSRF-Token")
    elif fault == "origin": client.headers["Origin"] = "https://wrong.example.test"
    elif fault == "anonymous": client.cookies.clear()
    elif fault == "disabled": mutate(v, "UPDATE useraccount SET enabled=0")
    elif fault == "extra_body": request["path"] = "/private/file.stl"
    monkeypatch.setattr(service, "generate", lambda *a, **k: pytest.fail("Denied export generated bytes"))
    response = (client.post(url(v), content='{"version_id":"x","version_id":"y","sha256":"x"}', headers={"Content-Type": "application/json"})
                if fault == "duplicate_body" else client.post(url(v), json=request))
    assert response.status_code in {401, 403, 422}


def test_http_mesh_errors_explain_no_automatic_repair_and_no_private_path(client, planning_vault):
    response = client.post("/plate-recipes/fixture-recipe/export", json={"version_id": "fixture-version", "sha256": __import__("preset_contract").digest(planning_vault.recipe_content)})
    assert response.status_code == 422 and "original was not repaired or changed" in response.text
    assert str(planning_vault.storage) not in response.text


@pytest.mark.parametrize("completion", ["late", "already_done", "delivered"])
def test_job_disposal_covers_disconnection_completion_races_without_disposing_delivered_value(completion, monkeypatch):
    closed, started, release = threading.Event(), threading.Event(), threading.Event()
    value = SimpleNamespace(close=closed.set)
    def work(*, cancelled, deadline):
        started.set()
        if completion == "late": release.wait(2)
        return value
    class Request:
        async def is_disconnected(self):
            if completion == "already_done": await asyncio.sleep(.05)
            return completion != "delivered"
    async def run():
        if completion == "delivered":
            result = await plate_jobs.execute(Request(), work, dispose=lambda v: v.close())
            await asyncio.sleep(.05)
            assert result is value and not closed.is_set()
            result.close()
        else:
            with pytest.raises(PlateError, match="cancelled"):
                await plate_jobs.execute(Request(), work, dispose=lambda v: v.close())
            release.set()
            for _ in range(100):
                if closed.is_set(): break
                await asyncio.sleep(.01)
        assert closed.is_set()
    asyncio.run(run())


def test_stream_failure_closes_output_even_before_background_tasks(export_vault):
    artifact = generated(export_vault)
    response = plate_routes.PlateDownload(artifact)
    async def run():
        async def receive(): return {"type": "http.request"}
        async def send(_): raise OSError("fixture client disconnected")
        with pytest.raises(Exception):
            await response({"type": "http", "asgi": {"spec_version": "2.4"}}, receive, send)
    asyncio.run(run())
    assert artifact.stream.closed
