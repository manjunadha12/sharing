"""Entrypoint for StudentStudio.exe."""

from __future__ import annotations

import sys
from pathlib import Path

BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtWidgets import QApplication

from shared.config import setup_logging
from shared.constants import STUDENT_APP_NAME
from student.app_window import StudentMainWindow


def main() -> int:
    logger = setup_logging("student_studio")
    logger.info("Launching %s...", STUDENT_APP_NAME)
    app = QApplication(sys.argv)
    app.setApplicationName(STUDENT_APP_NAME)
    app.setStyle("Fusion")
    pal = app.palette()
    pal.setColor(QPalette.ColorRole.Highlight, QColor("#5545E8"))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    if hasattr(QPalette.ColorRole, "Accent"):
        pal.setColor(QPalette.ColorRole.Accent, QColor("#5545E8"))
    app.setPalette(pal)

    icon_path = BASE_DIR / "assets" / "student_icon.ico"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    win = StudentMainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
