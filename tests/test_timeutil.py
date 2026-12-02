"""自动模式时间范围（方案 A）+ 时间解析测试。"""
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from core.timeutil import (
    SHANGHAI, compute_auto_range, parse_dt, floor_to_minute,
    format_minute, format_second, in_range,
)


class TestParseDt(unittest.TestCase):
    def test_parse_minute(self):
        dt = parse_dt("2026-12-01 10:12")
        self.assertEqual(dt.hour, 10)
        self.assertEqual(dt.minute, 12)
        self.assertEqual(dt.second, 0)

    def test_parse_second(self):
        dt = parse_dt("2026-12-01 10:12:35")
        self.assertEqual(dt.second, 35)

    def test_parse_invalid(self):
        self.assertIsNone(parse_dt("not-a-date"))
        self.assertIsNone(parse_dt(""))
        self.assertIsNone(parse_dt(None))

    def test_floor_to_minute(self):
        dt = datetime(2026, 12, 1, 10, 12, 35, 999999, tzinfo=SHANGHAI)
        f = floor_to_minute(dt)
        self.assertEqual((f.hour, f.minute, f.second), (10, 12, 0))


class TestComputeAutoRange(unittest.TestCase):
    def test_scheme_a_second_precision_history(self):
        """方案 A：上次 end 秒精度 → start floor 到分钟，end 精确到秒。"""
        now = datetime(2026, 12, 1, 12, 30, 57, tzinfo=SHANGHAI)
        r = compute_auto_range("2026-12-01 10:12:35", now=now)
        self.assertEqual(r, ("2026-12-01 10:12", "2026-12-01 12:30:57"))

    def test_scheme_a_minute_precision_history(self):
        """历史旧数据是分钟精度，floor 后不变。"""
        now = datetime(2026, 12, 1, 12, 30, 57, tzinfo=SHANGHAI)
        r = compute_auto_range("2026-12-01 10:12", now=now)
        self.assertEqual(r, ("2026-12-01 10:12", "2026-12-01 12:30:57"))

    def test_first_run_returns_none(self):
        self.assertIsNone(compute_auto_range(None))
        self.assertIsNone(compute_auto_range(""))

    def test_unparseable_history_returns_none(self):
        self.assertIsNone(compute_auto_range("garbage", now=datetime(2026, 12, 1, tzinfo=SHANGHAI)))

    def test_closed_range_inclusive(self):
        start = parse_dt("2026-12-01 10:12")
        end = parse_dt("2026-12-01 12:30:57")
        self.assertTrue(in_range(start, start, end))   # 左闭
        self.assertTrue(in_range(end, start, end))     # 右闭


if __name__ == "__main__":
    unittest.main()
