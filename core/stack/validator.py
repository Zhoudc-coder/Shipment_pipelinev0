"""堆叠校验：必需列 / SN / 数值 / 规格（迁移自原 stack_tool，业务规则不得改动）。

config 参数为 stack 段 dict（config["stack"]）。
"""
from __future__ import annotations

from typing import Any, Sequence

import pandas as pd

from core.stack.engine import calculate_item_value


def unique_in_order(values: Sequence[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for v in values:
        if v not in seen:
            result.append(v)
            seen.add(v)
    return result


def get_enabled_items(config: dict) -> list[dict]:
    return [it for it in config["items"] if it.get("enabled", True)]


def get_spec_items(config: dict) -> list[dict]:
    return [it for it in get_enabled_items(config) if it.get("spec_check", False)]


def get_numeric_input_columns(config: dict) -> list[str]:
    cols: list[str] = []
    for item in get_enabled_items(config):
        cols.extend(item["inputs"])
    return unique_in_order(cols)


def get_required_columns(config: dict) -> list[str]:
    return unique_in_order(
        [config["sn_column"], config["time_column"]] + get_numeric_input_columns(config)
    )


def validate_required_columns(df: pd.DataFrame, config: dict) -> list[str]:
    """返回缺失列名列表（空列表表示齐全）。不抛异常，便于一次列出全部缺失列。"""
    return [c for c in get_required_columns(config) if c not in df.columns]


def normalize_sn_series(series: pd.Series) -> pd.Series:
    return series.astype("string").str.strip()


def validate_sn_values(df: pd.DataFrame, config: dict) -> tuple[bool, pd.DataFrame]:
    """SN 校验（堆叠口径：CYV 前缀 + 长度 48）。返回 (是否全合法, 非法明细 DataFrame)。"""
    rule = config["sn_validation"]
    if not rule.get("enabled", True):
        return True, pd.DataFrame()

    sn_column = config["sn_column"]
    required_prefix = rule["required_prefix"].strip()
    required_length = int(rule["required_length"])

    normalized = normalize_sn_series(df[sn_column])
    valid_mask = (
        normalized.notna()
        & normalized.ne("")
        & normalized.str.startswith(required_prefix, na=False)
        & normalized.str.len().eq(required_length)
    )
    invalid_df = pd.DataFrame(index=df.index[~valid_mask])
    invalid_df[sn_column] = normalized.loc[~valid_mask]
    invalid_df["__DataFrameIndex__"] = invalid_df.index

    def reason_for(value: Any) -> str:
        if pd.isna(value) or str(value).strip() == "":
            return "SN为空"
        value = str(value).strip()
        reasons = []
        if not value.startswith(required_prefix):
            reasons.append(f"不是以 {required_prefix} 开头")
        if len(value) != required_length:
            reasons.append(f"长度为 {len(value)}，要求 {required_length} 位")
        return "；".join(reasons) if reasons else "SN格式不符合要求"

    invalid_df["__Reason__"] = [
        reason_for(v) for v in invalid_df[sn_column].tolist()
    ]
    return invalid_df.empty, invalid_df


def format_invalid_sn_message(invalid_df: pd.DataFrame, config: dict, max_rows: int = 20) -> str:
    if invalid_df.empty:
        return ""
    sn_column = config["sn_column"]
    lines = []
    for _, row in invalid_df.head(max_rows).iterrows():
        source_row = row.get("__DataFrameIndex__")
        try:
            excel_row = int(source_row) + 2
        except (TypeError, ValueError):
            excel_row = source_row
        lines.append(
            f"ExcelRow={excel_row}, SN={row.get(sn_column, pd.NA)}, 原因={row.get('__Reason__', '')}"
        )
    if len(invalid_df) > max_rows:
        lines.append(f"... 其余还有 {len(invalid_df) - max_rows} 行未展示")
    return "\n".join(lines)


def convert_numeric(df: pd.DataFrame, config: dict) -> pd.DataFrame:
    result = df.copy()
    result[config["sn_column"]] = normalize_sn_series(result[config["sn_column"]])
    for col in get_numeric_input_columns(config):
        result[col] = pd.to_numeric(result[col], errors="coerce")
    return result


def check_spec(df_numeric: pd.DataFrame, config: dict) -> tuple[bool, pd.DataFrame]:
    """规格校验：spec_check=true 的项，NaN 或越界 → 计入失败（业务规则不得改动）。"""
    mask = pd.Series(False, index=df_numeric.index)
    check_columns = []
    default_min = float(config["default_spec_min"])
    default_max = float(config["default_spec_max"])
    report_df = df_numeric.copy()

    for item in get_spec_items(config):
        output_name = item["output"]
        values = report_df.apply(
            lambda row: calculate_item_value([row[c] for c in item["inputs"]], item["operation"]),
            axis=1,
        )
        values = pd.to_numeric(values, errors="coerce")
        spec_min = float(item.get("spec_min", default_min))
        spec_max = float(item.get("spec_max", default_max))
        item_mask = values.isna() | (values < spec_min) | (values > spec_max)
        mask = mask | item_mask
        check_columns.append((output_name, values, spec_min, spec_max))

    bad_df = report_df.loc[mask].copy()
    for output_name, values, spec_min, spec_max in check_columns:
        bad_df[output_name] = values.loc[bad_df.index]
        bad_df[f"{output_name}__SpecMin"] = spec_min
        bad_df[f"{output_name}__SpecMax"] = spec_max
    return bad_df.empty, bad_df


def format_bad_rows_message(bad_df: pd.DataFrame, config: dict, max_rows: int = 20) -> str:
    if bad_df.empty:
        return ""
    sn_column = config["sn_column"]
    lines = []
    for idx, row in bad_df.head(max_rows).iterrows():
        try:
            excel_row = int(idx) + 2
        except (TypeError, ValueError):
            excel_row = idx
        details = []
        for item in get_spec_items(config):
            output_name = item["output"]
            value = row.get(output_name, pd.NA)
            spec_min = row.get(f"{output_name}__SpecMin", config["default_spec_min"])
            spec_max = row.get(f"{output_name}__SpecMax", config["default_spec_max"])
            if pd.isna(value) or value < spec_min or value > spec_max:
                details.append(f"{output_name}={value} (Spec:{spec_min}~{spec_max})")
        lines.append(
            f"ExcelRow={excel_row}, SN={row.get(sn_column, 'N/A')}, " + "；".join(details)
        )
    if len(bad_df) > max_rows:
        lines.append(f"... 其余还有 {len(bad_df) - max_rows} 行未展示")
    return "\n".join(lines)
