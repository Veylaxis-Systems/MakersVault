from pathlib import Path
import unittest


class PresetContractFixtureTests(unittest.TestCase):
    def test_api_and_bridge_wire_fixtures_are_identical(self):
        app = Path(__file__).resolve().parents[2]
        self.assertEqual(
            (app / "api/tests/fixtures/preset-bambu-v1.json").read_bytes(),
            (app / "slicer-bridge/internal/printerpreset/testdata/preset-bambu-v1.json").read_bytes(),
        )
