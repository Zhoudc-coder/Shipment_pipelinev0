"""入口：单实例锁 + QApplication + MainWindow。

单实例锁放在 work_root 下（QLockFile）；拿不到锁提示并退出。
config.json 与程序同目录；不存在则用默认值生成。
"""
from __future__ import annotations

import sys
from pathlib import Path


def _resolve_config(program_dir: Path) -> "AppConfig":
    from config.defaults import build_default_config
    from config.migration import write_unified_config
    from config.schema import load_config

    config_path = program_dir / "config.json"
    if not config_path.exists():
        write_unified_config(build_default_config(), config_path)
    return load_config(config_path)


def main() -> int:
    from PySide6.QtCore import QLockFile
    from PySide6.QtWidgets import QApplication, QMessageBox

    program_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) \
        else Path(__file__).resolve().parent

    try:
        config = _resolve_config(program_dir)
    except Exception as exc:  # noqa: BLE001 - 启动失败需给用户明确提示
        app = QApplication(sys.argv)
        QMessageBox.critical(None, "启动失败", f"配置文件加载失败：\n{exc}")
        return 1

    work_root = Path(config.get("app", "work_root", str(program_dir / "work")))
    try:
        work_root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        app = QApplication(sys.argv)
        QMessageBox.critical(None, "启动失败", f"无法创建工作目录 {work_root}：\n{exc}")
        return 1

    app = QApplication(sys.argv)
    app.setApplicationName("出货数据一体化处理工具")

    from gui.style import APP_QSS
    app.setStyleSheet(APP_QSS)

    lock: QLockFile | None = None
    if config.get("app", "single_instance", True):
        lock = QLockFile(str(work_root / "app.lock"))
        lock.setStaleLockTime(0)
        if not lock.tryLock(100):
            QMessageBox.warning(None, "已有一个实例", "已有一个实例在运行，请先关闭。")
            return 1

    from gui.main_window import MainWindow
    window = MainWindow(config, work_root)
    window.show()
    exit_code = app.exec()
    if lock is not None:
        lock.unlock()
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
