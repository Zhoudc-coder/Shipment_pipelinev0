"""全部默认值。业务规则与开关的单一来源。

注意（业务已确认）：
- 自动模式：check_duplicates=0 / read_box_and_version=0 / ignore_sn_format=1 /
  ignore_box_format=1 / unify_version_when_ignore_box=1 / export_by_version=0，
  且 classify_by_header 在自动模式运行时被强制覆盖为 0（此处保留默认 1，手动模式用）。
- 普通模式入口 GUI 完全隐藏（legacy_normal_mode_visible=0），代码与配置项保留。
"""
from __future__ import annotations

SCHEMA_VERSION = 3

# 堆叠运算白名单（业务规则，§4.2.4）：9 种运算 + 各运算要求的输入列个数。
# None 表示「≥1 列」。
SUPPORTED_OPERATIONS = {
    "direct",
    "abs_diff",
    "difference",
    "average",
    "sum",
    "min",
    "max",
    "multiply",
    "divide",
}

OPERATION_INPUT_COUNTS = {
    "direct": 1,
    "abs_diff": 2,
    "difference": 2,
    "average": None,
    "sum": None,
    "min": None,
    "max": None,
    "multiply": None,
    "divide": 2,
}

DEFAULT_MERGE = {
    "log_dir": "D:/merge_log",
    "retention_days": 15,
    "auto_export_boxes": 0,
    "auto_check_prev_days": 1,
    "special_mode_default": 1,
    "legacy_normal_mode_visible": 0,
    "ignore_box_format": 1,
    "unify_version_when_ignore_box": 1,
    "ignore_sn_format": 1,
    "check_duplicates": 0,
    "summary_format_is_csv": 1,
    "classify_by_header": 1,
    "read_box_and_version": 0,
    "export_by_version": 0,
    "source_dir": "/Volumes/10.10.86.11/M2177/07.整轴出货数据",
    "source_subdirs": ["Hinge-4346", "Hinge-4471", "Hinge-4472"],
    "force_merge_on_gap": 1,
    "backup_dir": "/Volumes/10.10.86.11/M2177/03.QE/Merged_Log_Database",
}

DEFAULT_STACK_SN_VALIDATION = {
    "enabled": True,
    "required_prefix": "CYV",
    "required_length": 48,
}

# 28 项 FAI 映射（与 FAI112 config.json 完全一致，业务规则不得改动）。
DEFAULT_STACK_ITEMS = [
    {"enabled": True, "output": "FAI112.4", "operation": "direct", "inputs": ["FAI112-4"], "spec_check": True},
    {"enabled": True, "output": "FAI112.3", "operation": "direct", "inputs": ["FAI112-3"], "spec_check": True},
    {"enabled": True, "output": "FAI112.2", "operation": "direct", "inputs": ["FAI112-2"], "spec_check": True},
    {"enabled": True, "output": "FAI112.1", "operation": "direct", "inputs": ["FAI112-1"], "spec_check": True},
    {"enabled": True, "output": "FAI112_1/4", "operation": "abs_diff", "inputs": ["FAI112-4", "FAI112-1"], "spec_check": False},
    {"enabled": True, "output": "Ave(FAI112_1+112_4)", "operation": "average", "inputs": ["FAI112-4", "FAI112-1"], "spec_check": False},
    {"enabled": True, "output": "FAI115.1.20N", "operation": "average", "inputs": ["FAI115-1"], "spec_check": False},
    {"enabled": True, "output": "FAI115.2.20N", "operation": "average", "inputs": ["FAI115-2"], "spec_check": False},
    {"enabled": True, "output": "FAI115.3.20N", "operation": "average", "inputs": ["FAI115-3"], "spec_check": False},
    {"enabled": True, "output": "FAI115.4.20N", "operation": "average", "inputs": ["FAI115-4"], "spec_check": False},
    {"enabled": True, "output": "FAI116.1.20N", "operation": "average", "inputs": ["FAI116-1"], "spec_check": False},
    {"enabled": True, "output": "FAI116.2.20N", "operation": "average", "inputs": ["FAI116-2"], "spec_check": False},
    {"enabled": True, "output": "FAI116.3.20N", "operation": "average", "inputs": ["FAI116-3"], "spec_check": False},
    {"enabled": True, "output": "FAI116.4.20N", "operation": "average", "inputs": ["FAI116-4"], "spec_check": False},
    {"enabled": True, "output": "FAI 7_3_CV2", "operation": "average", "inputs": ["FAI 7_3_CV2 Free"], "spec_check": False},
    {"enabled": True, "output": "FAI122.1", "operation": "average", "inputs": ["FAI122_1"], "spec_check": False},
    {"enabled": True, "output": "FAI035_SW_P1", "operation": "direct", "inputs": ["FAI 35_1 Free"], "spec_check": False},
    {"enabled": True, "output": "FAI035_SW_P2", "operation": "direct", "inputs": ["FAI 35_2 Free"], "spec_check": False},
    {"enabled": True, "output": "FAI035_SW_P3", "operation": "direct", "inputs": ["FAI 35_3 Free"], "spec_check": False},
    {"enabled": True, "output": "FAI035_SW_P4", "operation": "direct", "inputs": ["FAI 35_4 Free"], "spec_check": False},
    {"enabled": True, "output": "FAI035_SW_P5", "operation": "direct", "inputs": ["FAI 35_5 Free"], "spec_check": False},
    {"enabled": True, "output": "FAI035_SW_P6", "operation": "direct", "inputs": ["FAI 35_6 Free"], "spec_check": False},
    {"enabled": True, "output": "FAI035_SW_P7", "operation": "direct", "inputs": ["FAI 35_7 Free"], "spec_check": False},
    {"enabled": True, "output": "FAI035_SW_P8", "operation": "direct", "inputs": ["FAI 35_8 Free"], "spec_check": False},
    {"enabled": True, "output": "FAI035_SW_P9", "operation": "direct", "inputs": ["FAI 35_9 Free"], "spec_check": False},
    {"enabled": True, "output": "FAI035_SW_P10", "operation": "direct", "inputs": ["FAI 35_10 Free"], "spec_check": False},
    {"enabled": True, "output": "FAI035_SW_P11", "operation": "direct", "inputs": ["FAI 35_11 Free"], "spec_check": False},
    {"enabled": True, "output": "FAI035_SW_P12", "operation": "direct", "inputs": ["FAI 35_12 Free"], "spec_check": False},
]

DEFAULT_STACK = {
    "vendor_site_code": "AMHU",
    "target_site_code": "IPLH",
    "station_type": "AOI",
    "decimal_places": 3,
    "sn_column": "SN",
    "time_column": "Onekey_Open Test End Time",
    "timezone": "Asia/Shanghai",
    "output_suffix": "_stack_output.csv",  # 遗留字段，保留不删（不参与逻辑）
    "default_spec_min": 13.0,
    "default_spec_max": 15.0,
    "sn_validation": DEFAULT_STACK_SN_VALIDATION,
    "items": DEFAULT_STACK_ITEMS,
    # 上次输入值（沿用原 gui_state.json，BatchID 日期每次启动默认当天，不记忆）
    "last_build": "RAMP",
    "last_config": "AH-AMP1-A2-CSV18",
    "stop_on_row_error": True,
}

DEFAULT_UPLOAD = {
    "serin_executable": "C:/Tools/serin.exe",
    "server_url": "http://localhost:8080",
    "upload_patterns": ["*.zip"],
    "success_dir_name": "_success",
    "diagnose_required": True,
    "upload_timeout_seconds": 1800,
    "diagnose_timeout_seconds": 300,
    "retry_count": 2,
    "retry_backoff_seconds": [10, 30],
    "last_group": "X5181 - INSIGHTACORN",
    "groups": [
        {
            "name": "X5181 - INSIGHTACORN",
            "project": "X5181",
            "site": "INSIGHTACORN",
            "last_upload_path": "",
        }
    ],
}

DEFAULT_PIPELINE = {
    "default_mode": "auto",
    "auto_confirm": True,
    "default_lookback_hours": 24,
    "data_csv_name": "DATA.csv",
    "data_zip_name": "DATA.zip",
    "stage_timeout_seconds": {"merge": 7200, "stack": 3600, "pack": 600, "upload": 1800},
    "keep_runs_days": 30,
}

DEFAULT_APP = {
    "work_root": "D:/ShipmentWork",
    "single_instance": True,
    "app_version": "3.0.0",
}


def build_default_config() -> dict:
    """返回一份全新默认配置（深拷贝，避免共享可变引用）。"""
    import copy
    return {
        "schema_version": SCHEMA_VERSION,
        "app": copy.deepcopy(DEFAULT_APP),
        "merge": copy.deepcopy(DEFAULT_MERGE),
        "stack": copy.deepcopy(DEFAULT_STACK),
        "upload": copy.deepcopy(DEFAULT_UPLOAD),
        "pipeline": copy.deepcopy(DEFAULT_PIPELINE),
    }


DEFAULT_CONFIG = build_default_config()
