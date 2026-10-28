from pathlib import Path
import unittest


class PresetContractFixtureTests(unittest.TestCase):
    def test_api_and_bridge_wire_fixtures_are_identical(self):
        app = Path(__file__).resolve().parents[2]
        for adapter in ("bambu", "orca", "prusa"):
            with self.subTest(adapter=adapter):
                self.assertEqual(
                    (app / f"api/tests/fixtures/preset-{adapter}-v1.json").read_bytes(),
                    (app / f"slicer-bridge/internal/printerpreset/testdata/preset-{adapter}-v1.json").read_bytes(),
                )
