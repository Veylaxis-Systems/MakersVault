"""Read-only, standard-library audit of schema-19 recipe history and tombstones."""
import hashlib
import json

from plate_records import CATALOGS, TABLES, check_instance_links, check_version_links, validate_record
from preset_contract import canonical


FINDINGS = ("missing_plate_tables", "invalid_plate_recipe_ids", "invalid_plate_version_ids", "invalid_plate_instance_ids")
CATALOG_TABLES = dict(zip(CATALOGS, TABLES)) | {
    "projects": "project", "machines": "machineprofile", "printer-presets": "printerpreset",
    "printer-preset-snapshots": "printerpresetsnapshot", "artifacts": "asset", "revisions": "artifactrevision"}


def audit_plates(connection):
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    result = {key: [] for key in FINDINGS}
    result.update(plate_recipe_count=0, plate_version_count=0, plate_instance_count=0)
    result["missing_plate_tables"] = sorted(set(TABLES)-tables)
    if result["missing_plate_tables"]:
        return result

    def rows(query, args=()):
        cursor = connection.execute(query, args)
        keys = [column[0] for column in cursor.description]
        for row in cursor:
            yield dict(zip(keys, row))

    def portable(row):
        row = dict(row)
        if "content_json" in row:
            row["content"] = json.loads(row.pop("content_json"))
        return row

    def get(catalog, identifier):
        row = next(rows(f"SELECT * FROM {CATALOG_TABLES[catalog]} WHERE id=?", (identifier,)), None)
        return portable(row) if row is not None else None

    content_hash = hashlib.sha256()
    for catalog, table, count_key, finding in zip(CATALOGS, TABLES,
            ("plate_recipe_count", "plate_version_count", "plate_instance_count"), FINDINGS[1:]):
        order = "version_id, instance_id" if table == "platerecipeinstance" else "id"
        for raw in rows(f"SELECT * FROM {table} ORDER BY {order}"):
            result[count_key] += 1
            content_hash.update(canonical([table, raw]).encode())
            identifier = raw["version_id"]+":"+raw["instance_id"] if table == "platerecipeinstance" else raw["id"]
            try:
                row = validate_record(catalog, portable(raw))
                if catalog == "plate-recipes":
                    count, lowest, highest = connection.execute("SELECT COUNT(*),MIN(version),MAX(version) FROM platerecipeversion WHERE recipe_id=?", (row["id"],)).fetchone()
                    if get("projects", row["project_id"]) is None or (count, lowest, highest) != (row["current_version"], 1, row["current_version"]):
                        raise ValueError("Plate version history incomplete")
                    if row["archived_at"] is None and connection.execute("SELECT COUNT(*) FROM platerecipe WHERE project_id=? AND lower(name)=lower(?) AND archived_at IS NULL", (row["project_id"], row["name"])).fetchone()[0] != 1:
                        raise ValueError("Duplicate active plate name")
                elif catalog == "plate-recipe-versions":
                    check_version_links(row, get)
                    identities = {r[0] for r in connection.execute("SELECT instance_id FROM platerecipeinstance WHERE version_id=?", (row["id"],))}
                    if identities != {value["id"] for value in row["content"]["instances"]}:
                        raise ValueError("Plate instance index differs from content")
                else:
                    check_instance_links(row, get("plate-recipe-versions", row["version_id"]), get)
            except (ValueError, TypeError, KeyError, OverflowError):
                result[finding].append(identifier)
    result["plate_content_sha256"] = content_hash.hexdigest()
    return result
