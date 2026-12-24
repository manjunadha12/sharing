"""Entrypoint for TeacherStudio.exe."""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Ensure shared/ package resolves both in dev and PyInstaller frozen bundle
BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtWidgets import QApplication

from shared.config import setup_logging
from shared.constants import TEACHER_APP_NAME
from teacher.app_window import TeacherMainWindow


def main() -> int:
    logger = setup_logging("teacher_studio")
    logger.info("Launching %s...", TEACHER_APP_NAME)
    app = QApplication(sys.argv)
    app.setApplicationName(TEACHER_APP_NAME)
    app.setStyle("Fusion")
    pal = app.palette()
    pal.setColor(QPalette.ColorRole.Highlight, QColor("#5545E8"))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    if hasattr(QPalette.ColorRole, "Accent"):
        pal.setColor(QPalette.ColorRole.Accent, QColor("#5545E8"))
    app.setPalette(pal)

    icon_path = BASE_DIR / "assets" / "teacher_icon.ico"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    win = TeacherMainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
