"""集成测试：stack → pack → upload 全链路（小样本 + mock serin）。"""
import shutil
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from config.defaults import build_default_config
from config.schema import AppConfig
from core.models import Artifact, Manifest, StageStatus
from core.upload.serin_client import ProcessResult
from core.stack.validator import get_required_columns
from core.manifest import save_manifest
from services.run_service import RunService


def _valid_sn(i: int) -> str:
    return f"CYV{i:045d}"  # 长度 48，CYV 前缀


def _make_input_csv(path: Path, n_rows: int = 3) -> list[str]:
    cfg = build_default_config()["stack"]
    cols = get_required_columns(cfg)  # SN, time_column, 26 数值列
    rows = []
    for i in range(n_rows):
        row = {"SN": _valid_sn(i), cfg["time_column"]: "2026-11-30 10:00:00"}
        for c in cols[2:]:
            row[c] = 14.0
        rows.append(row)
    df = pd.DataFrame(rows, columns=cols)
    df.to_csv(path, index=False, encoding="utf-8-sig")
    return cols


def _mock_serin(exe, args, timeout):
    d = Path(args[args.index("-d") + 1])
    zips = list(d.glob("*.zip"))
    for z in zips:
        dest = d / "_success" / "1528515" / "AH-IPLH" / "2026-12-01" / "03" / "14_51_968682_abcd" / z.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(z), str(dest))
    stdout = ("Upload finished successfully.\n"
              "Total files uploaded: 1\n"
              "Total files failed to upload: 0\n"
              "Total data amount uploaded: 7.9 MiB\n"
              "Total time: 12.3 s\n")
    return ProcessResult(exit_code=0, stdout=stdout)


def _mock_diagnose(exe, timeout):
    stdout = ("Serin gateway connectivity is healthy.\n"
              "Serin Token Service connectivity is healthy.\n"
              "Serin storage connectivity is healthy.\n"
              "Uploaded a test file x for product y.\n")
    return ProcessResult(exit_code=0, stdout=stdout)


class TestPipelineIntegration(unittest.TestCase):
    def _setup(self, d: Path) -> tuple[RunService, object]:
        in_csv = d / "汇总.csv"
        _make_input_csv(in_csv, n_rows=3)
        config = AppConfig(build_default_config())
        svc = RunService(config, d / "work", device_id="dev1",
                         serin_runner=_mock_serin, diagnose_runner=_mock_diagnose)
        ctx = svc.create_run("auto", batch_id="b1")
        self.addCleanup(ctx.logger.close)
        merge_dir = ctx.work_dir / "01_merge"
        # 放一个 merge manifest 指向输入 CSV（stack 依赖）
        import shutil as _sh
        merged = merge_dir / "汇总.csv"
        _sh.copy2(in_csv, merged)
        m = Manifest(schema_version=1, run_id=ctx.run_id, batch_id="b1", stage="merge",
                     outputs=[Artifact(path=str(merged.relative_to(ctx.work_dir)), role="data",
                                       bytes=merged.stat().st_size)])
        save_manifest(m, merge_dir)
        return svc, ctx

    def test_stack_pack_upload_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            svc, ctx = self._setup(d)

            # stack
            r = ctx.stage_handlers["stack"]("stack")
            self.assertEqual(r.status, StageStatus.SUCCEEDED, r.error)
            data_csv = ctx.work_dir / "02_stack" / "DATA.csv"
            self.assertTrue(data_csv.exists())
            # S-03 行数守恒：3 行 × 28 items = 84 行
            with open(data_csv, encoding="utf-8-sig") as f:
                n = sum(1 for _ in f) - 1
            self.assertEqual(n, 3 * 28)
            self.assertEqual(r.manifest.counts["output_rows"], 84)

            # pack
            r2 = ctx.stage_handlers["pack"]("pack")
            self.assertEqual(r2.status, StageStatus.SUCCEEDED, r2.error)
            self.assertTrue((ctx.work_dir / "03_pack" / "DATA.zip").exists())

            # upload（mock serin）
            r3 = ctx.stage_handlers["upload"]("upload")
            self.assertEqual(r3.status, StageStatus.SUCCEEDED, r3.error)
            ledger = svc.pipeline_repo.get_upload_ledger_by_run(ctx.run_id)
            self.assertEqual(len(ledger), 1)
            self.assertEqual(ledger[0]["result"], "SUCCEEDED")

    def test_resume_latest_skips_completed(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            config = AppConfig(build_default_config())
            svc = RunService(config, d / "work", device_id="dev1",
                             serin_runner=_mock_serin, diagnose_runner=_mock_diagnose)
            ctx = svc.create_run("auto", batch_id="b1")
            self.addCleanup(ctx.logger.close)
            svc.pipeline_repo.upsert_stage(ctx.run_id, "merge", 0, "SUCCEEDED", counts="{}")
            svc.pipeline_repo.upsert_run(ctx.run_id, status="RUNNING")
            res = svc.resume_latest("auto")
            self.assertIsNotNone(res)
            rctx, start = res
            self.addCleanup(rctx.logger.close)
            self.assertEqual(start, "stack")

    def test_auto_pipeline_end_to_end(self):
        """自动模式全链路：合并→堆叠→打包→上传（含方案A时间范围）。"""
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            src = d / "src"
            dev = src / "Hinge-4346"
            dev.mkdir(parents=True)
            stack_cfg = build_default_config()["stack"]
            cols = get_required_columns(stack_cfg)
            rows = []
            for i in range(2):
                row = {"SN": _valid_sn(i), stack_cfg["time_column"]: "2026-11-30 10:00:00"}
                for c in cols[2:]:
                    row[c] = 14.0
                rows.append(row)
            pd.DataFrame(rows, columns=cols).to_csv(
                dev / "M2177-261201-001-v18.csv", index=False, encoding="utf-8-sig")

            cfg = build_default_config()
            cfg["merge"]["source_dir"] = str(src)
            cfg["merge"]["source_subdirs"] = ["Hinge-4346"]
            config = AppConfig(cfg)
            svc = RunService(config, d / "work", device_id="dev1",
                             serin_runner=_mock_serin, diagnose_runner=_mock_diagnose)

            # 写一条历史 committed 批次，使自动模式有上次 upload_end_time（不触发「第一次合并」）
            from core.timeutil import now_local, add_seconds, format_minute
            yesterday = format_minute(add_seconds(now_local(), -86400))
            svc.merge_repo.insert_batch_placeholder(
                "hist1", upload_start_time=yesterday, upload_end_time=yesterday,
                device_id="dev1", run_id="h")
            svc.merge_repo.mark_batch_committed(
                "hist1", box_codes=[], box_count=0, valid_sn_count=0, total_sn_count=0,
                process_codes=[], header_info="", output_files=[], assertions=[])

            ctx = svc.create_run("auto")
            self.addCleanup(ctx.logger.close)
            results = svc.run(ctx, start_stage="merge")
            statuses = {r.stage: r.status for r in results}
            for s in ("merge", "stack", "pack", "upload"):
                self.assertEqual(statuses.get(s), StageStatus.SUCCEEDED, f"{s} 未成功: {statuses}")
            # 产物齐全（DATA.zip 上传后被 serin 移入 _success，属正确行为）
            self.assertTrue((ctx.work_dir / "02_stack" / "DATA.csv").exists())
            archived_zips = list((ctx.work_dir / "03_pack").rglob("_success/**/DATA.zip"))
            self.assertTrue(archived_zips, "DATA.zip 应已归档到 _success")
            ledger = svc.pipeline_repo.get_upload_ledger_by_run(ctx.run_id)
            self.assertEqual(ledger[0]["result"], "SUCCEEDED")

    def test_manual_merge_range(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            src = d / "src"
            dev = src / "Hinge-4346"
            dev.mkdir(parents=True)
            (dev / "M2177-261201-001-v18.csv").write_text("SN,A,B\nSN1,1,2\n", encoding="utf-8-sig")
            cfg = build_default_config()
            cfg["merge"]["source_dir"] = str(src)
            cfg["merge"]["source_subdirs"] = ["Hinge-4346"]
            config = AppConfig(cfg)
            svc = RunService(config, d / "work", device_id="dev1")
            from core.timeutil import now_local, add_seconds, format_minute, format_second
            now = now_local()
            start = format_minute(add_seconds(now, -3600))
            end = format_second(add_seconds(now, 3600))
            ctx = svc.create_run("manual", batch_id="mb1", manual_range=(start, end))
            self.addCleanup(ctx.logger.close)
            r = ctx.stage_handlers["merge"]("merge")
            self.assertEqual(r.status, StageStatus.SUCCEEDED, r.error)
            self.assertTrue(list((ctx.work_dir / "01_merge").glob("*.csv")))

    def test_stack_missing_column_fails(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            cfg = build_default_config()["stack"]
            cols = get_required_columns(cfg)
            df = pd.DataFrame(columns=cols[: -1])  # 缺最后一列
            df.to_csv(d / "汇总.csv", index=False, encoding="utf-8-sig")
            config = AppConfig(build_default_config())
            svc = RunService(config, d / "work", device_id="dev1",
                             serin_runner=_mock_serin, diagnose_runner=_mock_diagnose)
            ctx = svc.create_run("auto", batch_id="b1")
            self.addCleanup(ctx.logger.close)
            merged = ctx.work_dir / "01_merge" / "汇总.csv"
            shutil.copy2(d / "汇总.csv", merged)
            m = Manifest(stage="merge", outputs=[Artifact(path=str(merged.relative_to(ctx.work_dir)), role="data")])
            save_manifest(m, ctx.work_dir / "01_merge")
            r = ctx.stage_handlers["stack"]("stack")
            self.assertEqual(r.status, StageStatus.FAILED)
            self.assertIn("缺少必要列", r.error)
if __name__ == "__main__":
    unittest.main()
