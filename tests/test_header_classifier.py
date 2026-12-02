"""表头族分类 / 兼容判定测试。"""
import unittest

from core.merge.header_classifier import (
    normalize_title_cell, titles_compatible, classify_titles, describe_title_diff,
)


class TestNormalize(unittest.TestCase):
    def test_nbsp_fullwidth(self):
        self.assertEqual(normalize_title_cell("\u00a0SN\u3000"), "SN")

    def test_bom_zw(self):
        self.assertEqual(normalize_title_cell("\ufeff\u200bSN\u200d"), "SN")

    def test_none(self):
        self.assertEqual(normalize_title_cell(None), "")


class TestCompatible(unittest.TestCase):
    def test_equal_length(self):
        self.assertTrue(titles_compatible(["A", "B"], ["X", "Y"]))  # 等长即兼容

    def test_prefix(self):
        self.assertTrue(titles_compatible(["A", "B"], ["A", "B", "C"]))  # 短是长前缀

    def test_non_prefix(self):
        self.assertFalse(titles_compatible(["A", "C"], ["A", "B", "C"]))

    def test_none(self):
        self.assertFalse(titles_compatible(None, ["A"]))


class TestClassify(unittest.TestCase):
    def test_two_families(self):
        items = [("f1", ["A", "B", "C"]), ("f2", ["X", "Y"]), ("f3", ["A", "B", "C", "D"])]
        families, failed = classify_titles(items)
        self.assertEqual(failed, [])
        self.assertEqual(len(families), 2)  # A 族 + X 族

    def test_prefix_same_family_longest_header(self):
        items = [("f1", ["A", "B"]), ("f2", ["A", "B", "C"])]
        families, _ = classify_titles(items)
        self.assertEqual(len(families), 1)
        self.assertEqual(families[0]["title_row"], ("A", "B", "C"))  # 族内最长
        self.assertEqual(families[0]["lengths"], {2, 3})

    def test_empty_title_failed(self):
        items = [("f1", [])]
        families, failed = classify_titles(items)
        self.assertEqual(families, [])
        self.assertEqual(len(failed), 1)


class TestDescribeDiff(unittest.TestCase):
    def test_diff(self):
        s = describe_title_diff(["A", "B"], ["A", "C"])
        self.assertIn("第2列", s)


if __name__ == "__main__":
    unittest.main()
