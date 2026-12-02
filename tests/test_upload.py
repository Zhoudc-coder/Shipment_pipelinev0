"""serin 输出解析 / 诊断 / _success 二次确认测试。"""
import tempfile
import unittest
from pathlib import Path

from core.upload.serin_client import parse_upload_output, build_send_args
from core.upload.diagnose import parse_diagnose_output, diagnose_all_passed
from core.upload.success_checker import find_success_match, confirm_success, top_level_zip_exists
from core.hashing import sha256_bytes

SUCCESS = (
    "Upload finished successfully.\n"
    "Total files uploaded: 1\n"
    "Total files failed to upload: 0\n"
    "Total data amount uploaded: 7.9 MiB\n"
    "Total time: 12.3 s\n"
)


class TestSerinParse(unittest.TestCase):
    def test_success(self):
        r = parse_upload_output(SUCCESS, local_zip_count=1)
        self.assertEqual(r.level, "success")
        self.assertEqual(r.uploaded, 1)
        self.assertEqual(r.failed, 0)

    def test_partial_failed(self):
        text = "Total files uploaded: 1\nTotal files failed to upload: 1\n"
        r = parse_upload_output(text, local_zip_count=2)
        self.assertEqual(r.level, "warning")

    def test_count_mismatch(self):
        r = parse_upload_output(SUCCESS, local_zip_count=2)
        self.assertEqual(r.level, "warning")  # uploaded=1 != local 2

    def test_error_keyword_tightened(self):
        text = SUCCESS + "[ERROR] upload failed\n"
        r = parse_upload_output(text, local_zip_count=1)
        self.assertTrue(r.has_error)
        self.assertEqual(r.level, "error")

    def test_filename_not_triggering_error(self):
        # 文件名/URL 含 ERROR 字样，行首无标记，不应误判
        text = SUCCESS + "path=/ERROR-logs/file.zip\n"
        r = parse_upload_output(text, local_zip_count=1)
        self.assertFalse(r.has_error)

    def test_build_send_args(self):
        self.assertEqual(
            build_send_args("X5181", "INSIGHTACORN", "/tmp/up"),
            ["send", "-p", "X5181", "-s", "INSIGHTACORN", "-d", "/tmp/up"],
        )


class TestDiagnose(unittest.TestCase):
    def test_all_passed(self):
        text = (
            "Serin gateway connectivity is healthy.\n"
            "Serin Token Service connectivity is healthy.\n"
            "Serin storage connectivity is healthy.\n"
            "Uploaded a test file x for product y.\n"
        )
        ok, missing = diagnose_all_passed(text, exit_code=0)
        self.assertTrue(ok)
        self.assertEqual(missing, [])

    def test_missing(self):
        ok, missing = diagnose_all_passed("Serin gateway connectivity is healthy.\nother", exit_code=0)
        self.assertFalse(ok)
        self.assertEqual(len(missing), 3)


class TestSuccessChecker(unittest.TestCase):
    def _make_success_tree(self, d: Path, content: bytes) -> tuple[Path, str, int]:
        """构造 _success/<proj>/<site>/<date>/<hour>/<ts>/DATA.zip，返回 (zip路径, sha, bytes)。"""
        zpath = d / "_success" / "1528515" / "AH-IPLH" / "2026-12-01" / "03" / "14_51_968682_c2b88abb" / "DATA.zip"
        zpath.parent.mkdir(parents=True, exist_ok=True)
        zpath.write_bytes(content)
        return zpath, sha256_bytes(content), len(content)

    def test_confirm_success(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            zpath, sha, n = self._make_success_tree(d, b"zipdata")
            ok, path = confirm_success(d, "DATA.zip", sha, n)
            self.assertTrue(ok)
            self.assertEqual(Path(path), zpath)

    def test_top_level_residual_unconfirmed(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            _, sha, n = self._make_success_tree(d, b"zipdata")
            (d / "DATA.zip").write_bytes(b"zipdata")  # 顶层残留
            ok, _ = confirm_success(d, "DATA.zip", sha, n)
            self.assertFalse(ok)

    def test_no_success_dir(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(confirm_success(Path(d), "DATA.zip", "sha", 7)[0])


if __name__ == "__main__":
    unittest.main()
