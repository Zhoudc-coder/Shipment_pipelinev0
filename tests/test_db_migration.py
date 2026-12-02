"""数据库迁移测试：增量 ALTER + 约束差异重建 + 行数一致。"""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from db.database import Database


OLD_SCHEMA = """
CREATE TABLE merged_boxes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, batch_id TEXT NOT NULL DEFAULT '',
    box_code TEXT, original_filename TEXT NOT NULL DEFAULT '',
    shipment_date TEXT NOT NULL DEFAULT '', upload_time TEXT NOT NULL DEFAULT '',
    merge_date TEXT NOT NULL DEFAULT '', merge_time TEXT NOT NULL DEFAULT '',
    output_filename TEXT NOT NULL DEFAULT '', valid_rows INTEGER NOT NULL DEFAULT 0,
    total_rows INTEGER NOT NULL DEFAULT 0, sequence_no INTEGER,
    extracted_version TEXT, source_device TEXT NOT NULL DEFAULT '',
    header_columns INTEGER, process_code TEXT NOT NULL DEFAULT ''
);
CREATE TABLE merged_sns (
    id INTEGER PRIMARY KEY AUTOINCREMENT, batch_id TEXT NOT NULL DEFAULT '',
    sn TEXT NOT NULL DEFAULT '', box_code TEXT, process_code TEXT NOT NULL DEFAULT '',
    merge_date TEXT NOT NULL DEFAULT '', merge_time TEXT NOT NULL DEFAULT ''
);
-- 旧结构：缺 header_info/process_codes 等
CREATE TABLE merge_batches (
    batch_id TEXT PRIMARY KEY, merge_timestamp TEXT NOT NULL DEFAULT '',
    box_codes TEXT NOT NULL DEFAULT '[]', box_count INTEGER NOT NULL DEFAULT 0,
    valid_sn_count INTEGER NOT NULL DEFAULT 0, total_sn_count INTEGER NOT NULL DEFAULT 0,
    upload_start_time TEXT NOT NULL DEFAULT '', upload_end_time TEXT NOT NULL DEFAULT '',
    force_merge INTEGER NOT NULL DEFAULT 0, device_list TEXT NOT NULL DEFAULT '',
    device_id TEXT NOT NULL DEFAULT '', "current_user" TEXT NOT NULL DEFAULT '',
    abnormal_info TEXT NOT NULL DEFAULT '0'
);
CREATE TABLE abnormal_data (
    id INTEGER PRIMARY KEY AUTOINCREMENT, batch_id TEXT NOT NULL DEFAULT '',
    sn TEXT NOT NULL DEFAULT '', box_code TEXT, process_code TEXT NOT NULL DEFAULT '',
    original_filename TEXT NOT NULL DEFAULT '', shipment_date TEXT NOT NULL DEFAULT '',
    upload_time TEXT NOT NULL DEFAULT '', merge_date TEXT NOT NULL DEFAULT '',
    merge_time TEXT NOT NULL DEFAULT '', row_data TEXT
);
-- 旧结构：skipped_items.box_code 为 NOT NULL（需重建为可空）
CREATE TABLE skipped_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT, batch_id TEXT NOT NULL DEFAULT '',
    item_type TEXT NOT NULL DEFAULT '', box_code TEXT NOT NULL,
    sn TEXT NOT NULL DEFAULT '', source_file TEXT NOT NULL DEFAULT '',
    reason_category TEXT NOT NULL DEFAULT '', reason_detail TEXT NOT NULL DEFAULT '',
    shipment_date TEXT NOT NULL DEFAULT '', upload_time TEXT NOT NULL DEFAULT '',
    merge_date TEXT NOT NULL DEFAULT '', merge_time TEXT NOT NULL DEFAULT '', row_data TEXT
);
"""


class TestMigration(unittest.TestCase):
    def _make_old_db(self, path: Path) -> None:
        conn = sqlite3.connect(path)
        conn.executescript(OLD_SCHEMA)
        conn.execute("INSERT INTO merge_batches (batch_id, merge_timestamp) VALUES ('b1','2026-12-01 10:00:00')")
        conn.execute("INSERT INTO skipped_items (batch_id, item_type, box_code, sn, source_file, reason_category) "
                     "VALUES ('b1','file','BOX1','','f.csv','read_error')")
        conn.execute("INSERT INTO skipped_items (batch_id, item_type, box_code, sn, source_file, reason_category) "
                     "VALUES ('b1','file','BOX2','','g.csv','read_error')")
        conn.commit()
        conn.close()

    def test_migrate_incremental_and_rebuild(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "merge_log.db"
            self._make_old_db(p)

            db = Database(p)
            db.connect()
            self.assertTrue(db.needs_migration())
            # 确认缺列 + 约束差异都被识别
            self.assertIn("merge_batches", db._missing_columns())
            self.assertIn("skipped_items", db._notnull_conflicts())

            ok, msg = db.migrate(confirm_rebuild=lambda conflicts: True)
            self.assertTrue(ok, msg)

            # 缺列已补齐
            cols = db.table_columns("merge_batches")
            for c in ("header_info", "process_codes", "run_id", "status"):
                self.assertIn(c, cols)
            # box_code 已可空
            self.assertEqual(db.table_columns("skipped_items")["box_code"][3], 0)
            # 行数一致（重建后 skipped_items 仍 2 行）
            n = db.execute("SELECT COUNT(*) FROM skipped_items").fetchone()[0]
            self.assertEqual(n, 2)
            db.close()

    def test_migrate_confirm_reject(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "merge_log.db"
            self._make_old_db(p)
            db = Database(p)
            db.connect()
            ok, msg = db.migrate(confirm_rebuild=lambda conflicts: False)
            self.assertFalse(ok)
            self.assertIn("未确认", msg)
            db.close()


if __name__ == "__main__":
    unittest.main()
