"""四阶段状态机编排（§5.6 / §6）。失败即停，不进入下一阶段。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from core.models import STAGES, StageResult, StageStatus


@dataclass
class RunOutcome:
    status: str = StageStatus.SUCCEEDED.value
    results: list[StageResult] = field(default_factory=list)
    failed_stage: str = ""


class Orchestrator:
    """按 merge→stack→pack→upload 顺序执行阶段 handler。

    stage_handlers: {stage: Callable[[str], StageResult]}。
    任一阶段 FAILED/ABORTED → 立即停止（失败即停），不进入下一阶段。
    """

    def __init__(self, stage_handlers: dict[str, Callable[[str], StageResult]]):
        self.stage_handlers = stage_handlers

    def run(self, start_stage: str = "merge") -> RunOutcome:
        outcome = RunOutcome()
        started = False
        for stage in STAGES:
            if stage == start_stage:
                started = True
            if not started:
                continue
            handler = self.stage_handlers.get(stage)
            if handler is None:
                outcome.results.append(StageResult(stage=stage, status=StageStatus.SKIPPED))
                continue
            result = handler(stage)
            outcome.results.append(result)
            if result.status in (StageStatus.FAILED, StageStatus.ABORTED):
                outcome.status = result.status.value
                outcome.failed_stage = stage
                break
            if result.status == StageStatus.UNCONFIRMED and stage == "upload":
                outcome.status = StageStatus.UNCONFIRMED.value
        return outcome


def run_status_from_results(results: list[StageResult]) -> str:
    """四阶段状态聚合（§5.6）。"""
    if any(r.status == StageStatus.FAILED for r in results):
        return StageStatus.FAILED.value
    if any(r.status == StageStatus.ABORTED for r in results):
        return StageStatus.ABORTED.value
    if any(r.status == StageStatus.UNCONFIRMED for r in results):
        return StageStatus.UNCONFIRMED.value
    if all(r.status in (StageStatus.SUCCEEDED, StageStatus.SKIPPED) for r in results):
        return StageStatus.SUCCEEDED.value
    return StageStatus.PENDING.value
