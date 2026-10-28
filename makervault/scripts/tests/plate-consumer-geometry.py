#!/usr/bin/env python3
"""Independent 3MF consumer round-trip checks; no product geometry imports.

Read fixture ZIPs in place without extracting. Compare each independent object's
world-space oriented triangles, including nested production-extension components.
Not a UI/editability or printer-selection claim by itself.
"""
import hashlib
import json
import math
from pathlib import PurePosixPath
import sys
import xml.etree.ElementTree as ET
import zipfile


CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
PRODUCTION = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
NS = {"m": CORE}
IDENTITY = (1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0)
CONSUMER_TOLERANCE_MM = 0.0001  # float32 consumer serialization, not planner tolerance


def matrix(value):
    result = tuple(float(v) for v in value.split()) if value else IDENTITY
    assert len(result) == 12 and all(math.isfinite(v) for v in result)
    return result


def transform(point, values):
    return tuple(sum(point[k]*values[k*3+axis] for k in range(3))+values[9+axis] for axis in range(3))


def oriented_key(triangle):
    # Cyclic rotation preserves winding; reversing a face is not equivalent.
    # Quantization is ONLY a stable ordering aid. Compare unrounded coordinates
    # numerically: equality of rounded decimals misclassifies boundary values.
    return min(triangle, triangle[1:]+triangle[:1], triangle[2:]+triangle[:2], key=ordering)


def ordering(triangle):
    return tuple(tuple(round(value, 3) for value in point) for point in triangle)


def inspect(filename):
    with zipfile.ZipFile(filename) as archive:
        entries = archive.infolist()
        assert 1 <= len(entries) <= 100 and len({v.filename for v in entries}) == len(entries)
        assert sum(v.file_size for v in entries) <= 256*1024*1024
        assert all(not v.filename.lower().endswith((".gcode", ".bgcode")) for v in entries), "Unexpected sliced output"
        parts = {}
        for entry in entries:
            if not entry.filename.endswith(".model"):
                continue
            assert entry.file_size <= 64*1024*1024
            raw = archive.read(entry)
            assert b"<!DOCTYPE" not in raw.upper() and b"<!ENTITY" not in raw.upper()
            element = ET.fromstring(raw)
            assert element.tag == "{"+CORE+"}model" and element.attrib.get("unit", "millimeter") == "millimeter"
            resources = {v.attrib["id"]: v for v in element.findall("m:resources/m:object", NS)}
            assert len(resources) == len(element.findall("m:resources/m:object", NS))
            parts[entry.filename] = (element, resources)
        assert "3D/3dmodel.model" in parts

        def object_mesh(part, identity, chain=()):
            key = (part, identity)
            assert key not in chain and len(chain) < 8
            obj = parts[part][1][identity]
            mesh = obj.find("m:mesh", NS)
            components = obj.find("m:components", NS)
            assert (mesh is None) != (components is None)
            if mesh is not None:
                vertices = [tuple(float(row.attrib[axis]) for axis in ("x", "y", "z")) for row in mesh.findall("m:vertices/m:vertex", NS)]
                assert vertices and all(math.isfinite(v) for point in vertices for v in point)
                triangles = []
                for row in mesh.findall("m:triangles/m:triangle", NS):
                    indices = tuple(int(row.attrib[axis]) for axis in ("v1", "v2", "v3"))
                    assert len(set(indices)) == 3 and all(0 <= index < len(vertices) for index in indices)
                    triangles.append(tuple(vertices[index] for index in indices))
                assert 4 <= len(triangles) <= 4_000_000
                return triangles, {key}
            triangles, used = [], set()
            for component in components:
                assert component.tag == "{"+CORE+"}component"
                reference = component.attrib.get("{"+PRODUCTION+"}path")
                target = reference.lstrip("/") if reference else part
                assert ".." not in PurePosixPath(target).parts and target in parts
                child, resources = object_mesh(target, component.attrib["objectid"], (*chain, key))
                values = matrix(component.attrib.get("transform"))
                triangles.extend(tuple(transform(point, values) for point in triangle) for triangle in child)
                used |= resources
            return triangles, used

        objects, used_resources = [], set()
        for item in parts["3D/3dmodel.model"][0].findall("m:build/m:item", NS):
            triangles, used = object_mesh("3D/3dmodel.model", item.attrib["objectid"])
            assert not used_resources.intersection(used), "Linked mesh resources across separately editable objects"
            used_resources |= used
            values = matrix(item.attrib.get("transform"))
            triangles = [tuple(transform(point, values) for point in triangle) for triangle in triangles]
            keys = sorted((oriented_key(triangle) for triangle in triangles), key=ordering)
            bounds = {"min": [min(p[i] for t in triangles for p in t) for i in range(3)],
                      "max": [max(p[i] for t in triangles for p in t) for i in range(3)]}
            objects.append({"triangles": keys, "bounds": bounds})
        assert 1 <= len(objects) <= 100
        return sorted(objects, key=lambda row: tuple(ordering(t) for t in row["triangles"]))


def compare(original, actual):
    assert len(actual) == len(original), "Object count changed"
    max_error = 0.0
    for expected, observed in zip(original, actual):
        assert len(expected["triangles"]) == len(observed["triangles"]), "Triangle count changed"
        for before, after in zip(expected["triangles"], observed["triangles"]):
            error = max(abs(a-b) for point_a, point_b in zip(before, after) for a, b in zip(point_a, point_b))
            max_error = max(max_error, error)
            assert error <= CONSUMER_TOLERANCE_MM, "World-space geometry, winding, units or placement changed"
    return max_error


def main():
    assert len(sys.argv) >= 3
    original = inspect(sys.argv[1])
    results = []
    for candidate in sys.argv[2:]:
        actual = inspect(candidate)
        max_error = compare(original, actual)
        with open(candidate, "rb") as stream:
            sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
        results.append({"file": candidate, "objects": len(actual), "triangles": sum(len(row["triangles"]) for row in actual),
            "bounds": [row["bounds"] for row in actual], "sha256": sha256,
            "world_geometry_tolerance_mm": CONSUMER_TOLERANCE_MM, "maximum_coordinate_error_mm": max_error,
            "independent_mesh_resources": True, "contains_gcode": False})
    print(json.dumps({"reference": sys.argv[1], "results": results}, indent=2))


if __name__ == "__main__":
    main()
