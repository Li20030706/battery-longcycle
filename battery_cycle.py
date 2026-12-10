# -*- coding: utf-8 -*-
"""电池长循环自动处理 CLI。

示例：
    python battery_cycle.py cell.nda --outdir figures --mass-mg 5.0 \
        --matlab-bin "<MATLAB 安装路径>/bin/matlab.exe"
"""
from __future__ import annotations

import argparse
import math
import os
import shutil
import sys

import battery_core as core
from cycle_metrics import (
    build_cycle_tables,
    diagnose_capacity_quantization,
    insert_gap_nan,
    segment_currents,
)
from nda_io import load_nda


def _resolve_mass(explicit_mg: float | None, metadata: dict) -> tuple[float, str]:
    if explicit_mg is not None:
        if not math.isfinite(explicit_mg) or explicit_mg <= 0:
            raise ValueError("--mass-mg 必须为正数")
        return float(explicit_mg), "cli"
    value = metadata.get("active_mass_mg")
    if isinstance(value, (int, float)) and math.isfinite(value) and value > 0:
        return float(value), "nda_metadata"
    raise ValueError(
        "活性质量缺失：NDA metadata 中没有正的 active_mass_mg，请显式传 --mass-mg"
    )


def _parse_cycle_range(text: str) -> tuple[int, int]:
    try:
        start_text, end_text = text.split(":", 1)
        start, end = int(start_text), int(end_text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--cycle-range 格式应为 START:END") from exc
    if start < 1 or end < start:
        raise argparse.ArgumentTypeError("--cycle-range 必须满足 1 <= START <= END")
    return start, end


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Neware .nda 长循环双轴图（MATLAB headless）")
    parser.add_argument("nda", help="输入 .nda 文件")
    parser.add_argument("--backend", choices=("matlab", "origin"), default="matlab")
    parser.add_argument("--outdir", default=os.path.dirname(os.path.abspath(__file__)))
    parser.add_argument("--name", default=None, help="显式覆盖默认输出主干（原名-电流密度-活性质量）")
    parser.add_argument("--mass-mg", type=float, default=None, help="活性物质质量（mg）")
    parser.add_argument(
        "--capacity-series",
        choices=("both", "discharge"),
        default="discharge",
        help="容量曲线：默认只画放电；both 显式画充放电两条",
    )
    parser.add_argument(
        "--matlab-bin",
        default=None,
        help="MATLAB 可执行文件；默认先读 MATLAB_BIN，再查 PATH 中的 matlab",
    )
    parser.add_argument("--current-tolerance", type=float, default=0.05, help="倍率分段相对容差")
    parser.add_argument("--cycle-range", type=_parse_cycle_range, default=None, help="只绘制指定圈区间，如 5:1000")
    parser.add_argument(
        "--require-charge-first",
        action="store_true",
        help="严格要求每圈先充后放；默认允许先放后充并记录审计",
    )
    parser.add_argument(
        "--allow-fragment",
        action="store_true",
        help="允许没有完整充放电圈的分段残片；默认拒绝",
    )
    parser.add_argument("--force", action="store_true", help="允许覆盖已有输出")
    args = parser.parse_args(argv)

    source = os.path.abspath(args.nda)
    outdir = os.path.abspath(args.outdir)
    nda = load_nda(source)
    mass_mg, mass_source = _resolve_mass(args.mass_mg, nda.metadata)
    cycles, steps, segments = build_cycle_tables(
        nda.frame,
        mass_mg,
        current_tolerance=args.current_tolerance,
        allow_discharge_first=not args.require_charge_first,
        allow_fragment=args.allow_fragment,
    )
    source_cycle_count = len(cycles)
    source_step_count = len(steps)
    quantization = diagnose_capacity_quantization(nda.frame, cycles)
    if args.cycle_range is not None:
        start, end = args.cycle_range
        selected_raw = {
            cycle["cycle_raw"]
            for cycle in cycles
            if start <= cycle["cycle_display"] <= end
        }
        cycles = [cycle for cycle in cycles if cycle["cycle_raw"] in selected_raw]
        steps = [step for step in steps if step["cycle_raw"] in selected_raw]
        if not cycles:
            raise ValueError("--cycle-range 范围内没有循环")
        segments = segment_currents(cycles, args.current_tolerance)
    source_stem = os.path.splitext(os.path.basename(source))[0]
    default_stem = core.make_output_stem(source_stem, segments, mass_mg)
    stem = args.name or default_stem
    rate_values = [float(segment["current_density_A_g"]) for segment in segments]
    naming_audit = {
        "source_stem": source_stem,
        "default_stem": default_stem,
        "output_stem": stem,
        "name_overridden": bool(args.name),
        "current_density_values_A_g": rate_values,
        "current_density_min_A_g": min(rate_values),
        "current_density_max_A_g": max(rate_values),
        "mass_mg": float(mass_mg),
        "multi_rate": len(rate_values) >= 2,
        "output_files": {"tif": stem + ".tif", "fig": stem + ".fig"},
    }
    incomplete_cycles = [
        {
            "cycle_display": cycle["cycle_display"],
            "q_charge_mAh": cycle["q_charge_mAh"],
            "q_discharge_mAh": cycle["q_discharge_mAh"],
            "reason": cycle.get("incomplete_reason"),
        }
        for cycle in cycles
        if not cycle.get("complete")
    ]
    low_charge_count = sum(
        cycle.get("incomplete_reason") == "zero_charge" for cycle in cycles
    )
    high_ce_count = sum(
        cycle.get("incomplete_reason") == "charge_below_half_discharge" for cycle in cycles
    )
    audit_warnings = list(nda.warnings)
    if quantization["capacity_at_quantization_floor"]:
        audit_warnings.append(
            "容量处于量化下限，疑似空圈/坏电池（放电中位数 %.6g mAh，量化步长 %.6g mAh）"
            % (
                quantization["discharge_capacity_median_mAh"],
                quantization["capacity_quantization_step_mAh"],
            )
        )
    if len(incomplete_cycles) > 0.10 * len(cycles):
        audit_warnings.append(
            "不完整圈占比 %.1f%% 超过 10%%（%d/%d）"
            % (100.0 * len(incomplete_cycles) / len(cycles), len(incomplete_cycles), len(cycles))
        )
    cycles = insert_gap_nan(cycles)
    spec = core.make_plot_spec(
        cycles,
        steps,
        segments,
        stem=stem,
        source_file=source,
        mass_mg=mass_mg,
        mass_source=mass_source,
        nda_version=nda.version,
        capacity_mode=nda.capacity_mode,
        audit_context={
            "cycle_source": nda.cycle_source,
            "step_source": nda.step_source,
            "warnings": audit_warnings,
            "fragment_allowed": bool(args.allow_fragment),
            "require_charge_first": bool(args.require_charge_first),
            "capacity_series": args.capacity_series,
            "cycle_range": list(args.cycle_range) if args.cycle_range else None,
            "source_cycle_count": source_cycle_count,
            "source_step_count": source_step_count,
            "plotted_cycle_count": len(cycles),
            "incomplete_cycle_count": len(incomplete_cycles),
            "low_charge_incomplete_count": low_charge_count,
            "high_ce_incomplete_count": high_ce_count,
            "incomplete_cycles": incomplete_cycles,
            "naming": naming_audit,
            **quantization,
        },
        plot_charge=args.capacity_series == "both",
    )
    spec["outdir"] = outdir
    print("NDA 版本:", nda.version)
    print("容量模式:", nda.capacity_mode)
    print("活性质量: %.6g mg (%s)" % (mass_mg, mass_source))
    print("输出主干:", stem)
    print("循环数:", len(cycles), "工步数:", len(steps), "记录数:", spec["audit"]["record_count"])
    print("电流密度分段:", ", ".join(segment["label"] for segment in segments))
    print("循环号来源:", nda.cycle_source, "工步号来源:", nda.step_source)
    for warning in spec["audit"].get("warnings", []):
        print("警告:", warning)
    if spec["audit"]["first_step_discharge"]:
        print("审计: 本文件存在首步为放电的循环（已允许并记录）")
    if spec["audit"]["incomplete_last_cycle"]:
        print("审计: 末圈不完整，CE 留 NaN")

    if args.backend == "matlab":
        matlab_bin = args.matlab_bin or os.environ.get("MATLAB_BIN") or shutil.which("matlab")
        if not matlab_bin:
            raise ValueError(
                "未找到 MATLAB：请设置 MATLAB_BIN、把 matlab 加入 PATH，或显式传 --matlab-bin"
            )
        from matlab_backend import render
    else:
        matlab_bin = args.matlab_bin
        from origin_backend import render
    paths = render(spec, outdir, force=args.force, matlab_bin=matlab_bin)
    for path in paths:
        print("输出:", path)
    return 0


if __name__ == "__main__":
    from runtime_guard import ensure_bare_python

    try:
        ensure_bare_python(sys.argv[0])
        raise SystemExit(main())
    except (FileExistsError, ValueError, RuntimeError, NotImplementedError) as exc:
        print("错误:", exc, file=sys.stderr)
        raise SystemExit(1)
