import copy
import hashlib

import pytest

from plate_contract import layout_verdict, recipe_content
from plate_geometry import ALGORITHM, TOLERANCE_MM, place_at
from preset_contract import GEOMETRY_KEYS, digest
from test_plate_geometry import analyze, binary
from test_printer_presets import fixture_candidate


def recipe_fixture():
    candidate = fixture_candidate()
    captured = "2026-10-28T18:00:00Z"
    preset = {"schema_version": 1, "imported": candidate, "overrides": {},
              "effective": {key: candidate[key] for key in GEOMETRY_KEYS}, "override_actor": None, "captured_at": captured}
    data = binary(); analysis = analyze(data)
    source = {"asset_id": "fixture-asset", "revision_id": "fixture-revision", "filename": "fixture.stl", "sha256": hashlib.sha256(data).hexdigest(),
              "bytes": len(data), "format": "binary", "triangles": 2, "bounds": analysis["bounds"]}
    instances = [{"id": "instance-a", "source": source, "units": "mm", "unit_scale": 1, "units_confirmed": True,
                  "transform": place_at(source["bounds"], "mm", 0, 1, 1)}]
    return {"schema_version": 1, "project_id": "fixture-project", "preset": {"id": "fixture-preset", "snapshot_id": "fixture-snapshot", "version": 1,
            "sha256": digest(preset), "content": preset, "machine": {"id": "fixture-machine", "name": "Fixture", "category": "fdm_printer", "manufacturer": None, "model": None}},
            "algorithm": ALGORITHM, "spacing_mm": 2, "clearance_mm": 1, "tolerance_mm": TOLERANCE_MM,
            "instances": instances, "validation": layout_verdict(preset["effective"], instances, 2, 1), "captured_at": captured}


def test_recipe_embeds_exact_source_and_preset_without_authority_or_paths():
    value = recipe_fixture(); before = copy.deepcopy(value)
    assert recipe_content(value) == before and value["validation"]["valid"] is True
    assert recipe_content(value, check_layout=False) == before


def test_invalid_or_unplaced_drafts_are_saved_as_truthful_geometry_not_printable_claims():
    value = recipe_fixture()
    value["instances"][0]["transform"] = None
    value["validation"] = layout_verdict(value["preset"]["content"]["effective"], value["instances"], 2, 1)
    assert recipe_content(value)["validation"]["valid"] is False
    assert value["validation"]["instances"][0]["reasons"] == ["not_placed"]
    value["instances"][0]["transform"] = place_at(value["instances"][0]["source"]["bounds"], "mm", 0, -5, -5)
    value["validation"] = layout_verdict(value["preset"]["content"]["effective"], value["instances"], 2, 1)
    assert recipe_content(value)["validation"]["instances"][0]["reasons"] == ["outside_bed"]


@pytest.mark.parametrize("fault", ["unknown", "preset_digest", "preset_geometry", "source_digest", "size", "path", "duplicate_instance",
                                  "units_unconfirmed", "scale", "timestamp", "timestamp_offset", "false_validity", "unknown_reason", "source_disagreement", "hidden_scale"])
def test_recipe_rejects_forged_ambiguous_or_unconfirmed_content(fault):
    value = recipe_fixture(); instance = value["instances"][0]
    if fault == "unknown": value["private_path"] = "/not-content"
    elif fault == "preset_digest": value["preset"]["sha256"] = "0"*64
    elif fault == "preset_geometry": value["preset"]["content"]["effective"]["max_height_mm"] = 5
    elif fault == "source_digest": instance["source"]["sha256"] = "not-a-digest"
    elif fault == "size": instance["source"]["bytes"] += 1
    elif fault == "path": instance["source"]["filename"] = "../fixture.stl"
    elif fault == "duplicate_instance": value["instances"].append(copy.deepcopy(instance))
    elif fault == "units_unconfirmed": instance["units_confirmed"] = False
    elif fault == "scale": instance["unit_scale"] = .5
    elif fault == "timestamp": value["captured_at"] = "2026-10-28"
    elif fault == "timestamp_offset": value["captured_at"] = "2026-10-28T18:00:00+02:00"
    elif fault == "false_validity": instance["transform"] = place_at(instance["source"]["bounds"], "mm", 0, -10, -10)
    elif fault == "unknown_reason": value["validation"]["instances"][0]["reasons"] = ["made_up"]
    elif fault == "source_disagreement":
        another = copy.deepcopy(instance); another["id"] = "instance-b"; another["source"]["asset_id"] = "other-asset"
        value["instances"].append(another)
    else: instance["transform"]["scale"] = .5
    with pytest.raises((ValueError, TypeError)):
        recipe_content(value)


def test_aggregate_sources_and_quantity_budgets_count_unique_revision_bytes():
    value = recipe_fixture()
    source = value["instances"][0]["source"]
    source["triangles"], source["bytes"] = 2_000_000, 100_000_084
    # Identical copies cost instances, not duplicate source analysis bytes.
    other = copy.deepcopy(value["instances"][0]); other["id"] = "instance-b"; other["transform"] = None
    value["instances"].append(other)
    value["validation"] = layout_verdict(value["preset"]["content"]["effective"], value["instances"], 2, 1)
    recipe_content(value)
    for index in (1, 2):
        other = copy.deepcopy(value["instances"][0]); other["id"] = f"new-{index}"; other["transform"] = None
        other["source"]["revision_id"] = f"revision-{index}"; value["instances"].append(other)
    with pytest.raises(ValueError, match="source processing budget"):
        recipe_content(value)


def test_offline_validation_recomputes_geometry_but_never_reads_original_files():
    value = recipe_fixture()
    value["instances"][0]["source"]["asset_id"] = "deleted-asset-tombstone"
    value["instances"][0]["source"]["revision_id"] = "deleted-revision-tombstone"
    assert recipe_content(value)["validation"]["valid"]
    # Availability is a separate runtime/export obligation, not portable authority.
