"""ZIP 打包 + 校验测试。"""
import tempfile
import unittest
import zipfile
from pathlib import Path

from core.pack.zipper import zip_csv, verify_zip, DATA_MEMBER


class TestZipper(unittest.TestCase):
    def _csv(self, d: Path, content: bytes = b"a,b\n1,2\n") -> Path:
        p = d / "DATA.csv"
        p.write_bytes(content)
        return p

    def test_zip_and_verify_ok(self):
        with tempfile.TemporaryDirectory() as d:
            csv = self._csv(Path(d))
            zp = zip_csv(csv, Path(d) / "DATA.zip")
            ok, errs = verify_zip(zp, csv)
            self.assertTrue(ok, errs)
            # 成员仅 DATA.csv
            with zipfile.ZipFile(zp) as z:
                self.assertEqual(z.namelist(), [DATA_MEMBER])

    def test_verify_sha_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            csv = self._csv(Path(d))
            zp = zip_csv(csv, Path(d) / "DATA.zip")
            # 篡改源文件
            csv.write_bytes(b"changed")
            ok, errs = verify_zip(zp, csv)
            self.assertFalse(ok)
            self.assertTrue(any("SHA256" in e for e in errs))

    def test_zip_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            csv = self._csv(Path(d))
            zp = zip_csv(csv, Path(d) / "DATA.zip")
            with self.assertRaises(FileExistsError):
                zip_csv(csv, Path(d) / "DATA.zip", overwrite=False)


if __name__ == "__main__":
    unittest.main()
