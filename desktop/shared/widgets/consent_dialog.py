"""Explicit opt-in Permission Request dialog matching reference-images/02-student-studio.png.

NON-NEGOTIABLE PRIVACY RULES:
- ALL permissions default to unchecked (OFF).
- 'Control mouse & keyboard' stays disabled unless 'View your screen' is checked.
- Closing or clicking Deny explicitly denies ALL access.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from shared.icons import INDIGO, make_icon


def _divider() -> QFrame:
    d = QFrame()
    d.setFixedHeight(1)
    d.setStyleSheet("background:#E2E5ED; border:none;")
    return d


class ConsentApprovalDialog(QDialog):
    def __init__(self, teacher_name: str, session_title: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Permission Request")
        self.setModal(True)
        self.setMinimumWidth(520)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 22)
        lay.setSpacing(12)

        hdr_row = QHBoxLayout()
        sh = QLabel()
        sh.setPixmap(make_icon("shield", INDIGO, 26).pixmap(26, 26))
        title = QLabel("Permission Request")
        title.setProperty("role", "title")
        hdr_row.addWidget(sh)
        hdr_row.addWidget(title)
        hdr_row.addStretch()
        lay.addLayout(hdr_row)

        info = QLabel(
            f"{teacher_name or 'Teacher'} is requesting permission for session "
            f"'{session_title or 'Coding Lesson'}'. "
            "No access is granted by default — choose exactly which permissions you allow."
        )
        info.setProperty("role", "subhead")
        info.setWordWrap(True)
        lay.addWidget(info)

        self.checks: dict[str, QCheckBox] = {}
        items = [
            ("screen", "screen", "View your screen", "Allow the teacher to see your screen."),
            ("control", "pen", "Control your mouse & keyboard", "Separate permission for remote control (requires screen view)."),
            ("whiteboard", "pen", "Whiteboard", "Allow collaborative drawing on the shared whiteboard."),
            ("files", "file", "File transfer", "Allow sending and receiving files during the session."),
        ]
        for key, ic, heading, desc in items:
            row = QHBoxLayout()
            row.setSpacing(12)
            il = QLabel()
            il.setPixmap(make_icon(ic, "#303749", 20).pixmap(20, 20))
            col = QVBoxLayout()
            col.setSpacing(2)
            cb = QCheckBox(heading.replace("&", "&&"))
            cb.setChecked(False)  # Non-negotiable: opt-in only!
            sub = QLabel(desc)
            sub.setProperty("role", "muted")
            sub.setWordWrap(True)
            col.addWidget(cb)
            col.addWidget(sub)
            row.addWidget(il, 0, Qt.AlignmentFlag.AlignTop)
            row.addLayout(col, 1)
            lay.addLayout(row)
            lay.addWidget(_divider())
            self.checks[key] = cb

        # Enforce control dependency on screen view
        self.checks["control"].setEnabled(False)

        def _on_screen_toggle(enabled: bool) -> None:
            self.checks["control"].setEnabled(enabled)
            if not enabled:
                self.checks["control"].setChecked(False)

        self.checks["screen"].toggled.connect(_on_screen_toggle)

        self.trust_cb = QCheckBox(
            f"Trust {teacher_name or 'this teacher'} for future sessions (auto-approve selected access — revoke anytime in Settings)"
        )
        self.trust_cb.setChecked(False)  # Always opt-in!
        lay.addWidget(self.trust_cb)

        note = QLabel(
            "You can pause, revoke trust, or disconnect at any time. The active remote-control banner stays visible whenever access is active. Windows UAC prompts are never bypassed."
        )
        note.setProperty("role", "muted")
        note.setWordWrap(True)
        lay.addWidget(note)

        # Convenience aliases for existing callers
        self.screen_cb = self.checks["screen"]
        self.control_cb = self.checks["control"]
        self.wb_cb = self.checks["whiteboard"]
        self.file_cb = self.checks["files"]

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        deny_btn = QPushButton("Deny")
        deny_btn.clicked.connect(self.reject)
        allow_btn = QPushButton("Allow selected permissions")
        allow_btn.setProperty("variant", "primary")
        allow_btn.clicked.connect(self.accept)
        btn_row.addWidget(deny_btn)
        btn_row.addWidget(allow_btn)
        lay.addLayout(btn_row)

    def selected_permissions(self) -> dict[str, bool]:
        screen_ok = self.screen_cb.isChecked()
        return {
            "screen": screen_ok,
            "control": bool(screen_ok and self.control_cb.isChecked()),
            "whiteboard": self.wb_cb.isChecked(),
            "files": self.file_cb.isChecked(),
            "voice": False,
            "trust_teacher": self.trust_cb.isChecked(),
        }
