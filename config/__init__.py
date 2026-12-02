"""配置层：默认值、schema 校验、旧配置迁移。

配置读取必须经 config.schema，业务模块不得直接 json.load。
"""
from config.defaults import DEFAULT_CONFIG
from config.schema import AppConfig, load_config, validate_config

__all__ = ["DEFAULT_CONFIG", "AppConfig", "load_config", "validate_config"]
