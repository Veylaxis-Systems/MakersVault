import copy
import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
import tarfile
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlmodel import Session

from content_store import LocalContentStore
from identity_service import bootstrap_initial_administrator
from migrations import MIGRATIONS, Migration, run_migrations
from models import (ArtifactRevision, Asset, PlateRecipe, PlateRecipeInstance,
                    PlateRecipeVersion, PrinterPreset, PrinterPresetSnapshot, Project)
from mvault_export import export_archive
from mvault_import import import_archive
from mvault_verify import (_database, _store_record, _validate_header, _validate_plate_references,
                           _validate_record, catalogs_for_version, features_for_version, verify_archive)
from plate_records import CATALOGS, TABLES
from plate_recovery import FINDINGS, audit_plates
from preset_contract import canonical, digest
from recovery import create_backup, verify_backup
from recovery_mutation import mark_restored_database
from test_plate_contract import recipe_fixture
from test_plate_geometry import binary
from test_printer_presets import start, vault
from test_recovery import rewrite_backup_manifest


@pytest.fixture
def plate_vault(vault):
    seed_plate(vault, recipe_fixture(), binary())
    yield vault


def seed_plate(vault, content, data):
    """Shared explicit fixture seed; callers choose exact source/content together."""
    content["preset"]["machine"]["id"] = vault.machine_id
    source = content["instances"][0]["source"]
    captured = content["captured_at"]
    key = "revisions/fixture-asset/fixture-revision/fixture.stl"
    path = vault.storage / key
    path.parent.mkdir(parents=True)
    path.write_bytes(data)
    preset = content["preset"]
    models = [
        Project(id=content["project_id"], name="Fixture project", created_at=captured, updated_at=captured),
        Asset(id=source["asset_id"], name="Fixture", filename=source["filename"], mime="model/stl", size=source["bytes"], storage_path=key, current_revision_id=source["revision_id"]),
        ArtifactRevision(id=source["revision_id"], asset_id=source["asset_id"], revision_number=1, created_at=captured,
                         filename=source["filename"], mime="model/stl", size=source["bytes"], sha256=source["sha256"], content_state="ready", storage_path=key),
        PrinterPreset(id=preset["id"], machine_id=vault.machine_id, label="Fixture preset", created_at=captured, updated_at=captured),
        PrinterPresetSnapshot(id=preset["snapshot_id"], preset_id=preset["id"], version=1, content_json=canonical(preset["content"]), sha256=preset["sha256"], created_at=captured),
        PlateRecipe(id="fixture-recipe", project_id=content["project_id"], name="Fixture plate", created_at=captured, updated_at=captured),
        PlateRecipeVersion(id="fixture-version", recipe_id="fixture-recipe", version=1, preset_id=preset["id"], preset_snapshot_id=preset["snapshot_id"], machine_id=vault.machine_id,
                           content_json=canonical(content), sha256=digest(content), created_at=captured),
    ]
    models.extend(PlateRecipeInstance(version_id="fixture-version", instance_id=value["id"],
        asset_id=value["source"]["asset_id"], revision_id=value["source"]["revision_id"]) for value in content["instances"])
    with Session(vault.engine) as session:
        for model in models:
            session.add(model); session.commit()
    vault.recipe_content, vault.source_path = content, path


def assert_clean(connection):
    report = audit_plates(connection)
    assert {key: report[key] for key in FINDINGS} == {key: [] for key in FINDINGS}
    return report


@pytest.mark.parametrize("versions", [1, 2])
def test_recipe_portable_roundtrip_and_standalone_verifier_preserve_exact_history(plate_vault, tmp_path, versions):
    v = plate_vault
    if versions == 2:
        with sqlite3.connect(v.database) as connection:
            connection.execute("INSERT INTO platerecipeversion SELECT 'second-version',recipe_id,2,preset_id,preset_snapshot_id,machine_id,content_json,sha256,created_at FROM platerecipeversion")
            connection.execute("INSERT INTO platerecipeinstance SELECT 'second-version',instance_id,asset_id,revision_id FROM platerecipeinstance")
            connection.execute("UPDATE platerecipe SET current_version=2")
    start(v)
    archive = tmp_path / "recipes.mvault"
    report = export_archive(v.database, v.storage, archive)
    checked = verify_archive(archive)
    assert report["format_version"] == checked["format_version"] == 2
    assert "plate-recipes-v1" in checked["required_features"]
    assert [checked["catalog_records"][key] for key in CATALOGS] == [1, versions, versions]
    tools_dir = tmp_path / "offline-tools"; tools_dir.mkdir()
    for module in ("mvault_verify", "preset_contract", "plate_contract", "plate_geometry", "plate_records"):
        shutil.copyfile(Path(__file__).parents[1] / f"{module}.py", tools_dir / f"{module}.py")
    # No application/server/database-framework imports are available in this copy.
    completed = subprocess.run([sys.executable, "-E", "-S", str(tools_dir / "mvault_verify.py"), str(archive)], cwd=tools_dir, capture_output=True, text=True, timeout=30)
    assert completed.returncode == 0, completed.stderr
    target = tmp_path / "restored.db"
    imported = import_archive(archive, target, tmp_path / "restored-storage")
    assert [imported["staged_audit"]["logical_records"][table] for table in TABLES] == [1, versions, versions]
    with sqlite3.connect(v.database) as before, sqlite3.connect(target) as after:
        assert assert_clean(before)["plate_content_sha256"] == assert_clean(after)["plate_content_sha256"]
        for table in TABLES:
            assert before.execute(f"SELECT * FROM {table}").fetchall() == after.execute(f"SELECT * FROM {table}").fetchall()
        assert after.execute("SELECT MAX(version) FROM schema_migration").fetchone()[0] == 19
        assert after.execute("SELECT COUNT(*) FROM presetimportrequest").fetchone()[0] == 0
        assert after.execute("SELECT COUNT(*) FROM useraccount").fetchone()[0] == 0


def test_raw_contract8_represents_recipe_history_and_restore_keeps_it(plate_vault, tmp_path):
    v = plate_vault; start(v)
    with sqlite3.connect(v.database) as connection:
        before = assert_clean(connection)
    database_tar, storage_tar = tmp_path / "database.tar", tmp_path / "storage.tar"
    with tarfile.open(database_tar, "w") as archive:
        archive.add(v.database, arcname="app.db")
    with tarfile.open(storage_tar, "w") as archive:
        archive.add(v.storage, arcname=".")
    backup = tmp_path / "schema19.backup.tar.gz"
    manifest = create_backup(database_tar, storage_tar, backup, "development", "schema19-fixture")
    assert manifest["recovery_contract_version"] == 8
    assert manifest["database"]["schema_version"] == 19
    assert manifest["consistency"]["plate_content_sha256"] == before["plate_content_sha256"]
    assert verify_backup(backup)["consistency"] == manifest["consistency"]
    mark_restored_database(v.database)
    with sqlite3.connect(v.database) as connection:
        assert assert_clean(connection)["plate_content_sha256"] == before["plate_content_sha256"]
        assert connection.execute("SELECT COUNT(*) FROM presetimportrequest").fetchone()[0] == 0


@pytest.mark.parametrize("foreign_keys", [0, 1])
@pytest.mark.parametrize("removed", ["artifactrevision", "printerpresetsnapshot", "printerpreset", "project", "platerecipe"])
def test_deletion_tombstones_links_or_cascades_owned_history_without_changing_content(plate_vault, foreign_keys, removed):
    v = plate_vault
    identifiers = {"artifactrevision": "fixture-revision", "printerpresetsnapshot": "fixture-snapshot", "printerpreset": "fixture-preset", "project": "fixture-project", "platerecipe": "fixture-recipe"}
    with sqlite3.connect(v.database) as connection:
        connection.execute(f"PRAGMA foreign_keys={foreign_keys}")
        before = connection.execute("SELECT content_json,sha256 FROM platerecipeversion").fetchall()
        connection.execute(f"DELETE FROM {removed} WHERE id=?", (identifiers[removed],))
        after = connection.execute("SELECT content_json,sha256 FROM platerecipeversion").fetchall()
        assert after == ([] if removed in {"project", "platerecipe"} else before)
        if removed == "artifactrevision":
            assert connection.execute("SELECT asset_id,revision_id FROM platerecipeinstance").fetchone() == ("fixture-asset", None)
        if removed == "printerpreset":
            assert connection.execute("SELECT preset_id,preset_snapshot_id FROM platerecipeversion").fetchone() == (None, None)
        assert_clean(connection)
        assert connection.execute("SELECT COUNT(*) FROM asset").fetchone()[0] == 1


@pytest.mark.parametrize("mutation", ["content", "digest", "version", "source", "relink", "project"])
def test_database_enforces_immutable_content_identity_and_one_way_tombstones(plate_vault, mutation):
    statements = {
        "content": "UPDATE platerecipeversion SET content_json='{}'",
        "digest": "UPDATE platerecipeversion SET sha256='"+"0"*64+"'",
        "version": "UPDATE platerecipeversion SET version=2",
        "source": "UPDATE platerecipeinstance SET revision_id='other'",
        "relink": "UPDATE platerecipeinstance SET revision_id='fixture-revision'",
        "project": "UPDATE platerecipe SET project_id='other'",
    }
    with sqlite3.connect(plate_vault.database) as connection:
        if mutation == "relink":
            connection.execute("UPDATE platerecipeinstance SET revision_id=NULL")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(statements[mutation])


def test_preset_source_machine_deletion_keeps_original_identities_as_tombstones(plate_vault, tmp_path):
    v = plate_vault
    with sqlite3.connect(v.database) as connection:
        before = connection.execute("SELECT content_json,sha256 FROM platerecipeversion").fetchall()
        connection.execute("DELETE FROM artifactrevision")
        connection.execute("DELETE FROM asset")
        connection.execute("DELETE FROM printerpresetsnapshot")
        connection.execute("DELETE FROM printerpreset")
        connection.execute("DELETE FROM machineprofile")
        assert connection.execute("SELECT content_json,sha256 FROM platerecipeversion").fetchall() == before
        assert connection.execute("SELECT preset_id,preset_snapshot_id,machine_id FROM platerecipeversion").fetchone() == (None, None, None)
        assert connection.execute("SELECT asset_id,revision_id FROM platerecipeinstance").fetchone() == (None, None)
        assert_clean(connection)
    # Deleted original bytes are not a hidden recipe byte cache.
    v.source_path.unlink()
    archive = tmp_path / "tombstones.mvault"
    export_archive(v.database, v.storage, archive)
    import_archive(archive, tmp_path / "tombstones.db", tmp_path / "tombstones-storage")
    with sqlite3.connect(tmp_path / "tombstones.db") as connection:
        assert_clean(connection)
        assert connection.execute("SELECT content_json,sha256 FROM platerecipeversion").fetchall() == before


def test_schema19_failure_rolls_back_tables_triggers_indexes_and_migration_history(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'migration.db'}")
    assert run_migrations(engine, MIGRATIONS[:18]) == 18
    with engine.connect() as connection:
        before = connection.exec_driver_sql("SELECT type,name,sql FROM sqlite_master ORDER BY type,name").fetchall()
    def interrupted(connection):
        MIGRATIONS[18].apply(connection)
        raise RuntimeError("interrupted schema19")
    with pytest.raises(RuntimeError, match="interrupted schema19"):
        run_migrations(engine, [*MIGRATIONS[:18], Migration(19, "interrupted", interrupted)])
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT type,name,sql FROM sqlite_master ORDER BY type,name").fetchall() == before
        assert connection.exec_driver_sql("SELECT MAX(version) FROM schema_migration").scalar_one() == 18
    assert run_migrations(engine) == run_migrations(engine) == 19
    engine.dispose()


def test_old_v2_preset_only_archives_still_restore_to_schema18(tmp_path):
    database, storage = tmp_path / "old.db", tmp_path / "old-storage"
    storage.mkdir(); engine = create_engine(f"sqlite:///{database}")
    run_migrations(engine, MIGRATIONS[:18]); engine.dispose()
    archive = tmp_path / "old.mvault"
    export_archive(database, storage, archive)
    assert "plate-recipes-v1" not in verify_archive(archive)["required_features"]
    import_archive(archive, tmp_path / "restored.db", tmp_path / "restored-storage")
    with sqlite3.connect(tmp_path / "restored.db") as connection:
        assert connection.execute("SELECT MAX(version) FROM schema_migration").fetchone()[0] == 18


def test_legacy_contract7_schema18_backup_is_reaudited_without_requiring_new_count_fields(tmp_path):
    database = tmp_path / "old.db"
    engine = create_engine(f"sqlite:///{database}")
    run_migrations(engine, MIGRATIONS[:18])
    bootstrap_initial_administrator(engine, username="fixture", password="fixture-only-password")
    engine.dispose()
    database_tar, storage_tar = tmp_path / "database.tar", tmp_path / "storage.tar"
    with tarfile.open(database_tar, "w") as archive:
        archive.add(database, arcname="app.db")
    with tarfile.open(storage_tar, "w"):
        pass
    current, legacy = tmp_path / "current.tar.gz", tmp_path / "legacy.tar.gz"
    create_backup(database_tar, storage_tar, current, "development", "contract7-compatibility")
    def old_report(manifest):
        manifest["recovery_contract_version"] = 7
        for table in ("printerpreset", "printerpresetsnapshot", "presetimportrequest"):
            manifest["database"]["row_counts"].pop(table)
    rewrite_backup_manifest(current, legacy, tmp_path, old_report)
    assert verify_backup(legacy)["recovery_contract_version"] == 7


@pytest.mark.parametrize("fault", ["feature_missing", "unknown_feature", "catalog_missing", "v1_feature"])
def test_portable_recipe_feature_requires_complete_known_catalog_contract(fault):
    header = {"format": "makersvault-portable-vault", "format_version": 2,
              "created_at": "2026-10-28T18:00:00Z", "optional_features": [],
              "required_features": list(features_for_version(2, plates=True)),
              "catalogs": list(catalogs_for_version(2, ("plate-recipes-v1",))),
              "source": {"makersvault_version": "development", "schema_version": 19}}
    _validate_header(copy.deepcopy(header))
    if fault == "feature_missing": header["required_features"].remove("plate-recipes-v1")
    elif fault == "unknown_feature": header["required_features"].append("plate-recipes-v2")
    elif fault == "catalog_missing": header["catalogs"].remove("plate-recipe-instances")
    else: header["format_version"] = 1
    with pytest.raises(ValueError):
        _validate_header(header)


@pytest.mark.parametrize("fault", ["missing_project", "history_gap", "missing_instance", "extra_instance",
                                  "preset_mismatch", "source_digest", "source_without_asset", "project_mismatch"])
def test_independent_portable_verifier_rejects_inconsistent_recipe_graph(plate_vault, fault):
    catalogs = dict(zip(CATALOGS, TABLES)) | {"projects": "project", "machines": "machineprofile",
        "printer-presets": "printerpreset", "printer-preset-snapshots": "printerpresetsnapshot",
        "artifacts": "asset", "revisions": "artifactrevision"}
    records = {}
    with sqlite3.connect(plate_vault.database) as connection:
        connection.row_factory = sqlite3.Row
        for catalog, table in catalogs.items():
            records[catalog] = [dict(row) for row in connection.execute(f"SELECT * FROM {table}")]
            for row in records[catalog]:
                if "content_json" in row:
                    row["content"] = json.loads(row.pop("content_json"))
    if fault == "missing_project": records["projects"] = []
    elif fault == "history_gap": records["plate-recipes"][0]["current_version"] = 2
    elif fault == "missing_instance": records["plate-recipe-instances"] = []
    elif fault == "extra_instance": records["plate-recipe-instances"][0]["instance_id"] = "other-instance"
    elif fault == "preset_mismatch": records["plate-recipe-versions"][0]["preset_id"] = None
    elif fault == "source_digest": records["revisions"][0]["sha256"] = "0"*64
    elif fault == "source_without_asset": records["plate-recipe-instances"][0]["asset_id"] = None
    else:
        row = records["plate-recipe-versions"][0]
        row["content"]["project_id"] = "different-project"
        row["sha256"] = digest(row["content"])
    db = _database(":memory:")
    try:
        for catalog, values in records.items():
            for row in values:
                if catalog in CATALOGS:
                    _validate_record(catalog, row, "fixture")
                _store_record(db, catalog, row, "fixture")
        with pytest.raises(ValueError, match="recipe reference graph"):
            _validate_plate_references(db)
    finally:
        db.close()


@pytest.mark.parametrize("fault", ["digest", "content", "missing_instance", "history_gap", "revision_digest"])
def test_raw_audit_detects_corruption_even_if_database_constraints_were_bypassed(plate_vault, fault):
    with sqlite3.connect(plate_vault.database) as connection:
        if fault in {"digest", "content"}:
            connection.execute("DROP TRIGGER platerecipeversion_immutable")
            if fault == "digest": connection.execute("UPDATE platerecipeversion SET sha256=?", ("0"*64,))
            else: connection.execute("UPDATE platerecipeversion SET content_json='{}'")
        elif fault == "missing_instance": connection.execute("DELETE FROM platerecipeinstance")
        elif fault == "history_gap": connection.execute("UPDATE platerecipe SET current_version=2")
        else: connection.execute("UPDATE artifactrevision SET sha256=?", ("0"*64,))
        report = audit_plates(connection)
        assert any(report[key] for key in FINDINGS)


def test_recipe_names_are_unique_only_for_active_plates_in_one_project(plate_vault):
    with sqlite3.connect(plate_vault.database) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO platerecipe SELECT 'other',project_id,upper(name),1,created_at,updated_at,NULL FROM platerecipe")
        connection.execute("UPDATE platerecipe SET archived_at=updated_at")
        connection.execute("INSERT INTO platerecipe SELECT 'other',project_id,upper(name),1,created_at,updated_at,NULL FROM platerecipe")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE platerecipe SET archived_at=NULL WHERE id='fixture-recipe'")


@pytest.mark.parametrize("state", ["available", "missing", "changed", "deleted"])
def test_project_export3_includes_detached_exact_source_closure_and_tombstones(plate_vault, monkeypatch, state):
    import project_export
    import revision_export
    v = plate_vault
    monkeypatch.setattr(project_export, "engine", v.engine)
    monkeypatch.setattr(project_export, "LOCAL_CONTENT_STORE", LocalContentStore(v.storage))
    monkeypatch.setattr(revision_export, "engine", v.engine)
    monkeypatch.setattr(revision_export, "resolve_revision_content_path", lambda revision: v.storage / revision.storage_path)
    monkeypatch.setattr(project_export, "ensure_storage_reserve", lambda *_: None)
    if state == "missing": v.source_path.unlink()
    if state == "changed": v.source_path.write_bytes(b"changed-after-analysis")
    if state == "deleted":
        with sqlite3.connect(v.database) as connection:
            connection.execute("DELETE FROM artifactrevision")
    if state == "changed":
        with pytest.raises(HTTPException) as caught:
            project_export.build_project_export("fixture-project")
        assert caught.value.status_code == 409
        assert list((v.storage / ".exports").iterdir()) == []
        return
    path, _ = project_export.build_project_export("fixture-project")
    with ZipFile(path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["version"] == 3 and manifest["memberships"] == []
        assert manifest["plate_recipes"]["versions"][0]["content"] == v.recipe_content
        assert manifest["artifacts"][0]["inclusion"] == "plate_source_closure"
        source = manifest["plate_sources"][0]
        assert source["project_member"] is False
        assert source["state"] == {"available": "available", "missing": "unavailable", "deleted": "deleted"}[state]
        if state == "available":
            assert hashlib.sha256(archive.read(source["entry"])).hexdigest() == source["sha256"]
        else:
            assert source["entry"] is None
