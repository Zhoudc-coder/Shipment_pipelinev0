"""合并核心（perform_merge）小样本测试：行数守恒 + 异常行口径。"""
import tempfile
import unittest
from pathlib import Path

from core.merge.file_parser import parse_filename
from core.merge.merger import perform_merge, is_abnormal_row, is_all_empty


class TestIsAbnormalRow(unittest.TestCase):
    def test_abnormal(self):
        row = ["SN"] + [0] * 10 + ["extra"]  # 第 2~11 列全 0
        self.assertTrue(is_abnormal_row(row))

    def test_not_abnormal(self):
        row = ["SN"] + [0] * 9 + [1] + ["extra"]
        self.assertFalse(is_abnormal_row(row))

    def test_too_short(self):
        self.assertFalse(is_abnormal_row(["SN", 0, 0]))


class TestPerformMerge(unittest.TestCase):
    def _write(self, d: Path, name: str, rows: list[list]):
        p = d / name
        with open(p, "w", encoding="utf-8-sig", newline="") as f:
            f.write("SN,FAI112-4,FAI112-1,箱码\n")
            for r in rows:
                f.write(",".join(str(x) for x in r) + "\n")
        return p

    def test_row_conservation(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            src = d / "src"
            out = d / "out"
            src.mkdir(); out.mkdir()

            f1 = self._write(src, "M2177-261201-001-v18.csv", [
                ["SN1", 1, 2, "B1"], ["SN2", 3, 4, "B2"],
            ])
            f2 = self._write(src, "M2177-261201-002-v18.csv", [
                ["SN3", 5, 6, "B3"],
            ])
            bi1 = parse_filename(f1)
            bi2 = parse_filename(f2)

            res = perform_merge(
                [(f1, bi1), (f2, bi2)], out, "汇总文件",
                special_mode=True, upload_start="2026-12-01 00:00", upload_end="2026-12-01 23:59",
                ignore_sn_format=True, ignore_box_format=True, read_box_and_version=False,
                check_duplicates=False, classify_by_header=False,
                unify_version_when_ignore_box=True, summary_format_is_csv=True,
            )
            self.assertTrue(res.success, res.error)
            self.assertEqual(len(res.output_files), 1)
            self.assertEqual(res.counts["total_rows"], 3)
            self.assertEqual(res.counts["valid_rows"], 3)
            self.assertEqual(len(res.sn_records), 3)
            # M-04 行数守恒通过
            self.assertTrue(res.checks[-1].passed)
            # 输出文件名含 v18（业务约定）
            self.assertIn("-v18", res.output_files[0])

    def test_abnormal_row_recorded_but_kept(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            src = d / "src"; out = d / "out"
            src.mkdir(); out.mkdir()
            # SN + 第2~11列全0（异常行）→ 仍计入汇总 + 记 abnormal
            f1 = self._write(src, "M2177-261201-001-v18.csv", [["SN1"] + [0] * 10])
            bi1 = parse_filename(f1)
            res = perform_merge(
                [(f1, bi1)], out, "汇总文件",
                special_mode=True, upload_start="2026-12-01 00:00", upload_end="2026-12-01 23:59",
                ignore_sn_format=True, ignore_box_format=True, read_box_and_version=False,
                check_duplicates=False, classify_by_header=False,
            )
            self.assertTrue(res.success)
            self.assertEqual(res.counts["valid_rows"], 1)       # 仍计入汇总
            self.assertEqual(res.counts["abnormal_rows"], 1)    # 且单独记录
            self.assertEqual(len(res.abnormal_records), 1)


if __name__ == "__main__":
    unittest.main()
