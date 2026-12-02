"""旧三份配置（merge / stack / upload）+ gui_state → 统一 config.json。

只负责数据映射；备份旧文件为 .bak 由调用方（services）负责。
未知字段保留（不丢弃），缺失字段补默认。
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from config.defaults import build_default_config


def _load_json(path: Path | str | None) -> dict:
    if not path:
        return {}
    p = Path(path)
    if not p.exists():
        return {}
    try:
        with p.open("r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


# 旧 merge config 字段 → 新 merge 段（同名映射）
_MERGE_FIELDS = [
    "log_dir", "retention_days", "auto_export_boxes", "auto_check_prev_days",
    "special_mode_default", "ignore_box_format", "unify_version_when_ignore_box",
    "ignore_sn_format", "check_duplicates", "summary_format_is_csv",
    "classify_by_header", "read_box_and_version", "export_by_version",
    "source_dir", "source_subdirs", "force_merge_on_gap", "backup_dir",
]

# 旧 stack config 字段 → 新 stack 段（同名映射）
_STACK_FIELDS = [
    "vendor_site_code", "target_site_code", "station_type", "decimal_places",
    "sn_column", "time_column", "timezone", "output_suffix",
    "default_spec_min", "default_spec_max", "sn_validation", "items",
]

# 旧 upload config 字段 → 新 upload 段（同名映射）
_UPLOAD_FIELDS = [
    "serin_executable", "server_url", "upload_patterns", "last_group", "groups",
]


def migrate(
    merge_config_path: Path | str | None = None,
    stack_config_path: Path | str | None = None,
    upload_config_path: Path | str | None = None,
    gui_state_path: Path | str | None = None,
) -> dict:
    """合并旧三份配置与 gui_state，返回统一 config dict（未校验，调用方校验）。"""
    merged = build_default_config()

    merge_cfg = _load_json(merge_config_path)
    for key in _MERGE_FIELDS:
        if key in merge_cfg:
            merged["merge"][key] = copy.deepcopy(merge_cfg[key])
    # 旧 merge config 可能存在的额外未知字段一并保留
    for key, val in merge_cfg.items():
        if key not in _MERGE_FIELDS:
            merged["merge"][key] = copy.deepcopy(val)

    stack_cfg = _load_json(stack_config_path)
    for key in _STACK_FIELDS:
        if key in stack_cfg:
            merged["stack"][key] = copy.deepcopy(stack_cfg[key])
    for key, val in stack_cfg.items():
        if key not in _STACK_FIELDS:
            merged["stack"][key] = copy.deepcopy(val)

    upload_cfg = _load_json(upload_config_path)
    for key in _UPLOAD_FIELDS:
        if key in upload_cfg:
            merged["upload"][key] = copy.deepcopy(upload_cfg[key])
    for key, val in upload_cfg.items():
        if key not in _UPLOAD_FIELDS:
            merged["upload"][key] = copy.deepcopy(val)

    # gui_state：Build / Config / stop_on_row_error 作为「上次值」迁移；BatchID 日期不迁移。
    gui = _load_json(gui_state_path)
    if isinstance(gui.get("build"), str) and gui["build"].strip():
        merged["stack"]["last_build"] = gui["build"].strip()
    if isinstance(gui.get("config"), str) and gui["config"].strip():
        merged["stack"]["last_config"] = gui["config"].strip()
    if isinstance(gui.get("stop_on_row_error"), bool):
        merged["stack"]["stop_on_row_error"] = gui["stop_on_row_error"]

    return merged


def write_unified_config(config: dict, dest: Path | str) -> Path:
    """把统一 config 写到目标文件（原子写）。"""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)
    tmp.replace(dest)
    return dest
