"""扫描完整性 gate 测试。"""
import tempfile
import unittest
from pathlib import Path

from core.merge.scanner import scan_all, natural_key


class TestScanner(unittest.TestCase):
    def test_natural_key(self):
        self.assertLess(natural_key("f2.csv"), natural_key("f10.csv"))

    def test_scan_ok(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            dev = root / "Hinge-4346"
            dev.mkdir()
            (dev / "a.csv").write_text("x")
            (dev / "b.xlsx").write_text("y")
            (dev / "ignore.txt").write_text("z")  # 非 csv/xlsx 忽略
            result = scan_all([dev])
            self.assertFalse(result.failed)
            self.assertEqual(result.scanned_files, 2)
            self.assertEqual(result.directories[0].status, "ok")

    def test_missing_dir_fails_gate(self):
        result = scan_all([Path("/nonexistent/Hinge-4346")])
        self.assertTrue(result.failed)
        self.assertEqual(result.directories[0].status, "missing")

    def test_sorted_scan_deterministic(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            dev = root / "H"
            dev.mkdir()
            for n in ["f10.csv", "f2.csv", "f1.csv"]:
                (dev / n).write_text("x")
            r1 = scan_all([dev])
            r2 = scan_all([dev])
            names1 = [Path(f.path).name for f in r1.directories[0].files]
            names2 = [Path(f.path).name for f in r2.directories[0].files]
            self.assertEqual(names1, ["f1.csv", "f2.csv", "f10.csv"])
            self.assertEqual(names1, names2)


if __name__ == "__main__":
    unittest.main()
