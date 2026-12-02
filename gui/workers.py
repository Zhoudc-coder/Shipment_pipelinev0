"""所有 QThread（只做调用与信号，不放业务逻辑）。"""
from __future__ import annotations

from PySide6.QtCore import QObject, QThread, Signal

from core.models import StageStatus
from core.pipeline.stage_info import extract_stage_info


class LogBridge(QObject):
    """把后台线程的日志转发到 GUI 主线程（Qt Signal 跨线程安全）。"""

    message = Signal(str)


class PipelineWorker(QThread):
    """在后台线程执行四阶段流水线（自动/手动）。"""

    log_signal = Signal(str)
    stage_signal = Signal(str, str, object)  # (stage, status, info dict)
    finished_signal = Signal(bool, str)      # (全部成功?, 消息)

    def __init__(self, run_service, ctx, start_stage: str = "merge"):
        super().__init__()
        self.run_service = run_service
        self.ctx = ctx
        self.start_stage = start_stage

    def run(self) -> None:
        try:
            results = self.run_service.run(self.ctx, self.start_stage)
            for r in results:
                info = extract_stage_info(r.stage, r.manifest)
                self.stage_signal.emit(r.stage, r.status.value, info)
                if r.error:
                    self.log_signal.emit(f"[{r.stage}] {r.status.value}: {r.error}")
            ok = all(r.status in (StageStatus.SUCCEEDED, StageStatus.SKIPPED) for r in results)
            self.finished_signal.emit(ok, "流水线完成" if ok else "流水线存在失败阶段")
        except Exception as exc:  # noqa: BLE001 - 异常必须回传界面，不得吞
            self.finished_signal.emit(False, f"流水线异常：{exc}")


class DiagnoseWorker(QThread):
    """后台执行 serin diagnose。"""

    log_signal = Signal(str)
    finished_signal = Signal(bool, str)  # (是否四项通过, 缺失项文本)

    def __init__(self, run_service):
        super().__init__()
        self.run_service = run_service

    def run(self) -> None:
        try:
            ok, missing = self.run_service._run_diagnose(self._log)
            self.finished_signal.emit(ok, "、".join(missing) if missing else "")
        except Exception as exc:  # noqa: BLE001
            self.finished_signal.emit(False, str(exc))

    def _log(self, msg: str) -> None:
        self.log_signal.emit(msg)


class StageWorker(QThread):
    """后台执行单个阶段（手动模式分步）。"""

    log_signal = Signal(str)
    finished_signal = Signal(bool, str)  # (成功?, 消息/错误)

    def __init__(self, handler, stage: str):
        super().__init__()
        self.handler = handler
        self.stage = stage

    def run(self) -> None:
        try:
            r = self.handler(self.stage)
            if r.error:
                self.log_signal.emit(f"[{self.stage}] {r.status.value}: {r.error}")
            self.finished_signal.emit(
                r.status in (StageStatus.SUCCEEDED, StageStatus.SKIPPED),
                r.error or f"{self.stage} 完成：{r.status.value}")
        except Exception as exc:  # noqa: BLE001
            self.finished_signal.emit(False, str(exc))


class UploadManualWorker(QThread):
    """手动上传：目录内 ZIP → serin send → _success 二次确认 → 台账。"""

    log_signal = Signal(str)
    finished_signal = Signal(bool, str, object)  # (ok, message, result dict)

    def __init__(self, run_service, directory: str, group: dict):
        super().__init__()
        self.run_service = run_service
        self.directory = directory
        self.group = group

    def run(self) -> None:
        try:
            res = self.run_service.upload_manual(self.directory, self.group)
            if res.get("error"):
                msg = res["error"]
            else:
                msg = (f"上传结果：{res.get('status')}（本地 {res.get('local_count')} 个，"
                       f"_success 命中 {len(res.get('archived', []))} 个）")
            self.finished_signal.emit(bool(res.get("ok")), msg, res)
        except Exception as exc:  # noqa: BLE001
            self.finished_signal.emit(False, str(exc), {})
