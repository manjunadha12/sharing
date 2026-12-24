"""Rich-Text Digital Notepad with Private/Shared pages, auto-save, merge sync, TXT/PDF export."""

from __future__ import annotations

import html
import json
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor, QTextDocument, QTextListFormat
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QDialog,
    QFileDialog,
    QFontComboBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from shared.config import get_local_notes_dir
from shared.crdt_sync import merge_texts
from shared.widgets.flow_layout import FlowLayout


@dataclass
class NotePage:
    id: str
    title: str
    content_html: str
    content_text: str
    is_shared: bool
    updated_at: str
    base_text: str = ""
    remote_id: str = ""


class DigitalNotepadWidget(QWidget):
    shared_note_changed = Signal(dict)  # emits note payload for live WS sync
    note_saved = Signal(dict)

    def __init__(self, role: str = "teacher", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.role = role
        self.pages: dict[str, NotePage] = {}
        self.current_id: Optional[str] = None
        self._suppress_change = False
        self._storage_file = get_local_notes_dir() / f"{role}_notes.json"

        self._build_ui()
        self._load_local()
        if not self.pages:
            self.create_page("Lesson Notes", is_shared=True)
            if self.role == "teacher":
                self.create_page("Private Teaching Prep", is_shared=False)
        self._refresh_list()

        # Debounced auto-save & live sync timer
        self._sync_timer = QTimer(self)
        self._sync_timer.setInterval(700)
        self._sync_timer.setSingleShot(True)
        self._sync_timer.timeout.connect(self._flush_current_page)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(14)

        page_hdr = QVBoxLayout()
        page_hdr.setSpacing(2)
        pt = QLabel("Digital Notepad" if self.role == "teacher" else "Shared Notes")
        pt.setProperty("role", "title")
        ps = QLabel("Organize private and shared lesson notes with auto-save and conflict-safe sync.")
        ps.setProperty("role", "subhead")
        page_hdr.addWidget(pt)
        page_hdr.addWidget(ps)
        outer.addLayout(page_hdr)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left sidebar card: pages list
        left = QFrame()
        left.setObjectName("card")
        left.setMinimumWidth(220)
        left.setMaximumWidth(290)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(14, 14, 14, 14)
        ll.setSpacing(10)
        nl = QLabel("My Notes")
        nl.setProperty("role", "section")
        ll.addWidget(nl)

        btn_row = QHBoxLayout()
        new_btn = QPushButton("+ New note")
        new_btn.setProperty("variant", "primary")
        new_btn.clicked.connect(self._new_page_dialog)
        del_btn = QPushButton("Delete")
        del_btn.setProperty("variant", "danger")
        del_btn.clicked.connect(self._delete_current_page)
        btn_row.addWidget(new_btn)
        btn_row.addWidget(del_btn)
        ll.addLayout(btn_row)

        self.page_list = QListWidget()
        self.page_list.currentItemChanged.connect(self._on_page_selected)
        ll.addWidget(self.page_list, 1)

        # Right side card: formatting toolbar + rich text editor
        right = QFrame()
        right.setObjectName("card")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(16, 14, 16, 14)
        rl.setSpacing(10)

        header = QHBoxLayout()
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Note title…")
        self.title_edit.textEdited.connect(self._on_text_edited)
        self.shared_cb = QCheckBox("Shared with student" if self.role == "teacher" else "Shared note")
        self.shared_cb.toggled.connect(self._on_shared_toggled)
        self.status_lbl = QLabel("Autosaved")
        self.status_lbl.setProperty("role", "live")
        header.addWidget(self.title_edit, 1)
        header.addWidget(self.shared_cb)
        header.addWidget(self.status_lbl)
        rl.addLayout(header)

        # Formatting toolbar
        tb = FlowLayout(h_spacing=4, v_spacing=5)
        self.font_box = QFontComboBox()
        self.font_box.setMaximumWidth(155)
        self.font_box.setCurrentFont(QFont("Segoe UI"))
        self.font_box.currentFontChanged.connect(lambda f: self._merge_fmt(lambda fmt: fmt.setFontFamily(f.family())))
        self.size_box = QSpinBox()
        self.size_box.setRange(8, 48)
        self.size_box.setValue(12)
        self.size_box.setFixedWidth(64)
        self.size_box.valueChanged.connect(lambda v: self._merge_fmt(lambda fmt: fmt.setFontPointSize(float(v))))
        tb.addWidget(self.font_box)
        tb.addWidget(self.size_box)

        bold_btn = QPushButton("B")
        bold_btn.setCheckable(True)
        bold_btn.setFixedWidth(30)
        bold_btn.clicked.connect(lambda c: self._merge_fmt(lambda f: f.setFontWeight(QFont.Weight.Bold if c else QFont.Weight.Normal)))

        italic_btn = QPushButton("I")
        italic_btn.setCheckable(True)
        italic_btn.setFixedWidth(30)
        italic_btn.clicked.connect(lambda c: self._merge_fmt(lambda f: f.setFontItalic(c)))

        under_btn = QPushButton("U")
        under_btn.setCheckable(True)
        under_btn.setFixedWidth(30)
        under_btn.clicked.connect(lambda c: self._merge_fmt(lambda f: f.setFontUnderline(c)))

        fg_btn = QPushButton("Text Color")
        fg_btn.clicked.connect(self._pick_fg)
        bg_btn = QPushButton("Highlight")
        bg_btn.clicked.connect(self._pick_bg)
        ul_btn = QPushButton("• List")
        ul_btn.clicked.connect(lambda: self._apply_list(QTextListFormat.Style.ListDisc))
        ol_btn = QPushButton("1. List")
        ol_btn.clicked.connect(lambda: self._apply_list(QTextListFormat.Style.ListDecimal))
        code_btn = QPushButton("Insert Code")
        code_btn.clicked.connect(self._insert_code_snippet)

        for w in (bold_btn, italic_btn, under_btn, fg_btn, bg_btn, ul_btn, ol_btn, code_btn):
            w.setProperty("variant", "tool")
            tb.addWidget(w)
        rl.addLayout(tb)

        # Second mini toolbar: Undo/Redo, Search/Replace, Save, Export
        tb2 = FlowLayout(h_spacing=4, v_spacing=5)
        self.editor = QTextEdit()
        self.editor.setAcceptRichText(True)
        self.editor.setFont(QFont("Segoe UI", 12))
        self.editor.textChanged.connect(self._on_text_edited)

        for lbl, fn in [
            ("Undo", self.editor.undo),
            ("Redo", self.editor.redo),
            ("Cut", self.editor.cut),
            ("Copy", self.editor.copy),
            ("Paste", self.editor.paste),
            ("Find && Replace", self._find_replace_dialog),
            ("Save", self._save_now),
            ("Export TXT", self.export_txt),
            ("Export PDF", self.export_pdf),
        ]:
            b = QPushButton(lbl)
            b.setProperty("variant", "tool")
            b.clicked.connect(fn)
            tb2.addWidget(b)
        rl.addLayout(tb2)
        rl.addWidget(self.editor, 1)

        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setSizes([240, 800])
        outer.addWidget(splitter, 1)

    def _merge_fmt(self, fn) -> None:
        fmt = QTextCharFormat()
        fn(fmt)
        cursor = self.editor.textCursor()
        if not cursor.hasSelection():
            cursor.select(QTextCursor.SelectionType.WordUnderCursor)
        cursor.mergeCharFormat(fmt)
        self.editor.mergeCurrentCharFormat(fmt)

    def _pick_fg(self) -> None:
        c = QColorDialog.getColor(QColor("#F1F5F9"), self, "Text Color")
        if c.isValid():
            self._merge_fmt(lambda f: f.setForeground(c))

    def _pick_bg(self) -> None:
        c = QColorDialog.getColor(QColor("#FACC15"), self, "Highlight Background Color")
        if c.isValid():
            self._merge_fmt(lambda f: f.setBackground(c))

    def _apply_list(self, style: QTextListFormat.Style) -> None:
        cursor = self.editor.textCursor()
        lf = QTextListFormat()
        lf.setStyle(style)
        cursor.createList(lf)

    def _insert_code_snippet(self) -> None:
        code, ok = QInputDialog.getMultiLineText(self, "Insert Code Snippet", "Paste or write code:")
        if ok and code:
            escaped = html.escape(code)
            block = (
                f'<pre style="background:#F3F4F6; color:#111827; padding:10px; '
                f'border:1px solid #D1D5DB; border-radius:6px; font-family:Consolas,monospace;">'
                f"{escaped}</pre><p></p>"
            )
            self.editor.textCursor().insertHtml(block)

    def _find_replace_dialog(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Find & Replace")
        lay = QVBoxLayout(dlg)
        find_in = QLineEdit()
        find_in.setPlaceholderText("Find text...")
        rep_in = QLineEdit()
        rep_in.setPlaceholderText("Replace with...")
        lay.addWidget(QLabel("Find:"))
        lay.addWidget(find_in)
        lay.addWidget(QLabel("Replace:"))
        lay.addWidget(rep_in)

        btns = QHBoxLayout()
        find_btn = QPushButton("Find Next")
        rep_all_btn = QPushButton("Replace All")
        btns.addWidget(find_btn)
        btns.addWidget(rep_all_btn)
        lay.addLayout(btns)

        def _find():
            if not self.editor.find(find_in.text()):
                self.editor.moveCursor(QTextCursor.MoveOperation.Start)
                self.editor.find(find_in.text())

        def _rep_all():
            target = find_in.text()
            if not target:
                return
            plain = self.editor.toPlainText().replace(target, rep_in.text())
            self.editor.setPlainText(plain)

        find_btn.clicked.connect(_find)
        rep_all_btn.clicked.connect(_rep_all)
        dlg.exec()

    def create_page(self, title: str, is_shared: bool = True, page_id: Optional[str] = None) -> NotePage:
        pid = page_id or uuid.uuid4().hex[:12]
        page = NotePage(
            id=pid,
            title=title,
            content_html="",
            content_text="",
            is_shared=is_shared,
            updated_at=datetime.now().strftime("%H:%M:%S"),
        )
        self.pages[pid] = page
        self._refresh_list(select_id=pid)
        self._save_local()
        return page

    def _new_page_dialog(self) -> None:
        title, ok = QInputDialog.getText(self, "New Note Page", "Page title:")
        if ok and title.strip():
            self.create_page(title.strip(), is_shared=True)

    def _delete_current_page(self) -> None:
        if not self.current_id:
            return
        res = QMessageBox.question(self, "Delete Note", "Delete the selected note page?")
        if res != QMessageBox.StandardButton.Yes:
            return
        self.pages.pop(self.current_id, None)
        self.current_id = None
        if not self.pages:
            self.create_page("Lesson Notes", is_shared=True)
        self._refresh_list()
        self._save_local()

    def _refresh_list(self, select_id: Optional[str] = None) -> None:
        self._suppress_change = True
        self.page_list.clear()
        for pid, page in self.pages.items():
            badge = "🌐" if page.is_shared else "🔒"
            item = QListWidgetItem(f"{badge} {page.title}")
            item.setData(Qt.ItemDataRole.UserRole, pid)
            self.page_list.addItem(item)
            if pid == (select_id or self.current_id):
                self.page_list.setCurrentItem(item)
        if self.page_list.currentRow() < 0 and self.page_list.count() > 0:
            self.page_list.setCurrentRow(0)
        self._suppress_change = False
        if self.page_list.currentItem():
            self._on_page_selected(self.page_list.currentItem(), None)

    def _on_page_selected(self, current: Optional[QListWidgetItem], _prev) -> None:
        if not current:
            return
        pid = current.data(Qt.ItemDataRole.UserRole)
        page = self.pages.get(pid)
        if not page:
            return
        self._suppress_change = True
        self.current_id = pid
        self.title_edit.setText(page.title)
        self.shared_cb.setChecked(page.is_shared)
        if page.content_html:
            self.editor.setHtml(page.content_html)
        else:
            self.editor.setPlainText(page.content_text)
        self._suppress_change = False

    def _on_shared_toggled(self, checked: bool) -> None:
        if self._suppress_change or not self.current_id:
            return
        page = self.pages.get(self.current_id)
        if page:
            page.is_shared = checked
            self._update_list_label(page)
            self._flush_current_page()

    def _update_list_label(self, page: NotePage) -> None:
        for i in range(self.page_list.count()):
            it = self.page_list.item(i)
            if it.data(Qt.ItemDataRole.UserRole) == page.id:
                badge = "🌐" if page.is_shared else "🔒"
                it.setText(f"{badge} {page.title}")
                break

    def _on_text_edited(self) -> None:
        if self._suppress_change or not self.current_id:
            return
        self.status_lbl.setText("Editing...")
        self._sync_timer.start()

    def _flush_current_page(self) -> None:
        if not self.current_id:
            return
        page = self.pages.get(self.current_id)
        if not page:
            return
        page.title = self.title_edit.text().strip() or "Untitled Note"
        page.content_html = self.editor.toHtml()
        page.content_text = self.editor.toPlainText()
        page.base_text = page.content_text
        page.updated_at = datetime.now().strftime("%H:%M:%S")
        self._update_list_label(page)
        self._save_local()
        self.status_lbl.setText(f"Saved {page.updated_at}")
        payload = asdict(page)
        self.note_saved.emit(payload)
        if page.is_shared:
            self.shared_note_changed.emit(payload)

    def _save_now(self) -> None:
        self._flush_current_page()

    def apply_remote_note(self, data: dict) -> None:
        """Merge incoming shared note update without losing concurrent local edits."""
        if not data.get("is_shared", True):
            return
        pid = str(data.get("id", "shared-main"))
        remote_text = str(data.get("content_text", ""))
        remote_html = str(data.get("content_html", ""))
        title = str(data.get("title", "Shared Note"))

        existing = self.pages.get(pid)
        if existing is None:
            page = NotePage(
                id=pid,
                title=title,
                content_html=remote_html,
                content_text=remote_text,
                is_shared=True,
                updated_at=datetime.now().strftime("%H:%M:%S"),
                base_text=remote_text,
            )
            self.pages[pid] = page
            self._refresh_list(select_id=self.current_id or pid)
            self._save_local()
            return

        merged_text = merge_texts(existing.base_text, existing.content_text, remote_text)
        use_html = remote_html if merged_text == remote_text and remote_html else ""
        existing.title = title
        existing.content_text = merged_text
        existing.content_html = use_html or existing.content_html if merged_text == existing.content_text else ""
        existing.base_text = merged_text
        existing.updated_at = datetime.now().strftime("%H:%M:%S")

        if self.current_id == pid:
            self._suppress_change = True
            cursor_pos = self.editor.textCursor().position()
            self.title_edit.setText(title)
            if use_html:
                self.editor.setHtml(use_html)
            else:
                self.editor.setPlainText(merged_text)
            c = self.editor.textCursor()
            c.setPosition(min(cursor_pos, len(self.editor.toPlainText())))
            self.editor.setTextCursor(c)
            self._suppress_change = False
        self._update_list_label(existing)
        self._save_local()

    def export_txt(self) -> None:
        if not self.current_id:
            return
        page = self.pages[self.current_id]
        path, _ = QFileDialog.getSaveFileName(self, "Export Note as TXT", f"{page.title}.txt", "Text Files (*.txt)")
        if path:
            Path(path).write_text(self.editor.toPlainText(), encoding="utf-8")
            QMessageBox.information(self, "Exported", f"Note saved to:\n{path}")

    def export_pdf(self) -> None:
        if not self.current_id:
            return
        page = self.pages[self.current_id]
        path, _ = QFileDialog.getSaveFileName(self, "Export Note as PDF", f"{page.title}.pdf", "PDF Files (*.pdf)")
        if path:
            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(path)
            doc: QTextDocument = self.editor.document()
            doc.print_(printer)
            QMessageBox.information(self, "Exported", f"PDF saved to:\n{path}")

    def _save_local(self) -> None:
        try:
            payload = {pid: asdict(p) for pid, p in self.pages.items()}
            self._storage_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _load_local(self) -> None:
        if not self._storage_file.exists():
            return
        try:
            raw = json.loads(self._storage_file.read_text(encoding="utf-8"))
            for pid, data in raw.items():
                valid = {k: v for k, v in data.items() if k in NotePage.__dataclass_fields__}
                self.pages[pid] = NotePage(**valid)
        except Exception:
            pass
