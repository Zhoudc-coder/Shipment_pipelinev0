"""_success 目录二次确认（提示词 §4.3.3，业务规则不得改动）。

- 层级由 serin 决定，程序禁止依赖固定层级，必须递归查找 {上传目录}/_success/**。
- 按文件名 + 字节数 + SHA256 匹配；匹配到的实际路径写入台账。
- 上传成功后上传目录顶层不再保留该 ZIP；顶层仍残留 → 判 UNCONFIRMED。
"""
from __future__ import annotations

from pathlib import Path

from core.hashing import sha256_file


def find_success_match(
    upload_dir: str | Path,
    zip_name: str,
    zip_sha256: str,
    zip_bytes: int,
    success_dir_name: str = "_success",
) -> str | None:
    """递归查找 {upload_dir}/{success_dir_name}/** 下与本次 ZIP 同名且 SHA256/字节数匹配的文件。

    返回匹配到的绝对路径；未命中返回 None。
    """
    success_root = Path(upload_dir) / success_dir_name
    if not success_root.is_dir():
        return None
    for p in success_root.rglob(zip_name):
        if not p.is_file():
            continue
        try:
            if zip_bytes and p.stat().st_size != zip_bytes:
                continue
            if zip_sha256 and sha256_file(p) != zip_sha256:
                continue
        except OSError:
            continue
        return str(p)
    return None


def top_level_zip_exists(upload_dir: str | Path, zip_name: str) -> bool:
    """上传目录顶层是否仍存在该 ZIP。True = 仍残留（未成功归档）。"""
    return (Path(upload_dir) / zip_name).exists()


def confirm_success(
    upload_dir: str | Path,
    zip_name: str,
    zip_sha256: str,
    zip_bytes: int,
    success_dir_name: str = "_success",
) -> tuple[bool, str | None]:
    """二次确认：命中 _success 且顶层无残留 → (True, 归档路径)；否则 (False, None)。"""
    matched = find_success_match(upload_dir, zip_name, zip_sha256, zip_bytes, success_dir_name)
    if matched is None:
        return False, None
    if top_level_zip_exists(upload_dir, zip_name):
        return False, None
    return True, matched
