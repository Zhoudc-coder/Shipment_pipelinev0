"""堆叠运算 / 校验 / 输出契约测试。"""
import math
import unittest

import pandas as pd

from core.stack.engine import calculate_item_value, is_na
from core.stack.validator import (
    get_required_columns, validate_sn_values, check_spec,
    convert_numeric, get_enabled_items,
)
from core.stack.writer import OUTPUT_COLUMNS, build_batch_id, normalize_batch_date, build_output_records


def _valid_sn() -> str:
    return "CYV" + "A" * 45  # 长度 48，CYV 前缀


class TestEngine(unittest.TestCase):
    def test_operations(self):
        self.assertEqual(calculate_item_value([5], "direct"), 5)
        self.assertEqual(calculate_item_value([3, 5], "abs_diff"), 2)
        self.assertEqual(calculate_item_value([5, 3], "difference"), 2)
        self.assertEqual(calculate_item_value([2, 4, 6], "average"), 4)
        self.assertEqual(calculate_item_value([7], "average"), 7)
        self.assertEqual(calculate_item_value([1, 2, 3], "sum"), 6)
        self.assertEqual(calculate_item_value([3, 1, 2], "min"), 1)
        self.assertEqual(calculate_item_value([3, 1, 2], "max"), 3)
        self.assertEqual(calculate_item_value([2, 3, 4], "multiply"), 24)
        self.assertEqual(calculate_item_value([10, 2], "divide"), 5)

    def test_nan_returns_none(self):
        self.assertIsNone(calculate_item_value([float("nan"), 1], "average"))

    def test_divide_zero_returns_none(self):
        self.assertIsNone(calculate_item_value([10, 0], "divide"))

    def test_is_na(self):
        self.assertTrue(is_na(float("nan")))
        self.assertTrue(is_na(None))
        self.assertFalse(is_na(0.0))


class TestValidator(unittest.TestCase):
    def _stack_cfg(self):
        return {
            "sn_column": "SN",
            "time_column": "T",
            "vendor_site_code": "AMHU", "target_site_code": "IPLH", "station_type": "AOI",
            "decimal_places": 3, "timezone": "Asia/Shanghai",
            "default_spec_min": 13.0, "default_spec_max": 15.0,
            "sn_validation": {"enabled": True, "required_prefix": "CYV", "required_length": 48},
            "items": [
                {"enabled": True, "output": "FAI112.4", "operation": "direct", "inputs": ["FAI112-4"], "spec_check": True},
                {"enabled": True, "output": "FAI112.1", "operation": "direct", "inputs": ["FAI112-1"], "spec_check": True},
                {"enabled": True, "output": "AVE", "operation": "average", "inputs": ["FAI112-4", "FAI112-1"], "spec_check": False},
                {"enabled": False, "output": "DISABLED", "operation": "direct", "inputs": ["FAI112-4"], "spec_check": False},
            ],
        }

    def test_required_columns(self):
        cols = get_required_columns(self._stack_cfg())
        self.assertEqual(cols, ["SN", "T", "FAI112-4", "FAI112-1"])

    def test_sn_validation(self):
        df = pd.DataFrame({"SN": [_valid_sn(), "BAD", "CYV" + "B" * 44]})  # 第二个非 CYV 长度错；第三个长度 47
        ok, bad = validate_sn_values(df, self._stack_cfg())
        self.assertFalse(ok)
        self.assertEqual(len(bad), 2)

    def test_spec_check_boundary_and_out_of_range(self):
        df = pd.DataFrame({
            "SN": [_valid_sn(), _valid_sn(), _valid_sn(), _valid_sn()],
            "T": ["2026-11-30 10:00"] * 4,
            "FAI112-4": [14.0, 13.0, 15.0, 16.0],  # 合法、下界、上界、越界
            "FAI112-1": [14.0, 14.0, 14.0, 14.0],
        })
        num = convert_numeric(df, self._stack_cfg())
        ok, bad = check_spec(num, self._stack_cfg())
        self.assertFalse(ok)
        self.assertEqual(len(bad), 1)  # 仅 16.0 越界（13.0/15.0 含等于合法）

    def test_spec_check_nan_fails(self):
        df = pd.DataFrame({
            "SN": [_valid_sn()], "T": ["2026-11-30 10:00"],
            "FAI112-4": [float("nan")], "FAI112-1": [14.0],
        })
        num = convert_numeric(df, self._stack_cfg())
        ok, bad = check_spec(num, self._stack_cfg())
        self.assertFalse(ok)  # spec 项 NaN → 失败（业务规则）


class TestWriter(unittest.TestCase):
    def test_output_columns_order(self):
        self.assertEqual(OUTPUT_COLUMNS, [
            "SerialNumber", "VendorSiteCode", "TargetSiteCode", "Build", "Config",
            "StationType", "TestStartTime", "FAI", "Measurement", "UniqueID", "BatchID",
        ])

    def test_batch_id(self):
        self.assertEqual(build_batch_id("AH-AMP1-A2-CSV18", "2026/11/30"), "AH-AMP1-A2-CSV18#20261130")
        self.assertEqual(normalize_batch_date("2026-04-08"), "20260408")

    def test_build_output_records(self):
        cfg = {
            "sn_column": "SN", "time_column": "T",
            "vendor_site_code": "AMHU", "target_site_code": "IPLH", "station_type": "AOI",
            "decimal_places": 3, "timezone": "Asia/Shanghai",
            "sn_validation": {"enabled": True, "required_prefix": "CYV", "required_length": 48},
            "items": [
                {"enabled": True, "output": "FAI112.4", "operation": "direct", "inputs": ["FAI112-4"], "spec_check": True},
                {"enabled": True, "output": "FAI112.1", "operation": "direct", "inputs": ["FAI112-1"], "spec_check": True},
            ],
        }
        sn = _valid_sn()
        df = pd.DataFrame({
            "SN": [sn, sn], "T": ["2026-11-30 10:00:00", "2026-11-30 10:01:00"],
            "FAI112-4": [14.0, 14.5], "FAI112-1": [13.5, 13.0],
        })
        recs = build_output_records(df, cfg, "RAMP", "AH-AMP1-A2-CSV18", "2026/11/30")
        self.assertEqual(len(recs), 4)  # 2 行 × 2 items
        self.assertEqual(recs[0]["UniqueID"], f"{sn}_FAI112.4")
        self.assertEqual(recs[0]["BatchID"], "AH-AMP1-A2-CSV18#20261130")
        self.assertEqual(recs[0]["FAI"], "FAI112.4")


if __name__ == "__main__":
    unittest.main()
