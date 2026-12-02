"""serin 进程调用 + 输出解析（迁移自 serin_uploader_v2.py，业务规则不得改动）。

- 上传命令固定：serin send -p <Project> -s <Site> -d <目录>。
- 成功判定：exit=0 + "Upload finished successfully." + failed=0 + uploaded==本地ZIP数 + 无 ERROR。
- 缺陷 #7 修复：ERROR 关键字收紧为行首/带方括号的 ERROR/FATAL 标记。
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SUCCESS_PHRASE = "Upload finished successfully."

# 行首/带方括号的 ERROR/FATAL（收紧，避免被文件名/URL 误触发）
ERROR_PATTERN = re.compile(r"(?m)^\s*\[?(?:ERROR|FATAL)\]?\b")


def build_send_args(project: str, site: str, directory: str | Path) -> list[str]:
    return ["send", "-p", project, "-s", site, "-d", str(directory)]


def build_diagnose_args() -> list[str]:
    return ["diagnose"]


def build_server_start_args() -> list[str]:
    return ["server", "start"]


def _last_int(text: str, patterns: list[str]) -> int | None:
    values: list[str] = []
    for p in patterns:
        values.extend(re.findall(p, text, flags=re.IGNORECASE))
    if not values:
        return None
    try:
        return int(values[-1])
    except ValueError:
        return None


def _last_text(text: str, patterns: list[str]) -> str | None:
    values: list[str] = []
    for p in patterns:
        values.extend(re.findall(p, text, flags=re.IGNORECASE))
    return values[-1].strip() if values else None


@dataclass
class UploadParse:
    uploaded: int | None = None
    failed: int | None = None
    data_amount: str | None = None
    total_time: str | None = None
    speed: str | None = None
    success_phrase: bool = False
    has_error: bool = False
    count_match: bool = False
    failed_zero: bool = False
    level: str = "error"          # success / warning / error
    status: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


def parse_upload_output(text: str, local_zip_count: int) -> UploadParse:
    """解析 serin send 输出，判定成功/部分成功/失败。"""
    uploaded = _last_int(text, [r"Total files uploaded:\s*(\d+)", r"Files uploaded:\s*(\d+)"])
    failed = _last_int(
        text,
        [r"Total files failed to upload:\s*(\d+)", r"Files failed to upload:\s*(\d+)"],
    )
    data_amount = _last_text(text, [r"Total data amount uploaded:\s*([^\r\n]+)",
                                    r"Data amount uploaded:\s*([^\r\n]+)"])
    total_time = _last_text(text, [r"Total time:\s*([^\r\n]+)"])
    speed = _last_text(text, [r"Average data throughput[^:]*:\s*([^\r\n]+)"])

    success_phrase = bool(re.search(re.escape(SUCCESS_PHRASE), text, flags=re.IGNORECASE))
    has_error = bool(ERROR_PATTERN.search(text))
    count_match = uploaded is not None and uploaded == local_zip_count
    failed_zero = failed == 0 if failed is not None else False

    r = UploadParse(
        uploaded=uploaded, failed=failed, data_amount=data_amount,
        total_time=total_time, speed=speed,
        success_phrase=success_phrase, has_error=has_error,
        count_match=count_match, failed_zero=failed_zero,
    )

    if success_phrase and failed_zero and count_match and not has_error:
        r.level = "success"
        r.status = "✓ 上传成功"
    elif uploaded is not None and uploaded > 0 and (failed is None or failed > 0 or not count_match):
        r.level = "warning"
        r.status = "⚠ 上传完成，但存在异常/数量不一致"
    else:
        r.level = "error"
        r.status = "✗ 上传失败或无法确认成功"
    return r


@dataclass
class ProcessResult:
    exit_code: int
    stdout: str
    stderr: str = ""
    timed_out: bool = False


def run_serin(executable: str, args: list[str], timeout_seconds: int = 1800) -> ProcessResult:
    """同步调用 serin（带超时）。超时抛 TimeoutExpired（由上层判定 FAILED）。

    GUI 层可替换为 QProcess 异步版；本函数供 core 层与自动模式（QThread 内）使用。
    """
    if not executable:
        raise ValueError("serin_executable 为空")
    exe = Path(executable)
    if not exe.exists():
        raise FileNotFoundError(f"serin 可执行文件不存在：{exe}")
    try:
        proc = subprocess.run(
            [str(exe), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
        )
        return ProcessResult(exit_code=proc.returncode, stdout=proc.stdout, stderr=proc.stderr)
    except subprocess.TimeoutExpired as e:
        return ProcessResult(
            exit_code=-1,
            stdout=(e.stdout or b"").decode("utf-8", errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or ""),
            stderr="TIMEOUT",
            timed_out=True,
        )
