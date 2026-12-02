"""阶段 manifest → 界面显示信息（纯逻辑，不依赖 Qt，可单测）。"""
from __future__ import annotations

from pathlib import Path


def extract_stage_info(stage: str, manifest) -> dict:
    """从阶段 manifest 提取界面要显示的关键信息。"""
    if manifest is None:
        return {}
    m = manifest

    def _name(p: str) -> str:
        return Path(p).name if p else ""

    if stage == "merge":
        return {
            "start": m.params.get("start", ""),
            "end": m.params.get("end", ""),
            "output": _name(m.outputs[0].path) if m.outputs else "",
            "files": m.counts.get("valid_files", 0),
            "sn": m.counts.get("valid_rows", 0),
        }
    if stage == "stack":
        return {
            "input": _name(m.inputs[0].path) if m.inputs else "",
            "output": _name(m.outputs[0].path) if m.outputs else "",
            "rows": m.counts.get("output_rows", 0),
        }
    if stage == "pack":
        return {
            "output": _name(m.outputs[0].path) if m.outputs else "",
            "bytes": m.counts.get("zip_bytes", 0),
        }
    if stage == "upload":
        return {
            "uploaded": m.counts.get("uploaded"),
            "failed": m.counts.get("failed"),
        }
    return {}
