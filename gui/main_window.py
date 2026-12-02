"""主窗口：Tab 与标题平行 + 右上角运行模式 + 流水线（整合参数 + 阶段卡片）。

自动模式：Tab = 流水线 / 数据库 / 设置
手动模式：Tab = 流水线 / 合并 / 堆叠 / 上传 / 数据库 / 设置
"""
from __future__ import annotations

import getpass
import socket
import uuid
from pathlib import Path

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QApplication, QDateEdit, QFileDialog, QFrame, QGridLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton,
    QRadioButton, QStackedWidget, QTabBar, QTextEdit, QVBoxLayout, QWidget,
)

from services.run_service import RunService
from gui.style import STAGE_META, STAGE_NAMES
from gui.workers import LogBridge, PipelineWorker
from gui.pages.database_page import DatabasePage
from gui.pages.settings_page import SettingsPage
from gui.pages.upload_page import UploadPage
from gui.pages.merge_page import MergePage
from gui.pages.stack_page import StackPage


def _default_device_id() -> str:
    try:
        hostname = socket.gethostname()
    except Exception:
        hostname = "UNKNOWN"
    mac = f"{uuid.getnode():012x}".upper()
    return f"{hostname}_{mac}"


class MainWindow(QMainWindow):
    def __init__(self, config, work_root: Path):
        super().__init__()
        self.config = config
        self.work_root = Path(work_root)
        self.device_id = _default_device_id()
        self.current_user = self._get_user()
        self.log_bridge = LogBridge()
        self.run_service = RunService(
            config, work_root, device_id=self.device_id, current_user=self.current_user,
            log_callback=self.log_bridge.message.emit)
        self.worker: PipelineWorker | None = None
        self.ctx = None
        self.current_mode = self.config.get("pipeline", "default_mode", "auto")

        self.setWindowTitle("出货数据一体化处理工具")
        self.resize(1180, 880)
        self.setMinimumSize(1000, 720)
        self._init_ui()
        self._center_window()

    def _center_window(self) -> None:
        """启动时把窗口移到屏幕可用区域中央。"""
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        frame = self.frameGeometry()
        frame.moveCenter(available.center())
        self.move(frame.topLeft())

    def _get_user(self) -> str:
        try:
            return getpass.getuser() or ""
        except Exception:
            return ""

    @staticmethod
    def _alabel(text: str) -> QLabel:
        """右对齐标签，紧挨右侧输入框，减少标签右侧空白。"""
        lab = QLabel(text)
        lab.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        return lab

    # ---- 顶部 + Tab + 内容 ----
    def _init_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(24, 12, 24, 12)
        root.setSpacing(8)

        # 顶部一行：大标题 + Tab 标签（与标题平行、略低）+ 运行模式
        top = QHBoxLayout()
        top.setSpacing(16)
        brand_col = QVBoxLayout()
        brand_col.setSpacing(2)
        title = QLabel("出货数据一体化处理工具")
        title.setObjectName("brandTitle")
        subtitle = QLabel("合并 · 堆叠 · 打包 · 上传  一体化流水线")
        subtitle.setObjectName("brandSubTitle")
        brand_col.addWidget(title)
        brand_col.addWidget(subtitle)
        top.addLayout(brand_col)
        top.addStretch(1)

        self.tab_bar = QTabBar()
        self.tab_bar.setExpanding(False)
        top.addWidget(self.tab_bar, 0, Qt.AlignBottom)
        top.addStretch(1)

        mode_wrap = QHBoxLayout()
        mode_wrap.setSpacing(12)
        mode_lab = QLabel("运行模式：")
        mode_lab.setStyleSheet("color:#64748B; font-weight:600;")
        self.auto_radio = QRadioButton("自动模式")
        self.manual_radio = QRadioButton("手动模式")
        self.auto_radio.setChecked(self.current_mode == "auto")
        self.manual_radio.setChecked(self.current_mode != "auto")
        self.auto_radio.toggled.connect(self._on_mode_toggled)
        mode_wrap.addWidget(mode_lab)
        mode_wrap.addWidget(self.auto_radio)
        mode_wrap.addWidget(self.manual_radio)
        top.addLayout(mode_wrap)
        root.addLayout(top)

        # 内容区
        self.stack = QStackedWidget()
        self.tab_bar.currentChanged.connect(self.stack.setCurrentIndex)
        root.addWidget(self.stack, 1)

        self.pipeline_page = self._build_pipeline_page()
        self._rebuild_tabs()

    def _rebuild_tabs(self, index: int = 0) -> None:
        self.tab_bar.blockSignals(True)
        while self.tab_bar.count():
            self.tab_bar.removeTab(0)
        while self.stack.count():
            w = self.stack.widget(0)
            self.stack.removeWidget(w)
            if w is not self.pipeline_page:
                w.deleteLater()

        self.tab_bar.addTab("流水线")
        self.stack.addWidget(self.pipeline_page)
        if self.current_mode == "manual":
            self.tab_bar.addTab("合并")
            self.stack.addWidget(MergePage(self.run_service))
            self.tab_bar.addTab("堆叠")
            self.stack.addWidget(StackPage(self.run_service))
            self.tab_bar.addTab("上传")
            self.stack.addWidget(UploadPage(self.run_service))
        self.tab_bar.addTab("数据库")
        self.stack.addWidget(DatabasePage(self.run_service))
        program_dir = Path(self.config.source_path).parent if self.config.source_path else self.work_root
        self.tab_bar.addTab("设置")
        self.stack.addWidget(SettingsPage(self.config, program_dir))

        self.tab_bar.blockSignals(False)
        idx = min(index, self.tab_bar.count() - 1)
        self.tab_bar.setCurrentIndex(idx)
        self.stack.setCurrentIndex(idx)

    def _on_mode_toggled(self, checked: bool) -> None:
        mode = "auto" if checked else "manual"
        if mode == self.current_mode:
            return
        self.current_mode = mode
        self._rebuild_tabs(0)

    # ---- 流水线页 ----
    def _build_pipeline_page(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(4, 8, 4, 4)
        root.setSpacing(10)

        # 合并参数 + 堆叠参数（横向两列）
        params_row = QHBoxLayout()
        params_row.setSpacing(12)

        merge_box = QGroupBox("合并参数")
        mg = QGridLayout(merge_box)
        mg.setHorizontalSpacing(12)
        mg.setVerticalSpacing(8)
        self.source_dir = QLineEdit(str(self.config.get("merge", "source_dir", "")))
        self.source_dir.setReadOnly(True)
        self.start_time_edit = QLineEdit("—")
        self.start_time_edit.setReadOnly(True)
        self.start_time_edit.setToolTip("自动合并的起始时间（运行后显示真实值）")
        self.end_time_edit = QLineEdit("—")
        self.end_time_edit.setReadOnly(True)
        self.end_time_edit.setToolTip("自动合并的结束时间（运行后显示真实值）")
        self.prefix = QLineEdit("汇总文件")
        self.output_dir = QLineEdit(str(self.config.get("merge", "output_dir", "") or ""))
        self.output_dir.setPlaceholderText("留空则使用运行目录（runs/…/01_merge）")
        out_browse = QPushButton("浏览")
        out_browse.setFixedWidth(64)
        out_browse.clicked.connect(self._on_browse_output)
        out_row = QHBoxLayout()
        out_row.setContentsMargins(0, 0, 0, 0)
        out_row.addWidget(self.output_dir, 1)
        out_row.addWidget(out_browse)
        mg.addWidget(self._alabel("源数据根目录"), 0, 0)
        mg.addWidget(self.source_dir, 0, 1, 1, 3)
        mg.addWidget(self._alabel("起始时间"), 1, 0)
        mg.addWidget(self.start_time_edit, 1, 1, 1, 3)
        mg.addWidget(self._alabel("结束时间"), 2, 0)
        mg.addWidget(self.end_time_edit, 2, 1, 1, 3)
        mg.addWidget(self._alabel("输出前缀"), 3, 0)
        mg.addWidget(self.prefix, 3, 1, 1, 3)
        mg.addWidget(self._alabel("输出文件存放路径"), 4, 0)
        mg.addLayout(out_row, 4, 1, 1, 3)
        mg.setColumnStretch(1, 1)
        mg.setColumnStretch(2, 1)
        mg.setColumnStretch(3, 1)
        params_row.addWidget(merge_box, 1)

        stack_box = QGroupBox("堆叠参数")
        sg = QGridLayout(stack_box)
        sg.setHorizontalSpacing(12)
        sg.setVerticalSpacing(8)
        self.build_edit = QLineEdit(str(self.config.get("stack", "last_build", "RAMP")))
        self.config_edit = QLineEdit(str(self.config.get("stack", "last_config", "AH-AMP1-A2-CSV18")))
        self.batch_date = QDateEdit()
        self.batch_date.setCalendarPopup(True)
        self.batch_date.setDisplayFormat("yyyy-MM-dd")
        self.batch_date.setDate(QDate.currentDate())
        self.vendor_edit = QLineEdit(str(self.config.get("stack", "vendor_site_code", "")))
        self.target_edit = QLineEdit(str(self.config.get("stack", "target_site_code", "")))
        self.station_edit = QLineEdit(str(self.config.get("stack", "station_type", "")))
        for e in (self.vendor_edit, self.target_edit, self.station_edit):
            e.setReadOnly(True)
        sg.addWidget(self._alabel("Build"), 0, 0)
        sg.addWidget(self.build_edit, 0, 1, 1, 3)
        sg.addWidget(self._alabel("Config"), 1, 0)
        sg.addWidget(self.config_edit, 1, 1, 1, 3)
        sg.addWidget(self._alabel("BatchID 日期"), 2, 0)
        sg.addWidget(self.batch_date, 2, 1, 1, 3)
        sg.addWidget(self._alabel("VendorSiteCode"), 3, 0)
        sg.addWidget(self.vendor_edit, 3, 1)
        sg.addWidget(self._alabel("TargetSiteCode"), 3, 2)
        sg.addWidget(self.target_edit, 3, 3)
        sg.addWidget(self._alabel("StationType"), 4, 0)
        sg.addWidget(self.station_edit, 4, 1, 1, 3)
        sg.setColumnStretch(0, 0)
        sg.setColumnStretch(1, 1)
        sg.setColumnStretch(2, 0)
        sg.setColumnStretch(3, 1)
        params_row.addWidget(stack_box, 1)
        root.addLayout(params_row)

        # 上传参数（整行，高度紧凑：一行输入框多一点）
        upload_box = QGroupBox("上传参数")
        upload_box.setObjectName("compactBox")
        ug = QGridLayout(upload_box)
        ug.setHorizontalSpacing(12)
        ug.setVerticalSpacing(6)
        groups = self.config.upload.get("groups") or []
        cur_name = self.config.upload.get("last_group", "")
        cur_group = next((g for g in groups if g.get("name") == cur_name),
                         groups[0] if groups else {"name": "", "project": "", "site": ""})
        self.upload_group_edit = QLineEdit(cur_group.get("name", ""))
        self.upload_project_edit = QLineEdit(cur_group.get("project", ""))
        self.upload_site_edit = QLineEdit(cur_group.get("site", ""))
        for e in (self.upload_group_edit, self.upload_project_edit, self.upload_site_edit):
            e.setReadOnly(True)
        ug.addWidget(self._alabel("配置组"), 0, 0)
        ug.addWidget(self.upload_group_edit, 0, 1)
        ug.addWidget(self._alabel("Project"), 0, 2)
        ug.addWidget(self.upload_project_edit, 0, 3)
        ug.addWidget(self._alabel("Site"), 0, 4)
        ug.addWidget(self.upload_site_edit, 0, 5)
        ug.setColumnStretch(0, 0)
        ug.setColumnStretch(1, 1)
        ug.setColumnStretch(2, 0)
        ug.setColumnStretch(3, 1)
        ug.setColumnStretch(4, 0)
        ug.setColumnStretch(5, 1)
        root.addWidget(upload_box)

        # 一键运行（独占一行，保持原样式）
        self.run_btn = QPushButton("▶  一键运行（合并 → 堆叠 → 打包 → 上传）")
        self.run_btn.setObjectName("primaryButton")
        self.run_btn.setMinimumHeight(52)
        self.run_btn.clicked.connect(self._on_run_clicked)
        root.addWidget(self.run_btn)

        # 阶段卡片：合并独占一行；堆叠占半行；打包/上传各四分之一
        grid = QGridLayout()
        grid.setSpacing(10)
        self.stage_cards: dict[str, dict] = {}
        for i, s in enumerate(("merge", "stack", "pack", "upload")):
            card = QFrame()
            card.setObjectName("stageCard")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(16, 10, 16, 10)
            cl.setSpacing(4)
            head = QHBoxLayout()
            name = QLabel(f"{'①②③④'[i]}  {STAGE_NAMES[s]}")
            name.setObjectName("stageName")
            status = QLabel()
            status.setObjectName("stageStatus")
            head.addWidget(name)
            head.addStretch(1)
            head.addWidget(status)
            cl.addLayout(head)
            detail = QLabel("")
            detail.setObjectName("stageDetail")
            detail.setWordWrap(True)
            cl.addWidget(detail)
            self.stage_cards[s] = {"card": card, "status": status, "detail": detail}
            self._set_stage_ui(s, "PENDING")
        grid.addWidget(self.stage_cards["merge"]["card"], 0, 0, 1, 4)
        grid.addWidget(self.stage_cards["stack"]["card"], 1, 0, 1, 2)
        grid.addWidget(self.stage_cards["pack"]["card"], 1, 2, 1, 1)
        grid.addWidget(self.stage_cards["upload"]["card"], 1, 3, 1, 1)
        for c in range(4):
            grid.setColumnStretch(c, 1)
        root.addLayout(grid)

        # 日志
        log_label = QLabel("运行日志")
        log_label.setStyleSheet("font-weight:700; color:#334155;")
        root.addWidget(log_label)
        self.log_text = QTextEdit()
        self.log_text.setObjectName("logView")
        self.log_text.setReadOnly(True)
        root.addWidget(self.log_text, 1)
        self.log_bridge.message.connect(self._append_log)

        return page

    def _set_stage_ui(self, stage: str, status: str, info: dict | None = None) -> None:
        icon, color, text = STAGE_META.get(status, STAGE_META["PENDING"])
        card = self.stage_cards[stage]
        card["status"].setText(f"{icon}  {text}")
        card["status"].setStyleSheet(
            f"font-size:12px; font-weight:700; color:{color};"
            f"background:{color}1A; border-radius:8px; padding:3px 10px;")
        card["card"].setStyleSheet(
            f"QFrame#stageCard {{ background:white; border-radius:12px;"
            f"border:1px solid {'#E3E8F0' if status in ('PENDING', 'SUCCEEDED') else color}; }}")

        if info:
            lines = self._stage_detail_lines(stage, info)
            card["detail"].setText("\n".join(lines))
        elif status == "PENDING":
            card["detail"].setText("")

    def _stage_detail_lines(self, stage: str, info: dict) -> list[str]:
        if stage == "merge":
            start = info.get("start") or "-"
            end = info.get("end") or "-"
            return [
                f"时间：{start}  ~  {end}",
                f"汇总文件：{info.get('output') or '-'}",
                f"文件数：{info.get('files', 0)}    SN 数：{info.get('sn', 0)}",
            ]
        if stage == "stack":
            return [
                f"原始文件：{info.get('input') or '-'}",
                f"生成文件：{info.get('output') or '-'}",
                f"堆叠行数：{info.get('rows', 0)}",
            ]
        if stage == "pack":
            return [
                f"ZIP：{info.get('output') or '-'}",
                f"大小：{info.get('bytes', 0)} 字节",
            ]
        if stage == "upload":
            return [
                f"已上传：{info.get('uploaded')}    失败：{info.get('failed')}",
            ]
        return []

    # ---- 交互 ----
    def _on_browse_output(self) -> None:
        start = self.output_dir.text().strip() or str(self.work_root)
        d = QFileDialog.getExistingDirectory(self, "选择汇总文件存放路径", start)
        if d:
            self.output_dir.setText(d)

    def _ui_params(self) -> dict:
        return {
            "prefix": self.prefix.text().strip() or "汇总文件",
            "output_dir": self.output_dir.text().strip(),
            "build": self.build_edit.text().strip(),
            "config": self.config_edit.text().strip(),
            "batch_date": self.batch_date.date().toString("yyyy-MM-dd"),
        }

    def _on_run_clicked(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.information(self, "正在运行", "流水线正在运行，请勿重复点击。")
            return
        if not self.build_edit.text().strip() or not self.config_edit.text().strip():
            QMessageBox.warning(self, "输入不完整", "请填写 Build 与 Config。")
            return
        try:
            self.ctx = self.run_service.create_run("auto", ui_params=self._ui_params())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "启动失败", str(exc))
            return

        self.run_btn.setEnabled(False)
        self.start_time_edit.setText("—")
        self.end_time_edit.setText("—")
        for s in self.stage_cards:
            self._set_stage_ui(s, "PENDING")
        self.worker = PipelineWorker(self.run_service, self.ctx, "merge")
        self.worker.stage_signal.connect(self._on_stage)
        self.worker.log_signal.connect(self._append_log)
        self.worker.finished_signal.connect(self._on_finished)
        self.worker.start()

    def _on_stage(self, stage: str, status: str, info: dict) -> None:
        self._set_stage_ui(stage, status, info)
        # 合并完成后回填真实起止时间
        if stage == "merge" and info:
            if info.get("start"):
                self.start_time_edit.setText(info["start"])
            if info.get("end"):
                self.end_time_edit.setText(info["end"])

    def _append_log(self, msg: str) -> None:
        self.log_text.append(msg)

    def _on_finished(self, ok: bool, msg: str) -> None:
        self.run_btn.setEnabled(True)
        self._append_log(msg)
        if ok:
            QMessageBox.information(self, "完成", "流水线执行完成。")
        else:
            QMessageBox.warning(self, "未完成", msg)

    # ---- 退出保护 ----
    def closeEvent(self, event) -> None:
        if self.worker is not None and self.worker.isRunning():
            ret = QMessageBox.question(
                self, "正在运行",
                "流水线仍在执行。是否中止当前阶段并退出？\n（未完成的阶段产物会保留，可断点续跑）",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if ret != QMessageBox.Yes:
                event.ignore()
                return
            self.worker.requestInterruption()
            self.worker.wait(3000)
        event.accept()
