"""断言 + 配置校验测试。"""
import tempfile
import unittest
from pathlib import Path

from core.pipeline.assertions import (
    assert_merge_row_conservation, assert_stack_row_count,
    assert_stack_unique_ids, assert_exact_columns,
)
from core.stack.writer import OUTPUT_COLUMNS
from config.defaults import build_default_config
from config.schema import validate_config, ConfigError, load_config


class TestAssertions(unittest.TestCase):
    def test_merge_conservation(self):
        self.assertTrue(assert_merge_row_conservation(100, 90, 10).passed)
        self.assertFalse(assert_merge_row_conservation(100, 90, 5).passed)

    def test_stack_rows(self):
        self.assertTrue(assert_stack_row_count(25680, 28, 719040).passed)
        self.assertFalse(assert_stack_row_count(25680, 28, 719000).passed)

    def test_unique_ids(self):
        self.assertTrue(assert_stack_unique_ids(["a", "b", "c"]).passed)
        self.assertFalse(assert_stack_unique_ids(["a", "b", "a"]).passed)

    def test_exact_columns(self):
        self.assertTrue(assert_exact_columns(OUTPUT_COLUMNS, OUTPUT_COLUMNS).passed)
        self.assertFalse(assert_exact_columns(["a"], OUTPUT_COLUMNS).passed)


class TestConfig(unittest.TestCase):
    def test_default_valid(self):
        validate_config(build_default_config())  # 不抛即通过

    def test_invalid_operation(self):
        cfg = build_default_config()
        cfg["stack"]["items"][0]["operation"] = "bogus"
        with self.assertRaises(ConfigError):
            validate_config(cfg)

    def test_duplicate_output(self):
        cfg = build_default_config()
        cfg["stack"]["items"][1]["output"] = cfg["stack"]["items"][0]["output"]
        with self.assertRaises(ConfigError):
            validate_config(cfg)

    def test_load_config(self):
        cfg = build_default_config()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "config.json"
            import json
            p.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
            app = load_config(p)
            self.assertEqual(app.get("stack", "decimal_places"), 3)
            self.assertEqual(len(app.config_hash()), 64)

    def test_wrong_schema_version(self):
        cfg = build_default_config()
        cfg["schema_version"] = 99
        with self.assertRaises(ConfigError):
            validate_config(cfg)


if __name__ == "__main__":
    unittest.main()
