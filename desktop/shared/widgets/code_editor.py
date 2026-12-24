"""Multi-tab Code Editor with line numbers, syntax highlighting, auto-indent, format, search/replace, and safe Run."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QTextCursor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from shared.code_runner import basic_format_code, detect_runtimes, execute_code
from shared.constants import (
    DEFAULT_CODE_TEMPLATES,
    EXTENSION_TO_LANGUAGE,
    LANGUAGE_EXTENSIONS,
    SUPPORTED_LANGUAGES,
)
from shared.syntax_highlighter import CodeSyntaxHighlighter


class _LineNumberArea(QWidget):
    def __init__(self, editor: "CodeTextEdit") -> None:
        super().__init__(editor)
        self.code_editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self.code_editor.line_number_area_width(), 0)

    def paintEvent(self, event) -> None:
        self.code_editor.line_number_area_paint_event(event)


class CodeTextEdit(QPlainTextEdit):
    def __init__(self, language: str = "Python", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.language = language
        self.file_path: Optional[Path] = None
        self.setFont(QFont("Consolas", 12))
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.highlighter = CodeSyntaxHighlighter(self.document(), language)
        self.line_area = _LineNumberArea(self)

        self.blockCountChanged.connect(self._update_line_area_width)
        self.updateRequest.connect(self._update_line_area)
        self._update_line_area_width(0)

    def set_language(self, lang: str) -> None:
        self.language = lang
        self.highlighter.set_language(lang)

    def line_number_area_width(self) -> int:
        digits = max(2, len(str(max(1, self.blockCount()))))
        return 14 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_line_area_width(self, _count: int) -> None:
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def _update_line_area(self, rect: QRect, dy: int) -> None:
        if dy:
            self.line_area.scroll(0, dy)
        else:
            self.line_area.update(0, rect.y(), self.line_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_line_area_width(0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        cr = self.contentsRect()
        self.line_area.setGeometry(QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height()))

    def line_number_area_paint_event(self, event) -> None:
        painter = QPainter(self.line_area)
        painter.fillRect(event.rect(), QColor("#F5F6FA"))
        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.setPen(QColor("#8C93A4"))
                painter.drawText(
                    0, top, self.line_area.width() - 6, self.fontMetrics().height(),
                    Qt.AlignmentFlag.AlignRight, str(block_number + 1),
                )
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_number += 1

    def keyPressEvent(self, event) -> None:
        # Smart auto-indent on Enter
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            cursor = self.textCursor()
            line_text = cursor.block().text()
            indent = ""
            for ch in line_text:
                if ch in (" ", "\t"):
                    indent += ch
                else:
                    break
            if line_text.rstrip().endswith((":", "{")):
                indent += "    "
            super().keyPressEvent(event)
            self.insertPlainText(indent)
            return
        if event.key() == Qt.Key.Key_Tab:
            self.insertPlainText("    ")
            return
        super().keyPressEvent(event)


class CodeEditorWidget(QWidget):
    send_code_demo = Signal(str, str, str)  # title, language, code

    def __init__(self, is_teacher: bool = True, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.is_teacher = is_teacher

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        # Page header
        hdr = QHBoxLayout()
        tc = QVBoxLayout()
        tc.setSpacing(2)
        t = QLabel("Code Editor" if is_teacher else "Code Demos")
        t.setProperty("role", "title")
        sub = QLabel("Workspace for coding, live demonstrations, and output.")
        sub.setProperty("role", "subhead")
        tc.addWidget(t)
        tc.addWidget(sub)
        hdr.addLayout(tc, 1)

        self.lang_box = QComboBox()
        self.lang_box.addItems(SUPPORTED_LANGUAGES)
        self.lang_box.currentTextChanged.connect(self._on_lang_changed)
        hdr.addWidget(self.lang_box)

        send_btn = QPushButton("Broadcast to student" if is_teacher else "Share code")
        send_btn.clicked.connect(self._broadcast_current)
        hdr.addWidget(send_btn)

        run_top = QPushButton("Run  ▶")
        run_top.setProperty("variant", "primary")
        run_top.clicked.connect(self.run_current)
        hdr.addWidget(run_top)
        layout.addLayout(hdr)

        # Main card containing toolbar + tabs + dark terminal
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 14, 14, 14)
        cl.setSpacing(10)

        tb = QHBoxLayout()
        tb.setSpacing(6)
        for lbl, fn in [
            ("+ New tab", lambda: self.add_tab("untitled.py", "Python")),
            ("Open", self.open_file),
            ("Save", self.save_file),
            ("Format", self.format_current),
            ("Find / Replace", self._find_replace),
            ("Runtimes", self._show_runtimes),
        ]:
            b = QPushButton(lbl)
            b.setProperty("variant", "tool")
            b.clicked.connect(fn)
            tb.addWidget(b)
        tb.addStretch()
        cl.addLayout(tb)

        splitter = QSplitter(Qt.Orientation.Vertical)
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.tabs.currentChanged.connect(self._sync_lang_combo)
        splitter.addWidget(self.tabs)

        out_wrap = QWidget()
        ol = QVBoxLayout(out_wrap)
        ol.setContentsMargins(0, 8, 0, 0)
        ol.setSpacing(6)
        out_hdr = QHBoxLayout()
        out_t = QLabel("Terminal / Output")
        out_t.setProperty("role", "strong")
        clr_out = QPushButton("Clear")
        clr_out.setProperty("variant", "link")
        out_hdr.addWidget(out_t)
        out_hdr.addStretch()
        out_hdr.addWidget(clr_out)
        ol.addLayout(out_hdr)

        self.output = QTextEdit()
        self.output.setObjectName("terminal")
        self.output.setReadOnly(True)
        self.output.setFont(QFont("Consolas", 11))
        self.output.setPlaceholderText("Click 'Run ▶' to execute code locally (always asks for confirmation first).")
        clr_out.clicked.connect(self.output.clear)
        ol.addWidget(self.output)
        splitter.addWidget(out_wrap)
        splitter.setSizes([500, 170])
        cl.addWidget(splitter, 1)
        layout.addWidget(card, 1)

        self.add_tab("demo.py", "Python", DEFAULT_CODE_TEMPLATES["Python"])

    def add_tab(self, title: str, language: str = "Python", content: str = "", file_path: Optional[Path] = None) -> CodeTextEdit:
        ed = CodeTextEdit(language=language)
        ed.file_path = file_path
        ed.setPlainText(content or DEFAULT_CODE_TEMPLATES.get(language, ""))
        idx = self.tabs.addTab(ed, title)
        self.tabs.setCurrentIndex(idx)
        return ed

    def current_editor(self) -> Optional[CodeTextEdit]:
        w = self.tabs.currentWidget()
        return w if isinstance(w, CodeTextEdit) else None

    def _close_tab(self, idx: int) -> None:
        if self.tabs.count() <= 1:
            return
        self.tabs.removeTab(idx)

    def _sync_lang_combo(self) -> None:
        ed = self.current_editor()
        if ed:
            self.lang_box.blockSignals(True)
            self.lang_box.setCurrentText(ed.language)
            self.lang_box.blockSignals(False)

    def _on_lang_changed(self, lang: str) -> None:
        ed = self.current_editor()
        if ed:
            ed.set_language(lang)

    def open_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Code File", "",
            "Source Files (*.py *.java *.c *.cpp *.html *.css *.js *.sql *.txt);;All Files (*.*)",
        )
        if not path:
            return
        p = Path(path)
        lang = EXTENSION_TO_LANGUAGE.get(p.suffix.lower(), "Python")
        self.add_tab(p.name, lang, p.read_text(encoding="utf-8", errors="replace"), file_path=p)

    def save_file(self) -> None:
        ed = self.current_editor()
        if not ed:
            return
        if ed.file_path is None:
            ext = LANGUAGE_EXTENSIONS.get(ed.language, ".txt")
            path, _ = QFileDialog.getSaveFileName(self, "Save Code File", f"code{ext}", f"Source Files (*{ext});;All Files (*.*)")
            if not path:
                return
            ed.file_path = Path(path)
            self.tabs.setTabText(self.tabs.currentIndex(), ed.file_path.name)
        ed.file_path.write_text(ed.toPlainText(), encoding="utf-8")
        self.output.setPlainText(f"Saved: {ed.file_path}")

    def format_current(self) -> None:
        ed = self.current_editor()
        if ed:
            ed.setPlainText(basic_format_code(ed.language, ed.toPlainText()))

    def _find_replace(self) -> None:
        ed = self.current_editor()
        if not ed:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Find & Replace")
        lay = QVBoxLayout(dlg)
        fi = QLineEdit()
        ri = QLineEdit()
        lay.addWidget(QLabel("Find:"))
        lay.addWidget(fi)
        lay.addWidget(QLabel("Replace:"))
        lay.addWidget(ri)
        row = QHBoxLayout()
        fb = QPushButton("Find Next")
        rb = QPushButton("Replace All")
        row.addWidget(fb)
        row.addWidget(rb)
        lay.addLayout(row)

        def _f():
            if not ed.find(fi.text()):
                ed.moveCursor(QTextCursor.MoveOperation.Start)
                ed.find(fi.text())

        fb.clicked.connect(_f)
        rb.clicked.connect(lambda: ed.setPlainText(ed.toPlainText().replace(fi.text(), ri.text())) if fi.text() else None)
        dlg.exec()

    def run_current(self) -> None:
        ed = self.current_editor()
        if not ed:
            return
        confirm = QMessageBox.question(
            self,
            "Confirm Code Execution",
            f"Run this {ed.language} code locally with a 10-second timeout?\n\nOnly run code you trust.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        res = execute_code(ed.language, ed.toPlainText(), timeout=10)
        parts = []
        if res.runtime_info:
            parts.append(f"[Runtime: {res.runtime_info} | Exit code: {res.exit_code}]")
        if res.stdout:
            parts.append(res.stdout)
        if res.stderr:
            parts.append(f"--- ERRORS ---\n{res.stderr}")
        if res.install_hint:
            parts.append(f"--- HOW TO INSTALL ---\n{res.install_hint}")
        self.output.setPlainText("\n".join(parts) or "(No output)")

    def _broadcast_current(self) -> None:
        ed = self.current_editor()
        if not ed:
            return
        title = self.tabs.tabText(self.tabs.currentIndex())
        self.send_code_demo.emit(title, ed.language, ed.toPlainText())
        self.output.setPlainText(f"Broadcasted '{title}' ({ed.language}) to session.")

    def receive_code_demo(self, msg: dict) -> None:
        title = str(msg.get("title", "demo.py"))
        lang = str(msg.get("language", "Python"))
        code = str(msg.get("code", ""))
        sender = str(msg.get("from_name", "Peer"))
        self.add_tab(f"📺 {title}", lang, code)
        self.output.setPlainText(f"Received live code demo from {sender} ({lang}). Review before clicking Run.")

    def _show_runtimes(self) -> None:
        rt = detect_runtimes()
        lines = [f"{lang:12s}: {'✅ ' + path if path else '❌ Not installed'}" for lang, path in rt.items()]
        QMessageBox.information(self, "Detected Language Runtimes", "\n".join(lines))
