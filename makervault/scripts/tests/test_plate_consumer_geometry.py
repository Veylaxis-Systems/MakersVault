import importlib.util
from pathlib import Path
import tempfile
import unittest
import zipfile


spec = importlib.util.spec_from_file_location("plate_consumer_geometry", Path(__file__).with_name("plate-consumer-geometry.py"))
consumer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(consumer)
MESH = '''<mesh><vertices><vertex x="0" y="0" z="0"/><vertex x="1" y="0" z="0"/><vertex x="0" y="1" z="0"/><vertex x="0" y="0" z="1"/></vertices><triangles><triangle v1="0" v2="2" v3="1"/><triangle v1="0" v2="1" v3="3"/><triangle v1="0" v2="3" v3="2"/><triangle v1="1" v2="2" v3="3"/></triangles></mesh>'''


class ConsumerGeometryTests(unittest.TestCase):
    def package(self, root, *, mesh=MESH, build=None, extra=None):
        filename = Path(root) / "fixture.3mf"
        build = build or '<item objectid="1" transform="1 0 0 0 1 0 0 0 1 4 5 0"/>'
        model = f'<model xmlns="{consumer.CORE}" unit="millimeter"><resources><object id="1" type="model">{mesh}</object></resources><build>{build}</build></model>'
        with zipfile.ZipFile(filename, "w") as archive:
            archive.writestr("3D/3dmodel.model", model)
            if extra:
                archive.writestr(*extra)
        return filename

    def test_world_transform_and_triangle_winding(self):
        with tempfile.TemporaryDirectory() as root:
            actual = consumer.inspect(self.package(root))
        self.assertEqual(len(actual), 1)
        self.assertEqual(actual[0]["bounds"], {"min": [4, 5, 0], "max": [5, 6, 1]})
        self.assertEqual(len(actual[0]["triangles"]), 4)
        triangle = ((0, 0, 0), (1, 0, 0), (0, 1, 0))
        self.assertEqual(consumer.oriented_key(triangle), consumer.oriented_key(triangle[1:]+triangle[:1]))
        self.assertNotEqual(consumer.oriented_key(triangle), consumer.oriented_key(tuple(reversed(triangle))))

    def test_linked_copies_do_not_count_as_independent_meshes(self):
        with tempfile.TemporaryDirectory() as root:
            filename = self.package(root, build='<item objectid="1"/><item objectid="1"/>')
            with self.assertRaisesRegex(AssertionError, "Linked mesh"):
                consumer.inspect(filename)

    def test_refuses_sliced_output_negative_indices_and_external_reference(self):
        for fault in ("gcode", "negative", "external", "cyclic"):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as root:
                mesh, extra = MESH, None
                if fault == "gcode": extra = ("Metadata/plate_1.gcode", "not run")
                elif fault == "negative": mesh = MESH.replace('v1="0"', 'v1="-1"', 1)
                elif fault == "external": mesh = f'<components><component xmlns:p="{consumer.PRODUCTION}" p:path="https://example.invalid/model" objectid="1"/></components>'
                else: mesh = '<components><component objectid="1"/></components>'
                with self.assertRaises(AssertionError):
                    consumer.inspect(self.package(root, mesh=mesh, extra=extra))

    def test_scale_or_move_changes_comparison_key(self):
        with tempfile.TemporaryDirectory() as root:
            before = consumer.inspect(self.package(root))
            scaled = consumer.inspect(self.package(root, build='<item objectid="1" transform="2 0 0 0 2 0 0 0 2 4 5 0"/>'))
            moved = consumer.inspect(self.package(root, build='<item objectid="1" transform="1 0 0 0 1 0 0 0 1 4 6 0"/>'))
        self.assertNotEqual(before, scaled)
        self.assertNotEqual(before, moved)
        for actual in (scaled, moved):
            with self.assertRaises(AssertionError): consumer.compare(before, actual)

    def test_numeric_tolerance_does_not_depend_on_rounding_boundaries(self):
        original = [{"triangles": [((1.000049, 0, 0), (2, 0, 0), (1, 1, 0))]}]
        within = [{"triangles": [((1.000051, 0, 0), (2, 0, 0), (1, 1, 0))]}]
        self.assertAlmostEqual(consumer.compare(original, within), .000002)
        outside = [{"triangles": [((1.000251, 0, 0), (2, 0, 0), (1, 1, 0))]}]
        with self.assertRaises(AssertionError): consumer.compare(original, outside)


if __name__ == "__main__":
    unittest.main()
