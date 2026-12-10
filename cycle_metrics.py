# -*- coding: utf-8 -*-
"""把 NDA 记录规范化为工步表与循环表。"""
from __future__ import annotations

import math
import statistics
from collections import OrderedDict

import polars as pl

CHARGE_TYPES = {
    "CC_Chg",
    "CV_Chg",
    "CCCV_Chg",
    "CP_Chg",
    "CR_Chg",
    "PCCCV_Chg",
    "CPCV_Chg",
    "CRCV_Chg",
}
DISCHARGE_TYPES = {
    "CC_DChg",
    "CV_DChg",
    "CCCV_DChg",
    "CP_DChg",
    "CR_DChg",
    "CPCV_DChg",
    "CRCV_DChg",
}
ACTIVE_TYPES = CHARGE_TYPES | DISCHARGE_TYPES
ALLOWED_SAME_DIRECTION = {
    ("CC_Chg", "CV_Chg"),
    ("CC_DChg", "CV_DChg"),
}


def _median(values: list[float]) -> float:
    return float(statistics.median(values)) if values else 0.0


def _validate_monotonic_capacity(values: list[float], label: str) -> None:
    for previous, current in zip(values, values[1:]):
        if current + 1e-6 < previous:
            raise ValueError("NDA:CapacityRollback: %s 在同一步内回退，拒绝静默取端点" % label)


def _validate_active_sequence(active: list[dict], raw_cycle: int, allow_discharge_first: bool) -> None:
    if not active:
        return
    first_active = active[0]["step_type"]
    if (
        first_active in DISCHARGE_TYPES
        and any(step["step_type"] in CHARGE_TYPES for step in active[1:])
        and not allow_discharge_first
    ):
        raise ValueError("NDA:DischargeFirst: cycle %d 先放后充" % raw_cycle)
    for previous, current in zip(active, active[1:]):
        prev_type = previous["step_type"]
        curr_type = current["step_type"]
        same_direction = (prev_type in CHARGE_TYPES and curr_type in CHARGE_TYPES) or (
            prev_type in DISCHARGE_TYPES and curr_type in DISCHARGE_TYPES
        )
        if same_direction and (prev_type, curr_type) not in ALLOWED_SAME_DIRECTION:
            raise ValueError(
                "NDA:UnexplainedStepSequence: cycle %d 出现连续同向工步 %s -> %s"
                % (raw_cycle, prev_type, curr_type)
            )


def build_cycle_tables(
    frame: pl.DataFrame,
    mass_mg: float,
    current_tolerance: float = 0.05,
    allow_discharge_first: bool = True,
    allow_fragment: bool = False,
):
    if not math.isfinite(mass_mg) or mass_mg <= 0:
        raise ValueError("活性质量必须为正数")
    if not 0 < current_tolerance < 1:
        raise ValueError("current_tolerance 必须在 (0,1) 内")

    rows = frame.select(
        [
            "index",
            "cycle_count",
            "step_count",
            "step_index",
            "step_type_name",
            "current_mA",
            "charge_capacity_mAh",
            "discharge_capacity_mAh",
        ]
    ).to_dicts()

    raw_cycles = [int(row["cycle_count"]) for row in rows]
    if any(b < a for a, b in zip(raw_cycles, raw_cycles[1:])):
        raise ValueError("NDA:CycleOrder: raw cycle 出现回退/重复成圈，拒绝静默重排")

    grouped_steps: OrderedDict[tuple[int, int], list[dict]] = OrderedDict()
    rows_by_cycle: OrderedDict[int, list[dict]] = OrderedDict()
    for row in rows:
        raw_cycle = int(row["cycle_count"])
        grouped_steps.setdefault((raw_cycle, int(row["step_count"])), []).append(row)
        rows_by_cycle.setdefault(raw_cycle, []).append(row)

    steps: list[dict] = []
    for (raw_cycle, step_count), step_rows in grouped_steps.items():
        step_rows.sort(key=lambda item: int(item["index"]))
        step_type = str(step_rows[0]["step_type_name"])
        q_charge = [max(0.0, float(row["charge_capacity_mAh"])) for row in step_rows]
        q_discharge = [max(0.0, float(row["discharge_capacity_mAh"])) for row in step_rows]
        _validate_monotonic_capacity(q_charge, "cycle %d step %d charge capacity" % (raw_cycle, step_count))
        _validate_monotonic_capacity(q_discharge, "cycle %d step %d discharge capacity" % (raw_cycle, step_count))
        active_currents = [
            abs(float(row["current_mA"])) for row in step_rows if str(row["step_type_name"]) in ACTIVE_TYPES
        ]
        steps.append(
            {
                "cycle_raw": int(raw_cycle),
                "step_count": int(step_count),
                "step_index": int(step_rows[0]["step_index"]),
                "step_type": step_type,
                "q_charge_mAh": float(q_charge[-1]),
                "q_discharge_mAh": float(q_discharge[-1]),
                "current_mA": _median(active_currents),
                "records_count": len(step_rows),
                "start_index": int(step_rows[0]["index"]),
                "end_index": int(step_rows[-1]["index"]),
            }
        )

    steps_by_cycle: OrderedDict[int, list[dict]] = OrderedDict()
    for step in steps:
        steps_by_cycle.setdefault(step["cycle_raw"], []).append(step)

    raw_values = sorted(steps_by_cycle)
    if raw_values and raw_values[0] not in (0, 1):
        raise ValueError("NDA:CycleStart: raw cycle 起点不是 0 或 1，无法无歧义显示为 1 基")
    cycle_offset = 1 if raw_values and raw_values[0] == 0 else 0

    cycles: list[dict] = []
    mass_g = mass_mg / 1000.0
    for raw_cycle, cycle_steps in steps_by_cycle.items():
        step_counts = [step["step_count"] for step in cycle_steps]
        if any(b <= a for a, b in zip(step_counts, step_counts[1:])):
            raise ValueError("NDA:StepOrder: cycle %d 内 step_count 回退" % raw_cycle)
        active = [step for step in cycle_steps if step["step_type"] in ACTIVE_TYPES]
        _validate_active_sequence(active, raw_cycle, allow_discharge_first)

        q_charge = math.fsum(step["q_charge_mAh"] for step in cycle_steps if step["step_type"] in CHARGE_TYPES)
        q_discharge = math.fsum(
            step["q_discharge_mAh"] for step in cycle_steps if step["step_type"] in DISCHARGE_TYPES
        )
        complete = q_charge > 0 and q_discharge > 0
        ce = 100.0 * q_discharge / q_charge if complete else math.nan
        cycle_rows = rows_by_cycle[raw_cycle]
        currents = [
            abs(float(row["current_mA"]))
            for row in cycle_rows
            if str(row["step_type_name"]) in ACTIVE_TYPES
        ]
        current_ma = _median(currents)
        if active and current_ma <= 0:
            raise ValueError("NDA:ZeroCurrent: cycle %d 非 rest 工步电流中位数为 0" % raw_cycle)
        cycles.append(
            {
                "cycle_raw": int(raw_cycle),
                "cycle_display": int(raw_cycle + cycle_offset),
                "step_type": ">".join(step["step_type"] for step in cycle_steps),
                "q_charge_mAh": q_charge,
                "q_discharge_mAh": q_discharge,
                "q_charge_specific_mAh_g": q_charge / mass_g,
                "q_discharge_specific_mAh_g": q_discharge / mass_g,
                "ce_percent": ce,
                "current_mA": current_ma,
                "current_density_A_g": current_ma / 1000.0 / mass_g,
                "records_count": len(cycle_rows),
                "step_count": len(cycle_steps),
                "complete": complete,
                "incomplete_reason": None if complete else "missing_reverse_step",
                "first_step_discharge": bool(active and active[0]["step_type"] in DISCHARGE_TYPES),
                "incomplete_last": False,
            }
        )

    for cycle in cycles:
        q_charge = cycle["q_charge_mAh"]
        q_discharge = cycle["q_discharge_mAh"]
        if q_charge <= 0:
            cycle["complete"] = False
            cycle["ce_percent"] = math.nan
            cycle["incomplete_reason"] = "zero_charge"
        elif q_discharge > 0 and q_charge < 0.5 * q_discharge:
            cycle["complete"] = False
            cycle["ce_percent"] = math.nan
            cycle["incomplete_reason"] = "charge_below_half_discharge"

    for cycle in cycles:
        if not cycle["complete"]:
            if cycle["q_discharge_mAh"] <= 0:
                cycle["q_discharge_mAh"] = math.nan
                cycle["q_discharge_specific_mAh_g"] = math.nan
            if cycle["q_charge_mAh"] <= 0:
                cycle["q_charge_mAh"] = math.nan
                cycle["q_charge_specific_mAh_g"] = math.nan

    complete_count = sum(cycle["complete"] for cycle in cycles)
    if complete_count == 0 and not allow_fragment:
        if len(cycles) == 1 and cycles[0].get("records_count") == 1:
            raise ValueError(
                "NDA:OnlyIncompleteLastCycle: 文件只有一条记录且该圈不完整，无法出图；"
                "请提供完整充放电数据"
            )
        raise ValueError(
            "NDA:FragmentFile: 没有完整充放电圈，CE 全为 NaN；这可能是分段导出残片，"
            "请提供完整文件、按顺序合并，或显式传 --allow-fragment"
        )
    for index, cycle in enumerate(cycles):
        if (
            not cycle["complete"]
            and cycle["incomplete_reason"] == "missing_reverse_step"
            and index < len(cycles) - 1
        ):
            raise ValueError(
                "NDA:IncompleteCycle: cycle %d 缺少对应反向工步，拒绝静默继续" % cycle["cycle_display"]
            )
    if cycles and not cycles[-1]["complete"]:
        cycles[-1]["incomplete_last"] = True

    displays = [cycle["cycle_display"] for cycle in cycles]
    if any(b <= a for a, b in zip(displays, displays[1:])):
        raise ValueError("NDA:CycleDisplayOrder: cycle_display 未严格递增")

    segments = _segment_currents(cycles, current_tolerance)
    return cycles, steps, segments


def drop_incomplete_last_cycle(cycles: list[dict], steps: list[dict]):
    """末圈完整则保留；不完整则整圈剔除，避免把截断容量画成衰减。"""
    before = len(cycles)
    dropped = None
    if cycles and not cycles[-1].get("complete"):
        if before == 1:
            raise ValueError(
                "NDA:OnlyIncompleteLastCycle: 文件只有一圈且不完整，剔除后为空，拒绝出图"
            )
        dropped = cycles[-1]
        dropped_raw = int(dropped["cycle_raw"])
        cycles = cycles[:-1]
        steps = [step for step in steps if int(step["cycle_raw"]) != dropped_raw]
    return cycles, steps, {
        "dropped_incomplete_last_cycle": dropped is not None,
        "cycle_count_before_drop": before,
        "cycle_count_after_drop": len(cycles),
        "dropped_incomplete_last_cycle_raw": dropped["cycle_raw"] if dropped else None,
        "dropped_incomplete_last_cycle_display": dropped["cycle_display"] if dropped else None,
        "dropped_incomplete_last_cycle_reason": dropped.get("incomplete_reason") if dropped else None,
        "dropped_incomplete_last_cycle_q_charge_mAh": dropped.get("q_charge_mAh") if dropped else None,
        "dropped_incomplete_last_cycle_q_discharge_mAh": dropped.get("q_discharge_mAh") if dropped else None,
    }


def apply_cycle_range(
    cycles: list[dict],
    steps: list[dict],
    cycle_range: tuple[int, int] | None,
    renumber: bool = True,
):
    """按原始 1-based 显示圈号裁剪，并可把裁剪起点重编号为 0。"""
    if cycle_range is None:
        return cycles, steps, {
            "cycle_range_requested": None,
            "cycle_range_applied": None,
            "cycle_renumber": False,
            "cycle_number_map": [],
        }
    start, end = cycle_range
    if start < 1 or end < start:
        raise ValueError("--cycle-range 必须满足 1 <= START <= END")
    if not cycles:
        raise ValueError("--cycle-range 无法应用于空循环表")
    max_display = max(int(cycle["cycle_display"]) for cycle in cycles)
    if start > max_display or end > max_display:
        raise ValueError(
            "--cycle-range 越界: 请求 %d:%d，文件最大圈号为 %d"
            % (start, end, max_display)
        )
    selected = [
        dict(cycle)
        for cycle in cycles
        if start <= int(cycle["cycle_display"]) <= end
    ]
    if not selected:
        raise ValueError("--cycle-range 范围内没有循环")
    selected_raw = {int(cycle["cycle_raw"]) for cycle in selected}
    selected_steps = [
        dict(step) for step in steps if int(step["cycle_raw"]) in selected_raw
    ]
    mapping = []
    for cycle in selected:
        original = int(cycle["cycle_display"])
        if renumber:
            cycle["cycle_display_original"] = original
            cycle["cycle_display"] = original - start
        mapping.append({"orig_cycle": original, "display_cycle": cycle["cycle_display"]})
    applied = [mapping[0]["orig_cycle"], mapping[-1]["orig_cycle"]]
    return selected, selected_steps, {
        "cycle_range_requested": [start, end],
        "cycle_range_applied": applied,
        "cycle_renumber": bool(renumber),
        "cycle_number_map": mapping,
    }


def mark_ce_flags(cycles: list[dict], threshold: float = 110.0) -> dict:
    """标记 CE>阈值的圈；只改标记，不改变 CE 数值或断线规则。"""
    flagged = []
    maximum = None
    for cycle in cycles:
        value = cycle.get("ce_percent")
        is_flagged = bool(value is not None and math.isfinite(value) and value > threshold)
        cycle["ce_flagged"] = is_flagged
        if is_flagged:
            flagged.append(int(cycle["cycle_display"]))
        if value is not None and math.isfinite(value):
            maximum = float(value) if maximum is None else max(maximum, float(value))
    limit = 1000
    return {
        "ce_above_110_count": len(flagged),
        "ce_above_110_cycles": flagged[:limit],
        "ce_above_110_cycles_truncated": len(flagged) > limit,
        "ce_above_110_max": maximum,
    }


def diagnose_capacity_quantization(frame: pl.DataFrame, cycles: list[dict]) -> dict:
    """估计记录精度；仅诊断，不修改容量或判定规则。

    量化步长取同一步内正容量增量的 1% 分位数，避开偶发浮点毛刺。
    放电容量中位数低于该步长 10 倍时，提示数据可能长期处于记录下限。
    """
    rows = frame.select(
        [
            "index",
            "cycle_count",
            "step_count",
            "charge_capacity_mAh",
            "discharge_capacity_mAh",
        ]
    ).sort("index").to_dicts()
    previous: dict[tuple[int, int], tuple[float, float]] = {}
    increments: list[float] = []
    for row in rows:
        key = (int(row["cycle_count"]), int(row["step_count"]))
        values = (
            max(0.0, float(row["charge_capacity_mAh"])),
            max(0.0, float(row["discharge_capacity_mAh"])),
        )
        if key in previous:
            for before, after in zip(previous[key], values):
                delta = after - before
                if delta > 1e-12:
                    increments.append(delta)
        previous[key] = values
    increments.sort()
    step = increments[int(0.01 * (len(increments) - 1))] if increments else None
    discharge_values = [
        float(cycle["q_discharge_mAh"])
        for cycle in cycles
        if math.isfinite(cycle["q_discharge_mAh"])
    ]
    median_discharge = _median(discharge_values)
    at_floor = bool(
        step is not None
        and step > 0
        and math.isfinite(median_discharge)
        and median_discharge > 0
        and median_discharge < 10.0 * step
    )
    return {
        "capacity_quantization_step_mAh": step,
        "discharge_capacity_median_mAh": median_discharge,
        "capacity_at_quantization_floor": at_floor,
        "capacity_quantization_positive_increments": len(increments),
    }


def segment_currents(cycles: list[dict], tolerance: float) -> list[dict]:
    return _segment_currents(cycles, tolerance)


def _segment_currents(cycles: list[dict], tolerance: float) -> list[dict]:
    segments: list[dict] = []
    for cycle in cycles:
        value = cycle["current_density_A_g"]
        if not math.isfinite(value) or value <= 0:
            continue
        if not segments:
            segments.append(
                {
                    "start_cycle": cycle["cycle_display"],
                    "end_cycle": cycle["cycle_display"],
                    "current_density_A_g": value,
                    "values": [value],
                }
            )
            continue
        reference = statistics.median(segments[-1]["values"])
        if abs(value - reference) / reference <= tolerance:
            segments[-1]["end_cycle"] = cycle["cycle_display"]
            segments[-1]["values"].append(value)
        else:
            segments.append(
                {
                    "start_cycle": cycle["cycle_display"],
                    "end_cycle": cycle["cycle_display"],
                    "current_density_A_g": value,
                    "values": [value],
                }
            )
    for segment in segments:
        segment["current_density_A_g"] = float(statistics.median(segment.pop("values")))
        segment["label"] = _format_rate(segment["current_density_A_g"])
    if not segments:
        raise ValueError("NDA:NoCurrentDensity: 无法识别任何有效电流密度")
    return segments


def _format_rate(value: float) -> str:
    if abs(value - round(value)) < 1e-6:
        return "%d A g⁻¹" % int(round(value))
    return "%.3g A g⁻¹" % value


def insert_gap_nan(cycles: list[dict]) -> list[dict]:
    """跳圈处在三条系列上插入 NaN，确保 MATLAB/Origin 断线。"""
    result: list[dict] = []
    for cycle in cycles:
        if result:
            previous = result[-1]
            if cycle["cycle_display"] != previous["cycle_display"] + 1:
                gap = dict(cycle)
                gap["cycle_raw"] = None
                gap["cycle_display"] = previous["cycle_display"] + 1
                gap["step_type"] = "GAP"
                for key in (
                    "q_charge_mAh",
                    "q_discharge_mAh",
                    "q_charge_specific_mAh_g",
                    "q_discharge_specific_mAh_g",
                    "ce_percent",
                    "current_mA",
                    "current_density_A_g",
                ):
                    gap[key] = math.nan
                gap["records_count"] = 0
                gap["step_count"] = 0
                gap["complete"] = False
                gap["incomplete_reason"] = "gap"
                gap["first_step_discharge"] = False
                gap["incomplete_last"] = False
                gap["ce_flagged"] = False
                result.append(gap)
        result.append(cycle)
    return result
