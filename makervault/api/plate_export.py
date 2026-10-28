"""Deterministic, unsliced 3MF from exact STL bytes, never preview geometry.

No paths, database, slicer settings, thumbnails or G-code. Call only in the
bounded export worker. Exact-coordinate indexing preserves every triangle's
vertices/order; there is no welding tolerance, repair, decimation or scaling
other than the explicitly confirmed unit conversion in the build transform.
"""
from array import array
import hashlib
import math
import zipfile
from xml.sax.saxutils import escape, quoteattr

from plate_contract import checksum, recipe_content
from plate_geometry import Budget, PlateError, STL
from preset_contract import digest


EXPORTER = "makersvault-3mf-v1"
MAX_OUTPUT_BYTES = 256 * 1024 * 1024
MAX_OUTPUT_TRIANGLES = 4_000_000  # counts copies, unlike unique-source analysis
MODEL_NS = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
CONTENT_TYPES = b'''<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>'''
RELATIONSHIPS = b'''<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>'''


def export_identity(recipe_sha256):
    checksum(recipe_sha256)
    return hashlib.sha256((EXPORTER + "\n" + recipe_sha256).encode("ascii")).hexdigest()


def number(value):
    # Fixed-point XML ST_Number, no exponent notation; round trips binary64.
    # Decimal(str(...)) avoids gratuitous precision while preserving the value.
    from decimal import Decimal
    if not math.isfinite(value):
        raise PlateError("plate_export_coordinate_invalid")
    return "0" if value == 0 else format(Decimal(str(value)), "f")


def matrix(instance):
    degrees = instance["transform"]["rotation_z_degrees"]
    cosine, sine = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    if degrees % 90 == 0:
        cosine, sine = ((1, 0), (0, 1), (-1, 0), (0, -1))[int(degrees / 90) % 4]
    scale = instance["unit_scale"]
    return " ".join(number(value) for value in (
        cosine*scale, sine*scale, 0, -sine*scale, cosine*scale, 0,
        0, 0, scale, *instance["transform"]["translation_mm"]))


def indexed_mesh(stream, source, budget):
    """Reject open/nonmanifold/inconsistently wound or inverted source shells.

    Positive volume is a conservative orientation check, not a self-intersection
    or printability proof. Negative-volume shells (including enclosed cavities)
    are unsupported here rather than silently inverted or filled differently.
    """
    reader = STL(stream, source["bytes"], budget)
    vertices, coordinates, faces, parents, ranks = {}, array("d"), array("I"), array("I"), array("B")
    edges = {}
    low, high = [math.inf]*3, [-math.inf]*3

    def root(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    def join(a, b):
        a, b = root(a), root(b)
        if a == b:
            return
        if ranks[a] < ranks[b]:
            a, b = b, a
        parents[b] = a
        if ranks[a] == ranks[b]:
            ranks[a] += 1

    for triangle in reader.triangles():
        budget.check()
        indices = []
        for vertex in triangle:
            index = vertices.get(vertex)
            if index is None:
                index = len(vertices)
                vertices[vertex] = index
                coordinates.extend(vertex)
                for axis in (0, 1, 2):
                    low[axis] = min(low[axis], vertex[axis])
                    high[axis] = max(high[axis], vertex[axis])
            indices.append(index)
        a, b, c = indices
        face_index = len(faces) // 3
        parents.append(face_index); ranks.append(0)
        if a == b or a == c or b == c:
            raise PlateError("plate_export_degenerate_mesh")
        u = [triangle[1][i]-triangle[0][i] for i in (0, 1, 2)]
        v = [triangle[2][i]-triangle[0][i] for i in (0, 1, 2)]
        if (u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0]) == (0, 0, 0):
            raise PlateError("plate_export_degenerate_mesh")
        for start, end in ((a, b), (b, c), (c, a)):
            # Keep a completed-edge marker: dropping it would miss 4+ uses.
            key = (min(start, end) << 32) | max(start, end)
            direction = 1 if start < end else -1
            previous = edges.get(key)
            if previous is None:
                edges[key] = direction * (face_index + 1)
            elif previous * direction < 0:
                join(face_index, abs(previous)-1)
                edges[key] = 0
            else:
                raise PlateError("plate_export_mesh_topology")
        faces.extend(indices)
    if reader.digest.hexdigest() != source["sha256"]:
        raise PlateError("stl_source_changed")
    if reader.count != source["triangles"] or reader.format != source["format"] or {"min": low, "max": high} != source["bounds"]:
        raise PlateError("plate_export_source_geometry_changed")
    if reader.count < 4 or any(edges.values()):
        raise PlateError("plate_export_mesh_topology")
    del edges, vertices, ranks
    # Translation-relative signed volumes avoid loss from large source origins.
    # Neumaier accumulation bounds cancellation error without retaining a list.
    volumes = {}
    for offset in range(0, len(faces), 3):
        if offset % 3072 == 0:
            budget.check()
        a, b, c = faces[offset:offset+3]
        component = root(offset // 3)
        origin_index = faces[component*3]
        origin = coordinates[origin_index*3:origin_index*3+3]
        av, bv, cv = ([coordinates[index*3+i]-origin[i] for i in (0, 1, 2)] for index in (a, b, c))
        term = av[0]*(bv[1]*cv[2]-bv[2]*cv[1]) + av[1]*(bv[2]*cv[0]-bv[0]*cv[2]) + av[2]*(bv[0]*cv[1]-bv[1]*cv[0])
        total, correction = volumes.get(component, (0.0, 0.0))
        updated = total + term
        correction += (total-updated)+term if abs(total) >= abs(term) else (term-updated)+total
        volumes[component] = (updated, correction)
    if any(not math.isfinite(total+correction) or total+correction <= 0 for total, correction in volumes.values()):
        raise PlateError("plate_export_mesh_orientation")
    budget.check()
    return coordinates, faces


class LimitedOutput:
    def __init__(self, stream, budget):
        self.stream, self.budget = stream, budget

    def write(self, data):
        self.budget.check()
        if self.stream.tell() + len(data) > MAX_OUTPUT_BYTES:
            raise PlateError("plate_export_byte_budget")
        return self.stream.write(data)

    def tell(self):
        return self.stream.tell()

    def seek(self, *args):
        return self.stream.seek(*args)

    def flush(self):
        self.stream.flush()


def zip_info(name):
    entry = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
    # Stored data is deterministic across zlib versions and cheap to generate;
    # there is no compression-ratio trap for consumers. Size is capped separately.
    entry.compress_type = zipfile.ZIP_STORED
    entry.create_system = 3
    entry.external_attr = 0o100600 << 16
    return entry


def write_3mf(output, content, recipe_sha256, streams, *, budget=None):
    budget = budget or Budget()
    budget.check()
    checksum(recipe_sha256)
    recipe_content(content)
    if digest(content) != recipe_sha256:
        raise PlateError("plate_export_recipe_changed")
    if content["validation"]["valid"] is not True:
        raise PlateError("plate_export_layout_invalid")
    instances = content["instances"]
    if sum(value["source"]["triangles"] for value in instances) > MAX_OUTPUT_TRIANGLES:
        raise PlateError("plate_export_triangle_budget")
    sources = {value["source"]["revision_id"]: value["source"] for value in instances}
    if set(streams) != set(sources):
        raise PlateError("plate_export_sources_invalid")
    identity = export_identity(recipe_sha256)
    output.seek(0); output.truncate(0)
    with zipfile.ZipFile(LimitedOutput(output, budget), "w", allowZip64=False) as archive:
        archive.writestr(zip_info("[Content_Types].xml"), CONTENT_TYPES)
        archive.writestr(zip_info("_rels/.rels"), RELATIONSHIPS)
        with archive.open(zip_info("3D/3dmodel.model"), "w") as model:
            def emit(value):
                budget.check()
                model.write(value.encode("utf-8"))
            emit(f'<?xml version="1.0" encoding="UTF-8"?><model xmlns="{MODEL_NS}" unit="millimeter" xml:lang="en-US">')
            emit(f'<metadata name="Application">{EXPORTER}</metadata><metadata name="Description">Unsliced geometry; recipe SHA-256 {recipe_sha256}. Select and verify the printer in your slicer.</metadata><resources>')
            for revision_id, source in sources.items():
                coordinates, faces = indexed_mesh(streams[revision_id], source, budget)
                for position, instance in enumerate(instances, 1):
                    if instance["source"]["revision_id"] != revision_id:
                        continue
                    # Each build item owns a separate mesh resource, not a shared
                    # instance that a consumer might edit as a linked copy.
                    emit(f'<object id="{position}" type="model" name={quoteattr(source["filename"])} partnumber={quoteattr(instance["id"])}><mesh><vertices>')
                    for start in range(0, len(coordinates), 3072):
                        emit("".join(f'<vertex x="{number(coordinates[i])}" y="{number(coordinates[i+1])}" z="{number(coordinates[i+2])}"/>'
                                     for i in range(start, min(start+3072, len(coordinates)), 3)))
                    emit('</vertices><triangles>')
                    for start in range(0, len(faces), 3072):
                        emit("".join(f'<triangle v1="{faces[i]}" v2="{faces[i+1]}" v3="{faces[i+2]}"/>'
                                     for i in range(start, min(start+3072, len(faces)), 3)))
                    emit('</triangles></mesh></object>')
                del coordinates, faces
            emit('</resources><build>')
            for position, instance in enumerate(instances, 1):
                emit(f'<item objectid="{position}" transform="{escape(matrix(instance))}" partnumber={quoteattr(instance["id"])}/>')
            emit('</build></model>')
    output.flush()
    size = output.tell(); output.seek(0)
    hasher = hashlib.sha256()
    while chunk := output.read(65536):
        budget.check(); hasher.update(chunk)
    output.seek(0)
    return {"exporter": EXPORTER, "identity": identity, "sha256": hasher.hexdigest(), "bytes": size,
            "objects": len(instances), "triangles": sum(value["source"]["triangles"] for value in instances)}
