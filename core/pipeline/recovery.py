"""断点续跑 / 幂等判定（§6.7 / §7.4）。"""
from __future__ import annotations

from core.models import STAGES, StageStatus

_TERMINAL_OK = {StageStatus.SUCCEEDED.value, StageStatus.SKIPPED.value}
_TERMINAL_BAD = {StageStatus.FAILED.value, StageStatus.ABORTED.value}


def is_stage_done(status: str) -> bool:
    """阶段已完成（可跳过）。"""
    return status in _TERMINAL_OK


def is_stage_failed(status: str) -> bool:
    return status in _TERMINAL_BAD


def next_pending_stage(stage_statuses: dict[str, str]) -> str | None:
    """按固定顺序返回第一个未完成阶段；全完成返回 None。"""
    for stage in STAGES:
        if not is_stage_done(stage_statuses.get(stage, StageStatus.PENDING.value)):
            return stage
    return None


def stage_ge(a: str, b: str) -> bool:
    return STAGES.index(a) >= STAGES.index(b)


def upload_idempotent(result: str) -> bool:
    """上传台账已 SUCCEEDED → 幂等跳过（不重复上传）。"""
    return result == StageStatus.SUCCEEDED.value
