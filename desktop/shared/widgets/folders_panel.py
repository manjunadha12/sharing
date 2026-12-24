"""Studio Modern UI Folders Vault matching reference-images/03-collaboration-tools.png."""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from shared.api_client import APIClient
from shared.config import get_app_data_dir
from shared.constants import SUPPORTED_LANGUAGES
from shared.icons import INDIGO, make_icon
from shared.widgets.flow_layout import FlowLayout


_KIND_OPTIONS = [
    ("Note", "note"),
    ("Code", "code"),
    ("Link", "link"),
    ("Checklist", "checklist"),
    ("File", "file"),
]


def _make_empty_state(title: str, subtitle: str) -> QFrame:
    box = QFrame()
    box.setObjectName("SurfaceAlt")
    lay = QVBoxLayout(box)
    lay.setContentsMargins(16, 24, 16, 24)
    lay.setSpacing(6)
    lay.addStretch()
    t = QLabel(title)
    t.setProperty("role", "strong")
    t.setAlignment(Qt.AlignmentFlag.AlignCenter)
    t.setWordWrap(True)
    s = QLabel(subtitle)
    s.setProperty("role", "muted")
    s.setAlignment(Qt.AlignmentFlag.AlignCenter)
    s.setWordWrap(True)
    lay.addWidget(t)
    lay.addWidget(s)
    lay.addStretch()
    return box


class FoldersVaultPanel(QWidget):
    folders_changed = Signal(list)
    open_code_in_editor = Signal(str, str, str)
    share_in_chat = Signal(str, str)
    check_student_folder_requested = Signal()

    def __init__(self, api: APIClient, role: str = "teacher", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.api = api
        self.role = role
        self._store_path = get_app_data_dir() / f"{role}_folders.json"
        self.folders: list[dict] = []
        self.items_by_folder: dict[str, list[dict]] = {}
        self.current_folder_id: Optional[str] = None
        self.current_item_id: Optional[str] = None

        self._load_local()
        self._build_ui()
        self._render_folders()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        hdr = QHBoxLayout()
        tc = QVBoxLayout()
        tc.setSpacing(2)
        t = QLabel("Folders Vault" if self.role == "teacher" else "My Folders")
        t.setProperty("role", "title")
        sub = QLabel("Organize saved code snippets, lesson notes, links, and imported files.")
        sub.setProperty("role", "subhead")
        tc.addWidget(t)
        tc.addWidget(sub)
        hdr.addLayout(tc, 1)

        if self.role == "teacher":
            chk_btn = QPushButton("Student code")
            chk_btn.setToolTip("Open a student's shared folders using their unique code")
            chk_btn.clicked.connect(self.check_student_folder_requested.emit)
            hdr.addWidget(chk_btn)
        sync_btn = QPushButton("Sync")
        sync_btn.clicked.connect(self.refresh_from_server)
        new_f_top = QPushButton("+ New folder")
        new_f_top.setProperty("variant", "primary")
        new_f_top.clicked.connect(self._create_folder)
        hdr.addWidget(sync_btn)
        hdr.addWidget(new_f_top)
        root.addLayout(hdr)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(10)

        # Column 1: Folders
        col1 = QFrame()
        col1.setObjectName("card")
        col1.setMinimumWidth(185)
        col1.setMaximumWidth(280)
        c1 = QVBoxLayout(col1)
        c1.setContentsMargins(14, 14, 14, 14)
        c1.setSpacing(10)

        f_hdr = QHBoxLayout()
        flbl = QLabel("Folders")
        flbl.setProperty("role", "section")
        self.folder_count_pill = QLabel("0")
        self.folder_count_pill.setProperty("role", "offline")
        f_hdr.addWidget(flbl)
        f_hdr.addStretch()
        f_hdr.addWidget(self.folder_count_pill)
        c1.addLayout(f_hdr)

        self.folder_stack = QStackedWidget()
        self.folder_empty = _make_empty_state(
            "No folders yet",
            'Click "+ New folder" above to organize notes, code snippets, and files.',
        )
        self.folder_list = QListWidget()
        self.folder_list.currentItemChanged.connect(self._on_folder_selected)
        self.folder_stack.addWidget(self.folder_empty)
        self.folder_stack.addWidget(self.folder_list)
        c1.addWidget(self.folder_stack, 1)

        fbtn_row = QHBoxLayout()
        fbtn_row.setSpacing(8)
        ren_f = QPushButton("Rename")
        ren_f.clicked.connect(self._rename_folder)
        del_f = QPushButton("Delete")
        del_f.setProperty("variant", "danger")
        del_f.clicked.connect(self._delete_folder)
        fbtn_row.addWidget(ren_f, 1)
        fbtn_row.addWidget(del_f, 1)
        c1.addLayout(fbtn_row)

        # Column 2: Items inside folder
        col2 = QFrame()
        col2.setObjectName("card")
        col2.setMinimumWidth(205)
        col2.setMaximumWidth(340)
        c2 = QVBoxLayout(col2)
        c2.setContentsMargins(14, 14, 14, 14)
        c2.setSpacing(10)

        i_hdr = QHBoxLayout()
        self.folder_title_lbl = QLabel("Items")
        self.folder_title_lbl.setProperty("role", "section")
        self.folder_title_lbl.setMinimumWidth(60)
        self.item_count_pill = QLabel("0")
        self.item_count_pill.setProperty("role", "offline")
        i_hdr.addWidget(self.folder_title_lbl, 1)
        i_hdr.addWidget(self.item_count_pill)
        c2.addLayout(i_hdr)

        self.item_search = QLineEdit()
        self.item_search.setPlaceholderText("Search saved items…")
        self.item_search.textChanged.connect(self._render_items)
        c2.addWidget(self.item_search)

        self.item_stack = QStackedWidget()
        self.item_empty = _make_empty_state(
            "No items to show",
            'Select or create a folder, then click "+ New item" or "Import".',
        )
        self.item_list = QListWidget()
        self.item_list.currentItemChanged.connect(self._on_item_selected)
        self.item_stack.addWidget(self.item_empty)
        self.item_stack.addWidget(self.item_list)
        c2.addWidget(self.item_stack, 1)

        add_item = QPushButton("+ New item")
        add_item.setProperty("variant", "primary")
        add_item.clicked.connect(self._new_item)
        c2.addWidget(add_item)

        ibtn_row = QHBoxLayout()
        ibtn_row.setSpacing(8)
        imp_file = QPushButton("Import")
        imp_file.clicked.connect(self._import_file)
        del_item = QPushButton("Delete")
        del_item.setProperty("variant", "danger")
        del_item.clicked.connect(self._delete_item)
        ibtn_row.addWidget(imp_file, 1)
        ibtn_row.addWidget(del_item, 1)
        c2.addLayout(ibtn_row)

        # Column 3: Item Editor / Preview
        col3 = QFrame()
        col3.setObjectName("card")
        col3.setMinimumWidth(270)
        c3 = QVBoxLayout(col3)
        c3.setContentsMargins(16, 16, 16, 16)
        c3.setSpacing(10)

        e_hdr = QHBoxLayout()
        elbl = QLabel("Item details")
        elbl.setProperty("role", "section")
        self.editor_status_pill = QLabel("Ready")
        self.editor_status_pill.setProperty("role", "offline")
        e_hdr.addWidget(elbl)
        e_hdr.addStretch()
        e_hdr.addWidget(self.editor_status_pill)
        c3.addLayout(e_hdr)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.item_title_in = QLineEdit()
        self.item_title_in.setPlaceholderText("Item title…")
        self.item_title_in.setMinimumWidth(80)
        self.kind_box = QComboBox()
        for label, val in _KIND_OPTIONS:
            self.kind_box.addItem(label, val)
        self.kind_box.setMinimumWidth(78)
        self.lang_box = QComboBox()
        self.lang_box.addItems(SUPPORTED_LANGUAGES)
        self.lang_box.setMinimumWidth(86)
        top.addWidget(self.item_title_in, 1)
        top.addWidget(self.kind_box)
        top.addWidget(self.lang_box)
        c3.addLayout(top)

        self.tags_in = QLineEdit()
        self.tags_in.setPlaceholderText("Tags (comma separated)")
        c3.addWidget(self.tags_in)

        self.content_edit = QTextEdit()
        self.content_edit.setFont(QFont("Consolas", 11))
        self.content_edit.setPlaceholderText("Save notes, code snippets, URLs, or lesson outlines here…")
        c3.addWidget(self.content_edit, 1)

        act_row = FlowLayout(h_spacing=8, v_spacing=6)
        save_btn = QPushButton("Save changes")
        save_btn.setProperty("variant", "primary")
        save_btn.clicked.connect(self._save_item)
        copy_btn = QPushButton("Copy")
        copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(self.content_edit.toPlainText()))
        open_code_btn = QPushButton("Open in Code Editor")
        open_code_btn.clicked.connect(self._send_to_code_editor)
        open_chat_btn = QPushButton("Send to Chat")
        open_chat_btn.clicked.connect(self._send_to_chat)
        export_btn = QPushButton("Export")
        export_btn.clicked.connect(self._export_item)
        for b in (save_btn, copy_btn, open_code_btn, open_chat_btn, export_btn):
            act_row.addWidget(b)
        c3.addLayout(act_row)

        splitter.addWidget(col1)
        splitter.addWidget(col2)
        splitter.addWidget(col3)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 0)
        splitter.setStretchFactor(2, 1)
        splitter.setSizes([235, 275, 580])
        root.addWidget(splitter, 1)

    def _can_sync(self) -> bool:
        return bool(self.api.access_token)

    def refresh_from_server(self) -> None:
        if not self._can_sync():
            return
        try:
            remote_folders = self.api.list_folders()
            self.folders = remote_folders
            self.items_by_folder = {}
            for f in remote_folders:
                self.items_by_folder[f["id"]] = self.api.list_folder_items(f["id"])
            self._save_local()
            self._render_folders()
        except Exception:
            pass

    def _current_kind(self) -> str:
        val = self.kind_box.currentData()
        return str(val) if val else self.kind_box.currentText().lower()

    def _set_kind(self, kind: str) -> None:
        idx = self.kind_box.findData(str(kind).lower())
        self.kind_box.setCurrentIndex(idx if idx >= 0 else 0)

    def _render_folders(self) -> None:
        self.folder_list.clear()
        self.folder_count_pill.setText(str(len(self.folders)))
        for f in self.folders:
            cnt = len(self.items_by_folder.get(f["id"], []))
            it = QListWidgetItem(make_icon("folder", f.get("color", INDIGO), 16), f"{f['name']}  ({cnt})")
            it.setData(Qt.ItemDataRole.UserRole, f["id"])
            self.folder_list.addItem(it)
            if f["id"] == self.current_folder_id:
                self.folder_list.setCurrentItem(it)
        if self.folder_list.currentRow() < 0 and self.folder_list.count() > 0:
            self.folder_list.setCurrentRow(0)
        if not self.folders:
            self.folder_stack.setCurrentWidget(self.folder_empty)
            self.item_stack.setCurrentWidget(self.item_empty)
            self.folder_title_lbl.setText("Items")
            self.folder_title_lbl.setToolTip("")
            self.item_count_pill.setText("0")
            self.item_list.clear()
        else:
            self.folder_stack.setCurrentWidget(self.folder_list)
        self.folders_changed.emit(self.folders)

    def _on_folder_selected(self, cur: Optional[QListWidgetItem], _prev) -> None:
        if not cur:
            return
        self.current_folder_id = cur.data(Qt.ItemDataRole.UserRole)
        folder = next((f for f in self.folders if f["id"] == self.current_folder_id), None)
        fname = folder["name"] if folder else "Items"
        fm = QFontMetrics(self.folder_title_lbl.font())
        self.folder_title_lbl.setText(fm.elidedText(fname, Qt.TextElideMode.ElideRight, 180))
        self.folder_title_lbl.setToolTip(fname)
        self._render_items()

    def _render_items(self) -> None:
        self.item_list.clear()
        if not self.current_folder_id:
            self.item_count_pill.setText("0")
            self.item_stack.setCurrentWidget(self.item_empty)
            return
        q = self.item_search.text().strip().lower()
        icon_map = {"code": "code", "note": "note", "link": "link", "checklist": "check", "file": "file"}
        total_items = 0
        for item in self.items_by_folder.get(self.current_folder_id, []):
            if q and q not in item.get("title", "").lower() and q not in item.get("tags", "").lower() and q not in item.get("content", "").lower():
                continue
            li = QListWidgetItem(make_icon(icon_map.get(item.get("kind", "note"), "file"), INDIGO, 16), item.get("title", "Untitled"))
            li.setData(Qt.ItemDataRole.UserRole, item["id"])
            self.item_list.addItem(li)
            total_items += 1
            if item["id"] == self.current_item_id:
                self.item_list.setCurrentItem(li)
        self.item_count_pill.setText(str(total_items))
        self.item_stack.setCurrentWidget(self.item_list if total_items > 0 else self.item_empty)

    def _on_item_selected(self, cur: Optional[QListWidgetItem], _prev) -> None:
        if not cur or not self.current_folder_id:
            return
        iid = cur.data(Qt.ItemDataRole.UserRole)
        item = next((x for x in self.items_by_folder.get(self.current_folder_id, []) if x["id"] == iid), None)
        if not item:
            return
        self.current_item_id = iid
        self.item_title_in.setText(item.get("title", ""))
        self._set_kind(item.get("kind", "note"))
        self.lang_box.setCurrentText(item.get("language", "Python"))
        self.tags_in.setText(item.get("tags", ""))
        self.content_edit.setPlainText(item.get("content", ""))
        self.editor_status_pill.setText("Loaded")
        self.editor_status_pill.setProperty("role", "live")
        self.editor_status_pill.style().unpolish(self.editor_status_pill)
        self.editor_status_pill.style().polish(self.editor_status_pill)

    def _create_folder(self) -> None:
        name, ok = QInputDialog.getText(self, "Create Folder", "Folder name:")
        if not ok or not name.strip():
            return
        col = QColorDialog.getColor(QColor(INDIGO), self, "Pick Folder Accent Color")
        color = col.name() if col.isValid() else INDIGO
        if self._can_sync():
            try:
                f = self.api.create_folder(name.strip(), "", color)
                self.folders.insert(0, f)
                self.items_by_folder[f["id"]] = []
                self.current_folder_id = f["id"]
                self._save_local()
                self._render_folders()
                return
            except Exception:
                pass
        fid = uuid.uuid4().hex[:12]
        self.folders.insert(0, {"id": fid, "name": name.strip(), "description": "", "color": color})
        self.items_by_folder[fid] = []
        self.current_folder_id = fid
        self._save_local()
        self._render_folders()

    def _rename_folder(self) -> None:
        if not self.current_folder_id:
            return
        folder = next((f for f in self.folders if f["id"] == self.current_folder_id), None)
        if not folder:
            return
        name, ok = QInputDialog.getText(self, "Rename Folder", "New name:", text=folder["name"])
        if not ok or not name.strip():
            return
        folder["name"] = name.strip()
        if self._can_sync():
            try:
                self.api.update_folder(folder["id"], name=folder["name"])
            except Exception:
                pass
        self._save_local()
        self._render_folders()

    def _delete_folder(self) -> None:
        if not self.current_folder_id:
            return
        if QMessageBox.question(self, "Delete Folder", "Delete this folder and all saved items inside it?") != QMessageBox.StandardButton.Yes:
            return
        fid = self.current_folder_id
        if self._can_sync():
            try:
                self.api.delete_folder(fid)
            except Exception:
                pass
        self.folders = [f for f in self.folders if f["id"] != fid]
        self.items_by_folder.pop(fid, None)
        self.current_folder_id = self.folders[0]["id"] if self.folders else None
        self.current_item_id = None
        self._save_local()
        self._render_folders()

    def _new_item(self) -> None:
        if not self.current_folder_id:
            QMessageBox.information(self, "Create Folder", "Please select or create a folder first.")
            return
        title, ok = QInputDialog.getText(self, "Save New Item", "Item title:")
        if not ok or not title.strip():
            return
        payload = {"title": title.strip(), "kind": self._current_kind(), "language": self.lang_box.currentText(), "content": "", "tags": ""}
        if self._can_sync():
            try:
                item = self.api.create_folder_item(self.current_folder_id, **payload)
                self.items_by_folder.setdefault(self.current_folder_id, []).insert(0, item)
                self.current_item_id = item["id"]
                self._save_local()
                self._render_folders()
                return
            except Exception:
                pass
        item = {"id": uuid.uuid4().hex[:12], "folder_id": self.current_folder_id, "updated_at": datetime.now().isoformat(), **payload}
        self.items_by_folder.setdefault(self.current_folder_id, []).insert(0, item)
        self.current_item_id = item["id"]
        self._save_local()
        self._render_folders()

    def _import_file(self) -> None:
        if not self.current_folder_id:
            QMessageBox.information(self, "Create Folder", "Create or select a folder first.")
            return
        path, _ = QFileDialog.getOpenFileName(self, "Import Text/Code File into Folder", "", "Text & Code (*.py *.js *.java *.c *.cpp *.html *.css *.sql *.txt *.md);;All Files (*.*)")
        if not path:
            return
        p = Path(path)
        text = p.read_text(encoding="utf-8", errors="replace")[:50000]
        kind = "code" if p.suffix.lower() in {".py", ".js", ".java", ".c", ".cpp", ".html", ".css", ".sql"} else "note"
        payload = {"title": p.name, "kind": kind, "language": "Python", "content": text, "tags": "imported"}
        if self._can_sync():
            try:
                item = self.api.create_folder_item(self.current_folder_id, **payload)
                self.items_by_folder.setdefault(self.current_folder_id, []).insert(0, item)
                self.current_item_id = item["id"]
                self._save_local()
                self._render_folders()
                return
            except Exception:
                pass
        item = {"id": uuid.uuid4().hex[:12], "folder_id": self.current_folder_id, **payload}
        self.items_by_folder.setdefault(self.current_folder_id, []).insert(0, item)
        self.current_item_id = item["id"]
        self._save_local()
        self._render_folders()

    def _save_item(self) -> None:
        if not self.current_folder_id:
            return
        if not self.current_item_id:
            self._new_item()
            return
        items = self.items_by_folder.get(self.current_folder_id, [])
        item = next((x for x in items if x["id"] == self.current_item_id), None)
        if not item:
            return
        item["title"] = self.item_title_in.text().strip() or "Untitled"
        item["kind"] = self._current_kind()
        item["language"] = self.lang_box.currentText()
        item["tags"] = self.tags_in.text().strip()
        item["content"] = self.content_edit.toPlainText()
        if self._can_sync():
            try:
                self.api.update_folder_item(
                    self.current_folder_id, item["id"],
                    title=item["title"], kind=item["kind"], language=item["language"],
                    tags=item["tags"], content=item["content"],
                )
            except Exception:
                pass
        self._save_local()
        self._render_items()
        QMessageBox.information(self, "Saved", f"Saved '{item['title']}' in folder.")

    def _delete_item(self) -> None:
        if not self.current_folder_id or not self.current_item_id:
            return
        fid, iid = self.current_folder_id, self.current_item_id
        if self._can_sync():
            try:
                self.api.delete_folder_item(fid, iid)
            except Exception:
                pass
        self.items_by_folder[fid] = [x for x in self.items_by_folder.get(fid, []) if x["id"] != iid]
        self.current_item_id = None
        self.item_title_in.clear()
        self.content_edit.clear()
        self._save_local()
        self._render_folders()

    def _send_to_code_editor(self) -> None:
        self.open_code_in_editor.emit(
            self.item_title_in.text().strip() or "saved_code.py",
            self.lang_box.currentText(),
            self.content_edit.toPlainText(),
        )

    def _send_to_chat(self) -> None:
        self.share_in_chat.emit(
            self.item_title_in.text().strip() or "Saved Item",
            self.content_edit.toPlainText(),
        )

    def _export_item(self) -> None:
        name = self.item_title_in.text().strip() or "saved_item.txt"
        path, _ = QFileDialog.getSaveFileName(self, "Export Saved Item", name, "All Files (*.*)")
        if path:
            Path(path).write_text(self.content_edit.toPlainText(), encoding="utf-8")

    def recent_items(self, limit: int = 4) -> list[dict]:
        all_items = []
        for f in self.folders:
            for it in self.items_by_folder.get(f["id"], []):
                all_items.append({**it, "_folder": f["name"]})
        return all_items[:limit]

    def _save_local(self) -> None:
        try:
            self._store_path.write_text(
                json.dumps({"folders": self.folders, "items_by_folder": self.items_by_folder}, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def _load_local(self) -> None:
        if not self._store_path.exists():
            return
        try:
            raw = json.loads(self._store_path.read_text(encoding="utf-8"))
            self.folders = raw.get("folders", [])
            self.items_by_folder = raw.get("items_by_folder", {})
        except Exception:
            pass
