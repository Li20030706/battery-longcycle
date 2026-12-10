# -*- coding: utf-8 -*-
"""后端无关的长循环图规格、样式常量与输出安全工具。"""
from __future__ import annotations

import math
import os
import re
import shutil
from pathlib import Path

DPI = 300
PAGE_W = 2972.0 / DPI
PAGE_H = 1410.0 / DPI
FONT = "Arial"
FONT_SIZE = 22
CURRENT_FONT_SIZE = 22
DEFAULT_RENUMBER_AFTER_RANGE = True
LINE_WIDTH = 2.0
AXIS_WIDTH = 2.0
MAJOR_TICK_PT = 7.2
MINOR_TICK_PT = 2.88
LEFT_TICK_STEP = 200.0
RIGHT_TICK_STEP = 20.0
RIGHT_AXIS_MIN = 120.0
CE_FLAG_THRESHOLD = 110.0
CE_FLAG_COLOR = "C00000"
CHARGE_COLOR = "FFB4B0"
DISCHARGE_COLOR = "F5736E"
CE_COLOR = "5F73FF"
AX_POS = (0.14, 0.22, 0.707, 0.690)


def nice_ceiling(value: float, step: float) -> float:
    if not math.isfinite(value):
        raise ValueError("轴上限必须为有限数")
    return max(step, math.ceil((float(value) - 1e-9) / step) * step)


def auto_tick_step(value: float, target_intervals: float = 5.0) -> float:
    """选择 1/2/5 系列刻度，使主刻度区间数尽量接近 target_intervals。"""
    value = max(float(value), 1e-12)
    raw = value / target_intervals
    exponent = math.floor(math.log10(raw))
    candidates = [mantissa * (10 ** exponent) for mantissa in (1, 2, 5, 10)]
    return float(min(candidates, key=lambda step: abs(math.log(value / step / target_intervals))))


def runner_name(stem: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_]", "_", stem)
    if not safe or safe[0].isdigit():
        safe = "battery_" + safe
    return "battery_run_" + safe


def make_output_stem(source_stem: str, segments: list[dict], mass_mg: float) -> str:
    """按用户确认的「原名-电流密度-活性质量」规则生成输出主干。"""
    if not segments:
        raise ValueError("至少需要一个电流密度分段才能命名输出")
    if not math.isfinite(mass_mg) or mass_mg <= 0:
        raise ValueError("活性质量必须为正数")
    rates = [float(segment["current_density_A_g"]) for segment in segments]
    if any(not math.isfinite(value) or value <= 0 for value in rates):
        raise ValueError("电流密度必须为有限正数")
    source = re.sub(r"\s+", "-", source_stem.strip())
    if not source:
        raise ValueError("NDA 原名为空")
    mass_text = format(float(mass_mg), ".3g")
    if len(rates) == 1:
        current_text = format(rates[0], ".3g")
    else:
        current_text = "%s-%s" % (format(min(rates), ".3g"), format(max(rates), ".3g"))
    return "%s-%sAg-1-%smg" % (source, current_text, mass_text)


def output_paths(spec: dict, outdir: str, backend: str = "matlab") -> list[str]:
    stem = spec["stem"]
    paths = [
        os.path.join(outdir, stem + ".tif"),
        os.path.join(outdir, stem + ".fig"),
        os.path.join(outdir, stem + "_canonical_cycles.csv"),
        os.path.join(outdir, stem + "_canonical_steps.csv"),
        os.path.join(outdir, stem + "_spec.json"),
    ]
    if backend == "matlab":
        paths.append(os.path.join(outdir, runner_name(stem) + ".m"))
    elif backend != "origin":
        raise ValueError("未知后端: " + backend)
    return paths


def ensure_output_allowed(paths: list[str], force: bool = False) -> None:
    if force:
        return
    conflicts = [p for p in paths if os.path.exists(p)]
    if conflicts:
        raise FileExistsError(
            "输出已存在，拒绝覆盖: %s\n（加 --force 或换 --name）" % ", ".join(conflicts)
        )


def publish_files(staged: list[str], final_paths: list[str], force: bool = False) -> None:
    """发布一组文件；失败时恢复旧文件或删除本轮新文件。"""
    if len(staged) != len(final_paths):
        raise ValueError("staged/final 数量不一致")
    ensure_output_allowed(final_paths, force)
    backups: dict[str, str] = {}
    published: list[str] = []
    try:
        for final in final_paths:
            if os.path.exists(final):
                backup = final + ".battery-backup"
                if os.path.exists(backup):
                    raise FileExistsError("备份路径已存在: " + backup)
                shutil.move(final, backup)
                backups[final] = backup
        for src, final in zip(staged, final_paths):
            Path(final).parent.mkdir(parents=True, exist_ok=True)
            shutil.move(src, final)
            published.append(final)
    except Exception:
        for final in reversed(published):
            if os.path.exists(final):
                os.remove(final)
        for final, backup in backups.items():
            if os.path.exists(backup):
                shutil.move(backup, final)
        raise
    for backup in backups.values():
        if os.path.exists(backup):
            try:
                os.remove(backup)
            except OSError:
                pass


def _nice_step_at_least(value: float) -> float:
    exponent = math.floor(math.log10(max(value, 1e-12)))
    for mantissa in (1, 2, 5, 10):
        step = mantissa * (10 ** exponent)
        if step >= value:
            return float(step)
    return float(10 ** (exponent + 1))


def auto_x_tick_step(
    x_max: float,
    font_size_pt: float = FONT_SIZE,
    plot_width_px: float = AX_POS[2] * PAGE_W * DPI,
    min_gap_px: float = 8.0,
) -> int:
    """按 Arial 实际字宽和绘图区宽度选择 1/2/5 步长，保证标签间隙。"""
    label = str(int(math.ceil(max(x_max, 1))))
    font_px = max(1, int(round(font_size_pt / 72 * DPI)))
    try:
        from PIL import ImageFont

        font = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", font_px)
        label_width = font.getlength(label) * 0.85 + 8.0
    except Exception:
        label_width = len(label) * font_px * 0.47 + 8.0
    max_ticks = max(2, int((plot_width_px + min_gap_px) // (label_width + min_gap_px)))
    min_step = max(x_max, 1.0) / (max_ticks - 1)
    return max(1, int(_nice_step_at_least(min_step)))


def _x_tick_step(x_max: float) -> int:
    return auto_x_tick_step(x_max)


def _tick_values(max_value: float, step: float) -> list[float]:
    count = int(math.floor(max_value / step + 1e-9))
    return [round(index * step, 10) for index in range(count + 1)]


def _minor_tick_values(max_value: float, step: float, major: list[float]) -> list[float]:
    if step < 2:
        return []
    return [value for value in _tick_values(max_value, step / 2) if value not in major]


def make_plot_spec(
    cycles: list[dict],
    steps: list[dict],
    segments: list[dict],
    *,
    stem: str,
    source_file: str,
    mass_mg: float,
    mass_source: str,
    nda_version: int,
    capacity_mode: str,
    audit_context: dict | None = None,
    plot_charge: bool = True,
) -> dict:
    capacity_values = [c["q_discharge_specific_mAh_g"] for c in cycles if math.isfinite(c["q_discharge_specific_mAh_g"])]
    if plot_charge:
        capacity_values += [c["q_charge_specific_mAh_g"] for c in cycles if math.isfinite(c["q_charge_specific_mAh_g"])]
    left_data_max = max(capacity_values + [0.0])
    left_step = auto_tick_step(left_data_max)
    left_max = nice_ceiling(left_data_max, left_step)
    ce_values = [c["ce_percent"] for c in cycles if math.isfinite(c["ce_percent"])]
    right_data_max = max([RIGHT_AXIS_MIN] + ce_values)
    right_step = auto_tick_step(right_data_max)
    right_max = nice_ceiling(right_data_max, right_step)
    x_step = _x_tick_step(max(c["cycle_display"] for c in cycles))
    x_max = max(float(x_step), math.ceil(max(c["cycle_display"] for c in cycles) / x_step) * x_step)
    x_major = _tick_values(x_max, x_step)
    x_minor = _minor_tick_values(x_max, x_step, x_major)
    left_major = _tick_values(left_max, left_step)
    left_minor = _minor_tick_values(left_max, left_step, left_major)
    right_major = _tick_values(right_max, right_step)
    right_minor = _minor_tick_values(right_max, right_step, right_major)
    return {
        "format": 1,
        "stem": stem,
        "source_file": os.path.abspath(source_file),
        "mass_mg": float(mass_mg),
        "mass_source": mass_source,
        "nda_version": int(nda_version),
        "capacity_mode": capacity_mode,
        "cycles": cycles,
        "steps": steps,
        "current_segments": segments,
        "style": {
            "dpi": DPI,
            "page_in": [PAGE_W, PAGE_H],
            "axes_pos": list(AX_POS),
            "font": FONT,
            "font_size": FONT_SIZE,
            "current_font_size": CURRENT_FONT_SIZE,
            "line_width": LINE_WIDTH,
            "axis_width": AXIS_WIDTH,
            "major_tick_pt": MAJOR_TICK_PT,
            "minor_tick_pt": MINOR_TICK_PT,
            "left_tick_step": left_step,
            "right_tick_step": right_step,
            "left_ylim": [0.0, left_max],
            "right_ylim": [0.0, right_max],
            "xlim": [0.0, x_max],
            "x_major_ticks": x_major,
            "x_minor_ticks": x_minor,
            "left_major_ticks": left_major,
            "left_minor_ticks": left_minor,
            "right_major_ticks": right_major,
            "right_minor_ticks": right_minor,
            "charge_color": CHARGE_COLOR,
            "discharge_color": DISCHARGE_COLOR,
            "ce_color": CE_COLOR,
            "ce_flag_color": CE_FLAG_COLOR,
            "ce_flag_threshold": CE_FLAG_THRESHOLD,
            "plot_charge": bool(plot_charge),
        },
        "audit": {
            "cycle_count": len(cycles),
            "step_count": len(steps),
            "record_count": sum(c["records_count"] for c in cycles),
            "current_segment_count": len(segments),
            "complete_cycle_count": sum(bool(c.get("complete")) for c in cycles),
            "first_step_discharge": any(bool(c.get("first_step_discharge")) for c in cycles),
            "incomplete_last_cycle": bool(cycles and cycles[-1].get("incomplete_last")),
            "x_tick_step": x_step,
            "font_size_pt": FONT_SIZE,
            "current_font_size_pt": CURRENT_FONT_SIZE,
            **(audit_context or {}),
        },
    }
