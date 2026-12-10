# -*- coding: utf-8 -*-
from __future__ import annotations

import math
import unittest

import polars as pl

from battery_core import (
    CURRENT_FONT_SIZE,
    DEFAULT_RENUMBER_AFTER_RANGE,
    auto_tick_step,
    auto_x_tick_step,
    make_output_stem,
    make_plot_spec,
    nice_ceiling,
)
from cycle_metrics import (
    apply_cycle_range,
    build_cycle_tables,
    diagnose_capacity_quantization,
    drop_incomplete_last_cycle,
    insert_gap_nan,
    mark_ce_flags,
    segment_currents,
)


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


def sample_cycles():
    cycles = []
    steps = []
    for number in range(1, 11):
        capacity = 300.0 if number == 1 else 240.0 if number == 6 else 100.0
        cycles.append(
            {
                "cycle_raw": number,
                "cycle_display": number,
                "q_charge_specific_mAh_g": capacity,
                "q_discharge_specific_mAh_g": capacity * 0.99,
                "ce_percent": 99.0,
                "current_density_A_g": 1.0,
                "records_count": 2,
                "step_count": 2,
                "complete": True,
            }
        )
        steps.append({"cycle_raw": number, "step_count": 2})
    return cycles, steps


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

    def test_cycle_range_renumbers_from_zero_and_keeps_mapping(self):
        cycles, steps = sample_cycles()
        selected, selected_steps, audit = apply_cycle_range(cycles, steps, (6, 10))
        self.assertEqual([cycle["cycle_display"] for cycle in selected], [0, 1, 2, 3, 4])
        self.assertEqual([cycle["cycle_display_original"] for cycle in selected], [6, 7, 8, 9, 10])
        self.assertEqual(audit["cycle_range_requested"], [6, 10])
        self.assertEqual(audit["cycle_range_applied"], [6, 10])
        self.assertTrue(audit["cycle_renumber"])
        self.assertEqual(audit["cycle_number_map"][0], {"orig_cycle": 6, "display_cycle": 0})
        self.assertEqual(audit["cycle_number_map"][-1], {"orig_cycle": 10, "display_cycle": 4})
        self.assertEqual(len(selected_steps), 5)

    def test_cycle_range_can_keep_original_numbers(self):
        cycles, steps = sample_cycles()
        selected, _, audit = apply_cycle_range(cycles, steps, (6, 10), renumber=False)
        self.assertEqual([cycle["cycle_display"] for cycle in selected], [6, 7, 8, 9, 10])
        self.assertFalse(audit["cycle_renumber"])
        self.assertEqual(audit["cycle_number_map"][0], {"orig_cycle": 6, "display_cycle": 6})

    def test_cycle_range_recomputes_axes(self):
        cycles, steps = sample_cycles()
        full_spec = make_plot_spec(
            cycles,
            steps,
            segment_currents(cycles, 0.05),
            stem="full",
            source_file="full.nda",
            mass_mg=1.0,
            mass_source="cli",
            nda_version=29,
            capacity_mode="separate_accumulators",
            plot_charge=False,
        )
        selected, selected_steps, _ = apply_cycle_range(cycles, steps, (6, 10))
        crop_spec = make_plot_spec(
            selected,
            selected_steps,
            segment_currents(selected, 0.05),
            stem="crop",
            source_file="full.nda",
            mass_mg=1.0,
            mass_source="cli",
            nda_version=29,
            capacity_mode="separate_accumulators",
            plot_charge=False,
        )
        self.assertEqual(full_spec["style"]["left_ylim"], [0.0, 300.0])
        self.assertEqual(crop_spec["style"]["left_ylim"], [0.0, 250.0])
        self.assertEqual(full_spec["style"]["xlim"], [0.0, 10.0])
        self.assertEqual(crop_spec["style"]["xlim"], [0.0, 4.0])

    def test_cycle_range_out_of_bounds_is_rejected(self):
        cycles, steps = sample_cycles()
        with self.assertRaisesRegex(ValueError, "越界"):
            apply_cycle_range(cycles, steps, (11, 12))
        with self.assertRaisesRegex(ValueError, "越界"):
            apply_cycle_range(cycles, steps, (1, 11))

    def test_default_cycle_range_renumber_is_enabled(self):
        self.assertTrue(DEFAULT_RENUMBER_AFTER_RANGE)

    def test_complete_last_cycle_is_kept(self):
        cycles, steps = sample_cycles()
        kept, kept_steps, audit = drop_incomplete_last_cycle(cycles, steps)
        self.assertEqual(len(kept), 10)
        self.assertEqual(len(kept_steps), 10)
        self.assertFalse(audit["dropped_incomplete_last_cycle"])
        self.assertEqual(audit["cycle_count_before_drop"], 10)
        self.assertEqual(audit["cycle_count_after_drop"], 10)
        self.assertIsNone(audit["dropped_incomplete_last_cycle_reason"])
        self.assertIsNone(audit["dropped_incomplete_last_cycle_q_charge_mAh"])
        self.assertIsNone(audit["dropped_incomplete_last_cycle_q_discharge_mAh"])

    def test_incomplete_last_cycle_is_dropped_and_axes_recomputed(self):
        cycles, steps = sample_cycles()
        cycles[-1]["complete"] = False
        cycles[-1]["incomplete_reason"] = "missing_reverse_step"
        cycles[-1]["q_charge_mAh"] = 40.0
        cycles[-1]["q_discharge_mAh"] = 100.0
        cycles[-1]["q_discharge_specific_mAh_g"] = math.nan
        kept, kept_steps, audit = drop_incomplete_last_cycle(cycles, steps)
        self.assertEqual(len(kept), 9)
        self.assertEqual(len(kept_steps), 9)
        self.assertTrue(audit["dropped_incomplete_last_cycle"])
        self.assertEqual(audit["dropped_incomplete_last_cycle_raw"], 10)
        self.assertEqual(audit["dropped_incomplete_last_cycle_reason"], "missing_reverse_step")
        self.assertEqual(audit["dropped_incomplete_last_cycle_q_charge_mAh"], 40.0)
        self.assertEqual(audit["dropped_incomplete_last_cycle_q_discharge_mAh"], 100.0)
        spec = make_plot_spec(
            kept,
            kept_steps,
            segment_currents(kept, 0.05),
            stem="dropped",
            source_file="dropped.nda",
            mass_mg=1.0,
            mass_source="cli",
            nda_version=29,
            capacity_mode="separate_accumulators",
            plot_charge=False,
        )
        self.assertEqual(spec["style"]["xlim"], [0.0, 9.0])
        self.assertEqual(spec["audit"]["cycle_count"], 9)

    def test_dropped_last_cycle_records_all_reason_types(self):
        for reason in ("zero_charge", "charge_below_half_discharge", "missing_reverse_step"):
            with self.subTest(reason=reason):
                cycles, steps = sample_cycles()
                cycles[-1]["complete"] = False
                cycles[-1]["incomplete_reason"] = reason
                cycles[-1]["q_charge_mAh"] = 1.25
                cycles[-1]["q_discharge_mAh"] = 2.5
                _, _, audit = drop_incomplete_last_cycle(cycles, steps)
                self.assertEqual(audit["dropped_incomplete_last_cycle_reason"], reason)
                self.assertEqual(audit["dropped_incomplete_last_cycle_q_charge_mAh"], 1.25)
                self.assertEqual(audit["dropped_incomplete_last_cycle_q_discharge_mAh"], 2.5)

    def test_only_incomplete_cycle_errors_instead_of_empty_plot(self):
        cycles, steps = sample_cycles()
        cycles = cycles[:1]
        steps = steps[:1]
        cycles[0]["complete"] = False
        with self.assertRaisesRegex(ValueError, "OnlyIncompleteLastCycle"):
            drop_incomplete_last_cycle(cycles, steps)

    def test_ce_flag_boundary_110_is_clean_110_1_is_flagged(self):
        cycles = [
            {"cycle_display": 0, "ce_percent": 110.0},
            {"cycle_display": 1, "ce_percent": 110.1},
            {"cycle_display": 2, "ce_percent": math.nan},
            {"cycle_display": 3, "ce_percent": 200.0},
        ]
        audit = mark_ce_flags(cycles)
        self.assertEqual([cycle["ce_flagged"] for cycle in cycles], [False, True, False, True])
        self.assertEqual(audit["ce_above_110_count"], 2)
        self.assertEqual(audit["ce_above_110_cycles"], [1, 3])
        self.assertEqual(audit["ce_above_110_max"], 200.0)

    def test_ce_above_120_expands_axis_without_truncation(self):
        cycles = [
            {"cycle_raw": 1, "cycle_display": 0, "q_charge_specific_mAh_g": 100.0,
             "q_discharge_specific_mAh_g": 99.0, "ce_percent": 110.1, "records_count": 2,
             "step_count": 2, "complete": True},
            {"cycle_raw": 2, "cycle_display": 1, "q_charge_specific_mAh_g": 100.0,
             "q_discharge_specific_mAh_g": 99.0, "ce_percent": 200.0, "records_count": 2,
             "step_count": 2, "complete": True},
        ]
        mark_ce_flags(cycles)
        spec = make_plot_spec(
            cycles,
            [],
            [{"label": "1 A g⁻¹", "current_density_A_g": 1.0, "start_cycle": 0, "end_cycle": 1}],
            stem="ce",
            source_file="ce.nda",
            mass_mg=1.0,
            mass_source="cli",
            nda_version=29,
            capacity_mode="separate_accumulators",
            plot_charge=False,
        )
        self.assertEqual(spec["style"]["right_ylim"], [0.0, 200.0])
        self.assertEqual(spec["cycles"][1]["ce_percent"], 200.0)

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
