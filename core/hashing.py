"""文件 SHA256 / 文本哈希。大文件分块读取，禁止整文件 read()。"""
from __future__ import annotations

import hashlib
from pathlib import Path

_CHUNK = 4 * 1024 * 1024  # 4 MB


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path | str, chunk_size: int = _CHUNK) -> str:
    """分块计算文件 SHA256。文件不存在则抛 FileNotFoundError。"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()
