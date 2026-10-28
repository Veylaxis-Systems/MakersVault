import copy
import hashlib
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
import zipfile

import pytest

import plate_export as exporter
import plate_export_supervisor as supervisor
from plate_contract import layout_verdict
from plate_geometry import Budget, PlateError, analyze_stl, place_at
from preset_contract import digest
from test_plate_contract import recipe_fixture


TETRA = (((0, 0, 0), (0, 1, 0), (1, 0, 0)),
         ((0, 0, 0), (1, 0, 0), (0, 0, 1)),
         ((0, 0, 0), (0, 0, 1), (0, 1, 0)),
         ((1, 0, 0), (0, 1, 0), (0, 0, 1)))


def stl_bytes(triangles=TETRA, *, ascii=False):
    if ascii:
        return ("solid fixture\n" + "".join("facet normal 0 0 0\nouter loop\n" +
            "".join("vertex " + " ".join(str(v) for v in point) + "\n" for point in triangle) +
            "endloop\nendfacet\n" for triangle in triangles) + "endsolid fixture\n").encode()
    return b"preserved original bytes".ljust(80, b"\x00") + struct.pack("<I", len(triangles)) + b"".join(
        struct.pack("<12fH", 0, 0, 0, *(v for point in triangle for v in point), 0) for triangle in triangles)


def export_fixture(data=None, *, copies=1, units="mm", rotation=0):
    data = stl_bytes() if data is None else data
    content = recipe_fixture()
    source = content["instances"][0]["source"]
    analysis = analyze_stl(io.BytesIO(data), len(data), hashlib.sha256(data).hexdigest())
    source.update({key: analysis[key] for key in ("sha256", "bytes", "triangles", "bounds", "format")})
    template = content["instances"][0]
    content["instances"] = []
    for i in range(copies):
        value = copy.deepcopy(template); value["id"] = f"object-{i}"
        value.update(units=units, unit_scale=1 if units == "mm" else 25.4,
                     transform=place_at(source["bounds"], units, rotation, 2+i*40, 2))
        content["instances"].append(value)
    content["validation"] = layout_verdict(content["preset"]["content"]["effective"], content["instances"], 2, 1)
    assert content["validation"]["valid"]
    return content, data


def export(content, data, **kwargs):
    output = io.BytesIO()
    result = exporter.write_3mf(output, content, digest(content),
                              {value["source"]["revision_id"]: io.BytesIO(data) for value in content["instances"]}, **kwargs)
    return output.getvalue(), result


def parsed(data):
    archive = zipfile.ZipFile(io.BytesIO(data))
    return archive, ET.fromstring(archive.read("3D/3dmodel.model"))


def nodes(element, path):
    return element.findall(path, {"m": exporter.MODEL_NS})


@pytest.mark.parametrize("ascii", [False, True])
def test_complete_exact_mesh_deterministic_minimal_package_and_independent_copies(ascii):
    content, data = export_fixture(stl_bytes(ascii=ascii), copies=3)
    before = copy.deepcopy(content)
    output, result = export(content, data)
    assert export(content, data) == (output, result) and content == before
    assert result == {"exporter": exporter.EXPORTER, "identity": exporter.export_identity(digest(content)),
                      "sha256": hashlib.sha256(output).hexdigest(), "bytes": len(output), "objects": 3, "triangles": 12}
    archive, model = parsed(output)
    assert archive.namelist() == ["[Content_Types].xml", "_rels/.rels", "3D/3dmodel.model"]
    assert all(entry.compress_type == zipfile.ZIP_STORED and entry.date_time == (1980, 1, 1, 0, 0, 0) for entry in archive.infolist())
    assert model.attrib["unit"] == "millimeter"
    objects = nodes(model, "m:resources/m:object")
    items = nodes(model, "m:build/m:item")
    assert len(objects) == len(items) == 3
    assert {row.attrib["id"] for row in objects} == {row.attrib["objectid"] for row in items} == {"1", "2", "3"}
    for obj in objects:
        vertices = [tuple(float(v.attrib[axis]) for axis in ("x", "y", "z")) for v in nodes(obj, "m:mesh/m:vertices/m:vertex")]
        triangles = [tuple(vertices[int(t.attrib[axis])] for axis in ("v1", "v2", "v3")) for t in nodes(obj, "m:mesh/m:triangles/m:triangle")]
        assert tuple(triangles) == TETRA and len(vertices) == 4
    xml = archive.read("3D/3dmodel.model")
    for forbidden in (b"gcode", b"printer_settings", b"filament", b"credential", b"storage_path", b"preview", b"thumbnail"):
        assert forbidden not in xml.lower()


@pytest.mark.parametrize("units,rotation", [("mm", 0), ("mm", 90), ("mm", -90), ("inch", 180), ("inch", 37)])
def test_source_origin_units_rotation_translation_and_grounding_are_not_baked_or_scaled_twice(units, rotation):
    shifted = tuple(tuple((v[0]-3, v[1]+5, v[2]-2) for v in face) for face in TETRA)
    content, data = export_fixture(stl_bytes(shifted), units=units, rotation=rotation)
    output, _ = export(content, data)
    _, model = parsed(output)
    vertices = [tuple(float(v.attrib[axis]) for axis in ("x", "y", "z")) for v in nodes(model, "m:resources/m:object/m:mesh/m:vertices/m:vertex")]
    assert set(vertices) == {v for face in shifted for v in face}
    transform = [float(v) for v in nodes(model, "m:build/m:item")[0].attrib["transform"].split()]
    actual = [tuple(sum(vertex[k]*transform[k*3+axis] for k in range(3)) + transform[9+axis] for axis in range(3)) for vertex in vertices]
    instance = content["instances"][0]
    import math
    angle = math.radians(rotation); scale = instance["unit_scale"]; t = instance["transform"]["translation_mm"]
    expected = [(scale*(math.cos(angle)*x-math.sin(angle)*y)+t[0], scale*(math.sin(angle)*x+math.cos(angle)*y)+t[1], scale*z+t[2]) for x, y, z in vertices]
    for a, b in zip(actual, expected):
        assert a == pytest.approx(b, abs=1e-12)
    assert min(v[2] for v in actual) == pytest.approx(0, abs=1e-12)


@pytest.mark.parametrize("fault,code", [("open", "topology"), ("reversed_face", "topology"), ("four_edges", "topology"),
                                     ("inverted", "orientation"), ("degenerate", "degenerate"), ("negative_shell", "orientation")])
def test_refuses_topology_or_orientation_without_silently_repairing(fault, code):
    triangles = list(TETRA)
    if fault == "open": triangles.pop()
    elif fault == "reversed_face": triangles[0] = tuple(reversed(triangles[0]))
    elif fault == "four_edges": triangles *= 2
    elif fault == "inverted": triangles = [tuple(reversed(face)) for face in triangles]
    elif fault == "degenerate": triangles.append((TETRA[0][0], TETRA[0][0], TETRA[0][1]))
    else:
        # Tiny inverted shell touches the larger positive one at one vertex:
        # components must follow shared edges, not shared vertices/total volume.
        triangles += [tuple(tuple(v/10 for v in point) for point in reversed(face)) for face in TETRA]
    content, data = export_fixture(stl_bytes(triangles))
    with pytest.raises(PlateError, match=code):
        export(content, data)


def test_escaped_labels_never_create_xml_parts_or_external_relationships():
    content, data = export_fixture()
    content["instances"][0]["source"]["filename"] = 'Mödel & "quoted" <tag>.stl'
    output, _ = export(content, data)
    archive, model = parsed(output)
    assert nodes(model, "m:resources/m:object")[0].attrib["name"] == 'Mödel & "quoted" <tag>.stl'
    assert len(list(ET.fromstring(archive.read("_rels/.rels")))) == 1


def test_exact_source_hash_geometry_and_recipe_hash_required():
    content, data = export_fixture()
    modified = bytearray(data); modified[0] ^= 1
    with pytest.raises(PlateError, match="source_changed"):
        export(content, modified)
    content["instances"][0]["source"]["bounds"]["max"][0] += .1
    with pytest.raises(PlateError, match="geometry_changed"):
        export(content, data)
    with pytest.raises(PlateError, match="recipe_changed"):
        exporter.write_3mf(io.BytesIO(), content, "0"*64, {})


def test_invalid_layout_output_and_expanded_copy_budgets_and_cancellation(monkeypatch):
    content, data = export_fixture(copies=2)
    monkeypatch.setattr(exporter, "MAX_OUTPUT_TRIANGLES", 7)
    with pytest.raises(PlateError, match="triangle_budget"):
        export(content, data)
    monkeypatch.setattr(exporter, "MAX_OUTPUT_TRIANGLES", 4_000_000)
    monkeypatch.setattr(exporter, "MAX_OUTPUT_BYTES", 1400)
    with pytest.raises(PlateError, match="byte_budget"):
        export(content, data)
    cancelled = threading.Event(); cancelled.set()
    with pytest.raises(PlateError, match="cancelled"):
        export(content, data, budget=Budget(cancelled=cancelled))
    with pytest.raises(PlateError, match="deadline"):
        export(content, data, budget=Budget(seconds=0))
    content["instances"][0]["transform"] = None
    content["validation"] = layout_verdict(content["preset"]["content"]["effective"], content["instances"], 2, 1)
    with pytest.raises(PlateError, match="layout_invalid"):
        export(content, data)


def test_distinct_sources_keep_own_exact_bytes_and_original_build_order():
    content, data = export_fixture(copies=3)
    other_data = stl_bytes(tuple(tuple(tuple(v*2 for v in point) for point in face) for face in TETRA))
    other, _ = export_fixture(other_data)
    content["instances"][1]["source"] = other["instances"][0]["source"]
    content["instances"][1]["source"]["revision_id"] = "second-source"
    output = io.BytesIO()
    exporter.write_3mf(output, content, digest(content), {"fixture-revision": io.BytesIO(data), "second-source": io.BytesIO(other_data)})
    _, model = parsed(output.getvalue())
    assert [row.attrib["id"] for row in nodes(model, "m:resources/m:object")] == ["1", "3", "2"]
    assert [row.attrib["objectid"] for row in nodes(model, "m:build/m:item")] == ["1", "2", "3"]


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux API export worker")
def test_real_export_worker_exact_bytes_no_source_writes_and_anonymous_output(tmp_path):
    content, data = export_fixture(copies=2)
    path = tmp_path / "private-source.stl"; path.write_bytes(data)
    initial = path.stat()
    with path.open("rb") as source, tempfile.TemporaryFile() as output:
        result = supervisor.export_descriptors(output, {"fixture-revision": source.fileno()}, content, digest(content))
        actual = output.read()
        assert (actual, result) == export(content, data)
        assert os.fstat(output.fileno()).st_nlink == 0 and not source.closed
    assert path.read_bytes() == data and path.stat().st_mtime_ns == initial.st_mtime_ns


@pytest.mark.parametrize("fault", ["named_output", "populated_output", "writable_source", "wrong_source_size", "descriptor_alias", "missing_source"])
def test_export_refuses_unsafe_descriptors_before_spawn(tmp_path, monkeypatch, fault):
    content, data = export_fixture()
    path = tmp_path / "private-source.stl"; path.write_bytes(data)
    monkeypatch.setattr(supervisor, "_invoke", lambda *a, **k: pytest.fail("Invalid export spawned worker"))
    with path.open("r+b" if fault == "writable_source" else "rb") as source, tempfile.TemporaryFile() as output:
        descriptors = {"fixture-revision": source.fileno()}
        if fault == "named_output":
            with (tmp_path / "private-output.3mf").open("w+b") as named:
                with pytest.raises(PlateError, match="descriptor_invalid"):
                    supervisor.export_descriptors(named, descriptors, content, digest(content))
            return
        if fault == "populated_output": output.write(b"occupied"); output.flush()
        elif fault == "wrong_source_size": content["instances"][0]["source"]["bytes"] += 1
        elif fault == "descriptor_alias": descriptors["fixture-revision"] = output.fileno()
        elif fault == "missing_source": descriptors = {}
        with pytest.raises(PlateError, match="(descriptor|sources)_invalid"):
            supervisor.export_descriptors(output, descriptors, content, digest(content))


def test_export_parent_revalidates_worker_digest_size_and_counts(tmp_path, monkeypatch):
    content, data = export_fixture()
    path = tmp_path / "private-source.stl"; path.write_bytes(data)
    expected, result = export(content, data)
    with path.open("rb") as source, tempfile.TemporaryFile() as output:
        def forged(*args):
            output.write(expected); output.flush()
            return {**result, "objects": 3}
        monkeypatch.setattr(supervisor, "_invoke", forged)
        with pytest.raises(PlateError, match="response_invalid"):
            supervisor.export_descriptors(output, {"fixture-revision": source.fileno()}, content, digest(content))


def test_worker_rejects_writable_source_independently_of_parent(tmp_path):
    content, data = export_fixture()
    path = tmp_path / "private-source.stl"; path.write_bytes(data)
    with path.open("r+b") as source, tempfile.TemporaryFile() as output:
        process = subprocess.run([sys.executable, "-I", "-B", str(supervisor._WORKER), str(output.fileno()), str(source.fileno())],
            input=json.dumps({"schema_version": 1, "content": content, "recipe_sha256": digest(content)}).encode(),
            pass_fds=(source.fileno(), output.fileno()), capture_output=True, timeout=5, check=True)
        assert process.stderr == b"" and json.loads(process.stdout) == {"schema_version": 1, "ok": False, "error": "stl_descriptor_invalid"}
        assert output.read() == b""


def test_shared_worker_slots_and_deadline_do_not_allow_export_to_bypass_analysis_budget(tmp_path, monkeypatch):
    import plate_supervisor
    content, data = export_fixture()
    path = tmp_path / "private-source.stl"; path.write_bytes(data)
    monkeypatch.setattr(plate_supervisor.subprocess, "Popen", lambda *a, **k: pytest.fail("Rejected export launched"))
    with path.open("rb") as source, tempfile.TemporaryFile() as output:
        args = (output, {"fixture-revision": source.fileno()}, content, digest(content))
        with pytest.raises(PlateError, match="deadline"):
            supervisor.export_descriptors(*args, deadline=time.monotonic()-1)
        assert plate_supervisor._SLOTS.acquire(False) and plate_supervisor._SLOTS.acquire(False)
        try:
            with pytest.raises(PlateError, match="workers_busy"):
                supervisor.export_descriptors(*args)
        finally:
            plate_supervisor._SLOTS.release(); plate_supervisor._SLOTS.release()
