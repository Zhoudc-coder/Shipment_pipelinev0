"""数据库页：批次查询 / 撤销 / 导出（原有功能入口，调用 db.repositories）。"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QHeaderView,
)


class DatabasePage(QWidget):
    def __init__(self, run_service, parent=None):
        super().__init__(parent)
        self.run_service = run_service
        self.repo = run_service.merge_repo
        self._init_ui()
        self._on_query()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)

        # 查询
        query_lay = QHBoxLayout()
        query_lay.addWidget(QLabel("批次查询："))
        self.query_btn = QPushButton("刷新")
        self.query_btn.clicked.connect(self._on_query)
        query_lay.addWidget(self.query_btn)
        query_lay.addStretch(1)
        root.addLayout(query_lay)

        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(["批次号", "合并时间", "箱码数", "有效SN数", "总SN数"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        root.addWidget(self.table, 1)

        # 撤销
        undo_lay = QHBoxLayout()
        undo_lay.addWidget(QLabel("批次号："))
        self.batch_edit = QLineEdit()
        undo_lay.addWidget(self.batch_edit, 1)
        self.undo_btn = QPushButton("撤销该批次")
        self.undo_btn.setObjectName("dangerButton")
        self.undo_btn.clicked.connect(self._on_undo)
        undo_lay.addWidget(self.undo_btn)
        root.addLayout(undo_lay)

        # 导出
        export_lay = QHBoxLayout()
        for label, slot in (("导出箱码", self._on_export_boxes),
                            ("导出SN", self._on_export_sns),
                            ("导出批次", self._on_export_batches)):
            btn = QPushButton(label)
            btn.clicked.connect(slot)
            export_lay.addWidget(btn)
        export_lay.addStretch(1)
        root.addLayout(export_lay)

    def _on_query(self) -> None:
        try:
            batches = self.repo.get_batches()
            self.table.setRowCount(len(batches))
            for i, b in enumerate(batches):
                self.table.setItem(i, 0, QTableWidgetItem(b["batch_id"]))
                self.table.setItem(i, 1, QTableWidgetItem(b["merge_timestamp"]))
                self.table.setItem(i, 2, QTableWidgetItem(str(b["box_count"])))
                self.table.setItem(i, 3, QTableWidgetItem(str(b["valid_sn_count"])))
                self.table.setItem(i, 4, QTableWidgetItem(str(b["total_sn_count"])))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "查询失败", str(exc))

    def _on_undo(self) -> None:
        batch_id = self.batch_edit.text().strip()
        if not batch_id:
            QMessageBox.warning(self, "输入错误", "请输入批次号")
            return
        ret = QMessageBox.question(self, "确认撤销",
                                   f"即将撤销批次 {batch_id} 的所有记录，不可恢复。确定继续？",
                                   QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ret != QMessageBox.Yes:
            return
        try:
            n = self.repo.undo_batch_by_id(batch_id)
            QMessageBox.information(self, "撤销完成", f"已删除 {n} 条箱码记录及其关联记录。")
            self._on_query()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "撤销失败", str(exc))

    def _export(self, table: str, columns: list[str]) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出", f"{table}.xlsx", "Excel (*.xlsx)")
        if not path:
            return
        try:
            n = self.repo.export_table(path, table, columns)
            QMessageBox.information(self, "导出完成", f"已导出 {n} 条记录。")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "导出失败", str(exc))

    def _on_export_boxes(self) -> None:
        self._export("merged_boxes",
                     ["box_code", "original_filename", "shipment_date", "upload_time",
                      "output_filename", "valid_rows", "total_rows", "process_code"])

    def _on_export_sns(self) -> None:
        self._export("merged_sns", ["sn", "box_code", "process_code", "merge_date", "merge_time"])

    def _on_export_batches(self) -> None:
        self._export("merge_batches",
                     ["batch_id", "merge_timestamp", "box_count", "valid_sn_count",
                      "total_sn_count", "upload_start_time", "upload_end_time", "force_merge"])
