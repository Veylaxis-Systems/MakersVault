import copy
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import sqlite3
import tarfile
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from fastapi import HTTPException
import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from identity_service import bootstrap_initial_administrator
from migrations import MIGRATIONS, Migration, run_migrations
from models import MachineProfile, PrinterPresetSnapshot, PresetImportRequest, UserAccount
from mvault_export import export_archive
from mvault_import import import_archive
from preset_contract import candidate, effective, geometry_batch_budget
from preset_recovery import audit_presets
from recovery import create_backup, verify_backup as verify_raw_backup
import preset_service as service
from recovery_mutation import mark_restored_database
from session_service import create_browser_session, authenticate_browser_session, revoke_browser_session


ORIGIN = "https://vault.example.test"


def fixture_candidate():
    return {"schema_version": 1, "adapter_id": "bambu", "parser_version": "fixture-1",
        "source": {"name": "Fixture printer", "model": "Fixture", "variant": "0.4",
                   "kind": "system", "application_version": "fixture", "bundle_version": "fixture"},
        "technology": "fdm", "bed_polygon_mm": [{"x": 0, "y": 0}, {"x": 200, "y": 0}, {"x": 200, "y": 200}, {"x": 0, "y": 200}],
        "exclusion_polygons_mm": [], "max_height_mm": 200, "nozzle_diameter_mm": 0.4,
        "source_origin_mm": {"x": -100, "y": -100},
        "provenance": {"bed": "source", "exclusions": "source", "height": "inherited", "nozzle": "source"}, "reasons": []}


@pytest.fixture
def vault(tmp_path):
    database = tmp_path / "app.db"
    engine = create_engine(f"sqlite:///{database}", connect_args={"check_same_thread": False})
    run_migrations(engine)
    bootstrap_initial_administrator(engine, username="preset-owner", password="test-preset-password")
    with Session(engine) as session:
        user = session.exec(select(UserAccount)).first()
        user.password_change_required = False
        session.add(user)
        now = service.timestamp()
        machine = MachineProfile(name="Fixture printer", category="fdm_printer", created_at=now, updated_at=now)
        session.add(machine)
        session.commit()
        user_id, machine_id = user.id, machine.id
    created = create_browser_session(engine, user_id=user_id, client_address=None, user_agent=None)
    principal = authenticate_browser_session(engine, created.secret)
    storage = tmp_path / "storage"
    storage.mkdir()
    yield SimpleNamespace(engine=engine, database=database, storage=storage, principal=principal, machine_id=machine_id)
    engine.dispose()


def start(vault, adapter_id="bambu"):
    request = service.create_request(vault.engine, vault.principal, ORIGIN, adapter_id)
    capability = parse_qs(urlsplit(request["launch_url"]).query)["capability"][0]
    verifier = "a" * 64
    challenge = hashlib.sha256(verifier.encode()).hexdigest()
    return request, capability, verifier, challenge


def stage(vault):
    request, cap, verifier, challenge = start(vault)
    claimed = service.claim(vault.engine, request["id"], cap, ORIGIN, {"schema_version": 1, "adapter_id": "bambu", "challenge": challenge})
    service.approve(vault.engine, vault.principal, request["id"], {"matching_code": claimed["matching_code"]})
    body = {"schema_version": 1, "presets": [fixture_candidate()]}
    submitted = service.submit(vault.engine, request["id"], cap, ORIGIN, verifier, body)
    selection = {"index": 0, "machine_id": vault.machine_id, "label": "0.4 mm", "preset_id": None, "expected_version": None, "overrides": {}}
    return request, cap, verifier, body, {"preview_digest": submitted["preview_digest"], "selections": [selection]}


def test_claim_review_commit_idempotency_and_immutable_refresh(vault):
    request, cap, verifier, payload, commit = stage(vault)
    first = service.commit(vault.engine, vault.principal, request["id"], commit)
    assert service.commit(vault.engine, vault.principal, request["id"], commit) == first
    assert service.submit(vault.engine, request["id"], cap, ORIGIN, verifier, payload)["state"] == "committed"
    original = service.list_presets(vault.engine)["items"][0]
    request2, _, _, _, refresh = stage(vault)
    refresh["selections"][0].update(preset_id=original["id"], expected_version=1, overrides={"max_height_mm": 180})
    service.commit(vault.engine, vault.principal, request2["id"], refresh)
    updated = service.list_presets(vault.engine)["items"][0]
    assert updated["current_version"] == 2
    assert updated["snapshot"]["content"]["imported"]["max_height_mm"] == 200
    assert updated["snapshot"]["content"]["effective"]["max_height_mm"] == 180
    with Session(vault.engine) as session:
        historical = session.get(PrinterPresetSnapshot, original["snapshot"]["id"])
        assert json.loads(historical.content_json) == original["snapshot"]["content"]
    with pytest.raises(IntegrityError):
        with vault.engine.begin() as conn:
            conn.exec_driver_sql("UPDATE printerpresetsnapshot SET content_json='{}'")


def test_competing_claims_cancel_without_replacing_workstation(vault):
    request, cap, _, challenge = start(vault)
    body = {"schema_version": 1, "adapter_id": "bambu", "challenge": challenge}
    def claim(challenge):
        try:
            return service.claim(vault.engine, request["id"], cap, ORIGIN, {**body, "challenge": challenge})["state"]
        except HTTPException as error:
            return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(claim, [challenge, "b"*64]))
    assert sorted(map(str, outcomes)) == ["409", "claimed"]
    with Session(vault.engine) as session:
        assert session.get(PresetImportRequest, request["id"]).state == "cancelled"


@pytest.mark.parametrize("fault", ["capability", "origin", "verifier", "adapter", "before_approval", "wrong_session", "wrong_account", "revoked", "role", "expired", "replay", "digest", "duplicate", "name_conflict", "stale_version"])
def test_import_negative_controls(vault, fault):
    request, cap, verifier, payload, commit = stage(vault)
    request_id = request["id"]
    operation = lambda: service.submit(vault.engine, request_id, cap, ORIGIN, verifier, payload)
    if fault in {"capability", "origin", "verifier"}:
        operation = lambda: service.submit(vault.engine, request_id, "b"*64 if fault == "capability" else cap,
            "https://wrong.example" if fault == "origin" else ORIGIN, "b"*64 if fault == "verifier" else verifier, payload)
    elif fault in {"adapter", "replay"}:
        payload["presets"][0]["adapter_id" if fault == "adapter" else "parser_version"] = "orca" if fault == "adapter" else "different"
    elif fault in {"before_approval", "expired"}:
        with vault.engine.begin() as conn:
            conn.exec_driver_sql("UPDATE presetimportrequest SET " + ("state='claimed'" if fault == "before_approval" else "created_at=1,expires_at=2") + " WHERE id=?", (request_id,))
    elif fault in {"wrong_session", "wrong_account"}:
        principal = SimpleNamespace(user_id=vault.principal.user_id, session_id=vault.principal.session_id)
        setattr(principal, "session_id" if fault == "wrong_session" else "user_id", str(uuid4()))
        operation = lambda: service.commit(vault.engine, principal, request_id, commit)
    elif fault == "revoked":
        with vault.engine.begin() as conn:
            conn.exec_driver_sql("UPDATE browsersession SET revoked_at=1")
    elif fault == "role":
        with vault.engine.begin() as conn:
            conn.exec_driver_sql("UPDATE useraccount SET role='viewer'")
    else:
        operation = lambda: service.commit(vault.engine, vault.principal, request_id, commit)
        if fault == "digest":
            commit["preview_digest"] = "0"*64
        elif fault == "duplicate":
            commit["selections"].append(copy.deepcopy(commit["selections"][0]))
        else:
            first = service.commit(vault.engine, vault.principal, request_id, commit)
            request, _, _, _, commit = stage(vault)
            request_id = request["id"]
            if fault == "stale_version":
                commit["selections"][0].update(preset_id=first["presets"][0]["preset_id"], expected_version=99)
    with pytest.raises(HTTPException) as caught:
        operation()
    assert caught.value.status_code in {401, 403, 404, 409, 410, 422}


def test_pending_limits_and_explicit_cancellation(vault):
    requests = [start(vault)[0] for _ in range(5)]
    with pytest.raises(HTTPException) as caught:
        start(vault)
    assert caught.value.status_code == 429
    service.cancel(vault.engine, vault.principal, requests[0]["id"])
    assert start(vault)[0]["state"] == "pending"


@pytest.mark.parametrize("fault", ["secret", "nan", "bool", "crossed", "backtracking", "unknown_exclusion", "unsupported_tool"])
def test_geometry_and_wire_reject_unsafe_or_ambiguous_metadata(fault):
    value = fixture_candidate()
    if fault == "secret": value["credentials"] = "must-not-cross"
    elif fault == "nan": value["max_height_mm"] = float("nan")
    elif fault == "bool": value["nozzle_diameter_mm"] = True
    elif fault == "crossed": value["bed_polygon_mm"][1], value["bed_polygon_mm"][2] = value["bed_polygon_mm"][2], value["bed_polygon_mm"][1]
    elif fault == "backtracking": value["bed_polygon_mm"].insert(1, {"x": 100, "y": 0}); value["bed_polygon_mm"].insert(2, {"x": 50, "y": 0})
    elif fault == "unknown_exclusion": value["exclusion_polygons_mm"] = None
    else: value["reasons"] = ["unsupported_multiple_tools"]
    with pytest.raises(ValueError):
        effective(value, {})


def test_v2_portable_roundtrip_preserves_history_without_authority(vault, tmp_path):
    request, _, _, _, commit = stage(vault)
    service.commit(vault.engine, vault.principal, request["id"], commit)
    start(vault)
    archive = tmp_path / "presets.mvault"
    report = export_archive(vault.database, vault.storage, archive)
    assert report["format_version"] == 2
    target = tmp_path / "restored.db"
    imported = import_archive(archive, target, tmp_path / "restored-storage")
    assert imported["staged_audit"]["logical_records"]["printerpreset"] == 1
    with sqlite3.connect(target) as connection:
        assert connection.execute("SELECT MAX(version) FROM schema_migration").fetchone()[0] == 19
        assert connection.execute("SELECT COUNT(*) FROM useraccount").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM presetimportrequest").fetchone()[0] == 0
        assert audit_presets(connection)["invalid_preset_snapshot_ids"] == []
        with sqlite3.connect(vault.database) as source:
            assert connection.execute("SELECT * FROM printerpresetsnapshot").fetchall() == source.execute("SELECT * FROM printerpresetsnapshot").fetchall()


def test_raw_restore_destroys_ephemeral_imports_and_preserves_content(vault):
    request, _, _, _, commit = stage(vault)
    service.commit(vault.engine, vault.principal, request["id"], commit)
    start(vault)
    with sqlite3.connect(vault.database) as connection:
        before = audit_presets(connection)
    mark_restored_database(vault.database)
    with sqlite3.connect(vault.database) as connection:
        after = audit_presets(connection)
        assert after["preset_content_sha256"] == before["preset_content_sha256"]
        assert connection.execute("SELECT COUNT(*) FROM presetimportrequest").fetchone()[0] == 0
        details = json.loads(connection.execute("SELECT details_json FROM recoverymarker WHERE kind='raw_restore'").fetchone()[0])
        assert details["revoked_preset_imports"] == 1


def test_older_schema_upgrade_is_additive_and_repeatable(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    assert run_migrations(engine, MIGRATIONS[:17]) == 17
    assert run_migrations(engine, MIGRATIONS[:18]) == 18
    assert run_migrations(engine, MIGRATIONS[:18]) == 18
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT COUNT(*) FROM printerpreset").scalar() == 0
    with pytest.raises(RuntimeError):
        run_migrations(engine, MIGRATIONS[:17])
    engine.dispose()


def test_failed_preset_migration_rolls_back_ddl_and_history(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'interrupted.db'}")
    run_migrations(engine, MIGRATIONS[:17])
    def interrupted(connection):
        MIGRATIONS[17].apply(connection)
        raise RuntimeError("injected failure after schema-18 DDL")
    with pytest.raises(RuntimeError, match="injected failure"):
        run_migrations(engine, [*MIGRATIONS[:17], Migration(18, "interrupted_presets", interrupted)])
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT MAX(version) FROM schema_migration").scalar_one() == 17
        assert connection.exec_driver_sql("SELECT COUNT(*) FROM sqlite_master WHERE name='printerpreset'").scalar_one() == 0
    assert run_migrations(engine, MIGRATIONS[:18]) == 18
    engine.dispose()


def test_polygon_work_is_bounded_before_expensive_validation():
    maximum = {"bed_polygon_mm": [{"x": 0, "y": 0}] * 256,
               "exclusion_polygons_mm": [[{"x": 0, "y": 0}] * 256] * 16}
    geometry_batch_budget([maximum])
    with pytest.raises(ValueError, match="select fewer"):
        geometry_batch_budget([maximum, maximum])


@pytest.mark.parametrize("adapter_id,height", [("bambu", 250), ("orca", 250), ("prusa", 260)])
def test_bridge_golden_candidate_is_valid_and_preserves_imported_geometry(adapter_id, height):
    projected = json.loads((Path(__file__).parent / f"fixtures/preset-{adapter_id}-v1.json").read_text())
    assert candidate(projected) == projected
    assert effective(projected, {})["max_height_mm"] == height
    assert effective(projected, {"max_height_mm": 240})["max_height_mm"] == 240
    assert projected["max_height_mm"] == height


@pytest.mark.parametrize("adapter_id", ["bambu", "orca", "prusa"])
def test_independent_adapter_claim_and_golden_persistence(vault, adapter_id):
    projected = json.loads((Path(__file__).parent / f"fixtures/preset-{adapter_id}-v1.json").read_text())
    request, cap, verifier, challenge = start(vault, adapter_id)
    claimed = service.claim(vault.engine, request["id"], cap, ORIGIN,
        {"schema_version": 1, "adapter_id": adapter_id, "challenge": challenge})
    service.approve(vault.engine, vault.principal, request["id"], {"matching_code": claimed["matching_code"]})
    wrong = {**projected, "adapter_id": "orca" if adapter_id != "orca" else "prusa"}
    with pytest.raises(HTTPException):
        service.submit(vault.engine, request["id"], cap, ORIGIN, verifier,
                       {"schema_version": 1, "presets": [wrong]})
    submitted = service.submit(vault.engine, request["id"], cap, ORIGIN, verifier,
                               {"schema_version": 1, "presets": [projected]})
    service.commit(vault.engine, vault.principal, request["id"], {
        "preview_digest": submitted["preview_digest"], "selections": [{
            "index": 0, "machine_id": vault.machine_id, "label": projected["source"]["name"],
            "preset_id": None, "expected_version": None, "overrides": {}}]})
    stored = service.list_presets(vault.engine)["items"][0]["snapshot"]["content"]
    assert stored["imported"] == projected
    assert stored["effective"] == effective(projected, {})


def test_current_raw_backup_represents_preset_content_and_operational_state(vault, tmp_path):
    request, _, _, _, commit = stage(vault)
    service.commit(vault.engine, vault.principal, request["id"], commit)
    start(vault)
    database_tar, storage_tar = tmp_path / "database.tar", tmp_path / "storage.tar"
    with tarfile.open(database_tar, "w") as archive:
        archive.add(vault.database, arcname="app.db")
    with tarfile.open(storage_tar, "w"):
        pass
    backup = tmp_path / "current.backup.tar.gz"
    manifest = create_backup(database_tar, storage_tar, backup, "development", "current-fixture")
    assert manifest["recovery_contract_version"] == 8
    assert manifest["database"]["schema_version"] == 19
    assert manifest["consistency"]["preset_count"] == 1
    assert manifest["consistency"]["preset_snapshot_count"] == 1
    assert manifest["consistency"]["pending_preset_import_count"] == 1
    verified = verify_raw_backup(backup)
    assert verified["consistency"]["preset_content_sha256"] == manifest["consistency"]["preset_content_sha256"]
