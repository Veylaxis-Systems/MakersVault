"""Standard-library recipe catalog and live-link checks shared by recovery tools.

The embedded identities are historical facts; nullable live links are tombstones,
never an instruction to reconnect a later object with the same name or identifier.
"""
from plate_contract import (INSTANCE_ID, checksum, identity, integer, recipe_content,
                            timestamp)
from preset_contract import digest, exact, label


CATALOGS = ("plate-recipes", "plate-recipe-versions", "plate-recipe-instances")
TABLES = ("platerecipe", "platerecipeversion", "platerecipeinstance")


def validate_record(catalog, row):
    if catalog == "plate-recipes":
        exact(row, {"id", "project_id", "name", "current_version", "created_at", "updated_at", "archived_at"})
        identity(row["id"]); identity(row["project_id"]); label(row["name"])
        integer(row["current_version"], 1, 2**31-1)
        timestamp(row["created_at"]); timestamp(row["updated_at"])
        if row["archived_at"] is not None:
            timestamp(row["archived_at"])
    elif catalog == "plate-recipe-versions":
        exact(row, {"id", "recipe_id", "version", "preset_id", "preset_snapshot_id", "machine_id", "content", "sha256", "created_at"})
        identity(row["id"]); identity(row["recipe_id"])
        integer(row["version"], 1, 2**31-1)
        for key in ("preset_id", "preset_snapshot_id", "machine_id"):
            if row[key] is not None:
                identity(row[key])
        timestamp(row["created_at"]); checksum(row["sha256"])
        recipe_content(row["content"])
        if digest(row["content"]) != row["sha256"] or row["created_at"] != row["content"]["captured_at"]:
            raise ValueError("Plate recipe version digest/time mismatch")
    elif catalog == "plate-recipe-instances":
        exact(row, {"version_id", "instance_id", "asset_id", "revision_id"})
        identity(row["version_id"])
        if not isinstance(row["instance_id"], str) or INSTANCE_ID.fullmatch(row["instance_id"]) is None:
            raise ValueError("Invalid plate instance identifier")
        for key in ("asset_id", "revision_id"):
            if row[key] is not None:
                identity(row[key])
    else:
        raise ValueError("Unknown plate catalog")
    return row


def check_version_links(row, get):
    parent = get("plate-recipes", row["recipe_id"])
    if parent is None or parent["project_id"] != row["content"]["project_id"]:
        raise ValueError("Plate recipe Project reference differs")
    preset = row["content"]["preset"]
    if row["preset_id"] is not None:
        if row["preset_id"] != preset["id"] or get("printer-presets", row["preset_id"]) is None:
            raise ValueError("Plate preset live link differs")
    if row["preset_snapshot_id"] is not None:
        stored = get("printer-preset-snapshots", row["preset_snapshot_id"])
        if row["preset_id"] is None or stored is None or row["preset_snapshot_id"] != preset["snapshot_id"] or any((
            stored["preset_id"] != preset["id"], stored["version"] != preset["version"],
            stored["sha256"] != preset["sha256"], stored["content"] != preset["content"],
        )):
            raise ValueError("Plate preset snapshot live link differs")
    if row["machine_id"] is not None:
        if row["machine_id"] != preset["machine"]["id"] or get("machines", row["machine_id"]) is None:
            raise ValueError("Plate Machine live link differs")


def check_instance_links(row, version, get):
    if version is None:
        raise ValueError("Plate instance version missing")
    value = next((value for value in version["content"]["instances"] if value["id"] == row["instance_id"]), None)
    if value is None:
        raise ValueError("Plate instance absent from version content")
    source = value["source"]
    if row["asset_id"] is not None:
        if row["asset_id"] != source["asset_id"] or get("artifacts", row["asset_id"]) is None:
            raise ValueError("Plate artifact live link differs")
    if row["revision_id"] is not None:
        revision = get("revisions", row["revision_id"])
        if row["asset_id"] is None or revision is None or row["revision_id"] != source["revision_id"] or any((
            revision["asset_id"] != source["asset_id"], revision["sha256"] != source["sha256"], revision["size"] != source["bytes"],
        )):
            raise ValueError("Plate source revision live link differs")
