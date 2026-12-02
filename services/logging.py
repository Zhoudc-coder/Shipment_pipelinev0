"""run.jsonl（结构化）+ run.log（人类可读）日志。禁止 print 作为业务日志。"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path


class RunLogger:
    """每次 run 的日志：run.jsonl 每行一个 JSON 事件；run.log 人类可读。

    callback 用于把日志实时桥接到界面（可选）。
    """

    def __init__(self, run_dir: Path, callback=None):
        run_dir.mkdir(parents=True, exist_ok=True)
        self.jsonl_path = run_dir / "run.jsonl"
        self.log_path = run_dir / "run.log"
        self._callback = callback
        self._jsonl = open(self.jsonl_path, "a", encoding="utf-8")
        self._log = open(self.log_path, "a", encoding="utf-8")

    def emit(self, level: str, message: str, **extra) -> None:
        ts = datetime.now().isoformat(timespec="seconds")
        event = {"ts": ts, "level": level, "message": message, **extra}
        self._jsonl.write(json.dumps(event, ensure_ascii=False) + "\n")
        self._jsonl.flush()
        self._log.write(f"[{ts}] [{level}] {message}\n")
        self._log.flush()
        if self._callback is not None:
            try:
                self._callback(f"[{level}] {message}")
            except Exception:  # noqa: BLE001 - 界面回调失败不应影响业务
                pass

    def info(self, message: str, **extra) -> None:
        self.emit("INFO", message, **extra)

    def warning(self, message: str, **extra) -> None:
        self.emit("WARNING", message, **extra)

    def error(self, message: str, **extra) -> None:
        self.emit("ERROR", message, **extra)

    def close(self) -> None:
        try:
            self._jsonl.close()
            self._log.close()
        except OSError:
            pass
