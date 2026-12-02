"""第七部分全部断言的 ID 与纯逻辑断言函数。

断言执行上下文（manifest/DB/文件）由 orchestrator 串联；本模块提供
可直接单测的行数守恒、列序、UniqueID 唯一性等纯逻辑断言。
"""
from __future__ import annotations

from typing import Any, Iterable

from core.models import Check

# 断言 ID 总表（§7.1）
MERGE_ASSERTIONS = ("M-01", "M-02", "M-03", "M-04", "M-05", "M-06", "M-07", "M-08")
STACK_ASSERTIONS = ("S-01", "S-02", "S-03", "S-04", "S-05", "S-06", "S-07")
PACK_ASSERTIONS = ("P-01", "P-02", "P-03", "P-04")
UPLOAD_ASSERTIONS = ("U-01", "U-02", "U-03", "U-04", "U-05")
ALL_ASSERTIONS = MERGE_ASSERTIONS + STACK_ASSERTIONS + PACK_ASSERTIONS + UPLOAD_ASSERTIONS


def check(assert_id: str, passed: bool, detail: str = "") -> Check:
    return Check(id=assert_id, passed=bool(passed), detail=detail)


def assert_eq(assert_id: str, actual: Any, expected: Any, label: str = "") -> Check:
    ok = actual == expected
    return check(assert_id, ok, f"{label} 实际={actual} 期望={expected}" if not ok else label)


def assert_merge_row_conservation(total_rows: int, valid_rows: int, skipped_rows: int) -> Check:
    """M-04：Σ源数据行 == 有效行 + 跳过行。"""
    ok = total_rows == valid_rows + skipped_rows
    return check("M-04", ok, f"{total_rows} == {valid_rows} + {skipped_rows}")


def assert_merge_output_rows(output_rows: int, valid_rows: int) -> Check:
    """M-04 补充：输出文件数据行 == Σ valid_rows。"""
    ok = output_rows == valid_rows
    return check("M-04", ok, f"输出 {output_rows} == 有效 {valid_rows}")


def assert_stack_row_count(input_rows: int, enabled_items: int, output_rows: int) -> Check:
    """S-03：DATA.csv 数据行数 == 输入行数 × 启用 items 数。"""
    expected = input_rows * enabled_items
    ok = output_rows == expected
    return check("S-03", ok, f"{input_rows}×{enabled_items}={expected}，实际 {output_rows}")


def assert_stack_unique_ids(unique_ids: Iterable[str]) -> Check:
    """S-04：本批次内 UniqueID 无重复。"""
    ids = list(unique_ids)
    dup = len(ids) - len(set(ids))
    return check("S-04", dup == 0, f"UniqueID 总数 {len(ids)}，重复 {dup} 条" if dup else f"UniqueID 无重复（{len(ids)} 条）")


def assert_exact_columns(actual: Iterable[str], expected: Iterable[str], label: str = "列序") -> Check:
    """S-05 / 11 列顺序校验。"""
    a = list(actual)
    e = list(expected)
    ok = a == e
    detail = f"{label}一致（{len(a)} 列）" if ok else f"{label}不一致：实际 {a} vs 期望 {e}"
    return check("S-05", ok, detail)


def assert_no_errors_in_manifest(errors: list[str]) -> Check:
    return check("M-06", not errors, "；".join(errors) if errors else "无错误")
