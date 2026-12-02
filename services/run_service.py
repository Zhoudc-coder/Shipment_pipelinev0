"""一次 run 的上下文 + 四阶段 handler 串联。

core 层不依赖 Qt；耗时操作由上层在 QThread 中调用本服务。
upload 支持注入 serin runner（测试用 mock，真实环境用 run_serin）。
"""
from __future__ import annotations

import csv
import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from config.schema import AppConfig
from core.atomic_io import atomic_replace, fsync_file
from core.hashing import sha256_file
from core.manifest import save_manifest, load_manifest, verify_chain
from core.merge.merger import perform_merge
from core.merge.scanner import scan_all, rescan_stability
from core.models import (
    Artifact, Manifest, Run, StageResult, StageStatus, Check, STAGES,
)
from core.pack.zipper import zip_csv, verify_zip
from core.pipeline.assertions import (
    assert_stack_row_count, assert_stack_unique_ids, assert_exact_columns,
)
from core.pipeline.orchestrator import Orchestrator, run_status_from_results
from core.stack import validator as stack_validator
from core.stack.writer import (
    OUTPUT_COLUMNS, build_output_records, save_output, read_required_chunks,
    format_measurement,
)
from core.timeutil import now_local, format_iso, SHANGHAI
from core.upload.diagnose import diagnose_all_passed
from core.upload.serin_client import run_serin, parse_upload_output
from core.upload.success_checker import confirm_success, find_success_match
from db.database import Database
from db.repositories import MergeRepository, PipelineRepository
from services.logging import RunLogger

STAGE_DIRS = {"merge": "01_merge", "stack": "02_stack", "pack": "03_pack", "upload": "04_report"}


def _resolve_path(work_dir: Path, p: str) -> Path:
    """绝对路径（含 Windows 盘符）直接用；相对路径拼到 work_dir 下。"""
    path = Path(p)
    return path if path.is_absolute() else work_dir / path


def _rel_path(work_dir: Path, p: str | Path) -> str:
    """尽量返回相对 work_dir 的路径；不在其下则返回绝对路径。"""
    path = Path(p)
    try:
        return str(path.relative_to(work_dir))
    except ValueError:
        return str(path)


@dataclass
class RunContext:
    run_id: str
    batch_id: str
    mode: str
    work_dir: Path
    config: AppConfig
    logger: RunLogger
    db: Database
    merge_repo: MergeRepository
    pipeline_repo: PipelineRepository
    device_id: str = ""
    current_user: str = ""
    config_hash: str = ""
    manual_range: tuple[str, str] | None = None   # 手动模式：(start, end)，None=自动模式
    ui_params: dict = field(default_factory=dict)  # UI 输入：prefix/build/config/batch_date
    stage_handlers: dict = field(default_factory=dict)


class RunService:
    def __init__(self, config: AppConfig, work_root: Path | str, *,
                 device_id: str = "", current_user: str = "",
                 serin_runner: Callable | None = None,
                 diagnose_runner: Callable | None = None,
                 on_diagnose_failed: Callable[[list], bool] | None = None,
                 backup_service=None,
                 log_callback: Callable[[str], None] | None = None):
        self.config = config
        self.work_root = Path(work_root)
        self.device_id = device_id
        self.current_user = current_user
        self.serin_runner = serin_runner or run_serin
        self.diagnose_runner = diagnose_runner
        self.on_diagnose_failed = on_diagnose_failed
        self.backup_service = backup_service
        self.log_callback = log_callback
        self.db = Database(self.work_root / "pipeline.db")
        self.db.connect()
        self.db.apply_schema()
        if self.db.needs_migration():
            ok, msg = self.db.migrate()
            if not ok:
                raise RuntimeError(f"数据库迁移失败：{msg}")
        self.pipeline_repo = PipelineRepository(self.db)
        self.merge_repo = MergeRepository(self.db)

    def _emit_log(self, message: str) -> None:
        """把 run 日志实时转发给界面（callback 可变，支持手动页切到自己的日志框）。"""
        cb = self.log_callback
        if cb is not None:
            try:
                cb(message)
            except Exception:  # noqa: BLE001
                pass

    # ---- run 生命周期 ----
    def create_run(self, mode: str = "auto", batch_id: str = "",
                   manual_range: tuple[str, str] | None = None,
                   ui_params: dict | None = None) -> RunContext:
        run_id = now_local().strftime("%Y%m%d_%H%M%S") + "_" + now_local().strftime("%f")[:2]
        work_dir = self.work_root / "runs" / run_id
        for d in STAGE_DIRS.values():
            (work_dir / d).mkdir(parents=True, exist_ok=True)
        logger = RunLogger(work_dir, callback=self._emit_log)
        ctx = RunContext(
            run_id=run_id, batch_id=batch_id, mode=mode, work_dir=work_dir,
            config=self.config, logger=logger, db=self.db,
            merge_repo=self.merge_repo,
            pipeline_repo=self.pipeline_repo,
            device_id=self.device_id, current_user=self.current_user,
            config_hash=self.config.config_hash(),
            manual_range=manual_range,
            ui_params=dict(ui_params or {}),
        )
        ctx.stage_handlers = {
            "merge": lambda stage: self._merge(ctx),
            "stack": lambda stage: self._stack(ctx),
            "pack": lambda stage: self._pack(ctx),
            "upload": lambda stage: self._upload(ctx),
        }
        self.pipeline_repo.upsert_run(
            run_id, batch_id=batch_id, mode=mode, status="RUNNING",
            started_at=format_iso(now_local()), work_dir=str(work_dir),
            device_id=self.device_id, current_user=self.current_user,
            app_version=self.config.get("app", "app_version", "3.0.0"),
            config_hash=ctx.config_hash)
        return ctx

    def run(self, ctx: RunContext, start_stage: str = "merge") -> list[StageResult]:
        orchestrator = Orchestrator(ctx.stage_handlers)
        outcome = orchestrator.run(start_stage)
        for r in outcome.results:
            self.pipeline_repo.upsert_stage(
                ctx.run_id, r.stage, STAGES.index(r.stage), r.status.value,
                counts=json.dumps(r.manifest.counts) if r.manifest else "{}",
                error=r.error,
                finished_at=format_iso(now_local()))
        status = run_status_from_results(outcome.results)
        self.pipeline_repo.upsert_run(ctx.run_id, status=status,
                                      finished_at=format_iso(now_local()))
        ctx.logger.close()
        return outcome.results

    def resume_latest(self, mode: str = "auto") -> tuple[RunContext, str] | None:
        """读取最近一个未完成（非 SUCCEEDED/FAILED/ABORTED）的 run，返回 (ctx, start_stage)。

        无未完成 run 返回 None。
        """
        row = self.db.execute(
            "SELECT run_id, batch_id, mode, work_dir FROM pipeline_runs "
            "WHERE status NOT IN ('SUCCEEDED','FAILED','ABORTED') "
            "ORDER BY started_at DESC LIMIT 1").fetchone()
        if not row:
            return None
        run_id, batch_id, rmode, work_dir = row
        stage_rows = self.db.execute(
            "SELECT stage, status FROM pipeline_stages WHERE run_id=? ORDER BY seq", (run_id,)).fetchall()
        stage_statuses = {s: st for s, st in stage_rows}
        from core.pipeline.recovery import next_pending_stage
        start = next_pending_stage(stage_statuses) or "merge"
        ctx = self._load_ctx(run_id, batch_id, rmode or mode, work_dir)
        return ctx, start

    def _load_ctx(self, run_id: str, batch_id: str, mode: str, work_dir: str | Path) -> RunContext:
        work_dir = Path(work_dir)
        for d in STAGE_DIRS.values():
            (work_dir / d).mkdir(parents=True, exist_ok=True)
        logger = RunLogger(work_dir, callback=self._emit_log)
        ctx = RunContext(
            run_id=run_id, batch_id=batch_id, mode=mode, work_dir=work_dir,
            config=self.config, logger=logger, db=self.db,
            merge_repo=self.merge_repo, pipeline_repo=self.pipeline_repo,
            device_id=self.device_id, current_user=self.current_user,
            config_hash=self.config.config_hash())
        ctx.stage_handlers = {
            "merge": lambda stage: self._merge(ctx),
            "stack": lambda stage: self._stack(ctx),
            "pack": lambda stage: self._pack(ctx),
            "upload": lambda stage: self._upload(ctx),
        }
        return ctx

    # ---- 阶段一：合并 ----
    def _merge(self, ctx: RunContext) -> StageResult:
        log = ctx.logger
        merge_cfg = self.config.merge
        source_dir = Path(merge_cfg["source_dir"])
        try:
            device_dirs = [source_dir / s for s in merge_cfg["source_subdirs"]]
            log.info(f"开始扫描源目录：{source_dir}（{len(device_dirs)} 个设备子目录）…")
            scan = scan_all(device_dirs)
            if scan.failed:
                return StageResult(stage="merge", status=StageStatus.FAILED,
                                   error="；".join(scan.errors))
            log.info(f"扫描完成：{len(device_dirs)} 个设备目录，{scan.scanned_files} 个候选文件，耗时 {scan.elapsed_seconds:.1f}s")
            unstable = rescan_stability(scan)
            if unstable:
                log.warning(f"扫描后 {len(unstable)} 个文件不稳定", files=[f.path for f in unstable])

            if not ctx.batch_id:
                ctx.batch_id = datetime.now().strftime("%Y%m%d%H%M%S%f")[:20]

            # 时间范围：手动模式用手选范围；自动模式用方案 A
            if ctx.manual_range is not None:
                start, end = ctx.manual_range
            else:
                last_end = ctx.merge_repo.get_last_upload_end_time(ctx.device_id)
                from core.timeutil import compute_auto_range
                auto = compute_auto_range(last_end)
                if auto is None:
                    return StageResult(stage="merge", status=StageStatus.FAILED,
                                       error="第一次合并：请手动选择上传日期开始/结束时间")
                start, end = auto
            log.info(f"合并时间范围：{start} ~ {end}")
            # 组装 file_infos（快速模式：不读箱码/版本）
            from core.merge.file_parser import parse_filename_without_box_and_version, parse_filename
            from core.timeutil import parse_dt, add_seconds
            start_dt, end_dt = parse_dt(start), parse_dt(end)
            file_infos = []
            for d in scan.directories:
                for snap in d.files:
                    p = Path(snap.path)
                    try:
                        bi = (parse_filename(p) if merge_cfg["read_box_and_version"]
                              else parse_filename_without_box_and_version(p, snap.mtime, snap.size))
                    except OSError:
                        continue
                    if bi is None:
                        continue
                    mtime_dt = datetime.fromtimestamp(snap.mtime, tz=SHANGHAI)
                    if start_dt <= mtime_dt < add_seconds(end_dt, 1):
                        file_infos.append((p, bi))

            if not file_infos:
                log.warning(f"合并时间范围 {start} ~ {end} 内没有可合并文件")
                return StageResult(stage="merge", status=StageStatus.SUCCEEDED,
                                   manifest=Manifest(stage="merge", run_id=ctx.run_id,
                                                     batch_id=ctx.batch_id,
                                                     counts={"selected_files": 0}))

            log.info(f"时间范围内入选 {len(file_infos)} 个文件，开始合并…")
            manifest_dir = ctx.work_dir / STAGE_DIRS["merge"]
            out_dir = Path(ctx.ui_params.get("output_dir") or manifest_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            log.info("正在加载历史去重数据（SN/箱码）…")
            existing_sns, sn_map = ctx.merge_repo.load_existing_sns()
            existing_box, box_fname = ctx.merge_repo.load_existing_box_codes()
            log.info(f"历史数据已加载：{len(existing_sns)} 个 SN，{len(existing_box)} 个箱码")

            ctx.merge_repo.insert_batch_placeholder(
                ctx.batch_id, upload_start_time=start, upload_end_time=end,
                device_id=ctx.device_id, device_list=",".join(merge_cfg["source_subdirs"]),
                current_user=ctx.current_user, run_id=ctx.run_id)

            # 自动模式 classify_by_header 强制 0（业务确认）
            classify = 0 if ctx.mode == "auto" else int(merge_cfg["classify_by_header"])

            res = perform_merge(
                file_infos, out_dir, (ctx.ui_params.get("prefix") or "汇总文件"),
                existing_box_codes=existing_box, existing_sns=existing_sns,
                sn_to_box_code=sn_map, existing_box_filename=box_fname,
                auto_export_boxes=bool(merge_cfg["auto_export_boxes"]),
                batch_id=ctx.batch_id, special_mode=True,
                upload_start=start, upload_end=end,
                ignore_sn_format=bool(merge_cfg["ignore_sn_format"]),
                ignore_box_format=bool(merge_cfg["ignore_box_format"]),
                check_duplicates=bool(merge_cfg["check_duplicates"]),
                read_box_and_version=bool(merge_cfg["read_box_and_version"]),
                summary_format_is_csv=bool(merge_cfg["summary_format_is_csv"]),
                classify_by_header=bool(classify),
                unify_version_when_ignore_box=bool(merge_cfg["unify_version_when_ignore_box"]),
                log_func=log.info)

            if not res.success:
                ctx.merge_repo.mark_batch_failed(ctx.batch_id, res.error)
                return StageResult(stage="merge", status=StageStatus.FAILED, error=res.error)

            checks = [c.to_dict() for c in res.checks]
            ctx.merge_repo.insert_merge_detail_records(
                ctx.batch_id, res.box_records, res.sn_records,
                res.abnormal_records, res.skipped_records,
                process_codes=res.process_codes, header_info=res.header_info)
            ctx.merge_repo.mark_batch_committed(
                ctx.batch_id, box_codes=[r[0] for r in res.box_records],
                box_count=len(res.box_records), valid_sn_count=len(res.sn_records),
                total_sn_count=res.counts["total_rows"],
                process_codes=res.process_codes, header_info=res.header_info,
                output_files=res.output_files, assertions=checks)

            manifest = self._make_manifest(ctx, "merge", outputs=[
                Artifact(path=_rel_path(ctx.work_dir, out_dir / f),
                         sha256=sha256_file(out_dir / f),
                         bytes=(out_dir / f).stat().st_size)
                for f in res.output_files if (out_dir / f).exists()
            ], counts=res.counts, checks=res.checks,
                params={"start": start, "end": end, "prefix": ctx.ui_params.get("prefix") or "汇总文件"})
            save_manifest(manifest, manifest_dir)

            if self.backup_service is not None:
                self.backup_service.submit({
                    "batch_id": ctx.batch_id, "box_records": res.box_records,
                    "sn_records": res.sn_records, "abnormal_records": res.abnormal_records,
                    "skipped_records": res.skipped_records,
                    "upload_start_time": start, "upload_end_time": end,
                    "device_id": ctx.device_id, "device_list": ",".join(merge_cfg["source_subdirs"]),
                    "current_user": ctx.current_user,
                    "process_codes": res.process_codes, "header_info": res.header_info})

            return StageResult(stage="merge", status=StageStatus.SUCCEEDED, manifest=manifest)
        except Exception as e:  # noqa: BLE001 - 失败即停，记录并返回
            log.error(f"合并失败：{e}")
            return StageResult(stage="merge", status=StageStatus.FAILED, error=str(e))

    # ---- 阶段二：堆叠 ----
    def _stack(self, ctx: RunContext) -> StageResult:
        log = ctx.logger
        stack_cfg = self.config.stack
        try:
            merge_manifest = self._load_prev_manifest(ctx, "merge")
            inputs = []
            if merge_manifest is not None:
                inputs = [a for a in merge_manifest.outputs if a.role == "data" or a.path.endswith(".csv")]
            if not inputs:
                return StageResult(stage="stack", status=StageStatus.FAILED,
                                   error="缺少合并阶段产物（manifest 无输出 CSV）")

            in_path = _resolve_path(ctx.work_dir, inputs[0].path)
            log.info(f"开始堆叠：读取 {in_path.name}…")
            out_dir = ctx.work_dir / STAGE_DIRS["stack"]
            out_path = out_dir / self.config.get("pipeline", "data_csv_name", "DATA.csv")

            build = ctx.ui_params.get("build") or stack_cfg.get("last_build", "")
            config_value = ctx.ui_params.get("config") or stack_cfg.get("last_config", "")
            batch_date = ctx.ui_params.get("batch_date") or now_local().strftime("%Y-%m-%d")

            # S-01 必需列齐全（一次报全）
            reader, required = read_required_chunks(in_path, stack_cfg, chunksize=5000)
            log.info(f"必需列 {len(required)} 个，开始分块堆叠（{len(stack_validator.get_enabled_items(stack_cfg))} 个启用项）…")
            first = next(reader, None)
            if first is None:
                return StageResult(stage="stack", status=StageStatus.FAILED, error="输入文件无数据行")
            missing = stack_validator.validate_required_columns(first, stack_cfg)
            if missing:
                return StageResult(stage="stack", status=StageStatus.FAILED,
                                   error="输入文件缺少必要列：\n" + "\n".join(missing))

            total_in = 0
            total_out = 0
            unique_ids: list[str] = []
            tmp = out_path.with_name(out_path.name + ".tmp")
            csv_f = open(tmp, "w", encoding="utf-8-sig", newline="")
            writer = csv.writer(csv_f, quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
            writer.writerow(OUTPUT_COLUMNS)

            def handle_chunk(chunk):
                nonlocal total_in, total_out
                num = stack_validator.convert_numeric(chunk, stack_cfg)
                # S-01/SN 校验（每块）
                sn_ok, bad_sn = stack_validator.validate_sn_values(chunk, stack_cfg)
                if not sn_ok:
                    raise ValueError("SN 校验失败：\n" + stack_validator.format_invalid_sn_message(bad_sn, stack_cfg))
                spec_items = stack_validator.get_spec_items(stack_cfg)
                if spec_items:
                    spec_ok, bad = stack_validator.check_spec(num, stack_cfg)
                    if not spec_ok:
                        raise ValueError("Spec 校验失败：\n" + stack_validator.format_bad_rows_message(bad, stack_cfg))
                recs = build_output_records(num, stack_cfg, build, config_value, batch_date)
                for r in recs:
                    row = [r[c] for c in OUTPUT_COLUMNS]
                    row[OUTPUT_COLUMNS.index("Measurement")] = format_measurement(
                        r["Measurement"], stack_cfg["decimal_places"])
                    writer.writerow(row)
                    unique_ids.append(r["UniqueID"])
                total_in += len(chunk)
                total_out += len(recs)
                log.info(f"堆叠进度：已读 {total_in} 行 → 已写 {total_out} 行")

            handle_chunk(first)
            for chunk in reader:
                handle_chunk(chunk)
            csv_f.flush()
            with open(tmp, "rb") as f:
                fsync_file(f)
            csv_f.close()
            atomic_replace(tmp, out_path)

            checks = [
                assert_stack_row_count(total_in, len(stack_validator.get_enabled_items(stack_cfg)), total_out),
                assert_stack_unique_ids(unique_ids),
                assert_exact_columns(OUTPUT_COLUMNS, OUTPUT_COLUMNS),
            ]
            if any(not c.passed for c in checks):
                out_path.unlink(missing_ok=True)
                return StageResult(stage="stack", status=StageStatus.FAILED,
                                   error="；".join(f"{c.id}:{c.detail}" for c in checks if not c.passed))

            manifest = self._make_manifest(ctx, "stack",
                inputs=[Artifact(path=inputs[0].path, sha256=inputs[0].sha256,
                                 bytes=inputs[0].bytes, rows=total_in, cols=inputs[0].cols)],
                outputs=[Artifact(path=str(out_path.relative_to(ctx.work_dir)),
                                  role="data", sha256=sha256_file(out_path),
                                  bytes=out_path.stat().st_size, rows=total_out, cols=11)],
                counts={"input_rows": total_in, "enabled_items": len(stack_validator.get_enabled_items(stack_cfg)),
                        "output_rows": total_out},
                checks=checks,
                params={"build": build, "config": config_value, "batch_date": batch_date})
            save_manifest(manifest, out_dir)
            self.pipeline_repo.insert_artifact(ctx.run_id, "stack", role="data",
                                               path=str(out_path), rows=total_out, cols=11,
                                               bytes=out_path.stat().st_size, sha256=sha256_file(out_path))
            return StageResult(stage="stack", status=StageStatus.SUCCEEDED, manifest=manifest)
        except Exception as e:  # noqa: BLE001
            log.error(f"堆叠失败：{e}")
            return StageResult(stage="stack", status=StageStatus.FAILED, error=str(e))

    # ---- 阶段三：打包 ----
    def _pack(self, ctx: RunContext) -> StageResult:
        log = ctx.logger
        try:
            stack_manifest = self._load_prev_manifest(ctx, "stack")
            if stack_manifest is None or not stack_manifest.outputs:
                return StageResult(stage="pack", status=StageStatus.FAILED, error="缺少堆叠阶段产物")
            csv_art = stack_manifest.outputs[0]
            csv_path = _resolve_path(ctx.work_dir, csv_art.path)
            log.info(f"开始打包：{csv_path.name} → {self.config.get('pipeline', 'data_zip_name', 'DATA.zip')}…")
            out_dir = ctx.work_dir / STAGE_DIRS["pack"]
            zip_path = out_dir / self.config.get("pipeline", "data_zip_name", "DATA.zip")

            zip_csv(csv_path, zip_path, overwrite=False)
            ok, errs = verify_zip(zip_path, csv_path)
            if not ok:
                zip_path.unlink(missing_ok=True)
                return StageResult(stage="pack", status=StageStatus.FAILED, error="；".join(errs))

            manifest = self._make_manifest(ctx, "pack",
                inputs=[Artifact(path=csv_art.path, sha256=csv_art.sha256, bytes=csv_art.bytes,
                                 rows=csv_art.rows, cols=csv_art.cols)],
                outputs=[Artifact(path=str(zip_path.relative_to(ctx.work_dir)), role="data",
                                  sha256=sha256_file(zip_path), bytes=zip_path.stat().st_size)],
                counts={"zip_members": 1, "zip_bytes": zip_path.stat().st_size},
                checks=[Check(id="P-03", passed=True, detail="解压 SHA256 与源一致")])
            save_manifest(manifest, out_dir)
            self.pipeline_repo.insert_artifact(ctx.run_id, "pack", role="data",
                                               path=str(zip_path), bytes=zip_path.stat().st_size,
                                               sha256=sha256_file(zip_path))
            return StageResult(stage="pack", status=StageStatus.SUCCEEDED, manifest=manifest)
        except Exception as e:  # noqa: BLE001
            log.error(f"打包失败：{e}")
            return StageResult(stage="pack", status=StageStatus.FAILED, error=str(e))

    # ---- 阶段四：上传 ----
    def _upload(self, ctx: RunContext) -> StageResult:
        log = ctx.logger
        upload_cfg = self.config.upload
        try:
            pack_manifest = self._load_prev_manifest(ctx, "pack")
            if pack_manifest is None or not pack_manifest.outputs:
                return StageResult(stage="upload", status=StageStatus.FAILED, error="缺少打包阶段产物")
            zip_art = pack_manifest.outputs[0]
            zip_path = _resolve_path(ctx.work_dir, zip_art.path)
            pack_dir = zip_path.parent
            group = self._current_group()
            zip_name = Path(zip_art.path).name
            zip_bytes = zip_art.bytes or zip_path.stat().st_size
            zip_sha = zip_art.sha256 or sha256_file(zip_path)
            success_dir = upload_cfg.get("success_dir_name", "_success")
            log.info(f"开始上传：{zip_name}（{zip_bytes} 字节），配置组 {group.get('name', '')}，"
                     f"Project {group.get('project', '')}，Site {group.get('site', '')}")

            if upload_cfg.get("diagnose_required"):
                log.info("执行 SERIN 诊断…")
                diag_ok, missing = self._run_diagnose(log)
                if not diag_ok:
                    log.warning(f"诊断未通过：{missing}")
                    if self.on_diagnose_failed is None or not self.on_diagnose_failed(missing):
                        self._write_ledger(ctx, group, zip_name, zip_bytes, zip_sha,
                                           StageStatus.FAILED.value)
                        return StageResult(stage="upload", status=StageStatus.FAILED,
                                           error="诊断未通过：" + "、".join(missing))
                    log.warning(f"诊断未通过但用户选择继续：{missing}")

            retry_count = int(upload_cfg.get("retry_count", 2))
            backoff = upload_cfg.get("retry_backoff_seconds", [10, 30])
            status = StageStatus.FAILED
            parsed = None
            archived = None
            last_ok = False
            exit_code = None
            for attempt in range(retry_count + 1):
                # 幂等：_success 已存在同 SHA256 → 直接 SUCCEEDED（不重复上传）
                existing = find_success_match(pack_dir, zip_name, zip_sha, zip_bytes,
                                              success_dir_name=success_dir)
                if existing is not None:
                    log.info(f"幂等命中：{zip_name} 已在 {existing}，跳过重复上传")
                    status, archived, last_ok = StageStatus.SUCCEEDED, existing, True
                    break

                log.info(f"执行 serin send（第 {attempt + 1}/{retry_count + 1} 次）…")
                result = self.serin_runner(
                    str(upload_cfg["serin_executable"]),
                    ["send", "-p", group["project"], "-s", group["site"], "-d", str(pack_dir)],
                    upload_cfg.get("upload_timeout_seconds", 1800))
                exit_code = result.exit_code
                parsed = parse_upload_output(result.stdout, local_zip_count=1)
                log.info(f"CLI 结果：{parsed.status}（uploaded={parsed.uploaded}, failed={parsed.failed}）")
                last_ok, archived = confirm_success(pack_dir, zip_name, zip_sha, zip_bytes,
                                                    success_dir_name=success_dir)
                log.info(f"_success 二次确认：{archived or '未命中'}")
                if parsed.level == "success" and last_ok:
                    status = StageStatus.SUCCEEDED
                    break
                if parsed.level == "success" and not last_ok:
                    status = StageStatus.UNCONFIRMED  # CLI 成功但 _success 未命中，不自动重试覆盖
                    break
                status = StageStatus.FAILED
                if attempt < retry_count:
                    wait = backoff[attempt] if attempt < len(backoff) else backoff[-1]
                    log.warning(f"上传失败（第 {attempt + 1}/{retry_count + 1} 次），{wait}s 后重试")
                    time.sleep(wait)

            self._write_ledger(ctx, group, zip_name, zip_bytes, zip_sha, status.value,
                               parsed=parsed, archived=archived, exit_code=exit_code)

            manifest = self._make_manifest(ctx, "upload",
                inputs=[Artifact(path=zip_art.path, sha256=zip_art.sha256, bytes=zip_art.bytes)],
                outputs=[Artifact(path=archived or "", role="archive", sha256=zip_sha, bytes=zip_bytes)],
                counts={"uploaded": (parsed.uploaded if parsed else None),
                        "failed": (parsed.failed if parsed else None)},
                checks=[Check(id="U-03", passed=last_ok, detail=f"_success 命中：{archived}")],
                params={"project": group.get("project"), "site": group.get("site")})
            save_manifest(manifest, ctx.work_dir / STAGE_DIRS["upload"])
            return StageResult(stage="upload", status=status, manifest=manifest)
        except Exception as e:  # noqa: BLE001
            log.error(f"上传失败：{e}")
            return StageResult(stage="upload", status=StageStatus.FAILED, error=str(e))

    def upload_manual(self, directory: str | Path, group: dict | None = None) -> dict:
        """手动上传：用户指定目录（含 *.zip）→ 诊断 → serin send（重试）→ _success 确认 → 台账。"""
        upload_cfg = self.config.upload
        d = Path(directory)
        group = group or self._current_group()
        log = self._emit_log

        if not d.is_dir():
            return {"ok": False, "error": f"上传目录不存在：{d}"}
        zips = sorted(z for z in d.glob("*.zip") if z.is_file())
        if not zips:
            return {"ok": False, "error": f"目录内没有 ZIP 文件：{d}"}
        local_count = len(zips)
        log(f"[INFO] 待上传 ZIP：{local_count} 个")
        # 上传前记录快照（serin 成功后 ZIP 会被移入 _success，不能再 stat）
        zip_snaps = [(z.name, z.stat().st_size, sha256_file(z)) for z in zips]

        if upload_cfg.get("diagnose_required"):
            log("[INFO] 执行 SERIN 诊断…")
            diag_ok, missing = self._run_diagnose(log)
            if not diag_ok:
                log(f"[WARNING] 诊断未通过：{missing}")
                if self.on_diagnose_failed is None or not self.on_diagnose_failed(missing):
                    return {"ok": False, "error": "诊断未通过：" + "、".join(missing)}

        retry_count = int(upload_cfg.get("retry_count", 2))
        backoff = upload_cfg.get("retry_backoff_seconds", [10, 30])
        parsed = None
        exit_code = None
        for attempt in range(retry_count + 1):
            log(f"[INFO] 执行 serin send（第 {attempt + 1}/{retry_count + 1} 次）…")
            result = self.serin_runner(
                str(upload_cfg["serin_executable"]),
                ["send", "-p", group["project"], "-s", group["site"], "-d", str(d)],
                upload_cfg.get("upload_timeout_seconds", 1800))
            exit_code = result.exit_code
            parsed = parse_upload_output(result.stdout, local_zip_count=local_count)
            log(f"[INFO] CLI 结果：{parsed.status}（uploaded={parsed.uploaded}, failed={parsed.failed}）")
            if parsed.level == "success":
                break
            if parsed.level == "error" and attempt < retry_count:
                wait = backoff[attempt] if attempt < len(backoff) else backoff[-1]
                log(f"[WARNING] 上传失败，{wait}s 后重试")
                time.sleep(wait)

        success_dir = upload_cfg.get("success_dir_name", "_success")
        archived: list[str] = []
        missing_zips: list[str] = []
        total_bytes = sum(b for _, b, _ in zip_snaps)
        for name, nbytes, sha in zip_snaps:
            ok, path = confirm_success(d, name, sha, nbytes, success_dir_name=success_dir)
            if ok:
                archived.append(path)
            else:
                missing_zips.append(name)
        log(f"[INFO] _success 二次确认：命中 {len(archived)}/{local_count}")

        if parsed.level == "success" and not missing_zips:
            result_status = "SUCCEEDED"
        elif parsed.level == "success" and missing_zips:
            result_status = "UNCONFIRMED"
        else:
            result_status = "FAILED"

        try:
            self.pipeline_repo.insert_upload_ledger(
                run_id=f"manual_{now_local().strftime('%Y%m%d_%H%M%S')}",
                batch_id="", group_name=group.get("name", ""),
                project=group.get("project", ""), site=group.get("site", ""),
                zip_name=zips[0].name if local_count == 1 else f"{local_count} zips",
                zip_bytes=total_bytes, zip_sha256="", local_zip_count=local_count,
                uploaded=parsed.uploaded, failed=parsed.failed,
                data_amount=parsed.data_amount, elapsed_seconds=parsed.total_time,
                success_dir_path=archived[0] if archived else "",
                success_dir_found=1 if archived else 0,
                exit_code=exit_code, result=result_status,
                created_at=format_iso(now_local()))
        except Exception as e:  # noqa: BLE001
            log(f"[WARNING] 上传台账写入失败：{e}")

        return {
            "ok": result_status == "SUCCEEDED",
            "status": result_status,
            "local_count": local_count,
            "archived": archived,
            "missing": missing_zips,
            "uploaded": parsed.uploaded,
            "failed": parsed.failed,
        }

    def _run_diagnose(self, log) -> tuple[bool, list]:
        upload_cfg = self.config.upload
        exe = str(upload_cfg["serin_executable"])
        timeout = upload_cfg.get("diagnose_timeout_seconds", 300)
        if self.diagnose_runner is not None:
            result = self.diagnose_runner(exe, timeout)
        else:
            result = run_serin(exe, ["diagnose"], timeout)
        return diagnose_all_passed(result.stdout, result.exit_code)

    def _write_ledger(self, ctx, group, zip_name, zip_bytes, zip_sha, result, *,
                      parsed=None, archived=None, exit_code=None):
        self.pipeline_repo.insert_upload_ledger(
            run_id=ctx.run_id, batch_id=ctx.batch_id,
            group_name=group.get("name", ""), project=group.get("project", ""),
            site=group.get("site", ""), zip_name=zip_name,
            zip_bytes=zip_bytes, zip_sha256=zip_sha, local_zip_count=1,
            uploaded=(parsed.uploaded if parsed else None),
            failed=(parsed.failed if parsed else None),
            data_amount=(parsed.data_amount if parsed else ""),
            elapsed_seconds=(parsed.total_time if parsed else ""),
            success_dir_path=archived or "", success_dir_found=1 if archived else 0,
            exit_code=exit_code, result=result, created_at=format_iso(now_local()))

    # ---- 辅助 ----
    def _make_manifest(self, ctx: RunContext, stage: str, *, inputs=None, outputs=None,
                       counts=None, checks=None, params=None) -> Manifest:
        return Manifest(
            schema_version=1, run_id=ctx.run_id, batch_id=ctx.batch_id, stage=stage,
            created_at=format_iso(now_local()),
            app_version=self.config.get("app", "app_version", "3.0.0"),
            config_hash=ctx.config_hash,
            inputs=inputs or [], outputs=outputs or [],
            counts=counts or {}, checks=checks or [],
            params=params or {})

    def _load_prev_manifest(self, ctx: RunContext, stage: str) -> Manifest | None:
        p = ctx.work_dir / STAGE_DIRS[stage] / "manifest.json"
        return load_manifest(p) if p.exists() else None

    def _current_group(self) -> dict:
        groups = self.config.upload.get("groups") or []
        last = self.config.upload.get("last_group", "")
        for g in groups:
            if g.get("name") == last:
                return g
        return groups[0] if groups else {"name": "", "project": "", "site": ""}
