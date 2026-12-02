"""四项连接诊断解析（迁移自 serin_uploader_v2.py DIAG_ITEMS）。"""
from __future__ import annotations

import re

DIAG_ITEMS = (
    ("gateway", "Gateway", r"Serin gateway connectivity is healthy\."),
    ("token", "Token Service", r"Serin Token Service connectivity is healthy\."),
    ("storage", "Storage", r"Serin storage connectivity is healthy\."),
    ("test_upload", "Test Upload", r"Uploaded a test file .*? for product .*?\."),
)


def parse_diagnose_output(text: str) -> dict[str, bool]:
    """返回 {key: passed}，四项是否命中。"""
    result: dict[str, bool] = {}
    for key, _display, pattern in DIAG_ITEMS:
        result[key] = bool(re.search(pattern, text, flags=re.IGNORECASE | re.DOTALL))
    return result


def diagnose_all_passed(text: str, exit_code: int) -> tuple[bool, list[str]]:
    """诊断是否四项全部命中且 exit=0。返回 (是否通过, 未通过项显示名列表)。"""
    state = parse_diagnose_output(text)
    missing = [display for key, display, _ in DIAG_ITEMS if not state[key]]
    if exit_code != 0 and not missing:
        missing = ["Exit Code 非 0"]
    return (exit_code == 0 and not missing), missing
