"""Bounded, standard-library-only preset contract shared by API and offline tools.

No paths, credentials, arbitrary slicer settings or executable templates cross
this boundary. A valid layout envelope is not a printer-safety certification.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime


GEOMETRY_KEYS = frozenset({"bed_polygon_mm", "exclusion_polygons_mm", "max_height_mm",
                           "nozzle_diameter_mm", "source_origin_mm"})
EPSILON = 1e-8
MAX_SUBMISSION_BYTES = 2 * 1024 * 1024
MAX_POLYGON_PAIR_CHECKS = 1_000_000


def geometry_batch_budget(values):
    """Bound quadratic polygon validation before doing any pair comparisons.

    A single maximum-size preset (17 polygons of 256 vertices) fits. Larger
    batches may be split; this does not change model upload or storage limits.
    """
    cost = 0
    for value in values:
        if not isinstance(value, dict):
            raise ValueError("Invalid preset geometry")
        polygons = [value.get("bed_polygon_mm")]
        exclusions = value.get("exclusion_polygons_mm")
        if exclusions is not None:
            if not isinstance(exclusions, list) or len(exclusions) > 16:
                raise ValueError("Invalid preset exclusions")
            polygons.extend(exclusions)
        for item in polygons:
            if item is None:
                continue
            if not isinstance(item, list) or not 3 <= len(item) <= 256:
                raise ValueError("Invalid preset polygon")
            cost += len(item) * (len(item) - 1) // 2
            if cost > MAX_POLYGON_PAIR_CHECKS:
                raise ValueError("Preset geometry batch is too complex; select fewer presets")


def canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def digest(value) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def exact(value, required, optional=()):
    if not isinstance(value, dict) or set(value) - set(required) - set(optional) or set(required) - set(value):
        raise ValueError("Unexpected or missing preset fields")
    return value


def label(value, *, empty=False):
    if not isinstance(value, str) or len(value) > 200 or (not empty and not value.strip()) or any(not c.isprintable() for c in value):
        raise ValueError("Invalid preset label")
    return value


def number(value, minimum=-10000, maximum=10000):
    if type(value) not in (int, float) or not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError("Invalid finite preset dimension")
    return value


def point(value):
    exact(value, {"x", "y"})
    number(value["x"]); number(value["y"])
    return (value["x"], value["y"])


def cross(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])


def on_segment(a, b, p):
    return abs(cross(a, b, p)) <= EPSILON and all(min(a[i], b[i])-EPSILON <= p[i] <= max(a[i], b[i])+EPSILON for i in (0, 1))


def intersects(a, b, c, d):
    p, q, r, s = cross(a, b, c), cross(a, b, d), cross(c, d, a), cross(c, d, b)
    return (((p > EPSILON and q < -EPSILON) or (p < -EPSILON and q > EPSILON)) and
            ((r > EPSILON and s < -EPSILON) or (r < -EPSILON and s > EPSILON))) or any((
                on_segment(a, b, c), on_segment(a, b, d), on_segment(c, d, a), on_segment(c, d, b)))


def polygon(value):
    if not isinstance(value, list) or not 3 <= len(value) <= 256:
        raise ValueError("A preset polygon needs 3–256 vertices")
    vertices = [point(p) for p in value]
    area = 0.0
    for i, a in enumerate(vertices):
        b, previous = vertices[(i+1) % len(vertices)], vertices[i-1]
        if math.dist(a, b) <= EPSILON:
            raise ValueError("Degenerate preset polygon")
        if abs(cross(previous, a, b)) <= EPSILON and sum((previous[j]-a[j])*(b[j]-a[j]) for j in (0, 1)) > EPSILON:
            raise ValueError("Backtracking preset polygon")
        area += a[0]*b[1]-b[0]*a[1]
        for j in range(i+2, len(vertices)):
            if i == 0 and j == len(vertices)-1:
                continue
            if intersects(a, b, vertices[j], vertices[(j+1) % len(vertices)]):
                raise ValueError("Self-intersecting preset polygon")
    if abs(area) <= EPSILON:
        raise ValueError("Degenerate preset polygon")
    return vertices


def geometry(value, *, complete=False):
    exact(value, GEOMETRY_KEYS)
    for key in GEOMETRY_KEYS:
        item = value[key]
        if item is None:
            if complete:
                raise ValueError("Required printer geometry is unknown")
            continue
        if key == "bed_polygon_mm":
            vertices = polygon(item)
            for axis in (0, 1):
                low, high = min(p[axis] for p in vertices), max(p[axis] for p in vertices)
                if abs(low) > EPSILON or high > 10000 or high-low <= EPSILON:
                    raise ValueError("Bed must be normalized without scaling")
        elif key == "exclusion_polygons_mm":
            if not isinstance(item, list) or len(item) > 16:
                raise ValueError("Too many exclusion polygons")
            for p in item:
                polygon(p)
        elif key == "source_origin_mm":
            point(item)
        elif key == "max_height_mm":
            number(item, EPSILON, 10000)
        else:
            number(item, 0.05, 10)
    return value


def candidate(value):
    exact(value, GEOMETRY_KEYS | {"schema_version", "adapter_id", "parser_version", "source", "technology", "provenance", "reasons"}, {"normalized_sha256"})
    if type(value["schema_version"]) is not int or value["schema_version"] != 1 or value["adapter_id"] not in {"bambu", "orca", "prusa"}:
        raise ValueError("Unsupported preset contract")
    label(value["parser_version"])
    source = exact(value["source"], {"name", "model", "variant", "kind", "application_version", "bundle_version"})
    for key in ("name", "model", "variant", "application_version", "bundle_version"):
        label(source[key], empty=key != "name")
    if source["kind"] not in {"system", "user"} or value["technology"] not in {"fdm", "unknown"}:
        raise ValueError("Unsupported preset source or technology")
    provenance = exact(value["provenance"], {"bed", "exclusions", "height", "nozzle"})
    if any(v not in {"source", "inherited", "unknown"} for v in provenance.values()):
        raise ValueError("Invalid imported provenance")
    reasons = value["reasons"]
    if not isinstance(reasons, list) or len(reasons) > 32 or any(not isinstance(v, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,79}", v) for v in reasons):
        raise ValueError("Invalid preset reason codes")
    if "normalized_sha256" in value and (not isinstance(value["normalized_sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", value["normalized_sha256"])):
        raise ValueError("Invalid reported preset fingerprint")
    geometry({key: value[key] for key in GEOMETRY_KEYS})
    return value


def effective(imported, overrides):
    candidate(imported)
    exact(overrides, set(), GEOMETRY_KEYS)
    if imported["technology"] != "fdm" or any(reason.startswith("unsupported_") for reason in imported["reasons"]):
        raise ValueError("This preset's printer/tool semantics are unsupported")
    result = {key: overrides.get(key, imported[key]) for key in GEOMETRY_KEYS}
    return geometry(result, complete=True)


def snapshot(value):
    exact(value, {"schema_version", "imported", "overrides", "effective", "override_actor", "captured_at"})
    if type(value["schema_version"]) is not int or value["schema_version"] != 1:
        raise ValueError("Unsupported preset snapshot")
    if value["override_actor"] is not None:
        label(value["override_actor"])
    if not isinstance(value["captured_at"], str) or len(value["captured_at"]) > 40:
        raise ValueError("Invalid preset capture time")
    if datetime.fromisoformat(value["captured_at"].replace("Z", "+00:00")).tzinfo is None:
        raise ValueError("Preset capture time needs a timezone")
    geometry(value["effective"], complete=True)
    if value["effective"] != effective(value["imported"], value["overrides"]):
        raise ValueError("Preset effective geometry differs from reviewed values")
    return value
