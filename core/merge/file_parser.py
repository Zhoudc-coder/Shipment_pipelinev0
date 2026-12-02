"""文件名解析 / 箱码与版本提取 / SN 校验（迁移自原 file_parser.py）。

修复缺陷 #2：stat 失败不再静默吞成 0——parse_filename* 在 stat 失败时抛 OSError，
由 scanner 层捕获并记为扫描异常（skipped + gate）。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from core.timeutil import parse_filename_date


@dataclass
class ParsedBoxInfo:
    box_code: str | None
    package_date: str          # YYYY-MM-DD
    sequence_no: int           # 当日序号
    version: str               # 版本号（如 '11'，不带 v）
    date_from_mtime: bool = False
    file_mtime: float = 0.0
    file_size: int = 0


def extract_version(stem: str) -> str | None:
    """按六级优先级从文件名提取版本号（无锚定，业务规则不得改动）。"""
    m = re.search(r"\(v(\d{2})\)", stem)
    if m:
        return m.group(1)
    m = re.search(r"（v(\d{2})）", stem)
    if m:
        return m.group(1)
    m = re.search(r"\(V(\d{2})\)", stem)
    if m:
        return m.group(1)
    m = re.search(r"（V(\d{2})）", stem)
    if m:
        return m.group(1)
    m = re.search(r"v(\d{2})", stem)
    if m:
        return m.group(1)
    if len(stem) > 19:
        m = re.search(r"V(\d{2})", stem[19:])
        if m:
            return m.group(1)
    m = re.search(r"[vV](\d+)", stem)
    if m:
        return m.group(1)
    return None


def stat_file(file_path: Path) -> tuple[float, int]:
    """stat 文件，失败抛 OSError（不吞，供 scanner 记 gate）。"""
    st = file_path.stat()
    return st.st_mtime, st.st_size


def parse_filename(file_path: Path) -> ParsedBoxInfo | None:
    """解析文件名（含 stat）。stat 失败抛 OSError。

    日期：优先 -YYMMDD-，其次任意 6 位数字，再失败用 mtime（date_from_mtime=True）。
    箱码：完整文件名（不含扩展名）。序号：日期后数字串倒序取第一个 <=4 位。
    版本：extract_version；无版本返回 None。
    """
    file_mtime, file_size = stat_file(file_path)
    stem = file_path.stem

    date_dt = parse_filename_date(stem)
    date_from_mtime = False
    if date_dt is None:
        if file_mtime > 0:
            date_dt = datetime.fromtimestamp(file_mtime)
            date_from_mtime = True
        else:
            return None
    package_date = date_dt.date().isoformat()

    box_code = stem

    date_match = re.search(r"-(\d{6})-", stem) or re.search(r"(\d{6})", stem)
    suffix = stem[date_match.end():] if date_match else stem
    number_sequences = re.findall(r"\d+", suffix)
    if not number_sequences:
        return None

    sequence_no: int | None = None
    for num_str in reversed(number_sequences):
        if len(num_str) <= 4:
            try:
                sequence_no = int(num_str)
                break
            except ValueError:
                continue
    if sequence_no is None:
        try:
            sequence_no = int(number_sequences[0])
        except ValueError:
            return None

    version = extract_version(stem)
    if version is None:
        return None

    return ParsedBoxInfo(
        box_code=box_code,
        package_date=package_date,
        sequence_no=sequence_no,
        version=version,
        date_from_mtime=date_from_mtime,
        file_mtime=file_mtime,
        file_size=file_size,
    )


def parse_filename_without_box_and_version(
    file_path: Path, file_mtime: float | None = None, file_size: int | None = None
) -> ParsedBoxInfo | None:
    """快速模式：仅从文件名日期或 mtime 构建分组信息，不读内容、不提取箱码/版本。

    版本统一内部占位 '0'；箱码为 None。stat 失败抛 OSError。
    """
    if file_mtime is None or file_size is None:
        file_mtime, file_size = stat_file(file_path)
    stem = file_path.stem

    date_dt = parse_filename_date(stem)
    date_from_mtime = False
    if date_dt is None and file_mtime > 0:
        date_dt = datetime.fromtimestamp(file_mtime)
        date_from_mtime = True
    if date_dt is None:
        return None

    return ParsedBoxInfo(
        box_code=None,
        package_date=date_dt.date().isoformat(),
        sequence_no=0,
        version="0",
        date_from_mtime=date_from_mtime,
        file_mtime=file_mtime or 0.0,
        file_size=file_size or 0,
    )


def validate_sn(sn: str) -> bool:
    """SN 校验（合并阶段口径，不得改动）：
    9 段；第 1 段长度 18、以 CYV 开头、以 H3K 结尾；其余 8 段均非空。
    """
    if not sn:
        return False
    sn = sn.strip()
    parts = sn.split("+")
    if len(parts) != 9:
        return False
    prefix = parts[0]
    if len(prefix) != 18:
        return False
    if not prefix.startswith("CYV") or not prefix.endswith("H3K"):
        return False
    for part in parts[1:]:
        if not part:
            return False
    return True
