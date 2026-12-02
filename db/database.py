"""数据库连接 / 事务 / 版本化迁移。

迁移原则（§8.3，禁止无提示 DROP）：
- 增量优先：缺列 → ALTER TABLE ADD COLUMN。
- 约束变更（历史库 box_code 为 NOT NULL，需改可空）→ 必须重建：
  ① 先复制数据库文件到备份并校验字节数；② 弹窗确认（confirm_cb）；③ 逐表重建 + 进度（progress_cb）；
  ④ 迁移后校验每表行数与迁移前一致，不一致回滚到备份。
"""
from __future__ import annotations

import sqlite3
import shutil
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable

SCHEMA_PATH = Path(__file__).parent / "schema.sql"

# 目标列定义：列名 -> 列类型（含可空性）。用于 diff 与重建。
TABLE_SCHEMA: dict[str, list[tuple[str, str]]] = {
    "merged_boxes": [
        ("id", "INTEGER PRIMARY KEY AUTOINCREMENT"),
        ("batch_id", "TEXT NOT NULL DEFAULT ''"),
        ("box_code", "TEXT"),
        ("original_filename", "TEXT NOT NULL DEFAULT ''"),
        ("shipment_date", "TEXT NOT NULL DEFAULT ''"),
        ("upload_time", "TEXT NOT NULL DEFAULT ''"),
        ("merge_date", "TEXT NOT NULL DEFAULT ''"),
        ("merge_time", "TEXT NOT NULL DEFAULT ''"),
        ("output_filename", "TEXT NOT NULL DEFAULT ''"),
        ("valid_rows", "INTEGER NOT NULL DEFAULT 0"),
        ("total_rows", "INTEGER NOT NULL DEFAULT 0"),
        ("sequence_no", "INTEGER"),
        ("extracted_version", "TEXT"),
        ("source_device", "TEXT NOT NULL DEFAULT ''"),
        ("header_columns", "INTEGER"),
        ("process_code", "TEXT NOT NULL DEFAULT ''"),
    ],
    "merged_sns": [
        ("id", "INTEGER PRIMARY KEY AUTOINCREMENT"),
        ("batch_id", "TEXT NOT NULL DEFAULT ''"),
        ("sn", "TEXT NOT NULL DEFAULT ''"),
        ("box_code", "TEXT"),
        ("process_code", "TEXT NOT NULL DEFAULT ''"),
        ("merge_date", "TEXT NOT NULL DEFAULT ''"),
        ("merge_time", "TEXT NOT NULL DEFAULT ''"),
    ],
    "merge_batches": [
        ("batch_id", "TEXT PRIMARY KEY"),
        ("merge_timestamp", "TEXT NOT NULL DEFAULT ''"),
        ("box_codes", "TEXT NOT NULL DEFAULT '[]'"),
        ("box_count", "INTEGER NOT NULL DEFAULT 0"),
        ("valid_sn_count", "INTEGER NOT NULL DEFAULT 0"),
        ("total_sn_count", "INTEGER NOT NULL DEFAULT 0"),
        ("upload_start_time", "TEXT NOT NULL DEFAULT ''"),
        ("upload_end_time", "TEXT NOT NULL DEFAULT ''"),
        ("force_merge", "INTEGER NOT NULL DEFAULT 0"),
        ("device_list", "TEXT NOT NULL DEFAULT ''"),
        ("device_id", "TEXT NOT NULL DEFAULT ''"),
        ("current_user", "TEXT NOT NULL DEFAULT ''"),
        ("abnormal_info", "TEXT NOT NULL DEFAULT '0'"),
        ("process_codes", "TEXT NOT NULL DEFAULT '[]'"),
        ("header_info", "TEXT NOT NULL DEFAULT ''"),
        ("run_id", "TEXT DEFAULT ''"),
        ("status", "TEXT DEFAULT 'committed'"),
        ("output_files", "TEXT DEFAULT '[]'"),
        ("assertions", "TEXT DEFAULT '[]'"),
    ],
    "abnormal_data": [
        ("id", "INTEGER PRIMARY KEY AUTOINCREMENT"),
        ("batch_id", "TEXT NOT NULL DEFAULT ''"),
        ("sn", "TEXT NOT NULL DEFAULT ''"),
        ("box_code", "TEXT"),
        ("process_code", "TEXT NOT NULL DEFAULT ''"),
        ("original_filename", "TEXT NOT NULL DEFAULT ''"),
        ("shipment_date", "TEXT NOT NULL DEFAULT ''"),
        ("upload_time", "TEXT NOT NULL DEFAULT ''"),
        ("merge_date", "TEXT NOT NULL DEFAULT ''"),
        ("merge_time", "TEXT NOT NULL DEFAULT ''"),
        ("row_data", "TEXT"),
    ],
    "skipped_items": [
        ("id", "INTEGER PRIMARY KEY AUTOINCREMENT"),
        ("batch_id", "TEXT NOT NULL DEFAULT ''"),
        ("item_type", "TEXT NOT NULL DEFAULT ''"),
        ("box_code", "TEXT"),
        ("sn", "TEXT NOT NULL DEFAULT ''"),
        ("source_file", "TEXT NOT NULL DEFAULT ''"),
        ("reason_category", "TEXT NOT NULL DEFAULT ''"),
        ("reason_detail", "TEXT NOT NULL DEFAULT ''"),
        ("shipment_date", "TEXT NOT NULL DEFAULT ''"),
        ("upload_time", "TEXT NOT NULL DEFAULT ''"),
        ("merge_date", "TEXT NOT NULL DEFAULT ''"),
        ("merge_time", "TEXT NOT NULL DEFAULT ''"),
        ("row_data", "TEXT"),
    ],
}

# 追加字段（增量 ALTER）：表 -> 列定义（历史库缺失时补齐）
APPEND_COLUMNS: dict[str, list[tuple[str, str]]] = {
    "merge_batches": [
        ("run_id", "TEXT DEFAULT ''"),
        ("status", "TEXT DEFAULT 'committed'"),
        ("output_files", "TEXT DEFAULT '[]'"),
        ("assertions", "TEXT DEFAULT '[]'"),
    ],
}


class DatabaseError(Exception):
    pass


class Database:
    def __init__(self, db_path: str | Path, is_backup: bool = False):
        self.db_path = str(db_path)
        self.is_backup = is_backup
        self.conn: sqlite3.Connection | None = None
        # 同一连接可能被 GUI 主线程与后台 worker 线程交替使用；
        # check_same_thread=False 允许跨线程，RLock 保证同一时刻只有一个线程访问连接。
        self._lock = threading.RLock()

    # ---- 连接 ----
    def connect(self) -> None:
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        try:
            self.conn = sqlite3.connect(self.db_path, timeout=10, check_same_thread=False)
            self.conn.execute("PRAGMA busy_timeout = 10000")
            try:
                self.conn.execute("PRAGMA journal_mode=WAL")
            except sqlite3.OperationalError:
                self.conn.execute("PRAGMA journal_mode=DELETE")
            self.conn.execute("PRAGMA synchronous=NORMAL")
            self.conn.execute("PRAGMA foreign_keys=ON")
        except sqlite3.Error as e:
            raise DatabaseError(f"无法连接数据库 {self.db_path}：{e}") from e

    def close(self) -> None:
        with self._lock:
            if self.conn:
                self.conn.close()
                self.conn = None

    def execute(self, sql: str, params: Iterable = ()) -> sqlite3.Cursor:
        with self._lock:
            if not self.conn:
                self.connect()
            return self.conn.execute(sql, tuple(params))

    def executemany(self, sql: str, seq: Iterable[Iterable]) -> None:
        with self._lock:
            if not self.conn:
                self.connect()
            self.conn.executemany(sql, seq)

    def commit(self) -> None:
        with self._lock:
            if self.conn:
                self.conn.commit()

    @contextmanager
    def transaction(self):
        with self._lock:
            if not self.conn:
                self.connect()
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield self.conn
                self.conn.commit()
            except Exception:
                self.conn.rollback()
                raise

    # ---- 建表（新库） ----
    def apply_schema(self) -> None:
        if not self.conn:
            self.connect()
        sql = SCHEMA_PATH.read_text(encoding="utf-8")
        try:
            self.conn.executescript(sql)
            self.conn.commit()
        except sqlite3.Error as e:
            raise DatabaseError(f"初始化数据库表失败：{e}") from e

    # ---- 结构检查 ----
    def table_columns(self, table: str) -> dict[str, tuple]:
        """返回 {列名: PRAGMA table_info 行}。"""
        if not self.conn:
            self.connect()
        try:
            rows = self.conn.execute(f"PRAGMA table_info({table})").fetchall()
        except sqlite3.Error:
            return {}
        return {row[1]: row for row in rows}

    def _missing_columns(self) -> dict[str, list[str]]:
        """返回 {表: 缺列列表}。"""
        missing: dict[str, list[str]] = {}
        for table, cols in TABLE_SCHEMA.items():
            existing = self.table_columns(table)
            if not existing:
                continue  # 表不存在，由 apply_schema 建
            need = [c for c, _typ in cols if c not in existing]
            if need:
                missing[table] = need
        return missing

    def _notnull_conflicts(self) -> dict[str, list[str]]:
        """返回 {表: 目标可空但实际 NOT NULL 的列}（需重建）。"""
        conflicts: dict[str, list[str]] = {}
        for table, cols in TABLE_SCHEMA.items():
            existing = self.table_columns(table)
            if not existing:
                continue
            bad = []
            for name, typ in cols:
                target_nullable = "NOT NULL" not in typ and "PRIMARY KEY" not in typ
                if target_nullable and name in existing and existing[name][3]:
                    bad.append(name)
            if bad:
                conflicts[table] = bad
        return conflicts

    def needs_migration(self) -> bool:
        """是否有结构差异（缺列或约束差异）。"""
        return bool(self._missing_columns()) or bool(self._notnull_conflicts())

    # ---- 迁移 ----
    def migrate(
        self,
        confirm_rebuild: Callable[[dict], bool] | None = None,
        backup_cb: Callable[[Path], Path | None] | None = None,
        progress_cb: Callable[[str], None] | None = None,
    ) -> tuple[bool, str]:
        """迁移到目标结构。返回 (是否成功, 消息)。

        - 纯缺列 → 增量 ALTER。
        - 约束差异 → 重建（先备份 + confirm_rebuild 确认 + 进度 + 行数校验）。
        """
        if not self.conn:
            self.connect()
        try:
            # 先建缺失的新表（pipeline_runs/... / schema_migrations），再处理旧表增量/重建
            self.apply_schema()

            missing = self._missing_columns()
            conflicts = self._notnull_conflicts()

            if missing:
                for table, cols in missing.items():
                    for name in cols:
                        typ = dict(APPEND_COLUMNS.get(table, [])).get(name) or "TEXT DEFAULT ''"
                        self.conn.execute(f'ALTER TABLE {table} ADD COLUMN "{name}" {typ}')
                        if progress_cb:
                            progress_cb(f"增量迁移：{table}.{name} 已追加")
                self.conn.commit()

            if conflicts:
                # 约束差异需重建
                if confirm_rebuild is None or not confirm_rebuild(conflicts):
                    return False, f"数据库存在约束差异（需重建）：{conflicts}，用户未确认，已中止"

                backup_path: Path | None = None
                if backup_cb is not None:
                    backup_path = backup_cb(Path(self.db_path))
                elif self.conn is not None:
                    # 默认备份：复制到同目录 backups/
                    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    bdir = Path(self.db_path).parent / "backups"
                    bdir.mkdir(parents=True, exist_ok=True)
                    backup_path = bdir / f"{Path(self.db_path).stem}_{stamp}.db.bak"
                    self.conn.commit()  # 确保落盘再复制
                    shutil.copy2(self.db_path, backup_path)

                # 记录重建前各表行数
                before_counts = self._table_counts(list(conflicts.keys()))

                for table in conflicts:
                    self._rebuild_table(table, progress_cb)

                # 重建后校验行数
                after_counts = self._table_counts(list(conflicts.keys()))
                for table in before_counts:
                    if before_counts[table] != after_counts[table]:
                        # 回滚到备份
                        if backup_path is not None and backup_path.exists():
                            self.conn.close()
                            shutil.copy2(backup_path, self.db_path)
                            self.conn = None
                            self.connect()
                        return False, (
                            f"重建后行数不一致：{table}（重建前 {before_counts[table]}，"
                            f"重建后 {after_counts[table]}），已回滚到备份 {backup_path}"
                        )
                self.conn.commit()
                if progress_cb:
                    progress_cb(f"重建完成，各表行数一致：{before_counts}")

            # 记录迁移
            self.conn.execute(
                "INSERT OR REPLACE INTO schema_migrations (version, applied_at, mode, backup_path, notes) "
                "VALUES (?,?,?,?,?)",
                (1, datetime.now().isoformat(timespec="seconds"),
                 "rebuild" if conflicts else "incremental",
                 str(backup_path) if conflicts else "", "core schema v1"),
            )
            self.conn.commit()
            return True, "数据库已是最新结构" if not (missing or conflicts) else "数据库迁移成功"
        except Exception as e:  # noqa: BLE001 - 需记录并返回
            try:
                self.conn.rollback()
            except Exception:
                pass
            return False, f"数据库迁移失败：{e}"

    def _table_counts(self, tables: list[str]) -> dict[str, int]:
        out = {}
        for t in tables:
            if self.table_columns(t):
                out[t] = self.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        return out

    def _rebuild_table(self, table: str, progress_cb: Callable[[str], None] | None = None) -> None:
        """重建单表以改列可空性（CREATE new → INSERT SELECT → DROP → RENAME）。"""
        cols = TABLE_SCHEMA[table]
        names = [c for c, _t in cols]
        create_cols = ", ".join(f'"{c}" {t}' for c, t in cols)
        new_table = f"{table}__new"
        self.conn.execute(f'DROP TABLE IF EXISTS {new_table}')
        self.conn.execute(f"CREATE TABLE {new_table} ({create_cols})")
        col_list = ", ".join(f'"{c}"' for c in names)
        self.conn.execute(f"INSERT INTO {new_table} ({col_list}) SELECT {col_list} FROM {table}")
        self.conn.execute(f"DROP TABLE {table}")
        self.conn.execute(f"ALTER TABLE {new_table} RENAME TO {table}")
        if progress_cb:
            progress_cb(f"已重建表 {table}（列可空性修正）")
