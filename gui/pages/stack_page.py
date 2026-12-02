"""堆叠页：手动模式（输入文件/Build/Config/BatchID日期 + 执行堆叠）。"""
from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QDateEdit, QFileDialog, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from core.manifest import save_manifest
from core.models import Artifact, Manifest
from gui.workers import LogBridge, StageWorker


class StackPage(QWidget):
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

        box = QGroupBox("堆叠（手动模式）")
        grid = QGridLayout(box)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)

        self.input_edit = QLineEdit()
        self.input_edit.setPlaceholderText("留空则使用本次合并产物")
        self.browse_btn = QPushButton("选择文件")
        self.browse_btn.clicked.connect(self._on_browse)
        in_lay = QHBoxLayout()
        in_lay.addWidget(self.input_edit, 1)
        in_lay.addWidget(self.browse_btn)

        self.build_edit = QLineEdit(self.config.get("stack", "last_build", "RAMP"))
        self.config_edit = QLineEdit(self.config.get("stack", "last_config", "AH-AMP1-A2-CSV18"))
        self.batch_date = QDateEdit()
        self.batch_date.setCalendarPopup(True)
        self.batch_date.setDisplayFormat("yyyy-MM-dd")
        self.batch_date.setDate(QDate.currentDate())

        self.vendor_edit = QLineEdit(str(self.config.get("stack", "vendor_site_code", "")))
        self.target_edit = QLineEdit(str(self.config.get("stack", "target_site_code", "")))
        self.station_edit = QLineEdit(str(self.config.get("stack", "station_type", "")))
        for e in (self.vendor_edit, self.target_edit, self.station_edit):
            e.setReadOnly(True)

        grid.addWidget(QLabel("输入文件"), 0, 0)
        grid.addLayout(in_lay, 0, 1)
        grid.addWidget(QLabel("Build"), 1, 0)
        grid.addWidget(self.build_edit, 1, 1)
        grid.addWidget(QLabel("Config"), 2, 0)
        grid.addWidget(self.config_edit, 2, 1)
        grid.addWidget(QLabel("BatchID 日期"), 3, 0)
        grid.addWidget(self.batch_date, 3, 1)
        grid.addWidget(QLabel("VendorSiteCode"), 4, 0)
        grid.addWidget(self.vendor_edit, 4, 1)
        grid.addWidget(QLabel("TargetSiteCode"), 5, 0)
        grid.addWidget(self.target_edit, 5, 1)
        grid.addWidget(QLabel("StationType"), 6, 0)
        grid.addWidget(self.station_edit, 6, 1)
        grid.setColumnStretch(1, 1)
        root.addWidget(box)

        self.run_btn = QPushButton("▶  执行堆叠（本阶段）")
        self.run_btn.setObjectName("primaryButton")
        self.run_btn.setMinimumHeight(40)
        self.run_btn.clicked.connect(self._on_run)
        root.addWidget(self.run_btn)

        self.log_text = QPlainTextEdit()
        self.log_text.setObjectName("logView")
        self.log_text.setReadOnly(True)
        root.addWidget(self.log_text, 1)
        self.log_bridge.message.connect(self.log_text.appendPlainText)

    def _on_browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择汇总 CSV", "", "CSV (*.csv)")
        if path:
            self.input_edit.setText(path)

    def _on_run(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.information(self, "正在运行", "堆叠正在执行，请稍候。")
            return
        try:
            self.ctx = self.run_service.create_run("manual", ui_params={
                "build": self.build_edit.text().strip(),
                "config": self.config_edit.text().strip(),
                "batch_date": self.batch_date.date().toString("yyyy-MM-dd"),
            })
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "启动失败", str(exc))
            return

        # 手动指定输入文件 → 复制到 01_merge 并写 manifest（作为上游依据）
        input_file = self.input_edit.text().strip()
        if input_file:
            if not Path(input_file).exists():
                QMessageBox.warning(self, "输入错误", f"输入文件不存在：{input_file}")
                return
            self._prepare_merge_manifest(self.ctx, Path(input_file))

        self.run_btn.setEnabled(False)
        self.log_text.clear()
        self._old_log_cb = self.run_service.log_callback
        self.run_service.log_callback = self.log_bridge.message.emit
        self.worker = StageWorker(self.ctx.stage_handlers["stack"], "stack")
        self.worker.log_signal.connect(self.log_text.appendPlainText)
        self.worker.finished_signal.connect(self._on_finished)
        self.worker.start()

    def _prepare_merge_manifest(self, ctx, input_file: Path) -> None:
        merge_dir = ctx.work_dir / "01_merge"
        merged = merge_dir / input_file.name
        shutil.copy2(input_file, merged)
        m = Manifest(
            schema_version=1, run_id=ctx.run_id, batch_id=ctx.batch_id, stage="merge",
            outputs=[Artifact(path=str(merged.relative_to(ctx.work_dir)), role="data",
                              bytes=merged.stat().st_size)])
        save_manifest(m, merge_dir)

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
            QMessageBox.information(self, "完成", "堆叠阶段完成。")
        else:
            QMessageBox.warning(self, "未完成", msg)
