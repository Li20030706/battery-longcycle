# -*- coding: utf-8 -*-
from __future__ import annotations

import math
import os
import unittest
from pathlib import Path

from battery_core import make_plot_spec
from cycle_metrics import build_cycle_tables, diagnose_capacity_quantization, insert_gap_nan
from nda_io import load_nda

REAL_DATA_TEXT = os.environ.get("BATTERY_REAL_DATA_DIR")
REAL_DATA_DIR = Path(REAL_DATA_TEXT) if REAL_DATA_TEXT else None


def _find_real_file(pattern: str):
    if REAL_DATA_DIR is None or not REAL_DATA_DIR.is_dir():
        return None
    matches = sorted(REAL_DATA_DIR.glob(pattern))
    return matches[0] if matches else None


REAL_FILE = _find_real_file("2026.6.11/*2818576735.nda")
FRAGMENT_FILE = _find_real_file("2026.6.11/*2818576734.nda")
EXTREME_FILE = _find_real_file("20261020/*/*20261020-7-3A_*.nda")


@unittest.skipUnless(REAL_FILE is not None and REAL_FILE.is_file(), "BATTERY_REAL_DATA_DIR 未设置或缺少单倍率样本")
class RealSingleRateRegressionTests(unittest.TestCase):
    def test_2124_cycles_last_discharge_nan_and_x_step(self):
        nda = load_nda(REAL_FILE)
        cycles, steps, segments = build_cycle_tables(nda.frame, 1.0)
        self.assertEqual(len(cycles), 2124)
        self.assertEqual(sum(cycle["complete"] for cycle in cycles), 2122)
        self.assertTrue(math.isnan(cycles[-1]["q_discharge_mAh"]))
        self.assertTrue(math.isnan(cycles[-1]["q_discharge_specific_mAh_g"]))
        self.assertTrue(math.isnan(cycles[0]["ce_percent"]))
        self.assertEqual(cycles[0]["incomplete_reason"], "charge_below_half_discharge")
        self.assertGreater(cycles[0]["q_discharge_mAh"], 0.0)
        cycles = insert_gap_nan(cycles)
        spec = make_plot_spec(
            cycles,
            steps,
            segments,
            stem="regression",
            source_file=str(REAL_FILE),
            mass_mg=1.0,
            mass_source="nda_metadata",
            nda_version=nda.version,
            capacity_mode=nda.capacity_mode,
            plot_charge=False,
        )
        self.assertEqual(spec["audit"]["x_tick_step"], 500)


@unittest.skipUnless(FRAGMENT_FILE is not None and FRAGMENT_FILE.is_file(), "BATTERY_REAL_DATA_DIR 未设置或缺少残片样本")
class RealFragmentRegressionTests(unittest.TestCase):
    def test_real_fragment_reports_fragment_error(self):
        nda = load_nda(FRAGMENT_FILE)
        with self.assertRaisesRegex(ValueError, "NDA:FragmentFile"):
            build_cycle_tables(nda.frame, mass_mg=1.0)


@unittest.skipUnless(EXTREME_FILE is not None and EXTREME_FILE.is_file(), "BATTERY_REAL_DATA_DIR 未设置或缺少压力样本")
class RealExtremeQuantizationRegressionTests(unittest.TestCase):
    def test_20884_cycle_quantization_floor_and_right_axis(self):
        nda = load_nda(str(EXTREME_FILE))
        mass_mg = float(nda.metadata["active_mass_mg"])
        cycles, steps, segments = build_cycle_tables(nda.frame, mass_mg)
        self.assertEqual(len(cycles), 20884)
        self.assertEqual(
            sum(
                cycle.get("incomplete_reason") in {"zero_charge", "charge_below_half_discharge"}
                for cycle in cycles
            ),
            3806,
        )
        finite_ce = [cycle["ce_percent"] for cycle in cycles if math.isfinite(cycle["ce_percent"])]
        self.assertAlmostEqual(max(finite_ce), 200.0)
        diagnostic = diagnose_capacity_quantization(nda.frame, cycles)
        self.assertTrue(diagnostic["capacity_at_quantization_floor"])
        cycles = insert_gap_nan(cycles)
        spec = make_plot_spec(
            cycles,
            steps,
            segments,
            stem="extreme",
            source_file=str(EXTREME_FILE),
            mass_mg=mass_mg,
            mass_source="nda_metadata",
            nda_version=nda.version,
            capacity_mode=nda.capacity_mode,
            plot_charge=False,
        )
        self.assertEqual(spec["style"]["right_ylim"], [0.0, 200.0])


if __name__ == "__main__":
    unittest.main()
