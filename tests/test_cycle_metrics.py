# -*- coding: utf-8 -*-
from __future__ import annotations

import math
import unittest

import polars as pl

from battery_core import (
    CURRENT_FONT_SIZE,
    auto_tick_step,
    auto_x_tick_step,
    make_output_stem,
    make_plot_spec,
    nice_ceiling,
)
from cycle_metrics import build_cycle_tables, diagnose_capacity_quantization, insert_gap_nan


def frame(rows):
    return pl.DataFrame(
        rows,
        schema={
            "index": pl.Int64,
            "cycle_count": pl.Int64,
            "step_count": pl.Int64,
            "step_index": pl.Int64,
            "step_type_name": pl.Utf8,
            "current_mA": pl.Float64,
            "charge_capacity_mAh": pl.Float64,
            "discharge_capacity_mAh": pl.Float64,
        },
        orient="row",
    )


class CycleMetricsTests(unittest.TestCase):
    def test_step_endpoint_not_row_sum(self):
        data = frame(
            [
                [1, 1, 1, 1, "CC_Chg", 100.0, 10.0, 0.0],
                [2, 1, 1, 1, "CC_Chg", 100.0, 20.0, 0.0],
                [3, 1, 1, 1, "CC_Chg", 100.0, 30.0, 0.0],
                [4, 1, 2, 2, "CC_DChg", -100.0, 0.0, 5.0],
                [5, 1, 2, 2, "CC_DChg", -100.0, 0.0, 10.0],
            ]
        )
        cycles, steps, segments = build_cycle_tables(data, mass_mg=50.0)
        self.assertEqual(len(steps), 2)
        self.assertAlmostEqual(cycles[0]["q_charge_mAh"], 30.0)
        self.assertAlmostEqual(cycles[0]["q_discharge_mAh"], 10.0)
        self.assertAlmostEqual(cycles[0]["ce_percent"], 100.0 / 3.0)
        self.assertAlmostEqual(cycles[0]["q_charge_specific_mAh_g"], 600.0)
        self.assertAlmostEqual(cycles[0]["current_density_A_g"], 2.0)
        self.assertEqual(segments[0]["label"], "2 A g⁻¹")

    def test_zero_charge_gives_nan_ce(self):
        data = frame([[1, 1, 1, 1, "CC_DChg", -100.0, 0.0, 10.0]])
        cycles, _, _ = build_cycle_tables(data, mass_mg=1.0, allow_fragment=True)
        self.assertTrue(math.isnan(cycles[0]["ce_percent"]))
        self.assertFalse(cycles[0]["complete"])

    def test_cycle_reappearance_is_rejected(self):
        data = frame(
            [
                [1, 1, 1, 1, "CC_Chg", 100.0, 10.0, 0.0],
                [2, 1, 2, 2, "CC_DChg", -100.0, 0.0, 5.0],
                [3, 2, 3, 1, "CC_Chg", 100.0, 10.0, 0.0],
                [4, 1, 4, 3, "CC_DChg", -100.0, 0.0, 5.0],
            ]
        )
        with self.assertRaisesRegex(ValueError, "回退|重复"):
            build_cycle_tables(data, mass_mg=1.0)

    def test_discharge_then_charge_is_rejected(self):
        data = frame(
            [
                [1, 1, 1, 1, "CC_DChg", -100.0, 0.0, 5.0],
                [2, 1, 2, 2, "CC_Chg", 100.0, 10.0, 0.0],
            ]
        )
        with self.assertRaisesRegex(ValueError, "先放后充"):
            build_cycle_tables(data, mass_mg=1.0, allow_discharge_first=False)
        cycles, _, _ = build_cycle_tables(data, mass_mg=1.0, allow_discharge_first=True)
        self.assertTrue(cycles[0]["first_step_discharge"])

    def test_fragment_without_complete_cycle_is_rejected(self):
        data = frame(
            [
                [1, 1, 1, 1, "Rest", 0.0, 0.0, 0.0],
                [2, 1, 2, 2, "CC_Chg", 100.0, 10.0, 0.0],
            ]
        )
        with self.assertRaisesRegex(ValueError, "FragmentFile"):
            build_cycle_tables(data, mass_mg=1.0)
        cycles, _, _ = build_cycle_tables(data, mass_mg=1.0, allow_fragment=True)
        self.assertFalse(cycles[0]["complete"])

    def test_low_charge_cycle_breaks_ce(self):
        data = frame(
            [
                [1, 1, 1, 1, "CC_Chg", 100.0, 100.0, 0.0],
                [2, 1, 2, 2, "CC_DChg", -100.0, 0.0, 90.0],
                [3, 2, 3, 1, "CC_Chg", 100.0, 100.0, 0.0],
                [4, 2, 4, 2, "CC_DChg", -100.0, 0.0, 90.0],
                [5, 3, 5, 1, "CC_Chg", 100.0, 5.0, 0.0],
                [6, 3, 6, 2, "CC_DChg", -100.0, 0.0, 80.0],
            ]
        )
        cycles, _, _ = build_cycle_tables(data, mass_mg=1.0)
        self.assertTrue(math.isnan(cycles[-1]["ce_percent"]))
        self.assertEqual(cycles[-1]["incomplete_reason"], "charge_below_half_discharge")
        self.assertTrue(cycles[-1]["incomplete_last"])

    def test_ce_above_200_is_nan_but_discharge_kept(self):
        data = frame(
            [
                [1, 1, 1, 1, "CC_Chg", 100.0, 40.0, 0.0],
                [2, 1, 2, 2, "CC_DChg", -100.0, 0.0, 100.0],
                [3, 2, 3, 1, "CC_Chg", 100.0, 100.0, 0.0],
                [4, 2, 4, 2, "CC_DChg", -100.0, 0.0, 99.0],
            ]
        )
        cycles, _, _ = build_cycle_tables(data, mass_mg=1.0)
        self.assertTrue(math.isnan(cycles[0]["ce_percent"]))
        self.assertEqual(cycles[0]["incomplete_reason"], "charge_below_half_discharge")
        self.assertEqual(cycles[0]["q_discharge_mAh"], 100.0)
        self.assertAlmostEqual(cycles[1]["ce_percent"], 99.0)

    def test_ce_exactly_200_remains_complete(self):
        data = frame(
            [
                [1, 1, 1, 1, "CC_Chg", 100.0, 50.0, 0.0],
                [2, 1, 2, 2, "CC_DChg", -100.0, 0.0, 100.0],
            ]
        )
        cycles, _, _ = build_cycle_tables(data, mass_mg=1.0)
        self.assertTrue(cycles[0]["complete"])
        self.assertAlmostEqual(cycles[0]["ce_percent"], 200.0)

    def test_incomplete_discharge_is_nan(self):
        data = frame(
            [
                [1, 1, 1, 1, "CC_Chg", 100.0, 100.0, 0.0],
                [2, 1, 2, 2, "CC_DChg", -100.0, 0.0, 90.0],
                [3, 2, 3, 1, "CC_Chg", 100.0, 100.0, 0.0],
            ]
        )
        cycles, _, _ = build_cycle_tables(data, mass_mg=1.0)
        self.assertTrue(math.isnan(cycles[-1]["q_discharge_mAh"]))
        self.assertTrue(math.isnan(cycles[-1]["q_discharge_specific_mAh_g"]))
        self.assertTrue(math.isnan(cycles[-1]["ce_percent"]))

    def test_two_cycle_spec_has_nonzero_x_step(self):
        cycles = [
            {"cycle_raw": 1, "cycle_display": 1, "q_charge_specific_mAh_g": 100.0,
             "q_discharge_specific_mAh_g": 90.0, "ce_percent": 90.0, "records_count": 2,
             "step_count": 2, "complete": True},
            {"cycle_raw": 2, "cycle_display": 2, "q_charge_specific_mAh_g": 99.0,
             "q_discharge_specific_mAh_g": 89.0, "ce_percent": 89.9, "records_count": 2,
             "step_count": 2, "complete": True},
        ]
        spec = make_plot_spec(
            cycles,
            [],
            [{"label": "1 A g⁻¹", "current_density_A_g": 1.0, "start_cycle": 1, "end_cycle": 2}],
            stem="two", source_file="two.nda", mass_mg=1.0, mass_source="cli",
            nda_version=29, capacity_mode="separate_accumulators", plot_charge=False,
        )
        self.assertGreaterEqual(spec["audit"]["x_tick_step"], 1)
        self.assertEqual(spec["style"]["xlim"][1], 2.0)

    def test_nonfinal_incomplete_cycle_is_rejected(self):
        data = frame(
            [
                [1, 1, 1, 1, "CC_Chg", 100.0, 10.0, 0.0],
                [2, 2, 2, 1, "CC_Chg", 100.0, 10.0, 0.0],
                [3, 2, 3, 2, "CC_DChg", -100.0, 0.0, 5.0],
            ]
        )
        with self.assertRaisesRegex(ValueError, "IncompleteCycle"):
            build_cycle_tables(data, mass_mg=1.0)

    def test_gap_inserts_nan_break(self):
        cycles = [
            {"cycle_raw": 1, "cycle_display": 1, "q_charge_specific_mAh_g": 10.0,
             "q_discharge_specific_mAh_g": 9.0, "ce_percent": 90.0, "records_count": 2,
             "step_count": 2, "complete": True},
            {"cycle_raw": 3, "cycle_display": 3, "q_charge_specific_mAh_g": 8.0,
             "q_discharge_specific_mAh_g": 7.0, "ce_percent": 87.5, "records_count": 2,
             "step_count": 2, "complete": True},
        ]
        result = insert_gap_nan(cycles)
        self.assertEqual(len(result), 3)
        self.assertTrue(math.isnan(result[1]["ce_percent"]))
        self.assertEqual(result[1]["step_type"], "GAP")

    def test_nice_ceiling(self):
        self.assertEqual(nice_ceiling(830.0, 200.0), 1000.0)
        self.assertEqual(nice_ceiling(121.0, 20.0), 140.0)

    def test_auto_tick_step_matches_reference(self):
        self.assertEqual(auto_tick_step(120.0), 20.0)
        self.assertEqual(auto_tick_step(300.0), 50.0)
        self.assertEqual(auto_tick_step(1000.0), 200.0)
        self.assertEqual(auto_tick_step(2171.0), 500.0)

    def test_all_text_font_size_is_22(self):
        self.assertEqual(CURRENT_FONT_SIZE, 22)

    def test_auto_x_tick_step_uses_label_width(self):
        self.assertEqual(auto_x_tick_step(1000.0, font_size_pt=22), 100)
        self.assertEqual(auto_x_tick_step(2171.0, font_size_pt=22), 500)
        self.assertEqual(auto_x_tick_step(2171.0, font_size_pt=15), 200)

    def test_capacity_quantization_floor_warning(self):
        rows = []
        for index in range(1, 8):
            rows.append(
                [index, 1, 1, 1, "CC_Chg", 100.0, index * 0.001, index * 0.001]
            )
        cycles = [{"q_discharge_mAh": 0.005}]
        diagnostic = diagnose_capacity_quantization(frame(rows), cycles)
        self.assertAlmostEqual(diagnostic["capacity_quantization_step_mAh"], 0.001)
        self.assertAlmostEqual(diagnostic["discharge_capacity_median_mAh"], 0.005)
        self.assertTrue(diagnostic["capacity_at_quantization_floor"])

    def test_capacity_above_quantization_floor_is_quiet(self):
        rows = []
        for index in range(1, 8):
            rows.append(
                [index, 1, 1, 1, "CC_Chg", 100.0, index * 0.01, index * 0.01]
            )
        cycles = [{"q_discharge_mAh": 0.2}]
        diagnostic = diagnose_capacity_quantization(frame(rows), cycles)
        self.assertAlmostEqual(diagnostic["capacity_quantization_step_mAh"], 0.01)
        self.assertFalse(diagnostic["capacity_at_quantization_floor"])

    def test_output_stem_single_rate(self):
        stem = make_output_stem(
            "2-4-240125-5-8-2818576820",
            [{"current_density_A_g": 0.99986}],
            0.58,
        )
        self.assertEqual(stem, "2-4-240125-5-8-2818576820-1Ag-1-0.58mg")

    def test_output_stem_multi_rate(self):
        stem = make_output_stem(
            "20261117-1-1-240125-1-2-2818576865",
            [{"current_density_A_g": 0.2}, {"current_density_A_g": 3.0}],
            0.7,
        )
        self.assertEqual(stem, "20261117-1-1-240125-1-2-2818576865-0.2-3Ag-1-0.7mg")

    def test_output_stem_removes_spaces_and_formats_mass(self):
        stem = make_output_stem(
            "1-8   0.1 A-240125-1-5-2818576735",
            [{"current_density_A_g": 0.11593}],
            1.0,
        )
        self.assertEqual(stem, "1-8-0.1-A-240125-1-5-2818576735-0.116Ag-1-1mg")


if __name__ == "__main__":
    unittest.main()
