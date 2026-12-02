"""DATA.zip 打包与校验（提示词 §6.5 / 断言 P-01~P-04）。"""
from __future__ import annotations

import zipfile
from pathlib import Path

from core.atomic_io import atomic_replace, fsync_file
from core.hashing import sha256_file

DATA_MEMBER = "DATA.csv"


def zip_csv(csv_path: str | Path, zip_path: str | Path,
            member_name: str = DATA_MEMBER, overwrite: bool = False) -> Path:
    """把 csv 打成 zip（DEFLATE，禁止分卷/加密，成员仅一个）。原子落盘。"""
    csv = Path(csv_path)
    final = Path(zip_path)
    if not csv.exists():
        raise FileNotFoundError(f"源 CSV 不存在：{csv}")
    tmp = final.with_name(final.name + ".tmp")
    final.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        z.write(csv, arcname=member_name)
    with open(tmp, "rb") as f:
        fsync_file(f)
    return atomic_replace(tmp, final, overwrite=overwrite)


def _extract_member_sha(zip_path: Path, member_name: str) -> tuple[str, int]:
    """解压成员并计算 SHA256 与字节数（流式，不整文件读入内存）。"""
    import hashlib
    h = hashlib.sha256()
    total = 0
    with zipfile.ZipFile(zip_path) as z:
        with z.open(member_name) as src:
            while True:
                chunk = src.read(4 * 1024 * 1024)
                if not chunk:
                    break
                h.update(chunk)
                total += len(chunk)
    return h.hexdigest(), total


def verify_zip(zip_path: str | Path, source_csv_path: str | Path) -> tuple[bool, list[str]]:
    """校验 ZIP：可打开 + CRC 正确（P-01）、仅有 DATA.csv（P-02）、解压 bytes/SHA256 == 源（P-03）。

    返回 (ok, errors)。errors 为空即通过。
    """
    zp = Path(zip_path)
    errors: list[str] = []
    if not zp.exists():
        return False, [f"ZIP 不存在：{zp}"]

    try:
        with zipfile.ZipFile(zp) as z:
            crc_bad = z.testzip()
            members = z.namelist()
    except zipfile.BadZipFile as e:
        return False, [f"ZIP 损坏或不可打开（{zp}）：{e}"]

    if crc_bad is not None:
        errors.append(f"ZIP 成员 CRC 校验失败：{crc_bad}")

    if members != [DATA_MEMBER]:
        errors.append(f"ZIP 内成员应为且仅为 {DATA_MEMBER}，实际 {members}")

    if DATA_MEMBER not in members:
        return False, errors

    try:
        extracted_sha, extracted_bytes = _extract_member_sha(zp, DATA_MEMBER)
    except Exception as e:  # noqa: BLE001 - 需给用户明确错误
        errors.append(f"解压 {DATA_MEMBER} 失败：{e}")
        return False, errors

    source = Path(source_csv_path)
    if not source.exists():
        errors.append(f"源 CSV 不存在，无法比对：{source}")
        return False, errors

    src_bytes = source.stat().st_size
    src_sha = sha256_file(source)
    if extracted_bytes != src_bytes:
        errors.append(f"解压字节数不一致：ZIP 内 {extracted_bytes}，源 {src_bytes}")
    if extracted_sha != src_sha:
        errors.append(f"解压 SHA256 不一致：ZIP 内 {extracted_sha}，源 {src_sha}")

    return (not errors), errors
