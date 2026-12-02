"""上传页：配置组 / 上传目录 / ZIP 计数 / 开始上传 / 诊断 / 服务器。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from gui.workers import DiagnoseWorker, LogBridge, UploadManualWorker


class UploadPage(QWidget):
    def __init__(self, run_service, parent=None):
        super().__init__(parent)
        self.run_service = run_service
        self.config = run_service.config
        self.diag_worker: DiagnoseWorker | None = None
        self.upload_worker: UploadManualWorker | None = None
        self.log_bridge = LogBridge()
        self._old_log_cb = None
        self._init_ui()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 12, 4, 4)
        root.setSpacing(10)

        # 配置组
        group_box = QGroupBox("上传配置组")
        g = QGridLayout(group_box)
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(8)
        self.group_combo = QComboBox()
        for grp in self.config.upload.get("groups") or []:
            self.group_combo.addItem(grp.get("name", ""))
        self.project_edit = QLineEdit()
        self.site_edit = QLineEdit()
        self.project_edit.setReadOnly(True)
        self.site_edit.setReadOnly(True)
        self.group_combo.currentIndexChanged.connect(self._on_group_changed)
        g.addWidget(QLabel("配置组"), 0, 0)
        g.addWidget(self.group_combo, 0, 1)
        g.addWidget(QLabel("Project"), 1, 0)
        g.addWidget(self.project_edit, 1, 1)
        g.addWidget(QLabel("Site"), 2, 0)
        g.addWidget(self.site_edit, 2, 1)
        g.setColumnStretch(1, 1)
        root.addWidget(group_box)

        # 上传目录 + ZIP 计数
        dir_box = QGroupBox("上传目录")
        dg = QGridLayout(dir_box)
        dg.setHorizontalSpacing(12)
        dg.setVerticalSpacing(8)
        self.folder_edit = QLineEdit()
        self.folder_edit.setPlaceholderText("选择包含 DATA.zip 的上传目录")
        self.browse_btn = QPushButton("浏览")
        self.browse_btn.clicked.connect(self._on_browse)
        self.file_count_label = QLabel("待上传 ZIP：0")
        self.file_count_label.setStyleSheet("color:#334155; font-weight:700;")
        dg.addWidget(QLabel("目录"), 0, 0)
        dg.addWidget(self.folder_edit, 0, 1)
        dg.addWidget(self.browse_btn, 0, 2)
        dg.addWidget(self.file_count_label, 1, 1)
        dg.setColumnStretch(1, 1)
        root.addWidget(dir_box)

        # SERIN 地址（只读）
        cli_box = QGroupBox("SERIN 地址")
        cli_lay = QHBoxLayout(cli_box)
        self.serin_edit = QLineEdit(str(self.config.upload.get("serin_executable", "")))
        self.serin_edit.setReadOnly(True)
        cli_lay.addWidget(self.serin_edit)
        root.addWidget(cli_box)

        # 操作按钮
        act_lay = QHBoxLayout()
        act_lay.setSpacing(10)
        self.upload_btn = QPushButton("▶  开始上传")
        self.upload_btn.setObjectName("primaryButton")
        self.upload_btn.setMinimumHeight(44)
        self.upload_btn.clicked.connect(self._on_upload)
        self.diag_btn = QPushButton("运行 Diagnose")
        self.diag_btn.clicked.connect(self._on_diagnose)
        self.server_btn = QPushButton("启动 Server 并打开页面")
        self.server_btn.clicked.connect(self._on_server)
        act_lay.addWidget(self.upload_btn, 2)
        act_lay.addWidget(self.diag_btn, 1)
        act_lay.addWidget(self.server_btn, 1)
        root.addLayout(act_lay)

        # 结果
        self.result_label = QLabel("状态：未开始")
        self.result_label.setStyleSheet("color:#475569; font-weight:700;")
        root.addWidget(self.result_label)

        # 日志
        self.log_text = QPlainTextEdit()
        self.log_text.setObjectName("logView")
        self.log_text.setReadOnly(True)
        root.addWidget(self.log_text, 1)
        self.log_bridge.message.connect(self.log_text.appendPlainText)

        self._on_group_changed(0)

    def _on_group_changed(self, index: int) -> None:
        groups = self.config.upload.get("groups") or []
        if 0 <= index < len(groups):
            self.project_edit.setText(groups[index].get("project", ""))
            self.site_edit.setText(groups[index].get("site", ""))
            self.folder_edit.setText(groups[index].get("last_upload_path", ""))
        self._refresh_count()

    def _on_browse(self) -> None:
        start = self.folder_edit.text().strip() or str(self.run_service.work_root)
        d = QFileDialog.getExistingDirectory(self, "选择上传目录（含 ZIP）", start)
        if d:
            self.folder_edit.setText(d)
            self._refresh_count()

    def _refresh_count(self) -> int:
        folder = self.folder_edit.text().strip()
        if not folder or not Path(folder).is_dir():
            self.file_count_label.setText("待上传 ZIP：0（目录无效）")
            return 0
        n = len([p for p in Path(folder).glob("*.zip") if p.is_file()])
        self.file_count_label.setText(f"待上传 ZIP：{n}")
        return n

    def _current_group(self) -> dict:
        groups = self.config.upload.get("groups") or []
        idx = self.group_combo.currentIndex()
        return groups[idx] if 0 <= idx < len(groups) else {}

    def _on_upload(self) -> None:
        if self.upload_worker is not None and self.upload_worker.isRunning():
            QMessageBox.information(self, "正在上传", "上传正在执行，请稍候。")
            return
        folder = self.folder_edit.text().strip()
        if not folder or not Path(folder).is_dir():
            QMessageBox.warning(self, "目录无效", "请选择有效的上传目录。")
            return
        n = self._refresh_count()
        if n <= 0:
            QMessageBox.warning(self, "没有 ZIP", "目录内没有 ZIP 文件。")
            return
        group = self._current_group()
        if not group.get("project") or not group.get("site"):
            QMessageBox.warning(self, "配置不完整", "当前配置组缺少 Project 或 Site。")
            return
        ret = QMessageBox.question(
            self, "确认上传",
            f"即将上传：\n配置组：{group.get('name', '')}\n"
            f"Project：{group.get('project', '')}\nSite：{group.get('site', '')}\n"
            f"目录：{folder}\nZIP 数：{n}\n\n确定？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ret != QMessageBox.Yes:
            return

        self.upload_btn.setEnabled(False)
        self.log_text.clear()
        self.result_label.setText("状态：上传中…")
        self.result_label.setStyleSheet("color:#3B82F6; font-weight:700;")
        self._old_log_cb = self.run_service.log_callback
        self.run_service.log_callback = self.log_bridge.message.emit
        self.upload_worker = UploadManualWorker(self.run_service, folder, group)
        self.upload_worker.finished_signal.connect(self._on_upload_finished)
        self.upload_worker.start()

    def _on_upload_finished(self, ok: bool, msg: str, res: dict) -> None:
        self.upload_btn.setEnabled(True)
        if self._old_log_cb is not None:
            self.run_service.log_callback = self._old_log_cb
            self._old_log_cb = None
        status = res.get("status", "")
        color = {"SUCCEEDED": "#10B981", "UNCONFIRMED": "#8B5CF6"}.get(status, "#EF4444")
        self.result_label.setText(f"状态：{msg}")
        self.result_label.setStyleSheet(f"color:{color}; font-weight:800;")
        if ok:
            QMessageBox.information(self, "上传完成", msg)
        else:
            QMessageBox.warning(self, "上传未完成", msg)

    def _on_diagnose(self) -> None:
        if self.diag_worker is not None and self.diag_worker.isRunning():
            return
        self.diag_btn.setEnabled(False)
        self.log_text.appendPlainText("开始诊断...")
        self.diag_worker = DiagnoseWorker(self.run_service)
        self.diag_worker.log_signal.connect(self.log_text.appendPlainText)
        self.diag_worker.finished_signal.connect(self._on_diag_finished)
        self.diag_worker.start()

    def _on_diag_finished(self, ok: bool, missing: str) -> None:
        self.diag_btn.setEnabled(True)
        if ok:
            self.log_text.appendPlainText("✓ Diagnose 四项全部通过。")
        else:
            self.log_text.appendPlainText(f"✗ Diagnose 未通过，缺失：{missing}")

    def _on_server(self) -> None:
        url = str(self.config.upload.get("server_url", "http://localhost:8080")).strip()
        QDesktopServices.openUrl(QUrl(url))
        self.log_text.appendPlainText(f"已请求打开：{url}")
