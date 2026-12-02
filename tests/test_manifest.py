"""manifest 读写 + 链式校验测试。"""
import tempfile
import unittest
from pathlib import Path

from core.manifest import save_manifest, load_manifest, verify_chain, verify_outputs
from core.models import Artifact, Manifest


class TestManifest(unittest.TestCase):
    def _make(self) -> Manifest:
        return Manifest(
            schema_version=1, run_id="r1", batch_id="b1", stage="stack",
            created_at="2026-12-01T10:00:00+08:00", app_version="3.0.0", config_hash="abc",
            inputs=[Artifact(path="01_merge/x.csv", sha256="sha-merge")],
            outputs=[Artifact(path="02_stack/DATA.csv", sha256="sha-stack", bytes=100, rows=10, cols=11)],
            counts={"input_rows": 10, "output_rows": 20},
            checks=[],
        )

    def test_roundtrip(self):
        m = self._make()
        with tempfile.TemporaryDirectory() as d:
            p = save_manifest(m, d)
            m2 = load_manifest(p)
            self.assertEqual(m2.run_id, "r1")
            self.assertEqual(m2.outputs[0].sha256, "sha-stack")
            self.assertEqual(m2.outputs[0].rows, 10)

    def test_verify_chain_ok(self):
        prev = Manifest(stage="merge", outputs=[Artifact(path="x.csv", sha256="aaa")])
        curr = Manifest(stage="stack", inputs=[Artifact(path="x.csv", sha256="aaa")])
        self.assertEqual(verify_chain(prev, curr), [])

    def test_verify_chain_mismatch(self):
        prev = Manifest(stage="merge", outputs=[Artifact(path="x.csv", sha256="aaa")])
        curr = Manifest(stage="stack", inputs=[Artifact(path="x.csv", sha256="bbb")])
        errs = verify_chain(prev, curr)
        self.assertEqual(len(errs), 1)

    def test_verify_outputs_sha(self):
        m = self._make()
        with tempfile.TemporaryDirectory() as d:
            import hashlib
            f = Path(d) / "DATA.csv"
            f.write_bytes(b"hello")
            m.outputs = [Artifact(path=str(f), sha256=hashlib.sha256(b"hello").hexdigest(),
                                  bytes=5, rows=1, cols=11)]
            self.assertEqual(verify_outputs(m), [])

    def test_verify_outputs_missing(self):
        m = self._make()
        m.outputs = [Artifact(path="/nonexistent/never.csv", sha256="x")]
        self.assertEqual(len(verify_outputs(m)), 1)


if __name__ == "__main__":
    unittest.main()
