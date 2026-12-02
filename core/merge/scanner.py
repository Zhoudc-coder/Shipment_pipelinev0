"""目录扫描 + 完整性 gate（提示词 §6.3.1，第一优先修复项）。

- 目录级状态全部成功才允许合并；任一必需目录失败 → 整批失败。
- stat 失败必须记录（不得吞成 0），纳入 gate。
- 固定自然排序，保证同一批数据多次运行结果一致。
- 扫描后再次 stat 复核（与快照比对 size/mtime），不一致进入不稳定清单。
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

from core.models import DirectoryScan, FileSnap, ScanResult

CSV_XLSX_SUFFIXES = (".csv", ".xlsx")


def natural_key(s: str) -> list:
    """自然排序键：数字段按数值、其余按小写。"""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


def scan_all(device_dirs: list[Path]) -> ScanResult:
    """扫描全部设备目录，执行目录级完整性 gate。

    stat 失败 / 目录缺失 / 遍历失败都置 failed=True；失败信息收集在 errors。
    """
    result = ScanResult()
    started = time.perf_counter()

    for d in sorted(device_dirs, key=lambda p: natural_key(str(p))):
        st = DirectoryScan(dir=str(d))
        if not d.exists() or not d.is_dir():
            st.status = "missing"
            result.failed = True
            result.errors.append(f"设备目录不存在：{d}")
            result.directories.append(st)
            continue
        try:
            entries = sorted(os.scandir(d), key=lambda e: natural_key(e.name))
            for entry in entries:
                try:
                    if entry.is_file() and Path(entry.name).suffix.lower() in CSV_XLSX_SUFFIXES:
                        try:
                            s = entry.stat()
                            st.files.append(FileSnap(entry.path, s.st_size, s.st_mtime))
                        except OSError as e:
                            st.stat_failures.append((entry.path, str(e)))
                            result.failed = True
                            result.errors.append(f"stat 失败：{entry.path}：{e}")
                except OSError as e:
                    # entry.is_file() 在部分文件系统上也可能抛
                    st.stat_failures.append((entry.path, str(e)))
                    result.failed = True
                    result.errors.append(f"stat 失败：{entry.path}：{e}")
            st.status = "ok"
        except OSError as e:
            st.status = "failed"
            result.failed = True
            result.errors.append(f"目录遍历失败：{d}：{e}")
        result.directories.append(st)

    result.scanned_files = sum(len(d.files) for d in result.directories)
    result.elapsed_seconds = round(time.perf_counter() - started, 3)
    return result


def rescan_stability(result: ScanResult) -> list[FileSnap]:
    """扫描后复核：对全部快照再次 stat，返回「与快照不一致」的文件清单。

    匹配规则与稳定性检查一致：size 完全相等且 mtime 差 < 1ms 视为稳定。
    """
    unstable: list[FileSnap] = []
    for d in result.directories:
        for snap in d.files:
            try:
                st = Path(snap.path).stat()
            except OSError:
                unstable.append(snap)
                continue
            if st.st_size != snap.size or abs(st.st_mtime - snap.mtime) >= 1e-3:
                unstable.append(snap)
    return unstable
