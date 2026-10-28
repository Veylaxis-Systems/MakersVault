"""Strict portable recipe content; no SQL, source paths, authority or byte cache.

Live database references are separate from immutable identity/snapshot content.
Only geometric validation is captured here; current source/Trash/Project/target
availability must be rechecked independently before regeneration or handoff.
"""
from datetime import datetime
import re

from plate_geometry import (ALGORITHM, MAX_INSTANCES, MAX_STL_BYTES, MAX_TRIANGLES,
                            TOLERANCE_MM, Budget, checked_bounds, envelope, finite,
                            validate_layout)
from preset_contract import canonical, digest, exact, label, snapshot


MAX_RECIPE_BYTES = 1024*1024
MAX_UNIQUE_SOURCES = 32
MAX_SOURCE_BYTES = 256*1024*1024
MAX_SOURCE_TRIANGLES = 4_000_000
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,254}\Z")
SHA = re.compile(r"[a-f0-9]{64}\Z")
INSTANCE_ID = re.compile(r"[A-Za-z0-9_-]{1,80}\Z")


def identity(value):
    if not isinstance(value, str) or ID.fullmatch(value) is None:
        raise ValueError("Invalid plate identity")
    return value


def checksum(value):
    if not isinstance(value, str) or SHA.fullmatch(value) is None:
        raise ValueError("Invalid plate digest")
    return value


def integer(value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError("Invalid plate count")
    return value


def timestamp(value):
    if not isinstance(value, str) or len(value) > 40 or not value.endswith("Z") or datetime.fromisoformat(value[:-1]+"+00:00").tzinfo is None:
        raise ValueError("Invalid plate timestamp")
    return value


def machine_snapshot(value):
    exact(value, {"id", "name", "category", "manufacturer", "model"})
    identity(value["id"]); label(value["name"])
    if value["category"] != "fdm_printer":
        raise ValueError("Plate target must be FDM")
    for key in ("manufacturer", "model"):
        if value[key] is not None:
            label(value[key], empty=True)
    return value


def preset_reference(value):
    exact(value, {"id", "snapshot_id", "version", "sha256", "content", "machine"})
    identity(value["id"]); identity(value["snapshot_id"])
    integer(value["version"], 1, 2**31-1)
    checksum(value["sha256"])
    snapshot(value["content"])
    if digest(value["content"]) != value["sha256"]:
        raise ValueError("Plate preset snapshot digest mismatch")
    machine_snapshot(value["machine"])
    return value


def source_reference(value):
    exact(value, {"asset_id", "revision_id", "sha256", "bytes", "filename", "format", "triangles", "bounds"})
    identity(value["asset_id"]); identity(value["revision_id"]); checksum(value["sha256"])
    integer(value["bytes"], 1, MAX_STL_BYTES)
    integer(value["triangles"], 1, MAX_TRIANGLES)
    name = value["filename"]
    if not isinstance(name, str) or not 1 <= len(name) <= 255 or not name.lower().endswith(".stl") or any(not c.isprintable() or c in "/\\" for c in name):
        raise ValueError("Invalid plate source filename")
    if value["format"] not in ("binary", "ascii"):
        raise ValueError("Unsupported plate source format")
    if value["format"] == "binary" and value["bytes"] != 84+50*value["triangles"]:
        raise ValueError("Binary STL size disagrees with triangle count")
    checked_bounds(value["bounds"])
    return value


def recipe_instances(values):
    if not isinstance(values, list) or not 1 <= len(values) <= MAX_INSTANCES:
        raise ValueError("Plate instance budget exceeded")
    identities, sources = set(), {}
    for value in values:
        exact(value, {"id", "source", "units", "unit_scale", "units_confirmed", "transform"})
        name = value["id"]
        if not isinstance(name, str) or INSTANCE_ID.fullmatch(name) is None or name in identities:
            raise ValueError("Invalid/repeated plate instance identity")
        identities.add(name)
        source = source_reference(value["source"])
        original = sources.setdefault(source["revision_id"], source)
        if original != source:
            raise ValueError("Conflicting source identities in one recipe")
        if value["units"] not in ("mm", "inch") or value["units_confirmed"] is not True or type(value["unit_scale"]) not in (int, float) or value["unit_scale"] != (1 if value["units"] == "mm" else 25.4):
            raise ValueError("Explicit plate units confirmation required")
        if value["transform"] is not None:
            envelope(source["bounds"], value["units"], value["transform"])
    if len(sources) > MAX_UNIQUE_SOURCES or sum(s["bytes"] for s in sources.values()) > MAX_SOURCE_BYTES or sum(s["triangles"] for s in sources.values()) > MAX_SOURCE_TRIANGLES:
        raise ValueError("Plate source processing budget exceeded; select fewer sources")
    return values


def layout_input(values):
    return [{"id": value["id"], "bounds": value["source"]["bounds"], "units": value["units"], "transform": value["transform"]}
            for value in values if value["transform"] is not None]


def layout_verdict(preset, values, spacing, clearance, *, placed_verdict=None):
    placed = layout_input(values)
    if placed_verdict is None:
        placed_verdict = validate_layout(preset, placed, spacing=spacing, clearance=clearance, budget=Budget()) if placed else {
            "algorithm": ALGORITHM, "tolerance_mm": TOLERANCE_MM, "valid": True, "instances": []}
    exact(placed_verdict, {"algorithm", "tolerance_mm", "valid", "instances"})
    if placed_verdict["algorithm"] != ALGORITHM or placed_verdict["tolerance_mm"] != TOLERANCE_MM or type(placed_verdict["valid"]) is not bool or not isinstance(placed_verdict["instances"], list) or len(placed_verdict["instances"]) != len(placed):
        raise ValueError("Invalid plate geometry verdict")
    results = {}
    allowed = {"below_bed", "above_max_height", "not_on_bed", "outside_bed", "bed_clearance", "exclusion_region", "object_spacing"}
    for expected, result in zip(placed, placed_verdict["instances"]):
        exact(result, {"id", "reasons"})
        if result["id"] != expected["id"] or not isinstance(result["reasons"], list) or any(code not in allowed for code in result["reasons"]) or len(result["reasons"]) != len(set(result["reasons"])):
            raise ValueError("Invalid plate instance verdict")
        results[result["id"]] = {"id": result["id"], "reasons": sorted(result["reasons"])}
    if placed_verdict["valid"] != all(not row["reasons"] for row in results.values()):
        raise ValueError("Inconsistent plate verdict")
    ordered = [results[value["id"]] if value["transform"] is not None else {"id": value["id"], "reasons": ["not_placed"]} for value in values]
    return {"algorithm": ALGORITHM, "tolerance_mm": TOLERANCE_MM,
            "valid": all(not row["reasons"] for row in ordered), "instances": ordered}


def recipe_content(value, *, check_layout=True):
    exact(value, {"schema_version", "project_id", "preset", "algorithm", "spacing_mm", "clearance_mm", "tolerance_mm", "instances", "validation", "captured_at"})
    if type(value["schema_version"]) is not int or value["schema_version"] != 1 or value["algorithm"] != ALGORITHM or value["tolerance_mm"] != TOLERANCE_MM:
        raise ValueError("Unsupported plate recipe contract")
    identity(value["project_id"])
    preset_reference(value["preset"])
    finite(value["spacing_mm"], 0, 100); finite(value["clearance_mm"], 0, 100)
    recipe_instances(value["instances"])
    timestamp(value["captured_at"])
    if len(canonical(value).encode("utf-8")) > MAX_RECIPE_BYTES:
        raise ValueError("Plate recipe metadata budget exceeded")
    validation = value["validation"]
    exact(validation, {"algorithm", "tolerance_mm", "valid", "instances"})
    if not isinstance(validation["instances"], list) or len(validation["instances"]) != len(value["instances"]):
        raise ValueError("Invalid stored plate verdict")
    placed_results = []
    for instance, row in zip(value["instances"], validation["instances"]):
        exact(row, {"id", "reasons"})
        if row["id"] != instance["id"]:
            raise ValueError("Stored plate verdict identity mismatch")
        if instance["transform"] is None:
            if row["reasons"] != ["not_placed"]:
                raise ValueError("Unplaced instance cannot be valid")
        else:
            placed_results.append(row)
    supplied = {"algorithm": validation["algorithm"], "tolerance_mm": validation["tolerance_mm"],
                "valid": all(not row["reasons"] for row in placed_results), "instances": placed_results}
    structural = layout_verdict(value["preset"]["content"]["effective"], value["instances"], value["spacing_mm"], value["clearance_mm"], placed_verdict=supplied)
    if type(validation["valid"]) is not bool or validation != structural:
        raise ValueError("Invalid stored plate verdict")
    # The false option is only for already validated worker results inside the
    # service; offline recovery/import always recomputes the geometric verdict.
    if check_layout:
        expected = layout_verdict(value["preset"]["content"]["effective"], value["instances"], value["spacing_mm"], value["clearance_mm"])
        if validation != expected:
            raise ValueError("Stored plate validation differs from geometry")
    return value
