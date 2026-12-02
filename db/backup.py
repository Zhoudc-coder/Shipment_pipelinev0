"""共享盘备份（§8.5）：串行队列 + 两阶段提交 + outbox 补写。

- 关键阶段（merge_batches + abnormal_data）优先提交，成功后回调界面。
- 明细阶段（merged_boxes + merged_sns + skipped_items）失败不阻塞界面，进入 outbox。
- 单消费者线程，同一时刻只有一个任务写共享库。
"""
from __future__ import annotations

import json
import queue
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

from db.database import Database, DatabaseError
from db.repositories import BackupOutboxRepository


def backup_db_path(backup_dir: str | Path, device_id: str) -> Path:
    """共享库路径：{backup_dir}/{device_id}/merge_log.db。"""
    return Path(backup_dir) / device_id / "merge_log.db"


class BackupService:
    def __init__(self, backup_dir: str | Path, device_id: str,
                 outbox: BackupOutboxRepository | None = None,
                 timeout_seconds: int = 60):
        self.backup_dir = str(backup_dir)
        self.device_id = device_id
        self.outbox = outbox
        self.timeout_seconds = timeout_seconds
        self._q: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._running = False

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._running = True
        self._thread = threading.Thread(target=self._worker, name="backup-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        self._q.put(None)

    @property
    def pending_count(self) -> int:
        return self._q.qsize()

    def submit(self, payload: dict, critical_cb: Callable[[bool, str], None] | None = None) -> None:
        self._q.put((payload, critical_cb))

    def _worker(self) -> None:
        while self._running:
            item = self._q.get()
            if item is None:
                break
            payload, critical_cb = item
            try:
                self._write(payload, critical_cb)
            except Exception as e:  # noqa: BLE001 - 单任务失败不影响队列继续
                if critical_cb:
                    critical_cb(False, f"共享盘备份异常：{e}")

    # ---- 两阶段写入 ----
    def _write(self, payload: dict, critical_cb: Callable[[bool, str], None] | None) -> None:
        path = backup_db_path(self.backup_dir, self.device_id)
        db = Database(path, is_backup=True)
        try:
            db.connect()
            db.apply_schema()
            if db.needs_migration():
                ok, msg = db.migrate()
                if not ok:
                    if critical_cb:
                        critical_cb(False, msg)
                    return

            batch_id = payload["batch_id"]
            # 关键阶段
            try:
                self._write_critical(db, payload)
            except Exception as e:
                if critical_cb:
                    critical_cb(False, f"共享盘备份关键记录写入失败：{e}")
                return
            if critical_cb:
                critical_cb(True, f"共享盘备份关键记录已写入（批次 {batch_id}）")

            # 明细阶段
            try:
                self._write_detail(db, payload)
            except Exception as e:
                self._enqueue_outbox(payload, str(e))
        finally:
            db.close()

    def _write_critical(self, db: Database, payload: dict) -> None:
        batch_id = payload["batch_id"]
        box_records = payload.get("box_records") or []
        abnormal_records = payload.get("abnormal_records") or []
        process_codes = payload.get("process_codes") or []
        header_info = payload.get("header_info", "")
        box_codes = [r[0] for r in box_records]
        total_sn_count = sum(r[8] for r in box_records)
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with db.transaction():
            if abnormal_records:
                db.executemany(
                    "INSERT INTO abnormal_data "
                    "(batch_id, sn, box_code, process_code, original_filename, shipment_date, upload_time, merge_date, merge_time, row_data) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?)",
                    [(batch_id,) + tuple(r) for r in abnormal_records])
            db.execute(
                "INSERT OR REPLACE INTO merge_batches "
                "(batch_id, merge_timestamp, box_codes, box_count, valid_sn_count, total_sn_count, "
                " upload_start_time, upload_end_time, force_merge, device_list, device_id, "
                ' "current_user", abnormal_info, process_codes, header_info, status) '
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (batch_id, ts, json.dumps(box_codes, ensure_ascii=False), len(box_codes),
                 len(payload.get("sn_records") or []), total_sn_count,
                 payload.get("upload_start_time") or "", payload.get("upload_end_time") or "",
                 int(payload.get("force_merge") or 0),
                 payload.get("device_list") or "", payload.get("device_id") or "",
                 payload.get("current_user") or "", payload.get("abnormal_info") or "0",
                 json.dumps(process_codes, ensure_ascii=False),
                 header_info if isinstance(header_info, str) else json.dumps(header_info, ensure_ascii=False),
                 "committed"))

    def _write_detail(self, db: Database, payload: dict) -> None:
        batch_id = payload["batch_id"]
        with db.transaction():
            if payload.get("box_records"):
                db.executemany(
                    "INSERT INTO merged_boxes "
                    "(batch_id, box_code, original_filename, shipment_date, upload_time, merge_date, merge_time, "
                    " output_filename, valid_rows, total_rows, sequence_no, extracted_version, source_device, header_columns, process_code) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    [(batch_id,) + tuple(r) for r in payload["box_records"]])
            if payload.get("sn_records"):
                db.executemany(
                    "INSERT INTO merged_sns (batch_id, sn, box_code, process_code, merge_date, merge_time) "
                    "VALUES (?,?,?,?,?,?)",
                    [(batch_id,) + tuple(r) for r in payload["sn_records"]])
            if payload.get("skipped_records"):
                db.executemany(
                    "INSERT INTO skipped_items "
                    "(batch_id, item_type, box_code, sn, source_file, reason_category, reason_detail, "
                    " shipment_date, upload_time, merge_date, merge_time, row_data) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    [(batch_id,) + tuple(r) for r in payload["skipped_records"]])

    def _enqueue_outbox(self, payload: dict, error: str) -> None:
        """明细失败 → payload 落本地 JSON + 入 outbox 补写队列。"""
        if self.outbox is None:
            return
        payload_dir = Path(self.backup_dir).parent / "outbox_payloads"
        payload_dir.mkdir(parents=True, exist_ok=True)
        pfile = payload_dir / f"{payload['batch_id']}_{int(time.time())}.json"
        try:
            pfile.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        except OSError:
            return
        self.outbox.enqueue(payload["batch_id"], str(backup_db_path(self.backup_dir, self.device_id)), str(pfile))
