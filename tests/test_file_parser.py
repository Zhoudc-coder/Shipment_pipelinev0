"""文件名解析 / SN 校验测试。"""
import tempfile
import unittest
from pathlib import Path

from core.merge.file_parser import (
    extract_version, validate_sn, parse_filename,
    parse_filename_without_box_and_version,
)


class TestExtractVersion(unittest.TestCase):
    def test_english_paren_lower(self):
        self.assertEqual(extract_version("abc(v18)"), "18")

    def test_chinese_paren_lower(self):
        self.assertEqual(extract_version("abc（v17）"), "17")

    def test_english_paren_upper(self):
        self.assertEqual(extract_version("abc(V16)"), "16")

    def test_chinese_paren_upper(self):
        self.assertEqual(extract_version("abc（V15）"), "15")

    def test_bare_lower(self):
        self.assertEqual(extract_version("abcv14xyz"), "14")

    def test_none(self):
        self.assertIsNone(extract_version("no_version_here"))


class TestValidateSn(unittest.TestCase):
    VALID = "CYVHZB01CQ00001H3K+A7+A2+906+881+870+875+0+0"

    def test_valid(self):
        self.assertTrue(validate_sn(self.VALID))

    def test_segment_count(self):
        self.assertFalse(validate_sn("CYVHZB01CQ00001H3K+A7+A2"))

    def test_prefix_len(self):
        self.assertFalse(validate_sn("CYVHZB01CQ0000H3K+A7+A2+9+8+8+8+7+0"))  # 17 位首段

    def test_prefix_wrong(self):
        self.assertFalse(validate_sn("XYZHZB01CQ00001H3K+A7+A2+9+8+8+8+7+0+0"))

    def test_suffix_wrong(self):
        self.assertFalse(validate_sn("CYVHZB01CQ00001XYZ+A7+A2+9+8+8+8+7+0+0"))

    def test_empty_segment(self):
        self.assertFalse(validate_sn("CYVHZB01CQ00001H3K++A2+9+8+8+8+7+0+0"))

    def test_empty_sn(self):
        self.assertFalse(validate_sn(""))
        self.assertFalse(validate_sn(None))


class TestParseFilename(unittest.TestCase):
    def _make(self, name: str) -> Path:
        d = tempfile.mkdtemp()
        p = Path(d) / name
        p.write_text("x", encoding="utf-8")
        return p

    def test_parse_standard(self):
        p = self._make("M2177-261201-001-v18.csv")
        info = parse_filename(p)
        self.assertIsNotNone(info)
        self.assertEqual(info.box_code, "M2177-261201-001-v18")
        self.assertEqual(info.version, "18")
        self.assertEqual(info.package_date, "2026-12-01")

    def test_parse_without_version_returns_none(self):
        p = self._make("M2177-261201-001.csv")
        self.assertIsNone(parse_filename(p))

    def test_fast_mode_placeholder(self):
        p = self._make("M2177-261201-001.csv")
        info = parse_filename_without_box_and_version(p)
        self.assertIsNotNone(info)
        self.assertIsNone(info.box_code)
        self.assertEqual(info.version, "0")
        self.assertEqual(info.package_date, "2026-12-01")


if __name__ == "__main__":
    unittest.main()
