"""堆叠输出：11 列契约 + 原子落盘（迁移自原 stack_tool，业务规则不得改动）。"""
from __future__ import annotations

import csv
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from core.atomic_io import atomic_replace, fsync_file
from core.stack.engine import calculate_item_value
from core.stack.validator import get_enabled_items

# 11 列名称与顺序不可变（下游已依赖）。
OUTPUT_COLUMNS = [
    "SerialNumber",
    "VendorSiteCode",
    "TargetSiteCode",
    "Build",
    "Config",
    "StationType",
    "TestStartTime",
    "FAI",
    "Measurement",
    "UniqueID",
    "BatchID",
]


def normalize_batch_date(date_text: str) -> str:
    dt = pd.to_datetime(date_text, errors="coerce")
    if pd.isna(dt):
        raise ValueError("BatchID 日期格式无效，请输入如 2026/04/08 或 2026-04-08")
    return pd.Timestamp(dt).strftime("%Y%m%d")


def format_measurement(value: Any, decimal_places: int) -> str:
    """Measurement 输出格式化：复刻原工具的 .round()（numpy half-even）+ %.Nf（含尾随零）。

    空值输出空串。
    """
    if value is None:
        return ""
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return ""
    # 与 pandas Series.round() 一致：numpy round（half-even），避免 Python round 的浮点差异
    rounded = float(np.round(float(value), decimal_places))
    return f"{rounded:.{decimal_places}f}"


def build_batch_id(config_value: str, batch_date_text: str) -> str:
    return f"{config_value}#{normalize_batch_date(batch_date_text)}"


def format_test_start_time(series: pd.Series, timezone_name: str) -> pd.Series:
    def to_iso8601(value: Any) -> Any:
        if pd.isna(value):
            return pd.NA
        ts = pd.to_datetime(value, errors="coerce")
        if pd.isna(ts):
            return pd.NA
        ts = pd.Timestamp(ts)
        if ts.tzinfo is None:
            ts = ts.tz_localize(timezone_name)
        else:
            ts = ts.tz_convert(timezone_name)
        return ts.isoformat()

    return series.apply(to_iso8601)


def build_output_records(
    df_numeric: pd.DataFrame,
    config: dict,
    build_value: str,
    config_value: str,
    batch_date_text: str,
) -> list[dict[str, Any]]:
    """把一块（已 to_numeric、usecols 精简后的）输入展开为 11 列记录列表。

    行序 = 输入行序 × items 顺序（不排序、不去重、不丢行）。
    """
    sn_column = config["sn_column"]
    df = df_numeric.copy()
    df["__TestStartTime__"] = format_test_start_time(df[config["time_column"]], config["timezone"])
    batch_id_value = build_batch_id(config_value, batch_date_text)

    records: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        sn = row[sn_column]
        test_start_time = row["__TestStartTime__"]
        for item in get_enabled_items(config):
            fai_name = item["output"]
            measurement = calculate_item_value(
                [row[c] for c in item["inputs"]], item["operation"]
            )
            records.append({
                "SerialNumber": sn,
                "VendorSiteCode": config["vendor_site_code"],
                "TargetSiteCode": config["target_site_code"],
                "Build": build_value,
                "Config": config_value,
                "StationType": config["station_type"],
                "TestStartTime": test_start_time,
                "FAI": fai_name,
                "Measurement": measurement,
                "UniqueID": f"{sn}_{fai_name}",
                "BatchID": batch_id_value,
            })
    return records


def records_to_dataframe(records: list[dict[str, Any]], config: dict) -> pd.DataFrame:
    df_out = pd.DataFrame(records, columns=OUTPUT_COLUMNS)
    df_out["Measurement"] = pd.to_numeric(df_out["Measurement"], errors="coerce").round(
        config["decimal_places"]
    )
    return df_out


def save_output(df_out: pd.DataFrame, output_path: str | Path, config: dict,
                overwrite: bool = False) -> Path:
    """原子写 DATA.csv：UTF-8 BOM、LF、%.{decimal_places}f、11 列固定。"""
    final = Path(output_path)
    if final.suffix.lower() != ".csv":
        raise ValueError("输出文件必须为 .csv 格式")
    tmp = final.with_name(final.name + ".tmp")
    final.parent.mkdir(parents=True, exist_ok=True)

    df_out.to_csv(
        tmp,
        index=False,
        encoding="utf-8-sig",
        float_format=f"%.{config['decimal_places']}f",
        lineterminator="\n",
    )
    with open(tmp, "rb") as f:
        fsync_file(f)
    return atomic_replace(tmp, final, overwrite=overwrite)


def read_required_chunks(
    input_path: str | Path,
    config: dict,
    chunksize: int = 50000,
):
    """usecols 只读必需列 + 分块读取（编码无 latin1 兜底）。

    先读表头检查必需列（S-01 一次报全缺失列），再用 usecols 分块读。
    """
    import core.stack.validator as v

    required = v.get_required_columns(config)
    encodings = ["utf-8", "utf-8-sig", "gbk", "gb18030"]
    header_cols: list[str] | None = None
    last_err: Exception | None = None
    used_encoding: str | None = None
    for enc in encodings:
        try:
            header_cols = pd.read_csv(input_path, nrows=0, encoding=enc).columns.tolist()
            used_encoding = enc
            break
        except UnicodeDecodeError as e:
            last_err = e
            continue
        except Exception as e:
            raise ValueError(f"读取文件失败：{e}")
    if header_cols is None:
        raise ValueError(
            f"无法读取文件（已尝试 utf-8/utf-8-sig/gbk/gb18030 仍失败）：{last_err}\n"
            f"请确认文件编码，不要使用 latin1。"
        )
    missing = [c for c in required if c not in header_cols]
    if missing:
        raise ValueError("输入文件缺少必要列：\n" + "\n".join(missing))

    reader = pd.read_csv(
        input_path, usecols=required, encoding=used_encoding, chunksize=chunksize,
    )
    return reader, required
