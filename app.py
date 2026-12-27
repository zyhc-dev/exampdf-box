"""卷小助 ExamPDF — Windows 桌面端 GUI 启动入口。

支持源码直接运行及 PyInstaller 单文件冻结打包运行，并自动配置高 DPI 缩放。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _setup_runtime_paths() -> None:
    """确保源码运行与 PyInstaller 冻结运行时均可正确解析本地模块路径。"""
    if getattr(sys, "frozen", False):
        base_dir = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    else:
        base_dir = Path(__file__).resolve().parent

    base_str = str(base_dir)
    if base_str not in sys.path:
        sys.path.insert(0, base_str)


def _setup_high_dpi() -> None:
    """在创建 QApplication 前配置 Qt6 高 DPI 缩放策略，防止高分屏模糊或裁切。"""
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication

        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    except Exception:
        pass


def main() -> int:
    _setup_runtime_paths()
    _setup_high_dpi()

    from gui.main_window import run_app

    return int(run_app())


if __name__ == "__main__":
    raise SystemExit(main())
