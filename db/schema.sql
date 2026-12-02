-- 出货数据一体化处理工具 数据库 schema（目标态）
-- 五张原表（保留原字段，merge_batches 追加 4 字段）+ 五张新表 + schema_migrations
-- 迁移策略见 db/database.py：增量 ALTER 优先；约束变更需备份+确认后重建。

-- ============ 原五表（字段与原 db.py 一致，仅 merge_batches 追加） ============

CREATE TABLE IF NOT EXISTS merged_boxes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT NOT NULL DEFAULT '',
    box_code TEXT,
    original_filename TEXT NOT NULL DEFAULT '',
    shipment_date TEXT NOT NULL DEFAULT '',
    upload_time TEXT NOT NULL DEFAULT '',
    merge_date TEXT NOT NULL DEFAULT '',
    merge_time TEXT NOT NULL DEFAULT '',
    output_filename TEXT NOT NULL DEFAULT '',
    valid_rows INTEGER NOT NULL DEFAULT 0,
    total_rows INTEGER NOT NULL DEFAULT 0,
    sequence_no INTEGER,
    extracted_version TEXT DEFAULT NULL,
    source_device TEXT NOT NULL DEFAULT '',
    header_columns INTEGER DEFAULT NULL,
    process_code TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS merged_sns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT NOT NULL DEFAULT '',
    sn TEXT NOT NULL DEFAULT '',
    box_code TEXT,
    process_code TEXT NOT NULL DEFAULT '',
    merge_date TEXT NOT NULL DEFAULT '',
    merge_time TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS merge_batches (
    batch_id TEXT PRIMARY KEY,
    merge_timestamp TEXT NOT NULL DEFAULT '',
    box_codes TEXT NOT NULL DEFAULT '[]',
    box_count INTEGER NOT NULL DEFAULT 0,
    valid_sn_count INTEGER NOT NULL DEFAULT 0,
    total_sn_count INTEGER NOT NULL DEFAULT 0,
    upload_start_time TEXT NOT NULL DEFAULT '',
    upload_end_time TEXT NOT NULL DEFAULT '',
    force_merge INTEGER NOT NULL DEFAULT 0,
    device_list TEXT NOT NULL DEFAULT '',
    device_id TEXT NOT NULL DEFAULT '',
    "current_user" TEXT NOT NULL DEFAULT '',
    abnormal_info TEXT NOT NULL DEFAULT '0',
    process_codes TEXT NOT NULL DEFAULT '[]',
    header_info TEXT NOT NULL DEFAULT '',
    -- 追加字段（§8.1）
    run_id TEXT DEFAULT '',
    status TEXT DEFAULT 'committed',
    output_files TEXT DEFAULT '[]',
    assertions TEXT DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS abnormal_data (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT NOT NULL DEFAULT '',
    sn TEXT NOT NULL DEFAULT '',
    box_code TEXT,
    process_code TEXT NOT NULL DEFAULT '',
    original_filename TEXT NOT NULL DEFAULT '',
    shipment_date TEXT NOT NULL DEFAULT '',
    upload_time TEXT NOT NULL DEFAULT '',
    merge_date TEXT NOT NULL DEFAULT '',
    merge_time TEXT NOT NULL DEFAULT '',
    row_data TEXT
);

CREATE TABLE IF NOT EXISTS skipped_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT NOT NULL DEFAULT '',
    item_type TEXT NOT NULL DEFAULT '',
    box_code TEXT DEFAULT NULL,
    sn TEXT NOT NULL DEFAULT '',
    source_file TEXT NOT NULL DEFAULT '',
    reason_category TEXT NOT NULL DEFAULT '',
    reason_detail TEXT NOT NULL DEFAULT '',
    shipment_date TEXT NOT NULL DEFAULT '',
    upload_time TEXT NOT NULL DEFAULT '',
    merge_date TEXT NOT NULL DEFAULT '',
    merge_time TEXT NOT NULL DEFAULT '',
    row_data TEXT
);

-- ============ 新增五表（§8.2） ============

CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id TEXT PRIMARY KEY,
    batch_id TEXT DEFAULT '',
    mode TEXT DEFAULT 'auto',
    status TEXT DEFAULT 'PENDING',
    started_at TEXT DEFAULT '',
    finished_at TEXT DEFAULT '',
    work_dir TEXT DEFAULT '',
    device_id TEXT DEFAULT '',
    current_user TEXT DEFAULT '',
    app_version TEXT DEFAULT '',
    config_hash TEXT DEFAULT '',
    result_summary TEXT DEFAULT '',
    error TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS pipeline_stages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    stage TEXT NOT NULL,
    seq INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'PENDING',
    started_at TEXT DEFAULT '',
    finished_at TEXT DEFAULT '',
    input_manifest TEXT DEFAULT '',
    output_manifest TEXT DEFAULT '',
    counts TEXT DEFAULT '{}',
    error TEXT DEFAULT '',
    UNIQUE(run_id, stage)
);

CREATE TABLE IF NOT EXISTS artifacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    stage TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT 'data',
    path TEXT NOT NULL,
    rows INTEGER NOT NULL DEFAULT 0,
    cols INTEGER NOT NULL DEFAULT 0,
    bytes INTEGER NOT NULL DEFAULT 0,
    sha256 TEXT NOT NULL DEFAULT '',
    created_at TEXT DEFAULT '',
    UNIQUE(run_id, path)
);

CREATE TABLE IF NOT EXISTS upload_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL DEFAULT '',
    batch_id TEXT NOT NULL DEFAULT '',
    group_name TEXT DEFAULT '',
    project TEXT DEFAULT '',
    site TEXT DEFAULT '',
    zip_name TEXT DEFAULT '',
    zip_bytes INTEGER NOT NULL DEFAULT 0,
    zip_sha256 TEXT NOT NULL DEFAULT '',
    local_zip_count INTEGER NOT NULL DEFAULT 0,
    uploaded INTEGER,
    failed INTEGER,
    data_amount TEXT DEFAULT '',
    elapsed_seconds TEXT DEFAULT '',
    success_dir_path TEXT DEFAULT '',
    success_dir_found INTEGER NOT NULL DEFAULT 0,
    exit_code INTEGER,
    result TEXT NOT NULL DEFAULT '',
    log_path TEXT DEFAULT '',
    created_at TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS backup_outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT NOT NULL DEFAULT '',
    backup_path TEXT NOT NULL DEFAULT '',
    payload_path TEXT NOT NULL DEFAULT '',
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT DEFAULT '',
    updated_at TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT '',
    mode TEXT NOT NULL DEFAULT '',
    backup_path TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT ''
);

-- ============ 索引（原 19 个 + 新增） ============

CREATE INDEX IF NOT EXISTS idx_merged_boxes_batch_id ON merged_boxes(batch_id);
CREATE INDEX IF NOT EXISTS idx_merged_boxes_box_code ON merged_boxes(box_code);
CREATE INDEX IF NOT EXISTS idx_merged_boxes_process_code ON merged_boxes(process_code);
CREATE INDEX IF NOT EXISTS idx_merged_boxes_merge_date ON merged_boxes(merge_date);
CREATE INDEX IF NOT EXISTS idx_merged_boxes_shipment_date ON merged_boxes(shipment_date);
CREATE INDEX IF NOT EXISTS idx_merged_boxes_upload_time ON merged_boxes(upload_time);
CREATE INDEX IF NOT EXISTS idx_merged_boxes_source_device ON merged_boxes(source_device);
CREATE INDEX IF NOT EXISTS idx_merged_sns_batch_id ON merged_sns(batch_id);
CREATE INDEX IF NOT EXISTS idx_merged_sns_sn ON merged_sns(sn);
CREATE INDEX IF NOT EXISTS idx_merged_sns_box_code ON merged_sns(box_code);
CREATE INDEX IF NOT EXISTS idx_merged_sns_process_code ON merged_sns(process_code);
CREATE INDEX IF NOT EXISTS idx_merged_sns_merge_date ON merged_sns(merge_date);
CREATE INDEX IF NOT EXISTS idx_abnormal_data_batch_id ON abnormal_data(batch_id);
CREATE INDEX IF NOT EXISTS idx_abnormal_data_sn ON abnormal_data(sn);
CREATE INDEX IF NOT EXISTS idx_abnormal_data_process_code ON abnormal_data(process_code);
CREATE INDEX IF NOT EXISTS idx_abnormal_data_shipment_date ON abnormal_data(shipment_date);
CREATE INDEX IF NOT EXISTS idx_abnormal_data_upload_time ON abnormal_data(upload_time);
CREATE INDEX IF NOT EXISTS idx_abnormal_data_merge_date ON abnormal_data(merge_date);
CREATE INDEX IF NOT EXISTS idx_skipped_items_batch_id ON skipped_items(batch_id);
CREATE INDEX IF NOT EXISTS idx_skipped_items_reason_category ON skipped_items(reason_category);
CREATE INDEX IF NOT EXISTS idx_skipped_items_shipment_date ON skipped_items(shipment_date);
CREATE INDEX IF NOT EXISTS idx_skipped_items_upload_time ON skipped_items(upload_time);
CREATE INDEX IF NOT EXISTS idx_skipped_items_merge_date ON skipped_items(merge_date);

CREATE INDEX IF NOT EXISTS idx_pipeline_runs_status ON pipeline_runs(status);
CREATE INDEX IF NOT EXISTS idx_pipeline_stages_run_id ON pipeline_stages(run_id);
CREATE INDEX IF NOT EXISTS idx_artifacts_run_id ON artifacts(run_id);
CREATE INDEX IF NOT EXISTS idx_upload_ledger_run_id ON upload_ledger(run_id);
CREATE INDEX IF NOT EXISTS idx_upload_ledger_batch_id ON upload_ledger(batch_id);
CREATE INDEX IF NOT EXISTS idx_backup_outbox_status ON backup_outbox(status);
