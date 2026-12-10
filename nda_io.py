# -*- coding: utf-8 -*-
"""Neware .nda 读取适配层。

故意调用 fastnda 底层 reader：公开 fastnda.read() 会把独立充/放电容量
合并成净容量，无法直接满足本项目的双容量曲线。底层 reader 还保留原始
index 顺序，便于在渲染前拦截重复 index 与乱序。
"""
from __future__ import annotations

import mmap
import struct
import warnings
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import polars as pl

REQUIRED_COLUMNS = {
    "index",
    "step_index",
    "step_type",
    "current_mA",
}


class NdaValidationError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__("%s: %s" % (code, message))
        self.code = code


@dataclass
class NdaData:
    frame: pl.DataFrame
    metadata: dict
    version: int
    capacity_mode: str
    cycle_source: str = "nda_field"
    step_source: str = "nda_field"
    warnings: list[str] = field(default_factory=list)


def _validate_layout(mm: mmap.mmap, version: int, path: Path) -> None:
    if version in {5, 6, 7, 8, 26, 28, 29}:
        begin, length = struct.unpack_from("<II", mm, 64)
        if length:
            if begin + length > len(mm):
                raise NdaValidationError(
                    "NDA:TruncatedFile",
                    "%s 的数据段声明 %d 字节，但文件只有 %d 字节" % (path, length, len(mm)),
                )
            record_len = 59 if version in {5, 6, 7, 8} else 86
            if length % record_len:
                raise NdaValidationError(
                    "NDA:TruncatedFile",
                    "%s 的数据段长度 %d 不是记录长度 %d 的整数倍" % (path, length, record_len),
                )


def _clean_datetime_component(value, default: int, low: int, high: int):
    expr = pl.lit(value) if isinstance(value, int) else value
    expr = pl.when(expr.is_null()).then(pl.lit(default)).otherwise(expr)
    expr = pl.when(expr < low).then(pl.lit(low)).otherwise(expr)
    return pl.when(expr > high).then(pl.lit(high)).otherwise(expr)


@contextmanager
def _safe_nda_datetime():
    """兼容 fastnda 1.3.1 在 Polars 2.x 下遇到 0 日期直接报错的问题。"""
    original = pl.datetime

    def safe_datetime(year, month, day, hour=None, minute=None, second=None, microsecond=None, **kwargs):
        year = _clean_datetime_component(year, 1970, 1, 9999)
        month = _clean_datetime_component(month, 1, 1, 12)
        day = _clean_datetime_component(day, 1, 1, 31)
        day = pl.when((month == 2) & (day > 28)).then(pl.lit(28)).otherwise(day)
        day = pl.when(month.is_in([4, 6, 9, 11]) & (day > 30)).then(pl.lit(30)).otherwise(day)
        if hour is not None:
            hour = _clean_datetime_component(hour, 0, 0, 23)
        if minute is not None:
            minute = _clean_datetime_component(minute, 0, 0, 59)
        if second is not None:
            second = _clean_datetime_component(second, 0, 0, 59)
        if microsecond is not None:
            microsecond = _clean_datetime_component(microsecond, 0, 0, 999999)
        return original(year, month, day, hour, minute, second, microsecond, **kwargs)

    pl.datetime = safe_datetime
    try:
        yield
    finally:
        pl.datetime = original


def _reconstruct_cycles(frame: pl.DataFrame) -> pl.DataFrame:
    from cycle_metrics import CHARGE_TYPES, DISCHARGE_TYPES

    cycle = 1
    seen: set[str] = set()
    values: list[int] = []
    for name in frame["step_type_name"].to_list():
        if name in CHARGE_TYPES:
            direction = "charge"
        elif name in DISCHARGE_TYPES:
            direction = "discharge"
        else:
            values.append(cycle)
            continue
        if len(seen) == 2:
            cycle += 1
            seen = set()
        seen.add(direction)
        values.append(cycle)
    return frame.with_columns(pl.Series("cycle_count", values, dtype=pl.UInt32))


def _reconstruct_steps(frame: pl.DataFrame) -> pl.DataFrame:
    if "step_index" not in frame.columns:
        raise NdaValidationError("NDA:MissingColumn", "缺少 step_index，无法重建工步号")
    return frame.with_columns(
        pl.col("step_index")
        .ne(pl.col("step_index").shift(1))
        .fill_null(True)
        .cum_sum()
        .cast(pl.UInt32)
        .alias("step_count")
    )


def load_nda(path: str | Path) -> NdaData:
    path = Path(path)
    if path.suffix.lower() != ".nda":
        raise ValueError("只支持 .nda 输入: " + str(path))
    if not path.is_file():
        raise FileNotFoundError(path)
    size = path.stat().st_size
    if size < 15:
        raise ValueError("NDA 文件过短，缺少文件头: " + str(path))
    with path.open("rb") as handle:
        header = handle.read(15)
    if header[:6] != b"NEWARE":
        raise ValueError("不是 Neware NDA 文件（缺少 NEWARE magic）: " + str(path))
    version = int(header[14])

    import fastnda
    import fastnda.nda as nda_module

    if fastnda.__version__ != "1.3.1":
        raise RuntimeError("fastnda 版本必须锁定为 1.3.1，当前为 %s" % fastnda.__version__)

    audit_warnings: list[str] = []
    with path.open("rb") as handle:
        mm = mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ)
        frame = None
        try:
            _validate_layout(mm, version, path)
            with warnings.catch_warnings():
                warnings.simplefilter("default")
                with _safe_nda_datetime():
                    frame = nda_module._read_nda(mm)
        finally:
            if frame is None:
                mm.close()
            else:
                try:
                    mm.close()
                except BufferError:
                    # 单记录等零拷贝路径仍持有 mmap；复制后再关闭，避免泄露或掩盖业务错误。
                    frame = pl.from_dicts(frame.to_dicts(), schema=frame.schema)
                    mm.close()

    missing = REQUIRED_COLUMNS - set(frame.columns)
    if missing:
        raise NdaValidationError("NDA:MissingColumn", "%s 缺少必要列: %s" % (path, ", ".join(sorted(missing))))
    if frame.is_empty():
        raise NdaValidationError("NDA:NoRecords", "%s 没有测量记录" % path)

    separate = {"charge_capacity_mAh", "discharge_capacity_mAh"}.issubset(frame.columns)
    if separate:
        capacity_mode = "separate_accumulators"
    elif "capacity_mAh" in frame.columns:
        capacity_mode = "derived_from_net_sign"
        frame = frame.with_columns(
            pl.when(pl.col("capacity_mAh") >= 0).then(pl.col("capacity_mAh")).otherwise(0.0).alias("charge_capacity_mAh"),
            pl.when(pl.col("capacity_mAh") < 0).then(-pl.col("capacity_mAh")).otherwise(0.0).alias("discharge_capacity_mAh"),
        )
    else:
        raise NdaValidationError("NDA:MissingCapacity", "%s 既没有独立充/放电容量，也没有净容量" % path)

    from fastnda.dicts import STEP_TYPE_MAP

    frame = frame.with_columns(
        pl.col("step_type").replace_strict(STEP_TYPE_MAP, default="Unknown").alias("step_type_name")
    )

    indices = frame["index"].to_list()
    has_duplicate = any(b == a for a, b in zip(indices, indices[1:]))
    has_order_issue = any(b < a or b > a + 1 for a, b in zip(indices, indices[1:]))
    if has_duplicate or has_order_issue:
        codes = []
        if has_duplicate:
            codes.append("NDA:DuplicateIndex")
        if has_order_issue:
            codes.append("NDA:IndexOrder")
        raise NdaValidationError(
            "+".join(codes),
            "%s 的 index 存在重复、乱序或跳号" % path,
        )

    cycle_source = "nda_field"
    if "cycle_count" not in frame.columns or frame["cycle_count"].null_count() == frame.height:
        frame = _reconstruct_cycles(frame)
        cycle_source = "reconstructed_from_steps"
        audit_warnings.append("cycle_count 缺失或全空，已按工步方向重建循环")
    elif frame["cycle_count"].null_count() > 0:
        raise NdaValidationError("NDA:PartialCycleNull", "%s 的 cycle_count 部分为空" % path)

    step_source = "nda_field"
    if "step_count" not in frame.columns or frame["step_count"].null_count() == frame.height:
        frame = _reconstruct_steps(frame)
        step_source = "reconstructed_from_step_index"
        audit_warnings.append("step_count 缺失或全空，已按 step_index 重建工步号")

    nulls = [
        name
        for name in [
            "index",
            "cycle_count",
            "step_count",
            "step_index",
            "current_mA",
            "charge_capacity_mAh",
            "discharge_capacity_mAh",
        ]
        if frame[name].null_count() > 0
    ]
    if nulls:
        raise NdaValidationError("NDA:NullField", "%s 必要字段存在空值: %s" % (path, ", ".join(nulls)))

    try:
        metadata = fastnda.read_metadata(path)
    except Exception as exc:
        metadata = {"metadata_error": "%s: %s" % (type(exc).__name__, exc)}
        audit_warnings.append("metadata 读取失败: %s" % metadata["metadata_error"])
    expected = metadata.get("num_datapoints")
    if isinstance(expected, int) and expected > 0 and frame.height != expected:
        raise NdaValidationError(
            "NDA:TruncatedFile",
            "%s metadata 声明 %d 条记录，实际读取 %d 条" % (path, expected, frame.height),
        )
    if version == 29:
        metadata["date_parser"] = "fastnda_polars_safe_datetime"
        audit_warnings.append("版本 29 日期解析使用零日期安全兼容层")
    return NdaData(
        frame=frame,
        metadata=metadata,
        version=version,
        capacity_mode=capacity_mode,
        cycle_source=cycle_source,
        step_source=step_source,
        warnings=audit_warnings,
    )
