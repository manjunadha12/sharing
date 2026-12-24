"""Clean frosted WhatsApp-style split-pane Chat (Contacts list + transparent message pane, no beige BG, no voice)."""

from __future__ import annotations

import html
import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices, QFont, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from shared.config import get_app_data_dir
from shared.constants import SUPPORTED_LANGUAGES
from shared.file_transfer import format_size, is_file_allowed

_URL_RE = re.compile(r"(https?://[^\s<>]+)")
_QUICK_EMOJIS = [
    "😊", "👍", "👏", "🎉", "🔥", "❤️", "✅", "🚀",
    "💡", "🤔", "👀", "🙌", "💻", "🐍", "📚", "⭐",
    "😂", "🙏", "👌", "✨",
]


def _initials(name: str) -> str:
    parts = [p for p in (name or "C").strip().split() if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    return (parts[0][:2] if parts else "CC").upper()


def _linkify(text: str) -> str:
    esc = html.escape(text)
    esc = _URL_RE.sub(r'<a href="\1" style="color:#4F46E5; text-decoration:underline;">\1</a>', esc)
    return esc.replace("\n", "<br>")


def _short_time(raw: str) -> str:
    if not raw:
        return datetime.now().strftime("%I:%M %p")
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt.strftime("%I:%M %p")
    except Exception:
        return str(raw)[11:16] or datetime.now().strftime("%I:%M %p")


class _CodeSnippetDialog(QDialog):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Send Code Snippet")
        self.resize(520, 360)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        top = QHBoxLayout()
        top.addWidget(QLabel("Language:"))
        self.lang_box = QComboBox()
        self.lang_box.addItems(SUPPORTED_LANGUAGES)
        top.addWidget(self.lang_box)
        top.addStretch()
        lay.addLayout(top)

        self.code_edit = QTextEdit()
        self.code_edit.setFont(QFont("Consolas", 11))
        self.code_edit.setPlaceholderText("Paste or write code to share in chat…")
        lay.addWidget(self.code_edit, 1)

        btns = QHBoxLayout()
        btns.addStretch()
        cancel_b = QPushButton("Cancel")
        cancel_b.clicked.connect(self.reject)
        send_b = QPushButton("Send Code  ➤")
        send_b.setProperty("variant", "primary")
        send_b.clicked.connect(self.accept)
        btns.addWidget(cancel_b)
        btns.addWidget(send_b)
        lay.addLayout(btns)

    def value(self) -> tuple[str, str]:
        return self.lang_box.currentText(), self.code_edit.toPlainText().rstrip()


class _ChatBubble(QFrame):
    """Minimal frosted chat bubble (clean glass look, zero beige wallpaper)."""

    def __init__(self, msg: dict, is_mine: bool, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        mtype = str(msg.get("message_type", "text"))
        body = str(msg.get("body", ""))
        sender = str(msg.get("sender_name", "User"))
        role = str(msg.get("sender_role", ""))
        ts = _short_time(str(msg.get("created_at", "")))
        synced = bool(msg.get("synced", True))
        meta = msg.get("meta") if isinstance(msg.get("meta"), dict) else {}

        bg = "rgba(99,102,241,0.16)" if is_mine else "rgba(255,255,255,0.86)"
        border = "rgba(99,102,241,0.32)" if is_mine else "rgba(255,255,255,0.95)"
        self.setObjectName("Bubble")
        self.setStyleSheet(
            f"QFrame#Bubble {{ background:{bg}; border:1px solid {border}; border-radius:14px; }}"
        )
        self.setMaximumWidth(540)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 6)
        lay.setSpacing(5)

        if not is_mine:
            name_col = "#4F46E5" if role == "teacher" else "#059669"
            nm = QLabel(sender)
            nm.setStyleSheet(f"color:{name_col}; font-size:11px; font-weight:700; border:none; background:transparent;")
            lay.addWidget(nm)

        if mtype == "code":
            lang = str(meta.get("language") or "Code")
            code_hdr = QHBoxLayout()
            l_lbl = QLabel(lang)
            l_lbl.setStyleSheet("color:#475569; font-size:11px; font-weight:700; border:none; background:transparent;")
            cp_btn = QPushButton("Copy")
            cp_btn.setStyleSheet(
                "QPushButton { background:rgba(255,255,255,0.8); border:1px solid #CBD5E1; border-radius:6px; padding:2px 8px; font-size:11px; font-weight:600; color:#1E293B; }"
                "QPushButton:hover { background:#FFFFFF; }"
            )
            cp_btn.clicked.connect(lambda: QApplication.clipboard().setText(body))
            code_hdr.addWidget(l_lbl)
            code_hdr.addStretch()
            code_hdr.addWidget(cp_btn)
            lay.addLayout(code_hdr)

            code_box = QLabel()
            code_box.setTextFormat(Qt.TextFormat.PlainText)
            code_box.setText(body)
            code_box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            code_box.setWordWrap(True)
            code_box.setStyleSheet(
                "background:#181A23; color:#E2E8F0; font-family:'Consolas', monospace; font-size:12px;"
                "padding:9px 11px; border-radius:8px; border:none;"
            )
            lay.addWidget(code_box)

        elif mtype == "file":
            fname = str(meta.get("filename") or body or "Shared file")
            fsize = str(meta.get("size") or "")
            fpath = str(meta.get("path") or "")
            fcard = QFrame()
            fcard.setStyleSheet(
                "background:rgba(255,255,255,0.72); border:1px solid rgba(148,163,184,0.32); border-radius:10px;"
            )
            fl = QHBoxLayout(fcard)
            fl.setContentsMargins(10, 8, 10, 8)
            fl.setSpacing(10)
            ico = QLabel("📄")
            ico.setStyleSheet("font-size:20px; border:none; background:transparent;")
            fl.addWidget(ico)
            fcol = QVBoxLayout()
            fcol.setSpacing(1)
            fn_lbl = QLabel(fname)
            fn_lbl.setStyleSheet("font-weight:700; font-size:12px; color:#111827; border:none; background:transparent;")
            fn_lbl.setWordWrap(True)
            sz_lbl = QLabel(fsize or "Shared attachment")
            sz_lbl.setStyleSheet("font-size:11px; color:#64748B; border:none; background:transparent;")
            fcol.addWidget(fn_lbl)
            fcol.addWidget(sz_lbl)
            fl.addLayout(fcol, 1)
            if fpath and Path(fpath).exists():
                open_b = QPushButton("Open")
                open_b.setProperty("variant", "primary")
                open_b.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(fpath)))
                fl.addWidget(open_b)
            lay.addWidget(fcard)

        elif mtype == "image":
            fpath = str(meta.get("path") or "")
            caption = str(meta.get("caption") or "")
            if fpath and Path(fpath).exists():
                pm = QPixmap(fpath)
                if not pm.isNull():
                    img_lbl = QLabel()
                    img_lbl.setPixmap(
                        pm.scaled(320, 220, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                    )
                    img_lbl.setStyleSheet("border:none; border-radius:8px; background:transparent;")
                    img_lbl.setCursor(Qt.CursorShape.PointingHandCursor)
                    img_lbl.mousePressEvent = lambda _e: QDesktopServices.openUrl(QUrl.fromLocalFile(fpath))
                    lay.addWidget(img_lbl)
            if caption or body:
                cap = QLabel(_linkify(caption or body))
                cap.setOpenExternalLinks(True)
                cap.setWordWrap(True)
                cap.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
                cap.setStyleSheet("color:#181B29; font-size:13px; border:none; background:transparent;")
                lay.addWidget(cap)

        else:
            txt = QLabel(_linkify(body))
            txt.setOpenExternalLinks(True)
            txt.setWordWrap(True)
            txt.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            txt.setStyleSheet("color:#181B29; font-size:13px; border:none; background:transparent;")
            lay.addWidget(txt)

        foot = QHBoxLayout()
        foot.addStretch()
        tick = "  ✓✓" if is_mine else ""
        tick_col = "#4F46E5" if (is_mine and synced) else "#64748B"
        t_lbl = QLabel(
            f'<span style="color:#64748B; font-size:10px;">{ts}</span>'
            f'<span style="color:{tick_col}; font-size:11px; font-weight:700;">{tick}</span>'
        )
        t_lbl.setStyleSheet("border:none; background:transparent;")
        foot.addWidget(t_lbl)
        lay.addLayout(foot)


class _ContactRow(QWidget):
    """Crisp contact item showing avatar, name, online dot, last message preview, and time."""

    def __init__(self, contact: dict, last_msg: Optional[dict], active: bool, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        name = str(contact.get("name", "Chat"))
        online = bool(contact.get("online", False))
        unread = int(contact.get("unread", 0))
        code = str(contact.get("code", ""))

        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 7, 8, 7)
        lay.setSpacing(10)

        av_bg = "#10B981" if online else "qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #6366F1,stop:1 #4F46E5)"
        av = QLabel(_initials(name))
        av.setFixedSize(38, 38)
        av.setAlignment(Qt.AlignmentFlag.AlignCenter)
        av.setStyleSheet(
            f"background:{av_bg}; color:#FFFFFF; font-weight:700; font-size:13px; border-radius:19px;"
        )
        lay.addWidget(av)

        col = QVBoxLayout()
        col.setSpacing(2)
        top = QHBoxLayout()
        dot_col = "#10B981" if online else "#94A3B8"
        dot = QLabel("●")
        dot.setStyleSheet(f"color:{dot_col}; font-size:10px; background:transparent;")
        nm = QLabel(name)
        nm.setStyleSheet(f"font-weight:{'700' if active else '600'}; font-size:13px; color:#181B29; background:transparent;")
        top.addWidget(dot)
        top.addWidget(nm, 1)
        if last_msg:
            tl = QLabel(_short_time(str(last_msg.get("created_at", ""))))
            tl.setStyleSheet("font-size:10px; color:#64748B; background:transparent;")
            top.addWidget(tl)
        col.addLayout(top)

        if last_msg:
            mt = str(last_msg.get("message_type", "text"))
            pv = f"📄 {last_msg.get('body', '')}" if mt == "file" else (
                f"🖼 {last_msg.get('body', 'Image')}" if mt == "image" else (
                    "</> Code snippet" if mt == "code" else str(last_msg.get("body", "")).replace("\n", " ")
                )
            )
            if len(pv) > 32:
                pv = pv[:31] + "…"
        else:
            pv = f"Online • {code}" if (online and code) else ("Online" if online else (code or "Tap to start chatting"))

        bot = QHBoxLayout()
        pv_lbl = QLabel(pv)
        pv_lbl.setStyleSheet("font-size:11px; color:#5C647E; background:transparent;")
        bot.addWidget(pv_lbl, 1)
        if unread > 0:
            ub = QLabel(str(unread))
            ub.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ub.setFixedSize(20, 20)
            ub.setStyleSheet("background:#10B981; color:#FFFFFF; font-size:10px; font-weight:700; border-radius:10px;")
            bot.addWidget(ub)
        col.addLayout(bot)
        lay.addLayout(col, 1)


class WhatsAppChatPanel(QWidget):
    """Split-pane frosted Glassmorphism Chat: clear Contacts sidebar + clean transparent chat pane."""

    send_chat = Signal(str, str)
    send_file_requested = Signal(str)
    share_screenshot_requested = Signal()
    connect_by_code_requested = Signal(str)  # emits normalized student code for live backend lookup

    def __init__(self, role: str = "teacher", display_name: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.role = role
        self.display_name = display_name or ("Teacher" if role == "teacher" else "Student")
        self.api = None  # optional APIClient attached by main window for code -> name lookup
        self._store_path = get_app_data_dir() / f"{role}_chat_threads.json"

        self._contacts: dict[str, dict] = {}
        self._threads: dict[str, list[dict]] = {}
        self._active_contact_id: str = "general"
        self._messages: list[dict] = []  # alias to active thread for callers/tests

        self._load_local()
        self._ensure_default_contact()
        self._build_ui()
        self._render_contacts()
        self._select_contact(self._active_contact_id)

    def _ensure_default_contact(self) -> None:
        if "general" not in self._contacts:
            self._contacts["general"] = {
                "id": "general",
                "name": "General Class Chat",
                "subtitle": "All messages in this session",
                "code": "",
                "online": False,
                "unread": 0,
            }
        self._threads.setdefault("general", [])

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(10)

        # --- LEFT: Contacts / Chats Sidebar ---
        left = QFrame()
        left.setObjectName("card")
        left.setMinimumWidth(240)
        left.setMaximumWidth(320)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(12, 14, 12, 12)
        ll.setSpacing(10)

        ch_hdr = QHBoxLayout()
        ct = QLabel("Chats")
        ct.setProperty("role", "section")
        new_c = QPushButton("+ New")
        new_c.setProperty("variant", "primary")
        new_c.setToolTip("Start a chat with a student/teacher")
        new_c.clicked.connect(self._add_contact_dialog)
        ch_hdr.addWidget(ct)
        ch_hdr.addStretch()
        ch_hdr.addWidget(new_c)
        ll.addLayout(ch_hdr)

        self.contact_search = QLineEdit()
        self.contact_search.setPlaceholderText("Search contacts…")
        self.contact_search.textChanged.connect(self._render_contacts)
        ll.addWidget(self.contact_search)

        # Quick connect by Student Code -> resolves real student name into Chats list
        code_row = QHBoxLayout()
        code_row.setSpacing(6)
        self.code_connect_in = QLineEdit()
        self.code_connect_in.setPlaceholderText("STU-XXXX-XXXX")
        self.code_connect_in.returnPressed.connect(self._connect_with_student_code)
        code_go = QPushButton("Connect")
        code_go.setToolTip("Resolve student code to their name and open chat")
        code_go.clicked.connect(self._connect_with_student_code)
        code_row.addWidget(self.code_connect_in, 1)
        code_row.addWidget(code_go)
        ll.addLayout(code_row)

        self.contact_list = QListWidget()
        self.contact_list.setStyleSheet(
            "QListWidget { background:transparent; border:none; outline:0; }"
            "QListWidget::item { border-radius:10px; margin-bottom:2px; padding:0; }"
            "QListWidget::item:selected { background:rgba(99,102,241,0.18); }"
            "QListWidget::item:hover { background:rgba(255,255,255,0.45); }"
        )
        self.contact_list.itemClicked.connect(self._on_contact_clicked)
        ll.addWidget(self.contact_list, 1)

        # --- RIGHT: Clean Transparent Glass Chat Pane ---
        right = QFrame()
        right.setObjectName("card")
        sl = QVBoxLayout(right)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)

        # Minimal frosted header showing WHO you're chatting with
        hdr = QFrame()
        hdr.setStyleSheet(
            "QFrame { background:rgba(255,255,255,0.42); border:none; border-bottom:1px solid rgba(255,255,255,0.82);"
            "border-top-left-radius:16px; border-top-right-radius:16px; }"
        )
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(16, 11, 16, 11)
        hl.setSpacing(12)

        self._avatar_lbl = QLabel("GC")
        self._avatar_lbl.setFixedSize(40, 40)
        self._avatar_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._avatar_lbl.setStyleSheet(
            "background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #6366F1,stop:1 #4F46E5);"
            "color:#FFFFFF; font-weight:700; font-size:14px; border-radius:20px;"
        )
        hl.addWidget(self._avatar_lbl)

        nc = QVBoxLayout()
        nc.setSpacing(1)
        self._peer_lbl = QLabel("General Class Chat")
        self._peer_lbl.setStyleSheet("color:#16192B; font-size:15px; font-weight:700; background:transparent;")
        self._status_lbl = QLabel("● Offline • local chat")
        self._status_lbl.setStyleSheet("color:#5C647E; font-size:11px; font-weight:600; background:transparent;")
        nc.addWidget(self._peer_lbl)
        nc.addWidget(self._status_lbl)
        hl.addLayout(nc, 1)

        srch_b = QPushButton("🔍")
        srch_b.setToolTip("Search messages")
        srch_b.setStyleSheet("QPushButton { padding:6px 10px; min-width:22px; }")
        srch_b.clicked.connect(self._toggle_search)
        hl.addWidget(srch_b)

        files_b = QPushButton("📎 File")
        files_b.setToolTip("Attach & send any file")
        files_b.clicked.connect(self._attach_file)
        hl.addWidget(files_b)

        code_b = QPushButton("</> Code")
        code_b.setToolTip("Send formatted code snippet")
        code_b.clicked.connect(self._send_code_dialog)
        hl.addWidget(code_b)

        clr_b = QPushButton("Clear")
        clr_b.setToolTip("Clear this conversation view")
        clr_b.clicked.connect(self._clear_local)
        hl.addWidget(clr_b)
        sl.addWidget(hdr)

        # Toggleable search bar
        self.search_bar = QFrame()
        self.search_bar.setStyleSheet("background:rgba(255,255,255,0.45); border-bottom:1px solid rgba(255,255,255,0.75);")
        sbl = QHBoxLayout(self.search_bar)
        sbl.setContentsMargins(14, 7, 14, 7)
        self.search_in = QLineEdit()
        self.search_in.setPlaceholderText("Search messages, files, or code…")
        self.search_in.textChanged.connect(self._render_messages)
        sbl.addWidget(self.search_in, 1)
        x_btn = QPushButton("✕")
        x_btn.setFixedWidth(30)
        x_btn.clicked.connect(lambda: (self.search_in.clear(), self.search_bar.hide()))
        sbl.addWidget(x_btn)
        self.search_bar.hide()
        sl.addWidget(self.search_bar)

        # Clean TRANSPARENT message stream (no beige/tan background!)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet(
            "QScrollArea { background:transparent; border:none; }"
            "QWidget#ChatBody { background:transparent; }"
        )
        self.chat_body = QWidget()
        self.chat_body.setObjectName("ChatBody")
        self.msg_lay = QVBoxLayout(self.chat_body)
        self.msg_lay.setContentsMargins(20, 14, 20, 14)
        self.msg_lay.setSpacing(8)
        self.scroll.setWidget(self.chat_body)
        sl.addWidget(self.scroll, 1)

        # Clean frosted bottom composer bar
        comp = QFrame()
        comp.setStyleSheet(
            "QFrame { background:rgba(255,255,255,0.42); border:none; border-top:1px solid rgba(255,255,255,0.82);"
            "border-bottom-left-radius:16px; border-bottom-right-radius:16px; }"
        )
        cl = QHBoxLayout(comp)
        cl.setContentsMargins(12, 10, 12, 10)
        cl.setSpacing(8)

        tool_css = (
            "QPushButton { background:rgba(255,255,255,0.68); border:1px solid rgba(255,255,255,0.92);"
            "border-radius:19px; min-width:38px; min-height:38px; font-size:16px; padding:0; }"
            "QPushButton:hover { background:rgba(255,255,255,0.96); }"
        )

        self.emoji_btn = QPushButton("😊")
        self.emoji_btn.setToolTip("Insert emoji")
        self.emoji_btn.setStyleSheet(tool_css)
        self.emoji_btn.clicked.connect(self._show_emoji_picker)
        cl.addWidget(self.emoji_btn)

        attach_btn = QPushButton("📎")
        attach_btn.setToolTip("Attach file (PDF, Python, ZIP, docs, etc.)")
        attach_btn.setStyleSheet(tool_css)
        attach_btn.clicked.connect(self._attach_file)
        cl.addWidget(attach_btn)

        img_btn = QPushButton("🖼")
        img_btn.setToolTip("Send image")
        img_btn.setStyleSheet(tool_css)
        img_btn.clicked.connect(self._attach_image)
        cl.addWidget(img_btn)

        shot_btn = QPushButton("📷")
        shot_btn.setToolTip("Capture / share screen")
        shot_btn.setStyleSheet(tool_css)
        shot_btn.clicked.connect(self.share_screenshot_requested.emit)
        cl.addWidget(shot_btn)

        self.msg_input = QLineEdit()
        self.msg_input.setPlaceholderText("Type a message…")
        self.msg_input.setStyleSheet(
            "QLineEdit { background:rgba(255,255,255,0.85); border:1px solid rgba(255,255,255,0.98);"
            "border-radius:20px; padding:9px 16px; font-size:13px; color:#181B29; min-height:22px; }"
            "QLineEdit:focus { border:1.5px solid #5B54F1; background:#FFFFFF; }"
        )
        self.msg_input.returnPressed.connect(self._send_text)
        cl.addWidget(self.msg_input, 1)

        send_btn = QPushButton("➤")
        send_btn.setToolTip("Send message")
        send_btn.setFixedSize(42, 42)
        send_btn.setStyleSheet(
            "QPushButton { background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #6366F1,stop:1 #4F46E5);"
            "color:#FFFFFF; border:none; border-radius:21px; font-size:17px; font-weight:700; padding:0; }"
            "QPushButton:hover { background:#4338CA; }"
        )
        send_btn.clicked.connect(self._send_text)
        cl.addWidget(send_btn)

        sl.addWidget(comp)

        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([265, 860])
        root.addWidget(splitter, 1)

    # --- Contacts management ---
    def set_identity(self, name: str, role: str = "") -> None:
        if name:
            self.display_name = name
        if role:
            self.role = role

    def sync_contacts_from_devices(self, entries: list[dict]) -> None:
        """Populate real saved student devices / session peers into the left Chats list."""
        for e in entries:
            name = str(e.get("name") or "").strip()
            if not name:
                continue
            cid = f"peer:{name.lower()}"
            existing = self._contacts.get(cid, {})
            self._contacts[cid] = {
                "id": cid,
                "name": name,
                "code": str(e.get("code") or existing.get("code", "")),
                "online": str(e.get("status", "")).lower() == "active",
                "unread": int(existing.get("unread", 0)),
            }
            self._threads.setdefault(cid, [])
        self._render_contacts()

    def set_peer_status(self, peer_name: str, online: bool) -> None:
        name = (peer_name or "").strip()
        if not name or name == "Class Chat":
            self._contacts["general"]["online"] = False
            if self._active_contact_id == "general":
                self._update_header()
            self._render_contacts()
            return
        cid = f"peer:{name.lower()}"
        existing = self._contacts.get(cid, {})
        self._contacts[cid] = {
            "id": cid,
            "name": name,
            "code": str(existing.get("code", "")),
            "online": bool(online),
            "unread": 0 if cid == self._active_contact_id else int(existing.get("unread", 0)),
        }
        self._threads.setdefault(cid, [])
        if online:
            self._select_contact(cid)
        else:
            self._render_contacts()
            self._update_header()

    def set_api(self, api) -> None:
        self.api = api

    def connect_or_add_contact(self, name: str, code: str = "", online: bool = False) -> str:
        """Add (or update) a named contact keyed cleanly by student code or name and open their chat."""
        nm = (name or "").strip() or (code or "Student")
        clean_code = (code or "").strip().upper()
        # Deduplicate by code if already saved
        existing_id = None
        if clean_code:
            for cid, c in self._contacts.items():
                if str(c.get("code", "")).upper() == clean_code:
                    existing_id = cid
                    break
        cid = existing_id or f"peer:{nm.lower()}"
        prev = self._contacts.get(cid, {})
        self._contacts[cid] = {
            "id": cid,
            "name": nm,
            "code": clean_code or str(prev.get("code", "")),
            "online": bool(online or prev.get("online", False)),
            "unread": 0,
        }
        self._threads.setdefault(cid, [])
        self._save_local()
        self._select_contact(cid)
        return cid

    def _connect_with_student_code(self) -> None:
        code = self.code_connect_in.text().strip().upper()
        if not code:
            return
        # First try resolving the student's real name via backend API
        if self.api is not None and getattr(self.api, "access_token", ""):
            try:
                info = self.api.lookup_student_by_code(code)
                real_name = str(info.get("display_name") or code).strip()
                norm_code = str(info.get("student_folder_code") or code).upper()
                self.code_connect_in.clear()
                self.connect_or_add_contact(real_name, norm_code, online=False)
                self.connect_by_code_requested.emit(norm_code)
                return
            except Exception as exc:
                QMessageBox.warning(self, "Student Code Not Found", str(exc))
                return
        # Offline fallback: ask user for a display name to associate with this code locally
        name, ok = QInputDialog.getText(
            self,
            "Offline Contact Label",
            f"Server not signed in. Enter a name to save for code {code}:",
        )
        if ok and name.strip():
            self.code_connect_in.clear()
            self.connect_or_add_contact(name.strip(), code, online=False)

    def _add_contact_dialog(self) -> None:
        code, ok = QInputDialog.getText(self, "New Chat", "Enter student code (STU-XXXX-XXXX) or leave blank to add by name:")
        if not ok:
            return
        code = code.strip().upper()
        if code and self.api is not None and getattr(self.api, "access_token", ""):
            try:
                info = self.api.lookup_student_by_code(code)
                self.connect_or_add_contact(
                    str(info.get("display_name") or code),
                    str(info.get("student_folder_code") or code),
                    online=False,
                )
                return
            except Exception as exc:
                QMessageBox.warning(self, "Code Lookup Failed", str(exc))
                return
        name, ok2 = QInputDialog.getText(self, "Contact Name", "Display name:")
        if ok2 and name.strip():
            self.connect_or_add_contact(name.strip(), code, online=False)

    def _on_contact_clicked(self, item: QListWidgetItem) -> None:
        cid = item.data(Qt.ItemDataRole.UserRole)
        if cid:
            self._select_contact(str(cid))

    def _select_contact(self, cid: str) -> None:
        if cid not in self._contacts:
            cid = "general"
        self._active_contact_id = cid
        self._contacts[cid]["unread"] = 0
        self._messages = self._threads.setdefault(cid, [])
        self._update_header()
        self._render_contacts()
        self._render_messages()

    def _update_header(self) -> None:
        c = self._contacts.get(self._active_contact_id, {"name": "General Class Chat", "online": False, "code": ""})
        name = str(c.get("name", "General Class Chat"))
        online = bool(c.get("online", False))
        code = str(c.get("code", ""))
        self._peer_lbl.setText(name)
        self._avatar_lbl.setText(_initials(name))
        bg = "#10B981" if online else "qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #6366F1,stop:1 #4F46E5)"
        self._avatar_lbl.setStyleSheet(f"background:{bg}; color:#FFFFFF; font-weight:700; font-size:14px; border-radius:20px;")
        if online:
            self._status_lbl.setText("● Online • live sync active")
            self._status_lbl.setStyleSheet("color:#059669; font-size:11px; font-weight:700; background:transparent;")
        else:
            extra = f" • {code}" if code else ""
            self._status_lbl.setText(f"● Offline • local chat{extra}")
            self._status_lbl.setStyleSheet("color:#5C647E; font-size:11px; font-weight:600; background:transparent;")
        self.msg_input.setPlaceholderText(f"Message {name}…")

    def _render_contacts(self) -> None:
        q = self.contact_search.text().strip().lower()
        self.contact_list.clear()
        items = list(self._contacts.values())
        items.sort(key=lambda c: (0 if c.get("online") else 1, 0 if c["id"] == "general" else 1, str(c.get("name", "")).lower()))
        for c in items:
            if q and q not in str(c.get("name", "")).lower() and q not in str(c.get("code", "")).lower():
                continue
            thread = self._threads.get(c["id"], [])
            last = thread[-1] if thread else None
            li = QListWidgetItem(self.contact_list)
            li.setData(Qt.ItemDataRole.UserRole, c["id"])
            row_w = _ContactRow(c, last, active=(c["id"] == self._active_contact_id))
            li.setSizeHint(row_w.sizeHint().expandedTo(row_w.minimumSizeHint()))
            self.contact_list.addItem(li)
            self.contact_list.setItemWidget(li, row_w)
            if c["id"] == self._active_contact_id:
                self.contact_list.setCurrentItem(li)

    # --- Messaging actions ---
    def _active_is_online(self) -> bool:
        return bool(self._contacts.get(self._active_contact_id, {}).get("online", False))

    def _toggle_search(self) -> None:
        vis = not self.search_bar.isVisible()
        self.search_bar.setVisible(vis)
        if vis:
            self.search_in.setFocus()

    def _show_emoji_picker(self) -> None:
        menu = QMenu(self)
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(8, 8, 8, 8)
        grid.setSpacing(4)
        for idx, em in enumerate(_QUICK_EMOJIS):
            b = QPushButton(em)
            b.setFixedSize(34, 34)
            b.setStyleSheet("QPushButton { border:0; background:transparent; font-size:18px; border-radius:6px; } QPushButton:hover { background:#E2E8F0; }")
            b.clicked.connect(lambda _c, e=em: (self.msg_input.insert(e), menu.close()))
            grid.addWidget(b, idx // 5, idx % 5)
        wa = QWidgetAction(menu)
        wa.setDefaultWidget(holder)
        menu.addAction(wa)
        menu.exec(self.emoji_btn.mapToGlobal(self.emoji_btn.rect().topLeft()))

    def _push_local_message(self, body: str, mtype: str = "text", meta: Optional[dict] = None) -> dict:
        msg = {
            "id": uuid.uuid4().hex[:12],
            "sender_name": self.display_name,
            "sender_role": self.role,
            "message_type": mtype,
            "body": body,
            "meta": meta or {},
            "created_at": datetime.now().isoformat(),
            "synced": self._active_is_online(),
        }
        self._threads.setdefault(self._active_contact_id, []).append(msg)
        self._messages = self._threads[self._active_contact_id]
        self._save_local()
        self._render_contacts()
        self._render_messages()
        return msg

    def _send_text(self) -> None:
        text = self.msg_input.text().strip()
        if not text:
            return
        self.msg_input.clear()
        if self._active_is_online():
            self.send_chat.emit(text, "text")
        else:
            self._push_local_message(text, "text")

    def _send_code_dialog(self) -> None:
        dlg = _CodeSnippetDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            lang, code = dlg.value()
            if code:
                self.send_code_snippet(lang, code)

    def send_code_snippet(self, lang: str, code: str) -> None:
        if self._active_is_online():
            self.send_chat.emit(f"[{lang}]\n{code}", "code")
        self._push_local_message(code, "code", {"language": lang})

    def send_text_note(self, title: str, content: str) -> None:
        text = f"📌 {title}\n\n{content}".strip()
        if self._active_is_online():
            self.send_chat.emit(text, "text")
        else:
            self._push_local_message(text, "text")

    def _attach_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Send File in Chat")
        if not path:
            return
        p = Path(path)
        ok, err = is_file_allowed(p)
        if not ok:
            QMessageBox.warning(self, "Blocked File Type", err)
            return
        meta = {"filename": p.name, "size": format_size(p.stat().st_size), "path": str(p)}
        self._push_local_message(p.name, "file", meta)
        if self._active_is_online():
            self.send_chat.emit(f"Shared file: {p.name} ({meta['size']})", "file")
            self.send_file_requested.emit(str(p))

    def _attach_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Send Image in Chat",
            "",
            "Images (*.png *.jpg *.jpeg *.webp *.gif *.bmp)",
        )
        if not path:
            return
        p = Path(path)
        meta = {"filename": p.name, "size": format_size(p.stat().st_size), "path": str(p), "caption": p.name}
        self._push_local_message(p.name, "image", meta)
        if self._active_is_online():
            self.send_chat.emit(f"Shared image: {p.name} ({meta['size']})", "file")
            self.send_file_requested.emit(str(p))

    def append_message(self, msg: dict) -> None:
        if not msg:
            return
        sender = str(msg.get("sender_name", "")).strip()
        sender_role = str(msg.get("sender_role", "")).lower()
        target_cid = self._active_contact_id
        if sender and sender_role != self.role.lower():
            cid = f"peer:{sender.lower()}"
            if cid not in self._contacts:
                self._contacts[cid] = {"id": cid, "name": sender, "code": "", "online": True, "unread": 0}
            target_cid = cid
        thread = self._threads.setdefault(target_cid, [])
        mid = msg.get("id")
        if mid and any(m.get("id") == mid for m in thread):
            return
        thread.append(msg)
        if target_cid != self._active_contact_id:
            self._contacts[target_cid]["unread"] = int(self._contacts[target_cid].get("unread", 0)) + 1
        self._messages = self._threads.setdefault(self._active_contact_id, [])
        self._save_local()
        self._render_contacts()
        self._render_messages()

    def load_history(self, messages: list[dict]) -> None:
        thread = self._threads.setdefault(self._active_contact_id, [])
        seen = {m.get("id") for m in thread if m.get("id")}
        for m in messages:
            if m.get("id") not in seen:
                thread.append(m)
        self._messages = thread
        self._save_local()
        self._render_contacts()
        self._render_messages()

    def _clear_local(self) -> None:
        thread = self._threads.get(self._active_contact_id, [])
        if not thread:
            return
        name = self._contacts.get(self._active_contact_id, {}).get("name", "this chat")
        if QMessageBox.question(self, "Clear Chat", f"Clear messages in '{name}'?") != QMessageBox.StandardButton.Yes:
            return
        thread.clear()
        self._messages = thread
        self._save_local()
        self._render_contacts()
        self._render_messages()

    def _render_messages(self) -> None:
        while self.msg_lay.count():
            it = self.msg_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
            elif it.layout() is not None:
                sub = it.layout()
                while sub.count():
                    sit = sub.takeAt(0)
                    sw = sit.widget()
                    if sw is not None:
                        sw.hide()
                        sw.setParent(None)
                        sw.deleteLater()

        thread = self._threads.get(self._active_contact_id, [])
        self._messages = thread
        q = self.search_in.text().strip().lower()
        shown = [
            m for m in thread
            if not q or q in str(m.get("body", "")).lower() or q in str(m.get("sender_name", "")).lower()
        ]

        peer_name = self._contacts.get(self._active_contact_id, {}).get("name", "Class Chat")
        pill_row = QHBoxLayout()
        pill_row.addStretch()
        dp = QLabel("Today" if shown else f"Start chatting with {peer_name}")
        dp.setStyleSheet(
            "background:rgba(255,255,255,0.68); color:#475569; font-size:11px; font-weight:600;"
            "padding:4px 12px; border-radius:10px; border:1px solid rgba(255,255,255,0.88);"
        )
        pill_row.addWidget(dp)
        pill_row.addStretch()
        self.msg_lay.addLayout(pill_row)

        for m in shown:
            is_mine = str(m.get("sender_role", "")).lower() == self.role.lower()
            row = QHBoxLayout()
            bubble = _ChatBubble(m, is_mine=is_mine)
            if is_mine:
                row.addStretch(1)
                row.addWidget(bubble, 0)
            else:
                row.addWidget(bubble, 0)
                row.addStretch(1)
            self.msg_lay.addLayout(row)

        self.msg_lay.addStretch(1)
        QTimer.singleShot(20, lambda: self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().maximum()))

    def _save_local(self) -> None:
        try:
            payload = {"contacts": self._contacts, "threads": {k: v[-200:] for k, v in self._threads.items()}}
            self._store_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _load_local(self) -> None:
        if not self._store_path.exists():
            return
        try:
            data = json.loads(self._store_path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                self._contacts = data.get("contacts", {})
                self._threads = data.get("threads", {})
        except Exception:
            self._contacts = {}
            self._threads = {}
