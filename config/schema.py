"""配置数据类与校验（config.json 的唯一读取入口）。

- load_config：读取 + 补默认 + 校验。
- AppConfig：不可变快照 + config_hash。
- validate_config：纯函数，供迁移与单测复用。
"""
from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from config.defaults import (
    DEFAULT_CONFIG,
    SCHEMA_VERSION,
    SUPPORTED_OPERATIONS,
    OPERATION_INPUT_COUNTS,
)


def _sha256_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


class ConfigError(ValueError):
    pass


def _err(msg: str) -> ConfigError:
    return ConfigError(msg)


def validate_config(config: dict) -> None:
    """校验合并后的统一 config（四段）。校验失败抛 ConfigError。"""
    if not isinstance(config, dict):
        raise _err("config.json 顶层必须是 JSON Object")

    version = config.get("schema_version")
    if not isinstance(version, int) or version != SCHEMA_VERSION:
        raise _err(f"不支持的 schema_version：{version!r}，要求 {SCHEMA_VERSION}")

    # ---- merge ----
    merge = config.get("merge")
    if not isinstance(merge, dict):
        raise _err("merge 段缺失或不是 Object")
    rd = merge.get("retention_days")
    if not isinstance(rd, int) or rd <= 0:
        raise _err("merge.retention_days 必须是大于 0 的整数")
    ss = merge.get("source_subdirs")
    if ss is not None and not isinstance(ss, list):
        raise _err("merge.source_subdirs 必须是字符串数组")

    # ---- stack ----
    stack = config.get("stack")
    if not isinstance(stack, dict):
        raise _err("stack 段缺失或不是 Object")

    for key in ("vendor_site_code", "target_site_code", "station_type",
                "sn_column", "time_column", "timezone"):
        if not isinstance(stack.get(key), str) or not str(stack[key]).strip():
            raise _err(f"stack.{key} 必须是非空字符串")

    dp = stack.get("decimal_places")
    if not isinstance(dp, int) or not (0 <= dp <= 10):
        raise _err("stack.decimal_places 必须是 0~10 的整数")

    for key in ("default_spec_min", "default_spec_max"):
        if not isinstance(stack.get(key), (int, float)):
            raise _err(f"stack.{key} 必须是数字")
    if stack["default_spec_min"] >= stack["default_spec_max"]:
        raise _err("stack.default_spec_min 必须小于 default_spec_max")

    snv = stack.get("sn_validation")
    if not isinstance(snv, dict):
        raise _err("stack.sn_validation 缺失或不是 Object")
    if not isinstance(snv.get("enabled"), bool):
        raise _err("stack.sn_validation.enabled 必须是布尔值")
    if not isinstance(snv.get("required_prefix"), str) or not snv["required_prefix"].strip():
        raise _err("stack.sn_validation.required_prefix 必须是非空字符串")
    if not isinstance(snv.get("required_length"), int) or snv["required_length"] <= 0:
        raise _err("stack.sn_validation.required_length 必须是大于 0 的整数")

    items = stack.get("items")
    if not isinstance(items, list) or not items:
        raise _err("stack.items 必须是非空列表")
    enabled_items = [it for it in items if isinstance(it, dict) and it.get("enabled", True)]
    if not enabled_items:
        raise _err("stack.items 中没有启用的输出项目")
    seen_outputs: set[str] = set()
    for idx, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            raise _err(f"stack.items 第 {idx} 项必须是 Object")
        if not item.get("enabled", True):
            continue
        output_name = str(item.get("output", "")).strip()
        if not output_name:
            raise _err(f"stack.items 第 {idx} 项缺少 output")
        if output_name in seen_outputs:
            raise _err(f"stack.items 中 output 重复：{output_name}")
        seen_outputs.add(output_name)

        operation = str(item.get("operation", "")).strip()
        if operation not in SUPPORTED_OPERATIONS:
            raise _err(f"stack.items 第 {idx} 项 operation 不支持：{operation}")
        inputs = item.get("inputs")
        if not isinstance(inputs, list) or not inputs:
            raise _err(f"stack.items 第 {idx} 项 inputs 必须是非空列表")
        if any(not isinstance(c, str) or not c.strip() for c in inputs):
            raise _err(f"stack.items 第 {idx} 项 inputs 含空列名或非字符串列名")
        required = OPERATION_INPUT_COUNTS[operation]
        if required is not None and len(inputs) != required:
            raise _err(f"stack.items 第 {idx} 项 operation={operation} 要求 {required} 个 inputs，当前 {len(inputs)}")
        if item.get("spec_check", False):
            smin = item.get("spec_min", stack["default_spec_min"])
            smax = item.get("spec_max", stack["default_spec_max"])
            if not isinstance(smin, (int, float)) or not isinstance(smax, (int, float)):
                raise _err(f"stack.items 第 {idx} 项 spec_min/spec_max 必须是数字")
            if smin >= smax:
                raise _err(f"stack.items 第 {idx} 项 Spec 范围无效")

    # ---- upload ----
    upload = config.get("upload")
    if not isinstance(upload, dict):
        raise _err("upload 段缺失或不是 Object")
    groups = upload.get("groups")
    if not isinstance(groups, list) or not groups:
        raise _err("upload.groups 必须是非空列表")
    for g in groups:
        if not isinstance(g, dict):
            raise _err("upload.groups 中存在非 Object 项")
        for key in ("name", "project", "site"):
            if not isinstance(g.get(key), str) or not g[key].strip():
                raise _err(f"upload.groups 中的 {key} 必须是非空字符串")

    # ---- pipeline ----
    pipeline = config.get("pipeline")
    if not isinstance(pipeline, dict):
        raise _err("pipeline 段缺失或不是 Object")
    if pipeline.get("default_mode") not in ("auto", "manual"):
        raise _err("pipeline.default_mode 必须是 auto 或 manual")


def _merge_defaults(config: dict) -> dict:
    """用默认值补齐缺失字段（浅层补齐，items/groups 等列表整段替换默认）。"""
    base = copy.deepcopy(DEFAULT_CONFIG)
    for section in ("app", "merge", "stack", "upload", "pipeline"):
        if not isinstance(config.get(section), dict):
            continue
        base[section].update(config[section])
    # schema_version 由顶层单独处理
    if isinstance(config.get("schema_version"), int):
        base["schema_version"] = config["schema_version"]
    return base


def load_config(path: Path | str) -> "AppConfig":
    """读取 config.json，补齐默认、校验，返回不可变 AppConfig 快照。"""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(
            f"未找到配置文件：{p}\n\n请将 config.json 放在程序同一文件夹内。"
        )
    try:
        with p.open("r", encoding="utf-8-sig") as f:
            raw = json.load(f)
    except json.JSONDecodeError as exc:
        raise ConfigError(
            f"配置文件 JSON 格式错误：{p}\n第 {exc.lineno} 行第 {exc.colno} 列：{exc.msg}"
        ) from exc

    if not isinstance(raw, dict):
        raise ConfigError("config.json 顶层必须是 JSON Object")

    merged = _merge_defaults(raw)
    validate_config(merged)
    return AppConfig(merged, source_path=str(p))


@dataclass(frozen=True)
class AppConfig:
    """不可变配置快照。运行时使用同一份，manifest 记录 config_hash。"""

    data: dict
    source_path: str = ""

    def get(self, section: str, key: str, default: Any = None) -> Any:
        return self.data.get(section, {}).get(key, default)

    @property
    def merge(self) -> dict:
        return self.data["merge"]

    @property
    def stack(self) -> dict:
        return self.data["stack"]

    @property
    def upload(self) -> dict:
        return self.data["upload"]

    @property
    def pipeline(self) -> dict:
        return self.data["pipeline"]

    @property
    def app(self) -> dict:
        return self.data["app"]

    def enabled_items(self) -> list[dict]:
        return [it for it in self.stack["items"] if it.get("enabled", True)]

    def config_hash(self) -> str:
        """对影响结果的全部配置做稳定 SHA256。"""
        canonical = json.dumps(
            self.data, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        return _sha256_text(canonical)
