"""Explicit disposable main-app fixture for actual browser/worker/database checks.

Only runnable with the private fixture paths and test environment below. Seeds
the selected preset/source; does not claim native preset-import qualification.
"""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import uvicorn
from sqlmodel import Session, select


def main():
    root = Path("/tmp/mv-plate-editor")
    if os.environ.get("MAKERSVAULT_ENV") != "test" or os.environ.get("DB_URL") != "sqlite:////tmp/mv-plate-editor/app.db" or os.environ.get("FILE_STORAGE") != str(root / "storage"):
        raise RuntimeError("Explicit isolated fixture environment required")
    root.mkdir()  # Refuse reuse, never clear an existing vault.
    from test_plate_persistence import seed_plate
    from test_plate_export import export_fixture
    from db import engine, LOCAL_CONTENT_STORE
    from migrations import run_migrations
    from identity_service import bootstrap_initial_administrator
    from models import MachineProfile, ProjectMembership, UserAccount
    from preset_service import timestamp
    from plate_recovery import audit_plates, FINDINGS
    from mvault_export import export_archive
    from mvault_import import import_archive
    run_migrations(engine)
    bootstrap_initial_administrator(engine, username="preset-owner", password="test-preset-password")
    with Session(engine) as session:
        user = session.exec(select(UserAccount)).first()
        user.password_change_required = False
        session.add(user)
        machine = MachineProfile(name="Fixture printer", category="fdm_printer", created_at=timestamp(), updated_at=timestamp())
        session.add(machine); session.commit()
        machine_id = machine.id
    state = SimpleNamespace(engine=engine, database=root / "app.db", storage=LOCAL_CONTENT_STORE.root, machine_id=machine_id)
    content, source_data = export_fixture()
    seed_plate(state, content, source_data)
    with Session(state.engine) as session:
        session.add(ProjectMembership(project_id="fixture-project", asset_id="fixture-asset", created_at=timestamp()))
        session.commit()
    before = hashlib.sha256(state.source_path.read_bytes()).hexdigest()
    from main import app
    try:
        uvicorn.run(app, host="0.0.0.0", port=8000, access_log=False, log_level="warning")
    finally:
        after = hashlib.sha256(state.source_path.read_bytes()).hexdigest()
        assert before == after, "Original source changed"
        with sqlite3.connect(state.database) as connection:
            report = audit_plates(connection)
            assert all(report[key] == [] for key in FINDINGS), report
            counts = {table: connection.execute("SELECT COUNT(*) FROM "+table).fetchone()[0] for table in ("platerecipe", "platerecipeversion", "platerecipeinstance")}
        archive = root / "browser-recipes.mvault"
        exported = export_archive(state.database, state.storage, archive)
        restored = root / "restored.db"
        imported = import_archive(archive, restored, root / "restored-storage")
        with sqlite3.connect(restored) as connection:
            recovered = audit_plates(connection)
            assert recovered["plate_content_sha256"] == report["plate_content_sha256"]
            restored_schema = connection.execute("SELECT MAX(version) FROM schema_migration").fetchone()[0]
        Path("/out/actual-api-state.json").write_text(json.dumps({"source_bytes_unchanged": True, "source_sha256": before,
            "counts": counts, "plate_content_sha256": report["plate_content_sha256"], "portable_format": exported["format_version"],
            "portable_staged_schema": restored_schema, "portable_recipe_history_equal": True}, indent=2)+"\n")
        engine.dispose()


if __name__ == "__main__":
    main()
