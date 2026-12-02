"""合并阶段业务规则常量与开关（业务规则，不得改动）。"""
from __future__ import annotations

import re

# 输出文件名中的业务版本（v18 约定）与内部占位版本（快速模式 v0）
FILENAME_VERSION = "18"
INTERNAL_VERSION = "0"

# 设备子文件夹命名匹配规则：H-数字、Hinge-数字（大小写不敏感）
DEVICE_NAME_PATTERN = re.compile(r"^h(?:inge)?-\d+", re.IGNORECASE)

REASON_LABELS = {
    'no_version': '文件未提取到版本号',
    'date_mismatch': '文件日期与选定日期不匹配',
    'upload_time_mismatch': '文件上传时间不在指定范围',
    'box_code_duplicate_db': '箱码已存在于数据库',
    'box_code_duplicate_batch': '同批次箱码重复',
    'read_error': '文件读取失败',
    'no_date': '文件日期无法确定',
    'sn_format': 'SN格式不符合',
    'empty_sn': 'SN为空（其他列有数据）',
    'sn_duplicate_db': 'SN与历史记录重复',
    'sn_duplicate_batch': '同批次SN重复',
    'row_too_wide': '行数据列数超过标题（已截断）',
    'file_moved': '文件不存在（可能被移动或删除）',
    'file_no_permission': '无权限访问文件',
    'file_busy': '文件被占用',
    'file_unstable': '文件在扫描后发生变化',
    'file_corrupt': '文件损坏',
    'file_stat_failed': '文件 stat 失败（扫描异常）',
}

SKIP_STATS_FILE_CATS = [
    'no_version', 'date_mismatch',
    'box_code_duplicate_db', 'box_code_duplicate_batch',
    'no_date',
    'file_moved', 'file_no_permission', 'file_busy', 'file_unstable', 'file_corrupt',
    'file_stat_failed', 'read_error',
]

SKIP_STATS_SN_CATS = [
    'sn_format', 'empty_sn', 'sn_duplicate_db',
    'sn_duplicate_batch', 'row_too_wide',
]

# 异常行判定：SN 之后的第 2~11 列（索引 1..10）全为 0（业务口径，判定不得改变）
ABNORMAL_ROW_COL_RANGE = (1, 11)
