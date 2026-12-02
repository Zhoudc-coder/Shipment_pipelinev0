"""设置页：关键配置项展示/编辑/保存。"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QGridLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox,
    QVBoxLayout, QWidget,
)


class SettingsPage(QWidget):
    def __init__(self, config, program_dir, parent=None):
        super().__init__(parent)
        self.config = config
        self.program_dir = program_dir
        self._init_ui()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 12, 4, 4)
        root.setSpacing(12)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)

        self.source_dir = QLineEdit(self.config.get("merge", "source_dir", ""))
        self.backup_dir = QLineEdit(self.config.get("merge", "backup_dir", ""))
        self.serin_exe = QLineEdit(self.config.get("upload", "serin_executable", ""))
        self.work_root = QLineEdit(self.config.get("app", "work_root", ""))
        self.retention = QSpinBox()
        self.retention.setRange(1, 365)
        self.retention.setValue(int(self.config.get("merge", "retention_days", 15)))

        grid.addWidget(QLabel("源数据根目录"), 0, 0)
        grid.addWidget(self.source_dir, 0, 1)
        grid.addWidget(QLabel("共享盘备份目录"), 1, 0)
        grid.addWidget(self.backup_dir, 1, 1)
        grid.addWidget(QLabel("serin.exe 路径"), 2, 0)
        grid.addWidget(self.serin_exe, 2, 1)
        grid.addWidget(QLabel("工作目录"), 3, 0)
        grid.addWidget(self.work_root, 3, 1)
        grid.addWidget(QLabel("保留期（天）"), 4, 0)
        grid.addWidget(self.retention, 4, 1)
        grid.setColumnStretch(1, 1)
        root.addLayout(grid)

        save_btn = QPushButton("保存配置")
        save_btn.setObjectName("primaryButton")
        save_btn.clicked.connect(self._on_save)
        root.addWidget(save_btn)
        root.addWidget(QLabel("其余配置项请直接编辑 config.json（items 可视化编辑待完善）。"))
        root.addStretch(1)

    def _on_save(self) -> None:
        from config.migration import write_unified_config
        data = self.config.data
        data["merge"]["source_dir"] = self.source_dir.text().strip()
        data["merge"]["backup_dir"] = self.backup_dir.text().strip()
        data["upload"]["serin_executable"] = self.serin_exe.text().strip()
        data["app"]["work_root"] = self.work_root.text().strip()
        data["merge"]["retention_days"] = self.retention.value()
        try:
            write_unified_config(data, self.program_dir / "config.json")
            QMessageBox.information(self, "已保存", "配置已保存，重启后生效。")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "保存失败", str(exc))
