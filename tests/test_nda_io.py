# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import unittest
from pathlib import Path

from battery_cycle import _resolve_mass
from cycle_metrics import build_cycle_tables
from nda_io import load_nda

FIXTURES_TEXT = os.environ.get("BATTERY_FIXTURES_DIR")
FIXTURES = Path(FIXTURES_TEXT) if FIXTURES_TEXT else None


@unittest.skipUnless(FIXTURES is not None and FIXTURES.is_dir(), "BATTERY_FIXTURES_DIR 未设置或无效")
class NdaIoIntegrationTests(unittest.TestCase):
    def test_versions_8_29_130(self):
        for name in ("nda8.nda", "new_nda_file.nda", "TestFile.nda"):
            with self.subTest(name=name):
                data = load_nda(os.path.join(FIXTURES, name))
                self.assertGreater(data.frame.height, 0)
                self.assertIn("step_type_name", data.frame.columns)

    def test_mass_resolution(self):
        self.assertEqual(_resolve_mass(5.0, {"active_mass_mg": 1.0}), (5.0, "cli"))
        self.assertEqual(_resolve_mass(None, {"active_mass_mg": 1.0}), (1.0, "nda_metadata"))
        with self.assertRaisesRegex(ValueError, "活性质量缺失"):
            _resolve_mass(None, {"active_mass_mg": 0.0})


class SingleRecordNdaTests(unittest.TestCase):
    def test_single_incomplete_record_has_clear_error(self):
        fixture = Path(__file__).parent / "data" / "only_incomplete.nda"
        data = load_nda(fixture)
        self.assertEqual(data.frame.height, 1)
        with self.assertRaisesRegex(ValueError, "NDA:OnlyIncompleteLastCycle"):
            build_cycle_tables(data.frame, mass_mg=50.0)


if __name__ == "__main__":
    unittest.main()
