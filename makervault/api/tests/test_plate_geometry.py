import copy
import hashlib
import io
import math
import random
import struct
import threading

import pytest

import plate_geometry as plate
from test_printer_presets import fixture_candidate
from preset_contract import GEOMETRY_KEYS


TRIANGLES = [((-5., -8., -2.), (45., -8., -2.), (-5., 12., 8.)),
             ((45., -8., -2.), (45., 12., 8.), (-5., 12., 8.))]


def binary(triangles=TRIANGLES, header=b"authored fixture", attribute=0):
    return header.ljust(80, b" ") + struct.pack("<I", len(triangles)) + b"".join(
        struct.pack("<12fH", 0, 0, 1, *(v for vertex in triangle for v in vertex), attribute) for triangle in triangles)


def ascii_stl(triangles=TRIANGLES):
    facets = []
    for triangle in triangles:
        facets.append("facet normal 0 0 1\nouter loop\n"+"".join("vertex " + " ".join(map(str, vertex))+"\n" for vertex in triangle)+"endloop\nendfacet\n")
    return ("solid authored\n"+"".join(facets)+"endsolid authored\n").encode("ascii")


def analyze(data, **kwargs):
    return plate.analyze_stl(io.BytesIO(data), len(data), hashlib.sha256(data).hexdigest(), **kwargs)


def bed(width=200, depth=200, height=200, polygon=None, exclusions=None):
    result = {k: copy.deepcopy(fixture_candidate()[k]) for k in GEOMETRY_KEYS}
    result.update(bed_polygon_mm=polygon or [{"x": 0, "y": 0}, {"x": width, "y": 0}, {"x": width, "y": depth}, {"x": 0, "y": depth}],
                  exclusion_polygons_mm=exclusions or [], max_height_mm=height)
    return result


def item(identity="a", width=10, depth=20, height=5, units="mm"):
    return {"id": identity, "bounds": {"min": [0, 0, 0], "max": [width, depth, height]}, "units": units}


@pytest.mark.parametrize("data,format", [(binary(), "binary"), (binary(header=b"solid misleading"), "binary"),
                                        (ascii_stl(), "ascii"), (ascii_stl().replace(b"facet normal 0 0 1", b"facet"), "ascii")])
def test_stl_full_geometry_units_and_original_bytes(data, format):
    original = bytes(data)
    result = analyze(data)
    assert result == {"schema_version": 1, "format": format, "sha256": hashlib.sha256(data).hexdigest(),
                      "bytes": len(data), "triangles": 2, "bounds": {"min": [-5., -8., -2.], "max": [45., 12., 8.]},
                      "units": "undeclared", "attributes_ignored": False}
    assert data == original


def test_binary_attribute_words_are_not_slicer_settings_or_colors():
    result = analyze(binary(attribute=0xffff))
    assert result["attributes_ignored"] is True
    assert result["bounds"] == analyze(binary())["bounds"]


@pytest.mark.parametrize("data", [b"", b"not an STL", binary()[:-1], binary()+b"x", binary([]),
    ascii_stl().replace(b"vertex", b"private-path"), ascii_stl().replace(b"-5.0", b"nan"),
    ascii_stl().replace(b"-5.0", b"1e999"), ascii_stl().replace(b"-5.0", b"True"),
    ascii_stl()+ascii_stl(), ascii_stl().replace(b"outer loop", b"outer loop\nvertex 0 0 0"),
    b"solid "+b"x"*4097+b"\nendsolid\n", ascii_stl().replace(b"authored", b"\xff"),
    binary([((math.inf, 0, 0), (1, 1, 1), (2, 2, 2))]), binary([((0, 0, 0), (1, 1, 0), (2, 2, 0))])])
def test_stl_rejects_unsafe_or_ambiguous_geometry(data):
    with pytest.raises(plate.PlateError) as error:
        analyze(data)
    assert "private-path" not in str(error.value)


def test_stl_budgets_cancellation_and_exact_identity(monkeypatch):
    data = binary()
    with pytest.raises(plate.PlateError, match="source_changed"):
        plate.analyze_stl(io.BytesIO(data), len(data), "0"*64)
    with pytest.raises(plate.PlateError, match="byte_budget"):
        plate.STL(io.BytesIO(data), plate.MAX_STL_BYTES+1)
    monkeypatch.setattr(plate, "MAX_TRIANGLES", 1)
    for value in (data, ascii_stl()):
        with pytest.raises(plate.PlateError, match="triangle_budget"):
            analyze(value)
    cancel = threading.Event(); cancel.set()
    with pytest.raises(plate.PlateError, match="cancelled"):
        analyze(data, budget=plate.Budget(cancelled=cancel))
    with pytest.raises(plate.PlateError, match="deadline"):
        analyze(data, budget=plate.Budget(seconds=-1))


def test_source_mutation_after_format_sniff_is_not_accepted():
    data = binary()
    class ChangingSource(io.BytesIO):
        reads = 0
        def read(self, size=-1):
            self.reads += 1
            if self.reads == 3:
                position = self.tell()
                self.seek(position)
                self.write(struct.pack("<f", .5))
                self.seek(position)
            return super().read(size)
    with pytest.raises(plate.PlateError, match="source_changed"):
        plate.analyze_stl(ChangingSource(data), len(data), hashlib.sha256(data).hexdigest())


def test_binary_iteration_is_chunked_and_has_no_thumbnail_sampling():
    # Full extrema deliberately occur only in the final facet, beyond a sample.
    data = binary([TRIANGLES[0]]*2500 + [((100., 200., 300.), (101., 200., 300.), (100., 201., 301.))])
    class BoundedReads(io.BytesIO):
        def read(self, size=-1):
            assert 0 <= size <= 1024*50
            return super().read(size)
    result = plate.analyze_stl(BoundedReads(data), len(data), hashlib.sha256(data).hexdigest())
    assert result["triangles"] == 2501 and result["bounds"]["max"] == [101., 201., 301.]


def test_rotations_units_and_translation_preserve_scale_and_source():
    bounds = {"min": [-5., -8., -2.], "max": [45., 12., 8.]}
    original = copy.deepcopy(bounds)
    transform = plate.place_at(bounds, "mm", 90, 1, 1)
    assert transform == {"rotation_z_degrees": 90, "translation_mm": [13, 6, 2]}
    assert plate.envelope(bounds, "mm", transform) == ([1, 1, 0], [21, 51, 10])
    inch = plate.envelope(bounds, "inch", plate.place_at(bounds, "inch", 0, 1, 1))
    assert [inch[1][i]-inch[0][i] for i in range(3)] == pytest.approx([1270, 508, 254])
    rotated = plate.envelope(item()["bounds"], "mm", plate.place_at(item()["bounds"], "mm", 45, 1, 1))
    assert rotated[1][0]-rotated[0][0] == pytest.approx(30/math.sqrt(2))
    assert bounds == original
    with pytest.raises(plate.PlateError, match="units_confirmation"):
        plate.place_at(bounds, "auto", 0, 0, 0)
    with pytest.raises(plate.PlateError, match="transform_invalid"):
        plate.envelope(bounds, "mm", {**transform, "scale": 0.5})


def placed(value, x, y, angle=0, z=0):
    return {**value, "transform": plate.place_at(value["bounds"], value["units"], angle, x, y, z)}


@pytest.mark.parametrize("position,reason", [((-1, 2, 0), "outside_bed"), ((0, 2, 0), "bed_clearance"),
    ((2, 2, -1), "below_bed"), ((2, 2, 1), "not_on_bed"), ((2, 2, 198), "above_max_height")])
def test_layout_boundary_height_and_grounding(position, reason):
    x, y, z = position
    result = plate.validate_layout(bed(), [placed(item(), x, y, z=z)])
    assert not result["valid"] and reason in result["instances"][0]["reasons"]


def test_concave_bed_rejects_rectangle_with_all_corners_inside():
    points = [(0, 0), (100, 0), (100, 100), (60, 100), (60, 40), (40, 40), (40, 100), (0, 100)]
    preset = bed(polygon=[{"x": x, "y": y} for x, y in points])
    assert all(plate.inside(p, points) for p in [(30, 30), (70, 30), (70, 70), (30, 70)])
    result = plate.validate_layout(preset, [placed(item(width=40, depth=40), 30, 30)], clearance=0)
    assert result["instances"][0]["reasons"] == ["outside_bed"]
    assert plate.validate_layout(preset, [placed(item(width=20, depth=20), 5, 5)])["valid"]


@pytest.mark.parametrize("position", [(30, 30), (40, 40), (29, 40), (50, 50)])
def test_exclusions_inside_crossing_touching_and_clearance(position):
    exclusion = [{"x": 40, "y": 40}, {"x": 50, "y": 40}, {"x": 50, "y": 50}, {"x": 40, "y": 50}]
    result = plate.validate_layout(bed(exclusions=[exclusion]), [placed(item(width=20, depth=20), *position)])
    assert "exclusion_region" in result["instances"][0]["reasons"]


def test_interobject_spacing_applies_to_both_objects():
    result = plate.validate_layout(bed(), [placed(item("a"), 2, 2), placed(item("b"), 13, 2)])
    assert not result["valid"] and all(r["reasons"] == ["object_spacing"] for r in result["instances"])
    assert plate.validate_layout(bed(), [placed(item("a"), 2, 2), placed(item("b"), 14, 2)])["valid"]
    assert plate.validate_layout(bed(), [placed(item("a"), 2, 2), placed(item("b"), 12, 2)], spacing=0)["valid"]


def test_deterministic_arrangement_and_only_cardinal_auto_rotations():
    items = [item(f"i{i:02}", width=10+i%3, depth=15+i%4) for i in range(20)]
    original = copy.deepcopy(items)
    result = plate.arrange(bed(), items)
    assert result == plate.arrange(bed(), items)
    reverse = plate.arrange(bed(), list(reversed(items)))
    assert {r["id"]: r["transform"] for r in result["instances"]} == {r["id"]: r["transform"] for r in reverse["instances"]}
    assert result["complete"] and items == original
    planned = [{**value, "transform": record["transform"]} for value, record in zip(items, result["instances"])]
    assert all(p["transform"]["rotation_z_degrees"] in (0, 90) for p in planned)
    assert plate.validate_layout(bed(), planned)["valid"]


def test_rotation_can_place_but_failure_is_not_impossibility_claim():
    result = plate.arrange(bed(30, 60), [item(width=50, depth=20)])
    assert result["complete"] and result["instances"][0]["transform"]["rotation_z_degrees"] == 90
    result = plate.arrange(bed(30, 60), [item(width=100, depth=100)])
    assert not result["complete"] and result["instances"][0]["reasons"] == ["not_placed_by_arrangement"]
    result = plate.arrange(bed(), [item()], budget=plate.Budget(work=0))
    assert result["instances"][0]["reasons"] == ["plate_work_budget"]


def test_rectangular_arrangements_have_independently_checked_bounds_and_gaps():
    randomizer = random.Random(5271)
    for _ in range(12):
        items = [item(f"p{i}", width=randomizer.randint(5, 35), depth=randomizer.randint(5, 35)) for i in range(8)]
        result = plate.arrange(bed(120, 110), items)
        boxes = []
        for value, record in zip(items, result["instances"]):
            if record["transform"] is None:
                continue
            low, high = plate.envelope(value["bounds"], "mm", record["transform"])
            assert low[0] >= 1-1e-6 and low[1] >= 1-1e-6 and high[0] <= 119+1e-6 and high[1] <= 109+1e-6
            for a, b in boxes:
                dx, dy = max(0, low[0]-b[0], a[0]-high[0]), max(0, low[1]-b[1], a[1]-high[1])
                assert math.hypot(dx, dy) >= 2-1e-6
            boxes.append((low, high))


@pytest.mark.parametrize("fault", ["count", "duplicate", "nan", "boolean", "unknown", "missing_units", "bad_bounds"])
def test_layout_input_contract(fault):
    values = [item()]
    if fault == "count": values = [item(str(i)) for i in range(101)]
    elif fault == "duplicate": values.append(item())
    elif fault == "nan": values[0]["bounds"]["max"][0] = math.nan
    elif fault == "boolean": values[0]["bounds"]["max"][0] = True
    elif fault == "unknown": values[0]["scale"] = .5
    elif fault == "missing_units": del values[0]["units"]
    else: values[0]["bounds"]["max"][0] = 0
    with pytest.raises(plate.PlateError):
        plate.arrange(bed(), values)
