"""各表读写（迁移自原 db.py + 新增 pipeline/outbox 表）。"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from openpyxl import Workbook

from db.database import Database


class MergeRepository:
    """合并五表读写。"""

    def __init__(self, db: Database):
        self.db = db

    # ---- 去重键加载（§4.1.4：结果必须与全量去重等价） ----
    def load_existing_box_codes(self) -> tuple[set, dict]:
        rows = self.db.execute("SELECT box_code, original_filename FROM merged_boxes").fetchall()
        codes = set()
        fnames = {}
        for code, fn in rows:
            if code is not None:
                codes.add(code)
                fnames[code] = fn
        return codes, fnames

    def load_existing_sns(self) -> tuple[set, dict]:
        rows = self.db.execute("SELECT sn, box_code FROM merged_sns").fetchall()
        sns = set()
        boxmap = {}
        for sn, box in rows:
            sns.add(sn)
            boxmap[sn] = box
        return sns, boxmap

    # ---- 批次占位 / committed（缺陷 #4 修复） ----
    def insert_batch_placeholder(self, batch_id: str, *, upload_start_time: str = "",
                                 upload_end_time: str = "", force_merge: int = 0,
                                 device_id: str = "", device_list: str = "", current_user: str = "",
                                 abnormal_info: str = "0", run_id: str = "") -> None:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.db.transaction():
            self.db.execute(
                "INSERT OR REPLACE INTO merge_batches "
                "(batch_id, merge_timestamp, box_codes, box_count, valid_sn_count, total_sn_count, "
                " upload_start_time, upload_end_time, force_merge, device_list, device_id, "
                ' "current_user", abnormal_info, process_codes, header_info, run_id, status) '
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (batch_id, ts, "[]", 0, 0, 0, upload_start_time, upload_end_time, int(force_merge),
                 device_list, device_id, current_user, abnormal_info, "[]", "", run_id, "writing"),
            )

    def insert_merge_detail_records(self, batch_id: str, box_records, sn_records,
                                    abnormal_records, skipped_records,
                                    *, process_codes, header_info="") -> None:
        """事务写入四张明细表 + 更新 merge_batches 计数。"""
        with self.db.transaction():
            if box_records:
                self.db.executemany(
                    "INSERT INTO merged_boxes "
                    "(batch_id, box_code, original_filename, shipment_date, upload_time, merge_date, merge_time, "
                    " output_filename, valid_rows, total_rows, sequence_no, extracted_version, source_device, header_columns, process_code) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    [(batch_id,) + tuple(r) for r in box_records])
            if sn_records:
                self.db.executemany(
                    "INSERT INTO merged_sns (batch_id, sn, box_code, process_code, merge_date, merge_time) "
                    "VALUES (?,?,?,?,?,?)",
                    [(batch_id,) + tuple(r) for r in sn_records])
            if abnormal_records:
                self.db.executemany(
                    "INSERT INTO abnormal_data "
                    "(batch_id, sn, box_code, process_code, original_filename, shipment_date, upload_time, merge_date, merge_time, row_data) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    [(batch_id,) + tuple(r) for r in abnormal_records])
            if skipped_records:
                self.db.executemany(
                    "INSERT INTO skipped_items "
                    "(batch_id, item_type, box_code, sn, source_file, reason_category, reason_detail, "
                    " shipment_date, upload_time, merge_date, merge_time, row_data) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    [(batch_id,) + tuple(r) for r in skipped_records])

    def mark_batch_committed(self, batch_id: str, *, box_codes, box_count, valid_sn_count,
                             total_sn_count, process_codes, header_info, output_files,
                             assertions) -> None:
        with self.db.transaction():
            self.db.execute(
                "UPDATE merge_batches SET box_codes=?, box_count=?, valid_sn_count=?, total_sn_count=?, "
                " process_codes=?, header_info=?, output_files=?, assertions=?, status='committed' "
                "WHERE batch_id=?",
                (json.dumps(box_codes, ensure_ascii=False), box_count, valid_sn_count, total_sn_count,
                 json.dumps(process_codes, ensure_ascii=False),
                 header_info if isinstance(header_info, str) else json.dumps(header_info, ensure_ascii=False),
                 json.dumps(output_files, ensure_ascii=False),
                 json.dumps(assertions, ensure_ascii=False), batch_id))

    def mark_batch_failed(self, batch_id: str, error: str = "") -> None:
        self.db.execute(
            "UPDATE merge_batches SET status='failed', assertions=? WHERE batch_id=?",
            (json.dumps([{"id": "M-00", "passed": False, "detail": error}], ensure_ascii=False), batch_id))
        self.db.commit()

    def mark_batch_aborted(self, batch_id: str) -> None:
        self.db.execute("UPDATE merge_batches SET status='aborted' WHERE batch_id=?", (batch_id,))
        self.db.commit()

    # ---- 断档基准 ----
    def get_last_upload_end_time(self, device_id: str | None = None) -> str | None:
        if device_id:
            row = self.db.execute(
                "SELECT upload_end_time FROM merge_batches "
                "WHERE upload_end_time IS NOT NULL AND upload_end_time != '' AND device_id = ? "
                "AND status='committed' ORDER BY merge_timestamp DESC LIMIT 1", (device_id,)).fetchone()
        else:
            row = self.db.execute(
                "SELECT upload_end_time FROM merge_batches "
                "WHERE upload_end_time IS NOT NULL AND upload_end_time != '' AND status='committed' "
                "ORDER BY merge_timestamp DESC LIMIT 1").fetchone()
        return row[0] if row else None

    # ---- 撤销 ----
    def undo_batch_by_id(self, batch_id: str) -> int:
        with self.db.transaction():
            cur = self.db.execute("DELETE FROM merged_boxes WHERE batch_id=?", (batch_id,))
            n = cur.rowcount
            self.db.execute("DELETE FROM merged_sns WHERE batch_id=?", (batch_id,))
            self.db.execute("DELETE FROM abnormal_data WHERE batch_id=?", (batch_id,))
            self.db.execute("DELETE FROM skipped_items WHERE batch_id=?", (batch_id,))
            self.db.execute("DELETE FROM merge_batches WHERE batch_id=?", (batch_id,))
        return n

    def undo_last_merge(self) -> int:
        row = self.db.execute("SELECT batch_id FROM merge_batches ORDER BY merge_timestamp DESC LIMIT 1").fetchone()
        return self.undo_batch_by_id(row[0]) if row else 0

    def undo_batches_in_range(self, start_time: str, end_time: str) -> int:
        rows = self.db.execute(
            "SELECT batch_id FROM merge_batches WHERE merge_timestamp >= ? AND merge_timestamp <= ?",
            (start_time, end_time)).fetchall()
        ids = [r[0] for r in rows]
        if not ids:
            return 0
        with self.db.transaction():
            ph = ",".join("?" * len(ids))
            for t in ("merged_boxes", "merged_sns", "abnormal_data", "skipped_items", "merge_batches"):
                self.db.execute(f"DELETE FROM {t} WHERE batch_id IN ({ph})", ids)
        return len(ids)

    # ---- 保留期清理（只删四张明细表） ----
    def cleanup_old_logs(self, retention_days: int = 15) -> None:
        cutoff = (date.today() - timedelta(days=retention_days)).isoformat()
        with self.db.transaction():
            for t in ("merged_sns", "merged_boxes", "abnormal_data", "skipped_items"):
                self.db.execute(f"DELETE FROM {t} WHERE merge_date < ?", (cutoff,))

    # ---- 查询 / 导出（保留原功能） ----
    def get_batches(self, date_filter: str | None = None) -> list[dict]:
        q = ("SELECT batch_id, merge_timestamp, box_count, valid_sn_count, total_sn_count, "
             "box_codes, process_codes, header_info FROM merge_batches")
        params: tuple = ()
        if date_filter:
            q += " WHERE date(merge_timestamp) = ?"
            params = (date_filter,)
        q += " ORDER BY merge_timestamp DESC"
        return [{"batch_id": r[0], "merge_timestamp": r[1], "box_count": r[2],
                 "valid_sn_count": r[3], "total_sn_count": r[4], "box_codes": r[5],
                 "process_codes": r[6], "header_info": r[7]} for r in self.db.execute(q, params)]

    def get_database_info(self) -> tuple[int, int]:
        boxes = self.db.execute("SELECT COUNT(*) FROM merged_boxes").fetchone()[0]
        sns = self.db.execute("SELECT COUNT(*) FROM merged_sns").fetchone()[0]
        return boxes, sns

    def export_table(self, output_path: str, table: str, columns: list[str],
                     date_filter: str | None = None) -> int:
        wb = Workbook(write_only=True)
        ws = wb.create_sheet(table)
        ws.append(columns)
        q = f"SELECT {', '.join(columns)} FROM {table} WHERE 1=1"
        params: list = []
        if date_filter and "shipment_date" in columns:
            q += " AND shipment_date = ?"
            params.append(date_filter)
        count = 0
        for row in self.db.execute(q, params):
            ws.append(list(row))
            count += 1
        wb.save(output_path)
        return count


class PipelineRepository:
    """pipeline_runs / pipeline_stages / artifacts / upload_ledger 读写。"""

    def __init__(self, db: Database):
        self.db = db

    def upsert_run(self, run_id: str, **fields: Any) -> None:
        cols = list(fields.keys())
        placeholders = ",".join("?" * len(cols))
        self.db.execute(
            f"INSERT INTO pipeline_runs (run_id, {','.join(cols)}) VALUES (?, {placeholders}) "
            f"ON CONFLICT(run_id) DO UPDATE SET {', '.join(f'{c}=excluded.{c}' for c in cols)}",
            (run_id, *fields.values()))
        self.db.commit()

    def upsert_stage(self, run_id: str, stage: str, seq: int, status: str, **fields: Any) -> None:
        cols = list(fields.keys())
        self.db.execute(
            f"INSERT INTO pipeline_stages (run_id, stage, seq, status, {','.join(cols)}) "
            f"VALUES (?,?,?,?, {','.join('?' * len(cols))}) "
            f"ON CONFLICT(run_id, stage) DO UPDATE SET seq=excluded.seq, status=excluded.status, "
            f"{', '.join(f'{c}=excluded.{c}' for c in cols)}",
            (run_id, stage, seq, status, *fields.values()))
        self.db.commit()

    def get_stage(self, run_id: str, stage: str) -> dict | None:
        row = self.db.execute(
            "SELECT stage, status, counts, error FROM pipeline_stages WHERE run_id=? AND stage=?",
            (run_id, stage)).fetchone()
        return {"stage": row[0], "status": row[1], "counts": row[2], "error": row[3]} if row else None

    def insert_artifact(self, run_id: str, stage: str, *, role: str, path: str,
                        rows: int = 0, cols: int = 0, bytes: int = 0, sha256: str = "") -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO artifacts (run_id, stage, role, path, rows, cols, bytes, sha256, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (run_id, stage, role, path, rows, cols, bytes, sha256, datetime.now().isoformat(timespec="seconds")))
        self.db.commit()

    def insert_upload_ledger(self, **fields: Any) -> None:
        keys = list(fields.keys())
        self.db.execute(
            f"INSERT INTO upload_ledger ({','.join(keys)}) VALUES ({','.join('?' * len(keys))})",
            tuple(fields[k] for k in keys))
        self.db.commit()

    def get_upload_ledger_by_run(self, run_id: str) -> list[dict]:
        rows = self.db.execute(
            "SELECT result, zip_name, uploaded, failed, success_dir_path, zip_sha256 FROM upload_ledger "
            "WHERE run_id=? ORDER BY id DESC", (run_id,)).fetchall()
        return [{"result": r[0], "zip_name": r[1], "uploaded": r[2], "failed": r[3],
                 "success_dir_path": r[4], "zip_sha256": r[5]} for r in rows]


class BackupOutboxRepository:
    """共享盘备份补写队列（§8.5）。"""

    def __init__(self, db: Database):
        self.db = db

    def enqueue(self, batch_id: str, backup_path: str, payload_path: str) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        self.db.execute(
            "INSERT INTO backup_outbox (batch_id, backup_path, payload_path, attempts, status, created_at, updated_at) "
            "VALUES (?,?,?,0,'pending',?,?)", (batch_id, backup_path, payload_path, now, now))
        self.db.commit()

    def peek_pending(self, limit: int = 10) -> list[dict]:
        rows = self.db.execute(
            "SELECT id, batch_id, backup_path, payload_path, attempts FROM backup_outbox "
            "WHERE status='pending' ORDER BY id LIMIT ?", (limit,)).fetchall()
        return [{"id": r[0], "batch_id": r[1], "backup_path": r[2],
                 "payload_path": r[3], "attempts": r[4]} for r in rows]

    def mark_sent(self, oid: int) -> None:
        self.db.execute("UPDATE backup_outbox SET status='sent', updated_at=? WHERE id=?",
                        (datetime.now().isoformat(timespec="seconds"), oid))
        self.db.commit()

    def mark_failed(self, oid: int, error: str) -> None:
        self.db.execute(
            "UPDATE backup_outbox SET attempts=attempts+1, last_error=?, updated_at=? WHERE id=?",
            (error[:500], datetime.now().isoformat(timespec="seconds"), oid))
        self.db.commit()
