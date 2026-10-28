"""Standard-library audit of schema-18 content and ephemeral import authority."""
import hashlib
import json
import re

from preset_contract import canonical, candidate, digest, label, snapshot


TABLES = ("printerpreset", "printerpresetsnapshot", "presetimportrequest")


def audit_presets(connection):
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    result = {"missing_preset_tables": sorted(set(TABLES)-tables), "invalid_preset_ids": [],
              "invalid_preset_snapshot_ids": [], "invalid_preset_import_ids": [],
              "preset_count": 0, "preset_snapshot_count": 0, "pending_preset_import_count": 0}
    if result["missing_preset_tables"]:
        return result
    def rows(table):
        cursor = connection.execute(f"SELECT * FROM {table} ORDER BY id")
        keys = [column[0] for column in cursor.description]
        for row in cursor:
            yield dict(zip(keys, row))
    content_hash, operational_hash = hashlib.sha256(), hashlib.sha256()
    for row in rows("printerpreset"):
        result["preset_count"] += 1
        content_hash.update(canonical(row).encode())
        try:
            label(row["label"])
            if row["machine_id"] and not connection.execute("SELECT 1 FROM machineprofile WHERE id=?", (row["machine_id"],)).fetchone():
                raise ValueError()
            count, highest = connection.execute("SELECT COUNT(*),MAX(version) FROM printerpresetsnapshot WHERE preset_id=?", (row["id"],)).fetchone()
            if count != row["current_version"] or highest != row["current_version"] or count < 1:
                raise ValueError()
        except (ValueError, TypeError, KeyError):
            result["invalid_preset_ids"].append(row["id"])
    for row in rows("printerpresetsnapshot"):
        result["preset_snapshot_count"] += 1
        content_hash.update(canonical(row).encode())
        try:
            content = snapshot(json.loads(row["content_json"]))
            if digest(content) != row["sha256"] or content["captured_at"] != row["created_at"] or not connection.execute("SELECT 1 FROM printerpreset WHERE id=?", (row["preset_id"],)).fetchone():
                raise ValueError()
        except (ValueError, TypeError, KeyError):
            result["invalid_preset_snapshot_ids"].append(row["id"])
    for row in rows("presetimportrequest"):
        operational_hash.update(canonical(row).encode())
        result["pending_preset_import_count"] += row["state"] in {"pending", "claimed", "approved", "staged"}
        try:
            if (row["state"] not in {"pending", "claimed", "approved", "staged", "committed", "cancelled"}
                or row["adapter_id"] not in {"bambu", "orca", "prusa"}
                or not 0 < row["expires_at"] - row["created_at"] <= 300
                or not re.fullmatch(r"[a-f0-9]{64}", row["capability_digest"])
                or not row["origin"].startswith("https://")):
                raise ValueError()
            if row["state"] in {"claimed", "approved", "staged", "committed"} and not re.fullmatch(r"[a-f0-9]{64}", row["challenge_digest"] or ""):
                raise ValueError()
            if row["state"] in {"staged", "committed"}:
                preview = json.loads(row["preview_json"])
                if set(preview) != {"schema_version", "presets"} or preview["schema_version"] != 1 or not 1 <= len(preview["presets"]) <= 100 or digest(preview) != row["preview_digest"]:
                    raise ValueError()
                for item in preview["presets"]:
                    candidate(item)
                    if item["adapter_id"] != row["adapter_id"]:
                        raise ValueError()
            if row["state"] == "committed" and (not row["receipt_json"] or not re.fullmatch(r"[a-f0-9]{64}", row["commit_digest"] or "")):
                raise ValueError()
        except (ValueError, TypeError, KeyError):
            result["invalid_preset_import_ids"].append(row["id"])
    result["preset_content_sha256"] = content_hash.hexdigest()
    result["preset_request_state_sha256"] = operational_hash.hexdigest()
    return result
