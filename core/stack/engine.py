"""堆叠运算（9 种，业务规则 §4.2.4 不得改动）。

纯 Python 实现，可被 pandas apply 调用。
- 任一输入为空（NaN/None）→ 返回 None（该项结果为空）。
- divide 除数为 0 → 返回 None。
"""
from __future__ import annotations

import math
from typing import Any, Sequence

from config.defaults import SUPPORTED_OPERATIONS, OPERATION_INPUT_COUNTS

__all__ = ["SUPPORTED_OPERATIONS", "OPERATION_INPUT_COUNTS", "calculate_item_value", "is_na"]


def is_na(v: Any) -> bool:
    if v is None:
        return True
    if isinstance(v, float) and math.isnan(v):
        return True
    # numpy 标量
    if hasattr(v, "item") and not isinstance(v, (str, bytes)):
        try:
            return is_na(v.item())
        except Exception:
            return False
    return False


def calculate_item_value(values: Sequence[Any], operation: str) -> Any:
    """按 operation 计算单个 item 的 Measurement 值。"""
    if operation not in SUPPORTED_OPERATIONS:
        raise ValueError(f"不支持的 operation：{operation}")
    if any(is_na(v) for v in values):
        return None

    if operation == "direct":
        return values[0]
    if operation == "abs_diff":
        return abs(values[0] - values[1])
    if operation == "difference":
        return values[0] - values[1]
    if operation == "average":
        return sum(values) / len(values)
    if operation == "sum":
        return sum(values)
    if operation == "min":
        return min(values)
    if operation == "max":
        return max(values)
    if operation == "multiply":
        result = 1
        for v in values:
            result *= v
        return result
    if operation == "divide":
        if values[1] == 0:
            return None
        return values[0] / values[1]

    raise ValueError(f"不支持的 operation：{operation}")
