"""表头族分类（迁移自原 merger.py 的 _classify_files_by_header，业务规则不得改动）。

- 规范化：去 BOM/零宽字符，NBSP 与全角空格转普通空格，strip。
- 兼容判定：列数相同即兼容；否则较短者必须是较长者的逐列前缀。
- 族内必须与全族所有表头兼容；输出表头 = 族内最长原始表头。
本模块是纯函数（不读文件），供 merger 与单测使用。
"""
from __future__ import annotations

from typing import Any, Hashable

_INVISIBLE_CHARS = ("\ufeff", "\u200b", "\u200c", "\u200d")
_SPACE_LIKE_CHARS = ("\xa0", "\u3000")


def normalize_title_cell(v: Any) -> str:
    """规范化标题单元格。None → ''。"""
    if v is None:
        return ""
    s = str(v)
    for ch in _INVISIBLE_CHARS:
        s = s.replace(ch, "")
    for ch in _SPACE_LIKE_CHARS:
        s = s.replace(ch, " ")
    return s.strip()


def titles_compatible(a: tuple | list | None, b: tuple | list | None) -> bool:
    """两个标题行是否可合并（业务规则）。"""
    if a is None or b is None:
        return False
    la, lb = len(a), len(b)
    if la == 0 or lb == 0:
        return False
    if la == lb:
        return True
    l = min(la, lb)
    for i in range(l):
        if normalize_title_cell(a[i]) != normalize_title_cell(b[i]):
            return False
    return True


def describe_title_diff(a, b, max_items: int = 5) -> str:
    """描述两个标题行差异，用于诊断。"""
    if a is None or b is None:
        return "标题为空"
    la, lb = len(a), len(b)
    common = min(la, lb)
    diffs = []
    for i in range(common):
        if normalize_title_cell(a[i]) != normalize_title_cell(b[i]):
            diffs.append((i, normalize_title_cell(a[i]), normalize_title_cell(b[i])))
            if len(diffs) >= max_items:
                break
    parts = []
    if la != lb:
        parts.append(f"列数不同: {la} vs {lb}")
    if diffs:
        diff_str = "; ".join(f"第{i + 1}列 {va!r} vs {vb!r}" for i, va, vb in diffs)
        total = sum(1 for i in range(common)
                    if normalize_title_cell(a[i]) != normalize_title_cell(b[i]))
        more = f"（共 {total} 处不同，仅显示前 {max_items} 处）" if total > max_items else ""
        parts.append(f"差异{diff_str}{more}")
    if not parts:
        return "规范化后标题一致（仅存在不可见差异）"
    return "；".join(parts)


def classify_titles(items: list[tuple[Hashable, tuple | list]]) -> tuple[list[dict], list]:
    """按标题行对文件分类（纯逻辑）。

    items: [(key, title_row)]，key 任意可哈希（文件标识），title_row 为该文件标题（序列）。
    返回 (families, failed)：
      families: [{'titles','normalized_titles','title_row','keys','lengths','len_diff_warned'}, ...]
      failed:   [(key, reason_category, reason_detail)]（标题为空等）
    """
    families: list[dict] = []
    failed: list = []

    for key, title_row in items:
        if title_row is None or len(title_row) == 0:
            failed.append((key, "read_error", "文件标题行为空"))
            continue
        title_tuple = tuple(title_row)
        title_len = len(title_tuple)
        normalized = tuple(normalize_title_cell(v) for v in title_tuple)

        matched = None
        for fam in families:
            if all(titles_compatible(title_tuple, t) for t in fam["titles"]):
                matched = fam
                break

        if matched is None:
            families.append({
                "titles": [title_tuple],
                "normalized_titles": {normalized},
                "title_row": title_tuple,
                "keys": [key],
                "lengths": {title_len},
                "len_diff_warned": set(),
            })
        else:
            if normalized not in matched["normalized_titles"]:
                same_len = any(len(t) == title_len for t in matched["titles"])
                if same_len and title_len not in matched["len_diff_warned"]:
                    matched["len_diff_warned"].add(title_len)
                matched["titles"].append(title_tuple)
                matched["normalized_titles"].add(normalized)
            if title_len > len(matched["title_row"]):
                matched["title_row"] = title_tuple
            matched["keys"].append(key)
            matched["lengths"].add(title_len)

    return families, failed
