"""Offline helper for generated Gate 13 volumes, never a live-vault tool."""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from uuid import uuid4


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def snapshot(database=Path("/app/data/app.db"), storage=Path("/app/storage")):
    if not database.exists():
        return {"schema": None, "database_sha256": None, "tables": {}, "files": {}}
    connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        tables = {}
        for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
            quoted = name.replace('"', '""')
            tables[name] = sorted([dict(row) for row in connection.execute(f'SELECT * FROM "{quoted}"')],
                                  key=lambda row: json.dumps(row, sort_keys=True))
        schema = connection.execute("SELECT MAX(version) FROM schema_migration").fetchone()[0]
    finally:
        connection.close()
    return {"schema": schema, "database_sha256": digest(database), "tables": tables,
            "files": {str(path.relative_to(storage)): digest(path)
                      for path in sorted(storage.rglob("*")) if path.is_file()}}


def seed_public_credential(user_id, database=Path("/app/data/app.db")):
    # Public P-256 generator point as an ES256 COSE key. This checks recovery
    # state; it is not a claim that a physical passkey ceremony was performed.
    x = "6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296"
    y = "4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5"
    encode = lambda value: base64.urlsafe_b64encode(value).rstrip(b"=").decode()
    public_key = encode(bytes.fromhex("a5010203262001215820" + x + "225820" + y))
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT MAX(version) FROM schema_migration").fetchone()[0] == 19
        assert connection.execute("SELECT role FROM useraccount WHERE id=?", (user_id,)).fetchone() == ("member",)
        connection.execute("UPDATE useraccount SET mfa_enabled=1 WHERE id=?", (user_id,))
        connection.execute("""INSERT INTO webauthncredential(
            id,user_id,credential_id,public_key,sign_count,transports_json,device_type,
            backed_up,label,created_at,last_used_at) VALUES (?,?,?,?,0,'["internal"]',
            'single_device',0,'Gate 13 public recovery fixture',?,NULL)""",
            (str(uuid4()), user_id, encode(uuid4().bytes), public_key, now))


def seed_plate_recipes(database=Path("/app/data/app.db"), storage=Path("/app/storage")):
    # Stopped disposable fixture only, not evidence of a public recipe API/editor.
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from plate_contract import layout_verdict, recipe_content
    from plate_geometry import ALGORITHM, TOLERANCE_MM, analyze_stl, place_at
    from plate_recovery import FINDINGS, audit_plates
    from preset_contract import canonical, digest as content_digest
    with sqlite3.connect(database) as connection:
        connection.row_factory = sqlite3.Row
        assert connection.execute("SELECT MAX(version) FROM schema_migration").fetchone()[0] == 19
        assert connection.execute("SELECT COUNT(*) FROM platerecipe").fetchone()[0] == 0
        project = connection.execute("SELECT * FROM project WHERE name='Recovery Project'").fetchone()
        revision = connection.execute("SELECT artifactrevision.* FROM artifactrevision JOIN asset ON asset.current_revision_id=artifactrevision.id WHERE asset.id='asset-managed'").fetchone()
        preset = connection.execute("SELECT * FROM printerpreset WHERE label='Recovery 0.4 mm'").fetchone()
        snapshot = connection.execute("SELECT * FROM printerpresetsnapshot WHERE preset_id=? AND version=?", (preset["id"], preset["current_version"])).fetchone()
        machine = connection.execute("SELECT * FROM machineprofile WHERE id=?", (preset["machine_id"],)).fetchone()
        assert project and revision and revision["content_state"] == "ready"
        path = (storage / revision["storage_path"]).resolve()
        assert path.is_relative_to(storage.resolve())
        with path.open("rb") as stream:
            analysis = analyze_stl(stream, revision["size"], revision["sha256"])
        source = {"asset_id": revision["asset_id"], "revision_id": revision["id"], "sha256": revision["sha256"],
                  "bytes": revision["size"], "filename": revision["filename"], "format": analysis["format"],
                  "triangles": analysis["triangles"], "bounds": analysis["bounds"]}
        captured = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        recipe_id = str(uuid4())
        connection.execute("INSERT INTO platerecipe(id,project_id,name,current_version,created_at,updated_at) VALUES (?,?,?,2,?,?)",
                           (recipe_id, project["id"], "Recovery plate", captured, captured))
        for number, position in ((1, 50), (2, 80)):
            version_id = str(uuid4())
            instances = [{"id": "source-a", "source": source, "units": "mm", "unit_scale": 1, "units_confirmed": True,
                          "transform": place_at(source["bounds"], "mm", 0, position, position)}]
            preset_content = json.loads(snapshot["content_json"])
            content = recipe_content({"schema_version": 1, "project_id": project["id"],
                "preset": {"id": preset["id"], "snapshot_id": snapshot["id"], "version": snapshot["version"], "sha256": snapshot["sha256"], "content": preset_content,
                           "machine": {key: machine[key] for key in ("id", "name", "category", "manufacturer", "model")}},
                "algorithm": ALGORITHM, "spacing_mm": 2, "clearance_mm": 1, "tolerance_mm": TOLERANCE_MM,
                "instances": instances, "validation": layout_verdict(preset_content["effective"], instances, 2, 1), "captured_at": captured})
            assert content["validation"]["valid"]
            connection.execute("INSERT INTO platerecipeversion(id,recipe_id,version,preset_id,preset_snapshot_id,machine_id,content_json,sha256,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (version_id, recipe_id, number, preset["id"], snapshot["id"], machine["id"], canonical(content), content_digest(content), captured))
            connection.execute("INSERT INTO platerecipeinstance VALUES (?,?,?,?)", (version_id, "source-a", revision["asset_id"], revision["id"]))
        report = audit_plates(connection)
        assert all(not report[key] for key in FINDINGS), report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("snapshot", "seed-public-credential", "seed-plate-recipes"))
    parser.add_argument("--user-id")
    parser.add_argument("--confirm-disposable", action="store_true")
    args = parser.parse_args()
    if args.action == "snapshot":
        print(json.dumps(snapshot(), sort_keys=True))
    elif args.action == "seed-plate-recipes":
        if not args.confirm_disposable:
            parser.error("Fixture mutation requires --confirm-disposable")
        seed_plate_recipes()
    else:
        if not args.confirm_disposable or not args.user_id:
            parser.error("Fixture mutation requires --confirm-disposable and --user-id")
        seed_public_credential(args.user_id)
