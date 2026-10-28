import copy
import json
import sqlite3
import threading
import time

from fastapi import HTTPException
import pytest
from sqlmodel import Session

from content_store import LocalContentStore
from models import ProjectMembership
from plate_contract import recipe_content
from plate_geometry import PlateError
from plate_recovery import audit_plates, FINDINGS
import plate_service as service
from preset_contract import digest
from test_plate_persistence import plate_vault
from test_printer_presets import vault


@pytest.fixture
def planning_vault(plate_vault, monkeypatch):
    import revision_workflow
    v = plate_vault
    monkeypatch.setattr(revision_workflow, "LOCAL_CONTENT_STORE", LocalContentStore(v.storage))
    with Session(v.engine) as session:
        session.add(ProjectMembership(project_id="fixture-project", asset_id="fixture-asset", created_at=service.timestamp()))
        session.commit()
    return v


def core(v, *, existing=False):
    content = v.recipe_content
    return {"base_version_id": "fixture-version" if existing else None,
            "preset": None if existing else {"id": "fixture-preset", "version": 1},
            "spacing_mm": 2, "clearance_mm": 1,
            "instances": [{"id": row["id"], "revision_id": row["source"]["revision_id"],
                           "sha256": row["source"]["sha256"], "units": row["units"], "units_confirmed": True,
                           "transform": copy.deepcopy(row["transform"])} for row in content["instances"]]}


def call(v, fn, *args):
    return fn(v.engine, v.principal, *args, cancelled=threading.Event(), deadline=time.monotonic()+10)


def save(v, body=None, *, existing=False):
    return call(v, service.save, "fixture-project", "fixture-recipe" if existing else None,
                {**(body or core(v, existing=existing)), "name": "My new plate", "expected_version": 1 if existing else None})


def mutate(v, sql, args=()):
    with v.engine.begin() as connection:
        connection.exec_driver_sql(sql, args)


def version_count(v):
    with sqlite3.connect(v.database) as connection:
        return connection.execute("SELECT COUNT(*) FROM platerecipeversion").fetchone()[0]


def test_full_byte_analysis_arrangement_save_and_immutable_history(planning_vault):
    v = planning_vault; before = v.source_path.read_bytes()
    analysis = call(v, service.analyze, "fixture-project", {"revision_ids": ["fixture-revision"]})
    assert analysis["units"] == "undeclared" and analysis["requires_dimension_confirmation"]
    assert analysis["sources"][0] == v.recipe_content["instances"][0]["source"]
    body = core(v)
    body["instances"][0]["transform"] = None
    second = copy.deepcopy(body["instances"][0]); second["id"] = "second"
    body["instances"].append(second)
    planned = call(v, service.plan, "fixture-project", None, body, "arrange")
    assert planned["can_generate"] and planned["content"]["validation"]["valid"]
    assert planned["source_status"] == [{"revision_id": "fixture-revision", "state": "verified", "detached": False}]
    for value, result in zip(body["instances"], planned["content"]["instances"]):
        value["transform"] = result["transform"]
    created = save(v, body)
    detail = service.recipe_detail(v.engine, created["id"])
    assert detail["requires_regeneration_check"] and detail["current_version"] == 1
    assert all(row["state"] == "requires_byte_check" for row in detail["source_status"])
    first = recipe_content(detail["version"]["content"])
    assert digest(first) == created["sha256"]
    body.update(base_version_id=created["version_id"], preset=None)
    body["instances"][0]["transform"] = None
    updated = call(v, service.save_version, created["id"], {**body, "name": "Edited", "expected_version": 1})
    assert updated["version"] == 2 and not updated["validation"]["valid"]
    assert service.recipe_detail(v.engine, created["id"], 1)["version"]["content"] == first
    assert len(service.list_versions(v.engine, created["id"])) == 2
    assert v.source_path.read_bytes() == before
    with sqlite3.connect(v.database) as connection:
        report = audit_plates(connection)
        assert {key: report[key] for key in FINDINGS} == {key: [] for key in FINDINGS}


@pytest.mark.parametrize("fault", ["extra", "bounds", "path", "digest", "units", "confirmation", "scale", "transform", "duplicate", "count", "spacing", "preset_version", "borrow", "wrong_base"])
def test_untrusted_request_cannot_supply_geometry_authority_or_implicit_units(planning_vault, fault):
    v = planning_vault; body = core(v); item = body["instances"][0]
    if fault == "extra": body["print_ready"] = True
    elif fault == "bounds": item["bounds"] = {"min": [0, 0, 0], "max": [1, 1, 1]}
    elif fault == "path": item["path"] = "/private.stl"
    elif fault == "digest": item["sha256"] = "0"*64
    elif fault == "units": item["units"] = "auto"
    elif fault == "confirmation": item["units_confirmed"] = 1
    elif fault == "scale": item["transform"]["scale"] = .5
    elif fault == "transform": item["transform"]["translation_mm"][0] = float("nan")
    elif fault == "duplicate": body["instances"].append(copy.deepcopy(item))
    elif fault == "count": body["instances"] = [{**item, "id": str(i)} for i in range(101)]
    elif fault == "spacing": body["spacing_mm"] = -1
    elif fault == "preset_version": body["preset"]["version"] = 2
    elif fault == "borrow": body["base_version_id"] = "fixture-version"
    else: body = core(v, existing=True); body["base_version_id"] = "wrong-version"
    with pytest.raises((HTTPException, ValueError)):
        save(v, body, existing=fault == "wrong_base")
    assert version_count(v) == 1


@pytest.mark.parametrize("change", ["trashed", "detached", "unready", "deleted", "nonstl", "project_trashed", "target_archived"])
def test_new_sources_and_targets_must_be_active_available_project_members(planning_vault, change):
    v = planning_vault
    statements = {"trashed": "UPDATE asset SET deleted_at='now'", "detached": "DELETE FROM projectmembership",
                  "unready": "UPDATE artifactrevision SET content_state='missing'", "deleted": "DELETE FROM artifactrevision",
                  "nonstl": "UPDATE artifactrevision SET filename='fixture.3mf'", "project_trashed": "UPDATE project SET deleted_at='now'",
                  "target_archived": "UPDATE printerpreset SET archived_at='now'"}
    mutate(v, statements[change])
    with pytest.raises(HTTPException): save(v)
    assert version_count(v) == 1


@pytest.mark.parametrize("change,reason", [("trash", "source_trashed"), ("missing", "source_missing"), ("delete", "source_deleted"), ("detach", "verified")])
def test_existing_sources_preserve_history_and_truthful_availability(planning_vault, change, reason):
    v = planning_vault; body = core(v, existing=True)
    statements = {"trash": "UPDATE asset SET deleted_at='now'", "missing": "UPDATE artifactrevision SET content_state='missing'",
                  "delete": "DELETE FROM artifactrevision", "detach": "DELETE FROM projectmembership"}
    mutate(v, statements[change])
    planned = call(v, service.plan, "fixture-project", "fixture-recipe", body, "validate")
    assert planned["source_status"][0]["state"] == reason
    assert planned["can_generate"] == (change == "detach")
    saved = save(v, body, existing=True)
    assert saved["version"] == 2
    assert service.recipe_detail(v.engine, "fixture-recipe")["version"]["content"]["instances"][0]["source"] == v.recipe_content["instances"][0]["source"]
    if change == "delete":
        with sqlite3.connect(v.database) as connection:
            assert connection.execute("SELECT revision_id FROM platerecipeinstance WHERE version_id=?", (saved["version_id"],)).fetchone()[0] is None


def test_source_rename_and_preset_refresh_never_replace_embedded_snapshot(planning_vault):
    v = planning_vault; original = copy.deepcopy(v.recipe_content)
    mutate(v, "UPDATE artifactrevision SET filename='renamed.stl'")
    mutate(v, "INSERT INTO printerpresetsnapshot SELECT 'new-snapshot',preset_id,2,content_json,sha256,created_at FROM printerpresetsnapshot")
    mutate(v, "UPDATE printerpreset SET current_version=2")
    save(v, existing=True)
    content = service.recipe_detail(v.engine, "fixture-recipe")["version"]["content"]
    assert content["preset"] == original["preset"]
    assert content["instances"][0]["source"] == original["instances"][0]["source"]


@pytest.mark.parametrize("deleted", [False, True])
def test_unavailable_target_is_embedded_not_reassociated(planning_vault, deleted):
    v = planning_vault
    mutate(v, "DELETE FROM printerpreset" if deleted else "UPDATE printerpreset SET archived_at='now'")
    planned = call(v, service.plan, "fixture-project", "fixture-recipe", core(v, existing=True), "validate")
    assert planned["target_warnings"] == ["preset_deleted" if deleted else "preset_archived"]
    assert planned["can_generate"] is not deleted
    saved = save(v, existing=True)
    with sqlite3.connect(v.database) as connection:
        assert connection.execute("SELECT preset_id FROM platerecipeversion WHERE id=?", (saved["version_id"],)).fetchone()[0] == (None if deleted else "fixture-preset")


@pytest.mark.parametrize("fault", ["changed_bytes", "missing_bytes", "symlink"])
def test_analysis_refuses_unverified_real_bytes_without_persisting(planning_vault, fault):
    v = planning_vault
    if fault == "changed_bytes":
        data = bytearray(v.source_path.read_bytes()); data[0] ^= 1; v.source_path.write_bytes(data)
    else:
        original = v.source_path.with_suffix(".held"); v.source_path.rename(original)
        if fault == "symlink": v.source_path.symlink_to(original)
    with pytest.raises((PlateError, HTTPException)): save(v)
    assert version_count(v) == 1


@pytest.mark.parametrize("mutation", ["role", "revoked", "disabled", "expired", "password", "detach", "trash", "target", "project"])
def test_mutation_during_computation_is_rechecked_before_atomic_save(planning_vault, monkeypatch, mutation):
    v = planning_vault; compute = service._compute
    statements = {"role": "UPDATE useraccount SET role='viewer'", "revoked": "UPDATE browsersession SET revoked_at=1",
                  "disabled": "UPDATE useraccount SET enabled=0", "expired": "UPDATE browsersession SET idle_expires_at=1",
                  "password": "UPDATE useraccount SET password_change_required=1", "detach": "DELETE FROM projectmembership",
                  "trash": "UPDATE asset SET deleted_at='now'", "target": "UPDATE printerpreset SET archived_at='now'",
                  "project": "UPDATE project SET deleted_at='now'"}
    def changed(*args):
        result = compute(*args)
        mutate(v, statements[mutation])
        return result
    monkeypatch.setattr(service, "_compute", changed)
    with pytest.raises(HTTPException): save(v)
    assert version_count(v) == 1


def test_version_conflict_and_duplicate_active_names_are_atomic(planning_vault):
    v = planning_vault
    first = save(v)
    with pytest.raises(HTTPException) as error: save(v)
    assert error.value.status_code == 409 and version_count(v) == 2
    body = core(v, existing=True)
    with pytest.raises(HTTPException):
        call(v, service.save, "fixture-project", "fixture-recipe", {**body, "name": "Conflict", "expected_version": 2})
    assert service.recipe_detail(v.engine, first["id"])["current_version"] == 1
    # A stale save loses even if another valid version is committed during its analysis.
    original_compute = service._compute
    advanced = False
    def competing(*args):
        nonlocal advanced
        result = original_compute(*args)
        if not advanced:
            advanced = True
            call(v, service.save_version, "fixture-recipe", {**body, "name": "Concurrent", "expected_version": 1})
        return result
    from unittest.mock import patch
    with patch.object(service, "_compute", competing), pytest.raises(HTTPException) as conflict:
        call(v, service.save_version, "fixture-recipe", {**body, "name": "Lost", "expected_version": 1})
    assert conflict.value.status_code == 409 and version_count(v) == 3
    assert service.recipe_detail(v.engine, "fixture-recipe")["name"] == "Concurrent"


def test_archive_restore_and_permanent_delete_remove_only_owned_metadata(planning_vault):
    v = planning_vault
    with pytest.raises(HTTPException): service.delete_recipe(v.engine, v.principal, "fixture-recipe", {"confirmation": "PERMANENTLY DELETE PLATE"})
    service.archive_recipe(v.engine, v.principal, "fixture-recipe", True)
    assert service.list_recipes(v.engine, "fixture-project") == []
    assert len(service.list_recipes(v.engine, "fixture-project", True)) == 1
    assert service.recipe_detail(v.engine, "fixture-recipe")["archived_at"]
    with pytest.raises(HTTPException): save(v, existing=True)
    service.archive_recipe(v.engine, v.principal, "fixture-recipe", False)
    assert len(service.list_recipes(v.engine, "fixture-project")) == 1
    service.archive_recipe(v.engine, v.principal, "fixture-recipe", True)
    with pytest.raises(HTTPException): service.delete_recipe(v.engine, v.principal, "fixture-recipe", {"confirmation": "wrong"})
    service.delete_recipe(v.engine, v.principal, "fixture-recipe", {"confirmation": "PERMANENTLY DELETE PLATE"})
    assert version_count(v) == 0 and v.source_path.is_file()
    with sqlite3.connect(v.database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM asset").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM printerpreset").fetchone()[0] == 1


def test_cancel_before_write_keeps_no_partial_recipe(planning_vault, monkeypatch):
    v = planning_vault; original = service._compute; cancelled = threading.Event()
    def finished(*args):
        result = original(*args); cancelled.set(); return result
    monkeypatch.setattr(service, "_compute", finished)
    with pytest.raises(PlateError, match="cancelled"):
        service.save(v.engine, v.principal, "fixture-project", None, {**core(v), "name": "Cancelled", "expected_version": None},
                     cancelled=cancelled, deadline=time.monotonic()+10)
    assert version_count(v) == 1


@pytest.mark.parametrize("outside", [False, True])
def test_actual_mounted_source_resolution_obeys_configured_root(planning_vault, tmp_path, monkeypatch, outside):
    import mount_import
    v = planning_vault
    root = tmp_path / "mount"; root.mkdir()
    path = (tmp_path if outside else root) / "mounted.stl"
    v.source_path.rename(path)
    mutate(v, "UPDATE artifactrevision SET storage_path=NULL,source_path=?", (str(path),))
    monkeypatch.setattr(mount_import, "MOUNT_IMPORT_PATH", str(root))
    if outside:
        with pytest.raises(PlateError): save(v)
        assert version_count(v) == 1
    else:
        assert save(v)["validation"]["valid"]
    assert path.is_file()


def test_explicit_inches_record_conversion_and_never_shrink_to_fit(planning_vault):
    v = planning_vault; body = core(v)
    body["instances"][0].update(units="inch", transform=None)
    result = call(v, service.plan, "fixture-project", None, body, "arrange")
    assert result["content"]["instances"][0]["unit_scale"] == 25.4
    assert result["content"]["instances"][0]["source"]["bounds"] == v.recipe_content["instances"][0]["source"]["bounds"]


def test_project_scope_is_enforced_for_recipes_and_hidden_with_trashed_project(planning_vault):
    v = planning_vault
    mutate(v, "INSERT INTO project(id,name,created_at,updated_at) VALUES('other-project','Other',?,?)", (service.timestamp(), service.timestamp()))
    with pytest.raises(HTTPException) as wrong:
        call(v, service.plan, "other-project", "fixture-recipe", core(v, existing=True), "validate")
    assert wrong.value.status_code == 404
    mutate(v, "UPDATE project SET deleted_at='now' WHERE id='fixture-project'")
    with pytest.raises(HTTPException): service.recipe_detail(v.engine, "fixture-recipe")
    with pytest.raises(HTTPException): service.list_versions(v.engine, "fixture-recipe")


def test_analysis_rechecks_membership_after_byte_work(planning_vault, monkeypatch):
    v = planning_vault; analyze = service.analyze_revisions
    def detached(*args, **kwargs):
        result = analyze(*args, **kwargs)
        mutate(v, "DELETE FROM projectmembership")
        return result
    monkeypatch.setattr(service, "analyze_revisions", detached)
    with pytest.raises(HTTPException):
        call(v, service.analyze, "fixture-project", {"revision_ids": ["fixture-revision"]})


def test_deleted_source_tombstone_never_reconnects_by_reused_id(planning_vault):
    v = planning_vault
    with v.engine.begin() as connection:
        row = connection.exec_driver_sql("SELECT * FROM artifactrevision").fetchone()
        columns = [column[1] for column in connection.exec_driver_sql("PRAGMA table_info(artifactrevision)")]
        connection.exec_driver_sql("DELETE FROM artifactrevision")
        connection.exec_driver_sql("INSERT INTO artifactrevision ("+",".join(columns)+") VALUES ("+",".join("?" for _ in columns)+")", tuple(row))
    saved = save(v, existing=True)
    assert saved["source_status"][0]["state"] == "source_deleted"
    with sqlite3.connect(v.database) as connection:
        assert connection.execute("SELECT revision_id FROM platerecipeinstance WHERE version_id=?", (saved["version_id"],)).fetchone() == (None,)
