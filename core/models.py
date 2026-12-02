"""核心数据类：Run/Stage/Artifact/Manifest/ScanResult/Result。

core 层不依赖 Qt，全部用 dataclass + 标准库类型。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class RunStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    ABORTED = "ABORTED"
    UNCONFIRMED = "UNCONFIRMED"


class StageStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    ABORTED = "ABORTED"
    UNCONFIRMED = "UNCONFIRMED"
    SKIPPED = "SKIPPED"


# 四个阶段固定顺序（提示词 §5.3）
STAGES: tuple[str, ...] = ("merge", "stack", "pack", "upload")


@dataclass
class Artifact:
    """一个产物/输入文件的清单条目。"""
    path: str
    role: str = "data"          # data / report / auxiliary / box_record
    sha256: str = ""
    bytes: int = 0
    rows: int = 0
    cols: int = 0
    manifest_ref: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "role": self.role,
            "sha256": self.sha256,
            "bytes": self.bytes,
            "rows": self.rows,
            "cols": self.cols,
            "manifest_ref": self.manifest_ref,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Artifact":
        return cls(
            path=str(d.get("path", "")),
            role=str(d.get("role", "data")),
            sha256=str(d.get("sha256", "")),
            bytes=int(d.get("bytes", 0) or 0),
            rows=int(d.get("rows", 0) or 0),
            cols=int(d.get("cols", 0) or 0),
            manifest_ref=str(d.get("manifest_ref", "")),
        )


@dataclass
class Check:
    """一条断言结果。"""
    id: str
    passed: bool
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "passed": self.passed, "detail": self.detail}

    @classmethod
    def from_dict(cls, d: dict) -> "Check":
        return cls(id=str(d.get("id", "")), passed=bool(d.get("passed", False)),
                   detail=str(d.get("detail", "")))


@dataclass
class Manifest:
    """阶段产物清单（提示词 §5.5）。"""
    schema_version: int = 1
    run_id: str = ""
    batch_id: str = ""
    stage: str = ""
    created_at: str = ""
    app_version: str = ""
    config_hash: str = ""
    inputs: list[Artifact] = field(default_factory=list)
    outputs: list[Artifact] = field(default_factory=list)
    counts: dict[str, Any] = field(default_factory=dict)
    checks: list[Check] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    params: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "run_id": self.run_id,
            "batch_id": self.batch_id,
            "stage": self.stage,
            "created_at": self.created_at,
            "app_version": self.app_version,
            "config_hash": self.config_hash,
            "inputs": [a.to_dict() for a in self.inputs],
            "outputs": [a.to_dict() for a in self.outputs],
            "counts": self.counts,
            "checks": [c.to_dict() for c in self.checks],
            "warnings": list(self.warnings),
            "errors": list(self.errors),
            "params": self.params,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Manifest":
        return cls(
            schema_version=int(d.get("schema_version", 1)),
            run_id=str(d.get("run_id", "")),
            batch_id=str(d.get("batch_id", "")),
            stage=str(d.get("stage", "")),
            created_at=str(d.get("created_at", "")),
            app_version=str(d.get("app_version", "")),
            config_hash=str(d.get("config_hash", "")),
            inputs=[Artifact.from_dict(x) for x in d.get("inputs", [])],
            outputs=[Artifact.from_dict(x) for x in d.get("outputs", [])],
            counts=dict(d.get("counts", {})),
            checks=[Check.from_dict(x) for x in d.get("checks", [])],
            warnings=list(d.get("warnings", [])),
            errors=list(d.get("errors", [])),
            params=dict(d.get("params", {})),
        )

    def passed(self) -> bool:
        return bool(self.checks) and all(c.passed for c in self.checks)


@dataclass
class FileSnap:
    """扫描期文件快照（用于稳定性复核）。"""
    path: str
    size: int
    mtime: float


@dataclass
class DirectoryScan:
    """单个设备目录的扫描结果。"""
    dir: str
    status: str = "pending"            # pending / ok / missing / failed
    files: list[FileSnap] = field(default_factory=list)
    stat_failures: list[tuple[str, str]] = field(default_factory=list)
    error: str = ""


@dataclass
class ScanResult:
    """目录扫描总结果（含完整性 gate 状态）。"""
    directories: list[DirectoryScan] = field(default_factory=list)
    failed: bool = False
    errors: list[str] = field(default_factory=list)
    scanned_files: int = 0
    elapsed_seconds: float = 0.0


@dataclass
class Run:
    """一次「合并→上传」运行。"""
    run_id: str = ""
    batch_id: str = ""
    mode: str = "auto"                 # auto / manual
    status: str = RunStatus.PENDING.value
    work_dir: str = ""
    device_id: str = ""
    current_user: str = ""
    app_version: str = ""
    config_hash: str = ""


@dataclass
class Stage:
    """一次运行的单个阶段状态。"""
    run_id: str = ""
    stage: str = ""
    seq: int = 0
    status: str = StageStatus.PENDING.value
    started_at: str = ""
    finished_at: str = ""
    error: str = ""
    counts: dict[str, Any] = field(default_factory=dict)


@dataclass
class StageResult:
    """阶段执行结果（供 orchestrator 聚合）。"""
    stage: str
    status: StageStatus
    manifest: Manifest | None = None
    error: str = ""
    warnings: list[str] = field(default_factory=list)
