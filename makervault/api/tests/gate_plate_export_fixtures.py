"""Generate owned unsliced consumer fixtures only; no database or slicer launch."""
import copy
import hashlib
import io
import json
from pathlib import Path

from plate_contract import layout_verdict, recipe_content
from plate_export import write_3mf
from plate_geometry import analyze_stl, place_at
from preset_contract import digest
from test_plate_contract import recipe_fixture
from test_plate_export import TETRA, stl_bytes


def main():
    root = Path("/out/fixtures")
    root.mkdir()  # Explicit new fixture output only, never overwrite/reuse.
    content = recipe_fixture()
    definitions = [
        ("millimetre", (20, 10, 7), (-5, 3, -2), False),
        ("inch", (1.25, .5, .75), (-.25, .125, -.5), True),
    ]
    sources, streams, source_bytes = {}, {}, {}
    for name, scale, offset, ascii in definitions:
        triangles = tuple(tuple(tuple(point[i]*scale[i]+offset[i] for i in range(3)) for point in face) for face in TETRA)
        data = stl_bytes(triangles, ascii=ascii)
        sha = hashlib.sha256(data).hexdigest()
        analysis = analyze_stl(io.BytesIO(data), len(data), sha)
        source = {"asset_id": name, "revision_id": name+"-v1", "filename": name+".stl",
                  **{key: analysis[key] for key in ("sha256", "bytes", "format", "triangles", "bounds")}}
        sources[name], streams[source["revision_id"]] = source, io.BytesIO(data)
        source_bytes[source["filename"]] = data
        with (root / source["filename"]).open("xb") as output:
            output.write(data)
    instances = []
    for index, (name, units, rotation, x, y) in enumerate([
        ("millimetre", "mm", 37, 12, 30), ("inch", "inch", 90, 70, 20),
        ("millimetre", "mm", -90, 120, 70), ("inch", "inch", -37, 145, 120),
    ]):
        source = copy.deepcopy(sources[name])
        instances.append({"id": "consumer-instance-"+str(index), "source": source, "units": units,
            "unit_scale": 1 if units == "mm" else 25.4, "units_confirmed": True,
            "transform": place_at(source["bounds"], units, rotation, x, y)})
    content["instances"] = instances
    content["validation"] = layout_verdict(content["preset"]["content"]["effective"], instances, 2, 1)
    recipe_content(content)
    assert content["validation"]["valid"]
    with (root / "units-rotation-copies.3mf").open("x+b") as output:
        metadata = write_3mf(output, content, digest(content), streams)
    for filename, data in source_bytes.items():
        assert (root / filename).read_bytes() == data
    with (root / "units-rotation-copies.json").open("x") as output:
        json.dump({"recipe": content, "export": metadata, "original_bytes_preserved": True}, output, indent=2)
    print(json.dumps(metadata))


if __name__ == "__main__":
    main()
