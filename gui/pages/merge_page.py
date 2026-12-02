"""合并页：手动模式（源目录/设备/时间范围/前缀 + 执行合并）。"""
from __future__ import annotations

from PySide6.QtCore import QDateTime
from PySide6.QtWidgets import (
    QDateTimeEdit, QGridLayout, QGroupBox, QLabel, QLineEdit, QMessageBox,
    QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from gui.workers import LogBridge, StageWorker


class MergePage(QWidget):
    def __init__(self, run_service, parent=None):
        super().__init__(parent)
        self.run_service = run_service
        self.config = run_service.config
        self.ctx = None
        self.worker: StageWorker | None = None
        self.log_bridge = LogBridge()
        self._old_log_cb = None
        self._init_ui()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 12, 4, 4)
        root.setSpacing(12)

        box = QGroupBox("合并（手动模式）")
        grid = QGridLayout(box)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        self.source_dir = QLineEdit(str(self.config.get("merge", "source_dir", "")))
        self.source_dir.setReadOnly(True)
        self.subdirs = QLineEdit("、".join(self.config.get("merge", "source_subdirs", [])))
        self.subdirs.setReadOnly(True)
        self.prefix = QLineEdit("汇总文件")
        self.start_edit = QDateTimeEdit()
        self.start_edit.setCalendarPopup(True)
        self.start_edit.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.start_edit.setDateTime(QDateTime.currentDateTime().addDays(-1))
        self.end_edit = QDateTimeEdit()
        self.end_edit.setCalendarPopup(True)
        self.end_edit.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.end_edit.setDateTime(QDateTime.currentDateTime())

        grid.addWidget(QLabel("源数据根目录"), 0, 0)
        grid.addWidget(self.source_dir, 0, 1)
        grid.addWidget(QLabel("设备子目录"), 1, 0)
        grid.addWidget(self.subdirs, 1, 1)
        grid.addWidget(QLabel("上传开始时间"), 2, 0)
        grid.addWidget(self.start_edit, 2, 1)
        grid.addWidget(QLabel("上传结束时间"), 3, 0)
        grid.addWidget(self.end_edit, 3, 1)
        grid.addWidget(QLabel("输出前缀"), 4, 0)
        grid.addWidget(self.prefix, 4, 1)
        grid.setColumnStretch(1, 1)
        root.addWidget(box)

        self.run_btn = QPushButton("▶  执行合并（本阶段）")
        self.run_btn.setObjectName("primaryButton")
        self.run_btn.setMinimumHeight(44)
        self.run_btn.clicked.connect(self._on_run)
        root.addWidget(self.run_btn)

        self.log_text = QPlainTextEdit()
        self.log_text.setObjectName("logView")
        self.log_text.setReadOnly(True)
        root.addWidget(self.log_text, 1)
        self.log_bridge.message.connect(self.log_text.appendPlainText)

    def _on_run(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.information(self, "正在运行", "合并正在执行，请稍候。")
            return
        start = self.start_edit.dateTime().toString("yyyy-MM-dd HH:mm")
        end = self.end_edit.dateTime().toString("yyyy-MM-dd HH:mm")
        if start >= end:
            QMessageBox.warning(self, "时间范围错误", "开始时间必须早于结束时间")
            return
        try:
            self.ctx = self.run_service.create_run(
                "manual", manual_range=(start, end),
                ui_params={"prefix": self.prefix.text().strip() or "汇总文件"})
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "启动失败", str(exc))
            return
        self.run_btn.setEnabled(False)
        self.log_text.clear()
        self._old_log_cb = self.run_service.log_callback
        self.run_service.log_callback = self.log_bridge.message.emit
        self.worker = StageWorker(self.ctx.stage_handlers["merge"], "merge")
        self.worker.log_signal.connect(self.log_text.appendPlainText)
        self.worker.finished_signal.connect(self._on_finished)
        self.worker.start()

    def _on_finished(self, ok: bool, msg: str) -> None:
        self.run_btn.setEnabled(True)
        self.log_text.appendPlainText(msg)
        if self._old_log_cb is not None:
            self.run_service.log_callback = self._old_log_cb
            self._old_log_cb = None
        if self.ctx is not None:
            try:
                self.ctx.logger.close()
            except Exception:
                pass
        if ok:
            QMessageBox.information(self, "完成", "合并阶段完成。")
        else:
            QMessageBox.warning(self, "未完成", msg)
