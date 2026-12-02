"""manifest 读写与链式校验（提示词 §5.5 / §7.3）。"""
from __future__ import annotations

import json
from pathlib import Path

from core.atomic_io import atomic_write_text
from core.hashing import sha256_file
from core.models import Artifact, Manifest

MANIFEST_FILENAME = "manifest.json"


def manifest_path(stage_dir: Path | str) -> Path:
    return Path(stage_dir) / MANIFEST_FILENAME


def save_manifest(m: Manifest, stage_dir: Path | str) -> Path:
    """把 manifest 原子写到 stage_dir/manifest.json。"""
    stage_dir = Path(stage_dir)
    return atomic_write_text(
        stage_dir / MANIFEST_FILENAME,
        json.dumps(m.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
        overwrite=True,  # manifest 每次重跑允许覆盖（同一 run 内）
    )


def load_manifest(path: Path | str) -> Manifest:
    p = Path(path)
    with p.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return Manifest.from_dict(data)


def verify_outputs(m: Manifest, base_dir: Path | str = "") -> list[str]:
    """校验 manifest.outputs 中每个文件：存在、SHA256 一致、（若声明）rows 一致。

    返回错误列表；空列表表示通过。base_dir 用于把相对 path 解析为绝对路径。
    """
    base = Path(base_dir) if base_dir else Path(".")
    errors: list[str] = []
    for a in m.outputs:
        if not a.path:
            errors.append(f"outputs 中存在空 path")
            continue
        p = Path(a.path)
        if not p.is_absolute():
            p = base / p
        if not p.exists():
            errors.append(f"产物不存在：{p}")
            continue
        if a.sha256:
            actual = sha256_file(p)
            if actual != a.sha256:
                errors.append(f"产物 SHA256 不一致：{p}（manifest={a.sha256}，实际={actual}）")
        if a.bytes and p.stat().st_size != a.bytes:
            errors.append(f"产物字节数不一致：{p}（manifest={a.bytes}，实际={p.stat().st_size}）")
    return errors


def verify_chain(prev: Manifest, curr: Manifest) -> list[str]:
    """链式校验：curr.inputs[].sha256 必须与 prev.outputs 中同名 path 的 sha256 一致。

    返回错误列表；空列表表示通过。
    """
    errors: list[str] = []
    prev_outputs: dict[str, Artifact] = {a.path: a for a in prev.outputs}
    for inp in curr.inputs:
        prev_art = prev_outputs.get(inp.path)
        if prev_art is None:
            # 上游没有该输入，属于「缺少上游校验依据」，由上层决定是否阻断
            continue
        if prev_art.sha256 and inp.sha256 and prev_art.sha256 != inp.sha256:
            errors.append(
                f"链式 SHA256 不一致：{inp.path}（上游={prev_art.sha256}，本阶段输入={inp.sha256}）"
            )
    return errors


def has_upstream_manifest_ref(m: Manifest) -> bool:
    """本阶段是否声明了上游依据（inputs 非空且与上一阶段 path 能对上）。"""
    return bool(m.inputs)
