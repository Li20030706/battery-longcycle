# -*- coding: utf-8 -*-
"""批量处理、同一样品备份识别与汇总。"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Callable


def parse_backup_name(path: str | Path) -> dict:
    """从 NDA 文件名提取采集 ID、样品描述前缀和可选时间戳。"""
    source = Path(path)
    stem = source.stem
    match = re.search(r"-(\d{6,})(?:_(\d{14}))?$", stem)
    if not match:
        raise ValueError("无法识别采集 ID: " + source.name)
    acquisition_id = match.group(1)
    timestamp = match.group(2)
    before_id = stem[: match.start()]
    host_match = re.search(r"_\d{1,3}(?:\.\d{1,3}){3}-BTS\d+-", before_id)
    if host_match:
        prefix = before_id[: host_match.start()]
    else:
        prefix = re.sub(r"-\d{6}-\d+(?:-\d+)*$", "", before_id)
    prefix = re.sub(r"\s+", " ", prefix).strip()
    if not prefix:
        raise ValueError("样品描述前缀为空: " + source.name)
    return {
        "acquisition_id": acquisition_id,
        "sample_prefix": prefix,
        "sample_prefix_key": prefix.casefold(),
        "timestamp": timestamp,
        "group_key": acquisition_id + "|" + prefix.casefold(),
    }


def group_backups(files: list[str | Path]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for item in files:
        path = Path(item)
        record = {"path": str(path), **parse_backup_name(path)}
        groups[record["group_key"]].append(record)
    for records in groups.values():
        records.sort(key=lambda item: item["path"])
    return dict(groups)


def inspect_nda(path: str | Path, mass_mg: float | None = None) -> dict:
    """解析单份 NDA，返回圈数或明确错误，供去重前比较。"""
    from cycle_metrics import build_cycle_tables
    from nda_io import load_nda

    source = Path(path)
    try:
        nda = load_nda(str(source))
        mass = mass_mg if mass_mg is not None else (nda.metadata.get("active_mass_mg") or 1.0)
        cycles, _, _ = build_cycle_tables(nda.frame, float(mass), allow_fragment=True)
        return {"status": "ok", "cycles": len(cycles)}
    except Exception as exc:  # 批量模式必须记录并继续
        return {"status": "error", "cycles": None, "error": str(exc)}


def choose_backup(records: list[dict]) -> tuple[dict | None, str]:
    valid = [record for record in records if record.get("status") == "ok"]
    if not valid:
        return None, "no_valid_file"
    winner = max(
        valid,
        key=lambda record: (
            int(record["cycles"]),
            record.get("timestamp") or "",
            record["path"],
        ),
    )
    top_cycles = max(int(record["cycles"]) for record in valid)
    tied = [record for record in valid if int(record["cycles"]) == top_cycles]
    if len(tied) == 1:
        reason = "max_cycle_count"
    else:
        timestamps = {record.get("timestamp") or "" for record in tied}
        reason = "latest_timestamp" if len(timestamps) > 1 else "deterministic_path"
    return winner, reason


def _markdown_cell(value) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def run_batch(
    input_dir: str | Path,
    outdir: str | Path,
    processor: Callable[[str, str], object],
    mass_mg: float | None = None,
    inspector: Callable[[str | Path], dict] | None = None,
) -> dict:
    """批量渲染；单份失败跳过，输出 JSON + Markdown 汇总。"""
    root = Path(input_dir).resolve()
    output_root = Path(outdir).resolve()
    if not root.is_dir():
        raise ValueError("批量输入目录不存在: " + str(root))
    output_root.mkdir(parents=True, exist_ok=True)
    inspect = inspector or (lambda path: inspect_nda(path, mass_mg))
    files = sorted(root.rglob("*.nda"))
    groups = group_backups(files)
    group_summaries = []
    render_success = 0
    render_failures = []
    duplicate_skipped = 0
    inspection_failures = 0

    for group_key, records in groups.items():
        for record in records:
            relative = Path(record["path"]).resolve().relative_to(root).as_posix()
            record["relative_path"] = relative
            try:
                record.update(inspect(record["path"]))
            except Exception as exc:
                record.update({"status": "error", "cycles": None, "error": str(exc)})
            if record["status"] != "ok":
                inspection_failures += 1
        winner, reason = choose_backup(records)
        winner_path = winner["path"] if winner else None
        if winner:
            duplicate_skipped += sum(
                1 for record in records if record["status"] == "ok" and record["path"] != winner_path
            )
            relative = Path(winner["relative_path"])
            mirror_out = output_root / relative.parent
            try:
                outputs = processor(winner["path"], str(mirror_out))
                if outputs is None or outputs == 0:
                    raise ValueError("单文件处理未返回真实产物路径")
                winner["render_status"] = "ok"
                winner["outputs"] = outputs
                render_success += 1
            except Exception as exc:
                winner["render_status"] = "error"
                winner["render_error"] = str(exc)
                render_failures.append({"path": winner["relative_path"], "error": str(exc)})
        group_summaries.append(
            {
                "group_key": group_key,
                "acquisition_id": records[0]["acquisition_id"],
                "sample_prefix": records[0]["sample_prefix"],
                "file_count": len(records),
                "kept": winner,
                "kept_reason": reason,
                "files": records,
            }
        )

    summary = {
        "input_dir": str(root),
        "output_dir": str(output_root),
        "total_files": len(files),
        "group_count": len(groups),
        "inspection_failures": inspection_failures,
        "duplicate_skipped": duplicate_skipped,
        "render_success": render_success,
        "render_failures": render_failures,
        "failed_total": inspection_failures + len(render_failures),
        "groups": group_summaries,
    }
    json_path = output_root / "batch_summary.json"
    md_path = output_root / "batch_summary.md"
    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# 批量处理汇总",
        "",
        f"- 总文件数：{summary['total_files']}",
        f"- 分组数：{summary['group_count']}",
        f"- 渲染成功：{summary['render_success']}",
        f"- 重复跳过：{summary['duplicate_skipped']}",
        f"- 解析失败：{summary['inspection_failures']}",
        f"- 渲染失败：{summary['render_failures']}",
        "",
        "| 分组 | 份数 | 保留文件 | 圈数 | 理由 |",
        "|---|---:|---|---:|---|",
    ]
    for group in group_summaries:
        kept = group["kept"]
        lines.append(
            "| %s | %d | %s | %s | %s |"
            % (
                _markdown_cell(group["group_key"]),
                group["file_count"],
                _markdown_cell(kept["relative_path"] if kept else "无有效文件"),
                kept.get("cycles") if kept else "-",
                group["kept_reason"],
            )
        )
    if render_failures:
        lines.extend(["", "## 渲染失败", ""])
        for failure in render_failures:
            lines.append("- %s：%s" % (failure["path"], failure["error"]))
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary
