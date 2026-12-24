"""Read-only Student Folders browser dialog accessed via the student's unique code.

Privacy guarantee: backend ONLY returns folders/items when the student has explicitly
enabled 'Allow teacher to view my saved folders' in Student Studio.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from shared.icons import INDIGO, make_icon
from shared.widgets.flow_layout import FlowLayout


class StudentFoldersViewerDialog(QDialog):
    """Glassmorphism read-only viewer for a student's shared Folders Vault."""

    open_in_code_editor = Signal(str, str, str)
    share_in_chat = Signal(str, str)
    chat_with_student = Signal(str, str)  # student_name, student_code

    def __init__(self, payload: dict, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.payload = payload
        self.folders: list[dict] = payload.get("folders", [])
        self.items_by_folder: dict[str, list[dict]] = payload.get("items_by_folder", {})
        self._cur_folder_id: Optional[str] = None
        self._cur_item: Optional[dict] = None

        student_name = payload.get("student_name", "Student")
        code = payload.get("student_folder_code", "")
        self.setWindowTitle(f"Student Folders — {student_name} ({code})")
        self.resize(1040, 620)
        self.setMinimumSize(780, 480)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        hdr = QHBoxLayout()
        tc = QVBoxLayout()
        tc.setSpacing(2)
        t = QLabel(f"{student_name}'s Shared Folders")
        t.setProperty("role", "section")
        sub = QLabel(f"Student code: {code}  •  Read-only access approved by student")
        sub.setProperty("role", "muted")
        tc.addWidget(t)
        tc.addWidget(sub)
        hdr.addLayout(tc, 1)

        msg_stu_btn = QPushButton(f"Chat with {student_name}")
        msg_stu_btn.setProperty("variant", "primary")
        msg_stu_btn.clicked.connect(lambda: self.chat_with_student.emit(student_name, code))
        hdr.addWidget(msg_stu_btn)

        pill = QLabel("Read-only")
        pill.setProperty("role", "live")
        hdr.addWidget(pill)
        root.addLayout(hdr)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        c1 = QFrame()
        c1.setObjectName("card")
        l1 = QVBoxLayout(c1)
        l1.setContentsMargins(12, 12, 12, 12)
        l1.addWidget(QLabel("Folders"))
        self.folder_list = QListWidget()
        self.folder_list.currentItemChanged.connect(self._on_folder)
        l1.addWidget(self.folder_list, 1)

        c2 = QFrame()
        c2.setObjectName("card")
        l2 = QVBoxLayout(c2)
        l2.setContentsMargins(12, 12, 12, 12)
        l2.addWidget(QLabel("Saved items"))
        self.item_list = QListWidget()
        self.item_list.currentItemChanged.connect(self._on_item)
        l2.addWidget(self.item_list, 1)

        c3 = QFrame()
        c3.setObjectName("card")
        l3 = QVBoxLayout(c3)
        l3.setContentsMargins(14, 12, 14, 12)
        l3.setSpacing(8)
        self.item_title = QLabel("Select an item to preview")
        self.item_title.setProperty("role", "strong")
        self.item_meta = QLabel("")
        self.item_meta.setProperty("role", "muted")
        self.preview = QTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setFont(QFont("Consolas", 11))
        l3.addWidget(self.item_title)
        l3.addWidget(self.item_meta)
        l3.addWidget(self.preview, 1)

        acts = FlowLayout(h_spacing=8, v_spacing=6)
        cp = QPushButton("Copy content")
        cp.clicked.connect(lambda: QApplication.clipboard().setText(self.preview.toPlainText()))
        ed = QPushButton("Open in Code Editor")
        ed.setProperty("variant", "primary")
        ed.clicked.connect(self._open_code)
        chat_btn = QPushButton("Share in Chat")
        chat_btn.clicked.connect(self._share_chat)
        close_b = QPushButton("Close")
        close_b.clicked.connect(self.accept)
        for b in (cp, ed, chat_btn, close_b):
            acts.addWidget(b)
        l3.addLayout(acts)

        splitter.addWidget(c1)
        splitter.addWidget(c2)
        splitter.addWidget(c3)
        splitter.setSizes([210, 240, 520])
        root.addWidget(splitter, 1)

        if not self.folders:
            self.item_title.setText("This student has no folders yet.")
        else:
            for f in self.folders:
                it = QListWidgetItem(make_icon("folder", f.get("color", INDIGO), 16), f"{f['name']}  ({f.get('item_count', 0)})")
                it.setData(Qt.ItemDataRole.UserRole, f["id"])
                self.folder_list.addItem(it)
            self.folder_list.setCurrentRow(0)

    def _on_folder(self, cur: Optional[QListWidgetItem], _prev) -> None:
        self.item_list.clear()
        if not cur:
            return
        fid = cur.data(Qt.ItemDataRole.UserRole)
        self._cur_folder_id = fid
        icon_map = {"code": "code", "note": "note", "link": "link", "checklist": "check", "file": "file"}
        for it in self.items_by_folder.get(fid, []):
            li = QListWidgetItem(make_icon(icon_map.get(it.get("kind", "note"), "file"), INDIGO, 16), it.get("title", "Untitled"))
            li.setData(Qt.ItemDataRole.UserRole, it)
            self.item_list.addItem(li)
        if self.item_list.count() > 0:
            self.item_list.setCurrentRow(0)
        else:
            self._cur_item = None
            self.item_title.setText("No saved items in this folder.")
            self.item_meta.setText("")
            self.preview.clear()

    def _on_item(self, cur: Optional[QListWidgetItem], _prev) -> None:
        if not cur:
            return
        it = cur.data(Qt.ItemDataRole.UserRole)
        self._cur_item = it
        self.item_title.setText(str(it.get("title", "Untitled")))
        self.item_meta.setText(f"{str(it.get('kind', 'note')).capitalize()}  •  {it.get('language', 'Python')}  •  Tags: {it.get('tags') or 'none'}")
        self.preview.setPlainText(str(it.get("content", "")))

    def _open_code(self) -> None:
        if not self._cur_item:
            return
        self.open_in_code_editor.emit(
            str(self._cur_item.get("title", "student_code.py")),
            str(self._cur_item.get("language", "Python")),
            str(self._cur_item.get("content", "")),
        )

    def _share_chat(self) -> None:
        if not self._cur_item:
            return
        self.share_in_chat.emit(
            str(self._cur_item.get("title", "Student Item")),
            str(self._cur_item.get("content", "")),
        )
