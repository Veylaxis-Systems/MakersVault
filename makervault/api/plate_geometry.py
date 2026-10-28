"""Pure bounded STL geometry and conservative layout primitives (no API/storage).

Coordinates are never taken from thumbnails, repaired, guessed or silently scaled.
This validates layout envelopes, not manifoldness or print safety.
"""
from __future__ import annotations

import hashlib
import math
import re
import struct
import time

from preset_contract import geometry, intersects, on_segment


ALGORITHM = "conservative-bbox-v1"
MAX_STL_BYTES = 128 * 1024 * 1024
MAX_TRIANGLES = 2_000_000
MAX_INSTANCES = 100
MAX_COORDINATE = 10_000_000
TOLERANCE_MM = 0.000001
MAX_LAYOUT_WORK = 2_000_000
NUMBER = re.compile(rb"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z")


class PlateError(ValueError):
    """Fixed public reason code; never include paths, raw source lines or labels."""


class Budget:
    def __init__(self, *, seconds=15, work=MAX_LAYOUT_WORK, cancelled=None):
        self.deadline = time.monotonic() + seconds
        self.remaining = work
        self.cancelled = cancelled

    def check(self, work=0):
        self.remaining -= work
        if self.cancelled is not None and self.cancelled.is_set():
            raise PlateError("plate_cancelled")
        if time.monotonic() >= self.deadline:
            raise PlateError("plate_deadline")
        if self.remaining < 0:
            raise PlateError("plate_work_budget")


def finite(value, minimum=-MAX_COORDINATE, maximum=MAX_COORDINATE):
    if type(value) not in (int, float) or not math.isfinite(value) or not minimum <= value <= maximum:
        raise PlateError("plate_dimension_invalid")
    return float(value)


class STL:
    """Streaming reader of one seekable, already-authorized STL primary file.

    Exact binary length wins over a misleading 'solid' header. Nonzero binary
    attribute words are ignored (not interpreted as colors or executable data).
    ASCII supports one solid, triangular facets and optional normals; no repair.
    A complete iteration verifies byte count and exposes the original byte digest.
    """
    def __init__(self, stream, size, budget=None):
        if type(size) is not int or not 1 <= size <= MAX_STL_BYTES:
            raise PlateError("stl_byte_budget")
        self.stream, self.size = stream, size
        self.budget = budget or Budget()
        self.budget.check()
        stream.seek(0)
        prefix = stream.read(84)
        count = struct.unpack("<I", prefix[80:84])[0] if len(prefix) == 84 else 0
        self.format = "binary" if len(prefix) == 84 and size == 84 + 50 * count else "ascii"
        if self.format == "binary" and not 1 <= count <= MAX_TRIANGLES:
            raise PlateError("stl_triangle_budget")
        self.expected_count = count
        self.digest, self.bytes, self.count, self.attributes_ignored = hashlib.sha256(), 0, 0, False
        stream.seek(0)
        self.started = False

    def read(self, count, *, line=False):
        data = self.stream.readline(count) if line else self.stream.read(count)
        self.bytes += len(data)
        if self.bytes > self.size:
            raise PlateError("stl_size_changed")
        self.digest.update(data)
        return data

    def line(self):
        while True:
            self.budget.check()
            raw = self.read(4097, line=True)
            if len(raw) > 4096 or any(c > 126 or (c < 32 and c not in (9, 10, 13)) for c in raw):
                raise PlateError("stl_ascii_invalid")
            if not raw:
                return b""
            value = raw.strip()
            if value:
                return value

    def vector(self, tokens):
        if len(tokens) != 3 or any(len(v) > 128 or NUMBER.fullmatch(v) is None for v in tokens):
            raise PlateError("stl_ascii_invalid")
        try:
            return tuple(finite(float(v)) for v in tokens)
        except (ValueError, OverflowError) as exc:
            raise PlateError("stl_coordinate_invalid") from exc

    def triangles(self):
        if self.started:
            raise PlateError("stl_reader_consumed")
        self.started = True
        if self.format == "binary":
            if len(self.read(84)) != 84:
                raise PlateError("stl_truncated")
            while self.count < self.expected_count:
                self.budget.check()
                number = min(1024, self.expected_count - self.count)
                block = self.read(number * 50)
                if len(block) != number * 50:
                    raise PlateError("stl_truncated")
                for record in struct.iter_unpack("<12fH", block):
                    if any(not math.isfinite(v) or abs(v) > MAX_COORDINATE for v in record[:12]):
                        raise PlateError("stl_coordinate_invalid")
                    self.attributes_ignored |= record[12] != 0
                    self.count += 1
                    yield (record[3:6], record[6:9], record[9:12])
            if self.read(1):
                raise PlateError("stl_trailing_data")
        else:
            opening = self.line().split(maxsplit=1)
            if not opening or opening[0] != b"solid":
                raise PlateError("stl_format_unsupported")
            while True:
                fields = self.line().split()
                if fields and fields[0] == b"endsolid":
                    if self.line():
                        raise PlateError("stl_multiple_solids_or_trailing_data")
                    break
                if fields == [b"facet"]:
                    pass
                elif fields[:2] == [b"facet", b"normal"]:
                    self.vector(fields[2:])
                else:
                    raise PlateError("stl_ascii_invalid")
                if self.line().split() != [b"outer", b"loop"]:
                    raise PlateError("stl_ascii_invalid")
                vertices = []
                for _ in range(3):
                    fields = self.line().split()
                    if not fields or fields[0] != b"vertex":
                        raise PlateError("stl_ascii_invalid")
                    vertices.append(self.vector(fields[1:]))
                if self.line() != b"endloop" or self.line() != b"endfacet":
                    raise PlateError("stl_ascii_invalid")
                self.count += 1
                if self.count > MAX_TRIANGLES:
                    raise PlateError("stl_triangle_budget")
                yield tuple(vertices)
        if self.count < 1 or self.bytes != self.size:
            raise PlateError("stl_empty_or_size_changed")
        self.budget.check()


def analyze_stl(stream, size, expected_sha256, *, budget=None):
    if not isinstance(expected_sha256, str) or re.fullmatch(r"[a-f0-9]{64}", expected_sha256) is None:
        raise PlateError("stl_identity_required")
    reader = STL(stream, size, budget)
    low, high = [math.inf] * 3, [-math.inf] * 3
    for triangle in reader.triangles():
        for vertex in triangle:
            for axis in (0, 1, 2):
                low[axis] = min(low[axis], vertex[axis])
                high[axis] = max(high[axis], vertex[axis])
    if reader.digest.hexdigest() != expected_sha256:
        raise PlateError("stl_source_changed")
    if any(high[i] - low[i] <= 0 for i in (0, 1, 2)):
        raise PlateError("stl_empty_extent")
    return {"schema_version": 1, "format": reader.format, "sha256": expected_sha256,
            "bytes": size, "triangles": reader.count, "bounds": {"min": low, "max": high},
            "units": "undeclared", "attributes_ignored": reader.attributes_ignored}


def checked_bounds(bounds):
    if not isinstance(bounds, dict) or set(bounds) != {"min", "max"}:
        raise PlateError("plate_bounds_invalid")
    for key in ("min", "max"):
        if not isinstance(bounds[key], list) or len(bounds[key]) != 3:
            raise PlateError("plate_bounds_invalid")
        for v in bounds[key]:
            finite(v)
    if any(bounds["max"][i] <= bounds["min"][i] for i in (0, 1, 2)):
        raise PlateError("plate_bounds_invalid")
    return bounds


def rotated_bounds(bounds, units, degrees):
    checked_bounds(bounds)
    if units not in ("mm", "inch"):
        raise PlateError("plate_units_confirmation_required")
    factor = 1.0 if units == "mm" else 25.4
    angle = finite(degrees, -360, 360)
    radians = math.radians(angle)
    cosine, sine = math.cos(radians), math.sin(radians)
    if angle % 90 == 0:  # exact cardinal rotations, no trigonometric drift
        cosine, sine = ((1, 0), (0, 1), (-1, 0), (0, -1))[int(angle / 90) % 4]
    points = [(factor * (cosine*x - sine*y), factor * (sine*x + cosine*y))
              for x in (bounds["min"][0], bounds["max"][0])
              for y in (bounds["min"][1], bounds["max"][1])]
    low = [min(p[axis] for p in points) for axis in (0, 1)] + [factor*bounds["min"][2]]
    high = [max(p[axis] for p in points) for axis in (0, 1)] + [factor*bounds["max"][2]]
    return low, high


def place_at(bounds, units, degrees, x, y, z=0):
    """Position the transformed conservative envelope's minimum at x/y/z.

    Returned translation applies AFTER unit conversion and source-origin Z
    rotation. The original STL orientation and byte stream remain unchanged.
    """
    low, _ = rotated_bounds(bounds, units, degrees)
    return {"rotation_z_degrees": degrees, "translation_mm": [finite(v)-low[i] for i, v in enumerate((x, y, z))]}


def envelope(bounds, units, transform):
    if not isinstance(transform, dict) or set(transform) != {"rotation_z_degrees", "translation_mm"}:
        raise PlateError("plate_transform_invalid")
    translation = transform["translation_mm"]
    if not isinstance(translation, list) or len(translation) != 3:
        raise PlateError("plate_transform_invalid")
    low, high = rotated_bounds(bounds, units, transform["rotation_z_degrees"])
    delta = [finite(v) for v in translation]
    return [low[i]+delta[i] for i in range(3)], [high[i]+delta[i] for i in range(3)]


def edges(polygon):
    return zip(polygon, polygon[1:]+polygon[:1])


def inside(point, polygon):
    result = False
    for a, b in edges(polygon):
        if on_segment(a, b, point):
            return True
        if (a[1] > point[1]) != (b[1] > point[1]) and point[0] < (b[0]-a[0])*(point[1]-a[1])/(b[1]-a[1])+a[0]:
            result = not result
    return result


def distance_to_segment(point, a, b):
    delta = (b[0]-a[0], b[1]-a[1])
    length2 = delta[0]**2+delta[1]**2
    fraction = max(0.0, min(1.0, ((point[0]-a[0])*delta[0]+(point[1]-a[1])*delta[1])/length2))
    return math.hypot(point[0]-a[0]-fraction*delta[0], point[1]-a[1]-fraction*delta[1])


def segment_distance(a, b, c, d):
    if intersects(a, b, c, d):
        return 0.0
    return min(distance_to_segment(a, c, d), distance_to_segment(b, c, d), distance_to_segment(c, a, b), distance_to_segment(d, a, b))


def crosses_interior(a, b, low, high):
    # Open rectangle clip. Boundary-aligned edges do not cut into its interior.
    start, end = 0.0, 1.0
    for axis in (0, 1):
        minimum, maximum = low[axis]+TOLERANCE_MM, high[axis]-TOLERANCE_MM
        if minimum >= maximum:
            return True  # envelope too thin to certify at this tolerance
        delta = b[axis]-a[axis]
        if abs(delta) <= 1e-12:
            if not minimum < a[axis] < maximum:
                return False
        else:
            first, last = sorted(((minimum-a[axis])/delta, (maximum-a[axis])/delta))
            start, end = max(start, first), min(end, last)
            if start >= end:
                return False
    return start < end and end > 0 and start < 1


class Bed:
    def __init__(self, preset, clearance, budget):
        try:
            geometry(preset, complete=True)
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            raise PlateError("plate_preset_invalid") from exc
        self.outer = [(p["x"], p["y"]) for p in preset["bed_polygon_mm"]]
        self.exclusions = [[(p["x"], p["y"]) for p in polygon] for polygon in preset["exclusion_polygons_mm"]]
        self.height = preset["max_height_mm"]
        self.clearance, self.budget = finite(clearance, 0, 100), budget

    def reasons(self, low, high):
        self.budget.check(1)
        reasons = []
        if low[2] < -TOLERANCE_MM:
            reasons.append("below_bed")
        if high[2] > self.height+TOLERANCE_MM:
            reasons.append("above_max_height")
        # No floating objects: lower face must remain on the bed for this feature.
        if low[2] > TOLERANCE_MM:
            reasons.append("not_on_bed")
        rectangle = [(low[0], low[1]), (high[0], low[1]), (high[0], high[1]), (low[0], high[1])]
        self.budget.check(4*len(self.outer))
        if not all(inside(p, self.outer) for p in rectangle) or any(crosses_interior(a, b, low, high) for a, b in edges(self.outer)):
            reasons.append("outside_bed")
        elif self.clearance > 0:
            self.budget.check(4*len(self.outer))
            if any(segment_distance(a, b, c, d)+TOLERANCE_MM < self.clearance for a, b in edges(rectangle) for c, d in edges(self.outer)):
                reasons.append("bed_clearance")
        for polygon in self.exclusions:
            self.budget.check(8*len(polygon))
            if any(inside(p, polygon) for p in rectangle) or any(inside(p, rectangle) for p in polygon) or any(
                    segment_distance(a, b, c, d) <= self.clearance+TOLERANCE_MM for a, b in edges(rectangle) for c, d in edges(polygon)):
                reasons.append("exclusion_region")
                break
        return reasons


def too_close(a, b, spacing):
    overlap = all(min(a[1][i], b[1][i])-max(a[0][i], b[0][i]) > TOLERANCE_MM for i in (0, 1))
    gap = math.hypot(*(max(0.0, a[0][i]-b[1][i], b[0][i]-a[1][i]) for i in (0, 1)))
    return overlap or gap+TOLERANCE_MM < spacing


def instances(value):
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_INSTANCES:
        raise PlateError("plate_instance_budget")
    ids = set()
    for item in value:
        if not isinstance(item, dict) or set(item) - {"id", "bounds", "units", "transform"} or not {"id", "bounds", "units"} <= set(item):
            raise PlateError("plate_instance_invalid")
        if not isinstance(item["id"], str) or re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", item["id"]) is None or item["id"] in ids:
            raise PlateError("plate_instance_identity_invalid")
        ids.add(item["id"])
        rotated_bounds(item["bounds"], item["units"], 0)
    return value


def validate_layout(preset, items, *, spacing=2, clearance=1, budget=None):
    budget = budget or Budget()
    bed = Bed(preset, clearance, budget)
    spacing = finite(spacing, 0, 100)
    items = instances(items)
    placed, results = [], []
    for item in items:
        if "transform" not in item:
            raise PlateError("plate_transform_required")
        box = envelope(item["bounds"], item["units"], item["transform"])
        reasons = bed.reasons(*box)
        for prior, prior_result in placed:
            budget.check(1)
            if too_close(box, prior, spacing):
                reasons.append("object_spacing")
                if "object_spacing" not in prior_result["reasons"]:
                    prior_result["reasons"].append("object_spacing")
        result = {"id": item["id"], "reasons": sorted(set(reasons))}
        results.append(result)
        placed.append((box, result))
    return {"algorithm": ALGORITHM, "tolerance_mm": TOLERANCE_MM, "valid": all(not r["reasons"] for r in results), "instances": results}


def arrange(preset, items, *, spacing=2, clearance=1, budget=None):
    budget = budget or Budget()
    bed = Bed(preset, clearance, budget)
    spacing = finite(spacing, 0, 100)
    items = instances(items)
    dimensions = {item["id"]: rotated_bounds(item["bounds"], item["units"], 0) for item in items}
    def priority(item):
        low, high = dimensions[item["id"]]
        return (-(high[0]-low[0])*(high[1]-low[1]), -max(high[i]-low[i] for i in (0, 1)), item["id"])
    placed, results, exhausted = [], {}, False
    for item in sorted(items, key=priority):
        transform, reason = None, "not_placed_by_arrangement"
        if exhausted:
            results[item["id"]] = {"id": item["id"], "transform": None, "reasons": ["plate_work_budget"]}
            continue
        try:
            budget.check()
            for degrees in (0, 90):
                low, high = rotated_bounds(item["bounds"], item["units"], degrees)
                width, depth = high[0]-low[0], high[1]-low[1]
                xs = {bed.clearance, *(p[0]+bed.clearance for p in bed.outer), *(p[0]-width-bed.clearance for p in bed.outer)}
                ys = {bed.clearance, *(p[1]+bed.clearance for p in bed.outer), *(p[1]-depth-bed.clearance for p in bed.outer)}
                for polygon in bed.exclusions:
                    xs.update(p[0]+bed.clearance+TOLERANCE_MM*2 for p in polygon)
                    ys.update(p[1]+bed.clearance+TOLERANCE_MM*2 for p in polygon)
                for minimum, maximum in placed:
                    xs.update((maximum[0]+spacing, minimum[0]-width-spacing))
                    ys.update((maximum[1]+spacing, minimum[1]-depth-spacing))
                for y in sorted(ys):
                    for x in sorted(xs):
                        budget.check(1)
                        candidate_transform = place_at(item["bounds"], item["units"], degrees, x, y)
                        box = envelope(item["bounds"], item["units"], candidate_transform)
                        if bed.reasons(*box):
                            continue
                        collision = False
                        for prior in placed:
                            budget.check(1)
                            if too_close(box, prior, spacing):
                                collision = True
                                break
                        if not collision:
                            transform = candidate_transform
                            placed.append(box)
                            break
                    if transform is not None:
                        break
                if transform is not None:
                    break
        except PlateError as exc:
            if str(exc) != "plate_work_budget":
                raise
            reason, exhausted = "plate_work_budget", True
        results[item["id"]] = {"id": item["id"], "transform": transform, "reasons": [] if transform is not None else [reason]}
    return {"algorithm": ALGORITHM, "tolerance_mm": TOLERANCE_MM,
            "complete": all(r["transform"] is not None for r in results.values()),
            "instances": [results[item["id"]] for item in items]}
