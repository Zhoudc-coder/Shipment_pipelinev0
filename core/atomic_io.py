"""临时文件 + fsync + 原子替换。同名默认不覆盖，冲突即失败。

所有产物先写 .tmp，fsync 后 rename 为正式名。rename 前目标若已存在且
overwrite=False（默认），抛 FileExistsError，绝不静默覆盖。
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import BinaryIO, TextIO


def fsync_file(f: BinaryIO | TextIO) -> None:
    f.flush()
    os.fsync(f.fileno())


def fsync_dir(path: Path) -> None:
    """目录 fsync，保证 rename 落盘。Windows 不支持目录 fsync，忽略。"""
    try:
        fd = os.open(str(path), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def atomic_replace(tmp_path: Path | str, final_path: Path | str, overwrite: bool = False) -> Path:
    """把 tmp 原子替换为 final。overwrite=False 且 final 已存在则抛 FileExistsError。"""
    tmp = Path(tmp_path)
    final = Path(final_path)
    if not tmp.exists():
        raise FileNotFoundError(f"临时文件不存在：{tmp}")
    if final.exists() and not overwrite:
        raise FileExistsError(f"目标文件已存在（不覆盖）：{final}")
    final.parent.mkdir(parents=True, exist_ok=True)
    os.replace(tmp, final)
    fsync_dir(final.parent)
    return final


class AtomicTextWriter:
    """写文本临时文件，commit() 后原子替换；abort() 删除临时文件。"""

    def __init__(self, final_path: Path | str, encoding: str = "utf-8", overwrite: bool = False):
        self.final = Path(final_path)
        self.encoding = encoding
        self.overwrite = overwrite
        self.tmp = self.final.with_name(self.final.name + ".tmp")
        self._f: TextIO | None = None

    def __enter__(self) -> TextIO:
        self.final.parent.mkdir(parents=True, exist_ok=True)
        self._f = open(self.tmp, "w", encoding=self.encoding, newline="")
        return self._f

    def __exit__(self, exc_type, exc, tb):
        if self._f is not None:
            self._f.close()
            self._f = None
        if exc_type is None:
            self.commit()
        else:
            self.abort()
        return False

    def commit(self) -> Path:
        if self._f is not None and not self._f.closed:
            fsync_file(self._f)
            self._f.close()
            self._f = None
        return atomic_replace(self.tmp, self.final, overwrite=self.overwrite)

    def abort(self) -> None:
        if self._f is not None and not self._f.closed:
            self._f.close()
            self._f = None
        try:
            self.tmp.unlink(missing_ok=True)
        except OSError:
            pass


def atomic_write_text(path: Path | str, content: str, encoding: str = "utf-8",
                      overwrite: bool = False) -> Path:
    with AtomicTextWriter(path, encoding=encoding, overwrite=overwrite) as f:
        f.write(content)
    return Path(path)


def atomic_write_bytes(path: Path | str, data: bytes, overwrite: bool = False) -> Path:
    final = Path(path)
    tmp = final.with_name(final.name + ".tmp")
    final.parent.mkdir(parents=True, exist_ok=True)
    with open(tmp, "wb") as f:
        f.write(data)
        fsync_file(f)
    return atomic_replace(tmp, final, overwrite=overwrite)
