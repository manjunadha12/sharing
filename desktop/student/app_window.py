"""StudentStudio main window redesigned to match Studio_Modern_UI reference boards.

Preserves ALL real backend API/WebSocket connections, explicit opt-in dual-layer consent,
always-visible safety indicator, screen streaming, input consent guard, notes, whiteboard,
code demos, file transfer, voice/chat, To-Do list, and My Folders.
"""

from __future__ import annotations

import logging
import os
import time
from typing import Optional

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from shared.api_client import APIClient, APIError
from shared.config import SettingsStore, generate_local_profile_id, generate_local_student_code, http_to_ws_url
from shared.constants import APP_VERSION, STUDENT_APP_NAME
from shared.icons import INDIGO, make_brand_badge, make_icon
from shared.input_control import RemoteInputController
from shared.screen_capture import ScreenStreamer, list_monitors
from shared.theme import THEME_NAMES, build_stylesheet, paint_glass_backdrop
from shared.updater import UpdatesSettingsPanel
from shared.widgets.auth_dialog import ModernAuthScreen
from shared.widgets.code_editor import CodeEditorWidget
from shared.widgets.consent_dialog import ConsentApprovalDialog
from shared.widgets.file_panel import FileTransferPanel
from shared.widgets.folders_panel import FoldersVaultPanel
from shared.widgets.remote_view import RemoteScreenPanel
from shared.widgets.todo_panel import TodoListPanel
from shared.widgets.whatsapp_chat import WhatsAppChatPanel
from shared.widgets.whiteboard import WhiteboardWidget
from shared.ws_client import StudioWebSocketClient

logger = logging.getLogger("studio.student")

STUDENT_NAV = [
    ("connect", "Join Session", "link"),
    ("screen", "Shared Screen", "screen"),
    ("todo", "To-Do", "check"),
    ("folders", "My Folders", "folder"),
    ("whiteboard", "Whiteboard", "pen"),
    ("code", "Code Demos", "code"),
    ("files", "Files", "file"),
    ("chat", "Chat", "chat"),
    ("settings", "Settings", "gear"),
]


def _lbl(text: str = "", role: str | None = None, wrap: bool = False) -> QLabel:
    x = QLabel(text)
    x.setTextFormat(Qt.TextFormat.PlainText)
    if role:
        x.setProperty("role", role)
    x.setWordWrap(wrap)
    return x


def _divider() -> QFrame:
    d = QFrame()
    d.setFixedHeight(1)
    d.setStyleSheet("background:#E2E5ED; border:none;")
    return d


def _avatar(initials: str) -> QLabel:
    av = _lbl(initials[:2].upper(), "avatar")
    av.setFixedSize(38, 38)
    av.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return av


def _initials(name: str) -> str:
    parts = [p for p in (name or "S").strip().split() if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    return (parts[0][:2] if parts else "S").upper()


class FloatingIndicator(QWidget):
    """Always-on-top compact indicator visible whenever screen sharing or remote control is active."""

    def __init__(self, on_pause, on_disconnect) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.FramelessWindowHint
        )
        self.setStyleSheet(
            "background:#CC3341; color:#FFFFFF; border:2px solid #991B1B; border-radius:10px; padding:4px;"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 4, 10, 4)
        self.lbl = QLabel("Remote Access Active")
        self.lbl.setStyleSheet("border:none; font-weight:700; color:#FFFFFF;")
        pb = QPushButton("Pause")
        pb.setStyleSheet("background:#FFFFFF; color:#181B29; border:none; border-radius:5px; padding:3px 9px; font-weight:600;")
        pb.clicked.connect(on_pause)
        db = QPushButton("Stop")
        db.setStyleSheet("background:#181B29; color:#FFFFFF; border:none; border-radius:5px; padding:3px 9px; font-weight:600;")
        db.clicked.connect(on_disconnect)
        lay.addWidget(self.lbl)
        lay.addWidget(pb)
        lay.addWidget(db)
        self.move(24, 24)


class StudentMainWindow(QMainWindow):
    _local_preview_sig = Signal(dict)

    def __init__(self) -> None:
        super().__init__()
        self.settings_store = SettingsStore("student_settings.json")
        self.api = APIClient(self.settings_store.settings.server_url)
        self.ws = StudioWebSocketClient(self)
        self.current_session: Optional[dict] = None
        self.current_user: Optional[dict] = None
        self._monitors = list_monitors()

        self.streamer = ScreenStreamer(on_frame=self._on_captured_frame)
        self.input_ctrl = RemoteInputController(
            is_allowed=self._is_remote_control_permitted,
            monitor_rect_provider=self._get_monitor_rect,
        )
        self.indicator = FloatingIndicator(
            on_pause=self._toggle_pause_control,
            on_disconnect=self._disconnect_now,
        )

        self.nav_buttons: dict[str, QPushButton] = {}
        self.page_indices: dict[str, int] = {}

        self.setWindowTitle(f"{STUDENT_APP_NAME} v{APP_VERSION}")
        self.resize(1440, 900)
        self.setMinimumSize(1024, 700)

        self._root_stack = QStackedWidget()
        self._root_stack.setObjectName("root")
        self.setCentralWidget(self._root_stack)

        self.auth_screen = ModernAuthScreen(self.api, self.settings_store, role="student")
        self.auth_screen.authenticated.connect(self._on_authenticated)
        self.auth_screen.quick_guest_joined.connect(self._on_quick_guest_joined)
        self._root_stack.addWidget(self.auth_screen)

        self._dashboard = QWidget()
        self._dashboard.setObjectName("root")
        self._build_dashboard_ui(self._dashboard)
        self._root_stack.addWidget(self._dashboard)
        self._root_stack.setCurrentIndex(0)

        self._local_preview_ts = 0.0
        self._local_preview_sig.connect(self.shared_view.display_frame_message)
        self._connect_signals()
        self._apply_theme(self.settings_store.settings.theme)

        if self.settings_store.settings.auto_check_updates and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            QTimer.singleShot(3500, lambda: self.updates_panel.run_check(manual=False))

    def _is_remote_control_permitted(self) -> bool:
        s = self.current_session
        return bool(s and s.get("status") == "active" and s.get("remote_control_allowed") and not s.get("control_paused"))

    def _get_monitor_rect(self, index: int) -> tuple[int, int, int, int]:
        for m in self._monitors:
            if m["index"] == index:
                return int(m["left"]), int(m["top"]), int(m["width"]), int(m["height"])
        m = self._monitors[0]
        return int(m["left"]), int(m["top"]), int(m["width"]), int(m["height"])

    def _on_captured_frame(self, frame_msg: dict) -> None:
        if self.current_session and self.current_session.get("screen_share_allowed"):
            self.ws.send(frame_msg)
            # Throttle & marshal local self-preview safely to GUI thread (~1 fps) so student laptop stays fast
            now = time.monotonic()
            if now - self._local_preview_ts >= 1.2:
                self._local_preview_ts = now
                self._local_preview_sig.emit(frame_msg)

    def _build_dashboard_ui(self, container: QWidget) -> None:
        outer = QHBoxLayout(container)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # --- Sidebar ---
        self.sidebar = QFrame()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(230)
        sl = QVBoxLayout(self.sidebar)
        sl.setContentsMargins(12, 16, 12, 12)
        sl.setSpacing(5)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(9)
        logo = QLabel()
        logo.setPixmap(make_brand_badge(32))
        brand_row.addWidget(logo)
        brand_row.addWidget(_lbl("Student Studio", "brand"), 1)
        self.sidebar_hide_btn = QPushButton("☰")
        self.sidebar_hide_btn.setProperty("variant", "tool")
        self.sidebar_hide_btn.setFixedSize(32, 30)
        self.sidebar_hide_btn.setToolTip("Hide sidebar")
        self.sidebar_hide_btn.clicked.connect(self._toggle_sidebar)
        brand_row.addWidget(self.sidebar_hide_btn)
        sl.addLayout(brand_row)
        sl.addWidget(_divider())

        for key, text, ic in STUDENT_NAV:
            btn = QPushButton(f"  {text}")
            btn.setProperty("variant", "nav")
            btn.setIcon(make_icon(ic, "#303749", 18))
            btn.setIconSize(QSize(18, 18))
            btn.setCheckable(True)
            btn.setMinimumHeight(37)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c, k=key: self.navigate(k))
            self.nav_buttons[key] = btn
            sl.addWidget(btn)

        sl.addStretch()
        sl.addWidget(_divider())

        acct_row = QHBoxLayout()
        acct_row.setSpacing(9)
        self.side_avatar = _avatar("S")
        acol = QVBoxLayout()
        acol.setSpacing(1)
        self.side_name_lbl = _lbl("Student", "strong")
        self.sidebar_status = _lbl("No remote access", "muted")
        self.side_pid_lbl = _lbl("", "muted")
        self.side_pid_lbl.setStyleSheet("font-family:'Consolas',monospace; font-size:10px; color:#4F46E5; font-weight:700; background:transparent;")
        acol.addWidget(self.side_name_lbl)
        acol.addWidget(self.sidebar_status)
        acol.addWidget(self.side_pid_lbl)
        acct_row.addWidget(self.side_avatar)
        acct_row.addLayout(acol, 1)
        sl.addLayout(acct_row)

        signout_btn = QPushButton("  Sign Out")
        signout_btn.setProperty("variant", "nav")
        signout_btn.setIcon(make_icon("logout", "#303749", 17))
        signout_btn.clicked.connect(self._sign_out)
        sl.addWidget(signout_btn)
        outer.addWidget(self.sidebar)

        # --- Content Area ---
        content = QWidget()
        content.setObjectName("root")
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)

        # Always-visible top bar / safety banner
        self.safety_banner = QFrame()
        self.safety_banner.setObjectName("topbar")
        self.safety_banner.setMinimumHeight(57)
        bl = QHBoxLayout(self.safety_banner)
        bl.setContentsMargins(18, 6, 20, 6)
        bl.setSpacing(8)

        self.menu_btn = QPushButton("☰")
        self.menu_btn.setProperty("variant", "tool")
        self.menu_btn.setFixedSize(34, 32)
        self.menu_btn.setToolTip("Show sidebar")
        self.menu_btn.clicked.connect(self._toggle_sidebar)
        self.menu_btn.setVisible(False)
        bl.addWidget(self.menu_btn)

        self.banner_lbl = _lbl("Your laptop is private — no teacher connected", "strong")
        bl.addWidget(self.banner_lbl, 1)

        self.toggle_ctrl_btn = QPushButton("Allow control")
        self.toggle_ctrl_btn.setEnabled(False)
        self.toggle_ctrl_btn.clicked.connect(self._toggle_remote_control)
        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setEnabled(False)
        self.pause_btn.clicked.connect(self._toggle_pause_control)
        self.stop_share_btn = QPushButton("Stop screen")
        self.stop_share_btn.setEnabled(False)
        self.stop_share_btn.clicked.connect(self._toggle_screen_share)
        self.disc_btn = QPushButton("Disconnect")
        self.disc_btn.setProperty("variant", "danger")
        self.disc_btn.setEnabled(False)
        self.disc_btn.clicked.connect(self._disconnect_now)
        for b in (self.toggle_ctrl_btn, self.pause_btn, self.stop_share_btn, self.disc_btn):
            bl.addWidget(b)
        cl.addWidget(self.safety_banner)

        self.stack = QStackedWidget()
        cl.addWidget(self.stack, 1)
        outer.addWidget(content, 1)

        self._register_page("connect", self._build_join_page(), scroll=True)
        self._register_page("screen", self._build_screen_page(), scroll=False)

        self.todo_panel = TodoListPanel(self.api, role="student")
        self._register_page("todo", self.todo_panel, scroll=False)

        self.folders_panel = FoldersVaultPanel(self.api, role="student")
        self._register_page("folders", self.folders_panel, scroll=False)
        self.todo_panel.set_folders(self.folders_panel.folders)

        self.whiteboard = WhiteboardWidget(is_teacher=False)
        self._register_page("whiteboard", self.whiteboard, scroll=False)

        self.code_editor = CodeEditorWidget(is_teacher=False)
        self._register_page("code", self.code_editor, scroll=False)

        self.file_panel = FileTransferPanel(self.api, self.settings_store)
        self._register_page("files", self.file_panel, scroll=False)

        self.chat_panel = WhatsAppChatPanel(role="student")
        self.chat_panel.set_api(self.api)
        self._register_page("chat", self.chat_panel, scroll=False)

        self._register_page("settings", self._build_settings_page(), scroll=True)
        self.navigate("connect")

    def _register_page(self, key: str, w: QWidget, scroll: bool = False) -> None:
        wrap = QWidget()
        wrap.setObjectName("page")
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(24, 20, 24, 20)
        wl.addWidget(w)
        if scroll:
            sa = QScrollArea()
            sa.setWidgetResizable(True)
            sa.setWidget(wrap)
            self.page_indices[key] = self.stack.addWidget(sa)
        else:
            self.page_indices[key] = self.stack.addWidget(wrap)

    def navigate(self, key: str) -> None:
        if key not in self.page_indices:
            return
        self.stack.setCurrentIndex(self.page_indices[key])
        for k, b in self.nav_buttons.items():
            b.setChecked(k == key)
        if key == "files":
            self.file_panel.refresh_files()
        elif key == "todo":
            self.todo_panel.refresh_from_server()
        elif key == "folders":
            self.folders_panel.refresh_from_server()
        elif key == "connect":
            self._refresh_home_cards()

    def _build_join_page(self) -> QWidget:
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)

        lay.addWidget(_lbl("Join your teacher's session", "title"))
        lay.addWidget(_lbl("Enter the session code provided by your teacher to join the live class.", "subhead", True))

        top_row = QHBoxLayout()
        top_row.setSpacing(16)

        join_card = QFrame()
        join_card.setObjectName("card")
        jl = QVBoxLayout(join_card)
        jl.setContentsMargins(20, 18, 20, 18)
        jl.setSpacing(10)
        jl.addWidget(_lbl("Your display name", "strong"))
        self.name_in = QLineEdit(self.settings_store.settings.last_display_name)
        self.name_in.setPlaceholderText("Enter your name")
        jl.addWidget(self.name_in)
        jl.addWidget(_lbl("Session code", "strong"))
        crow = QHBoxLayout()
        self.code_in = QLineEdit()
        self.code_in.setPlaceholderText("Enter session code (e.g., XXXX-XXXX)")
        self.code_in.returnPressed.connect(self._join_with_code)
        join_btn = QPushButton("Join session  →")
        join_btn.setProperty("variant", "primary")
        join_btn.clicked.connect(self._join_with_code)
        crow.addWidget(self.code_in, 1)
        crow.addWidget(join_btn)
        jl.addLayout(crow)
        self.join_status = _lbl("Ready to connect.", "muted", True)
        jl.addWidget(self.join_status)
        top_row.addWidget(join_card, 5)

        # Privacy shield card matching 02-student-studio.png
        self.privacy_card = QFrame()
        self.privacy_card.setObjectName("greenCard")
        pl = QVBoxLayout(self.privacy_card)
        pl.setContentsMargins(20, 18, 20, 18)
        pl.setSpacing(10)
        prow = QHBoxLayout()
        sh = QLabel()
        sh.setPixmap(make_icon("shield", "#067B55", 38).pixmap(38, 38))
        self.privacy_title = _lbl("Your laptop is private", "section")
        prow.addWidget(sh)
        prow.addWidget(self.privacy_title, 1)
        pl.addLayout(prow)
        self.privacy_desc = _lbl(
            "No screen is shared, and your teacher cannot see or control your laptop unless you give explicit permission.",
            "subhead", True,
        )
        pl.addWidget(self.privacy_desc)
        self.privacy_pill = _lbl("No screen shared", "live")
        pl.addWidget(self.privacy_pill, 0, Qt.AlignmentFlag.AlignLeft)
        top_row.addWidget(self.privacy_card, 4)
        lay.addLayout(top_row)

        # Unique Student Folder Code card (explicit opt-in toggle — default OFF!)
        if not self.settings_store.settings.student_folder_code:
            self.settings_store.settings.student_folder_code = generate_local_student_code()
            self.settings_store.save()
        fc_card = QFrame()
        fc_card.setObjectName("indigoCard")
        fcl = QHBoxLayout(fc_card)
        fcl.setContentsMargins(20, 14, 20, 14)
        fcl.setSpacing(14)
        fc_txt = QVBoxLayout()
        fc_txt.setSpacing(3)
        fc_txt.addWidget(_lbl("My Unique Folder Code", "section"))
        fc_txt.addWidget(_lbl("Share this code with your teacher so they can inspect your saved folders read-only (only when enabled below).", "muted", True))
        self.folder_share_cb = QCheckBox("Allow teacher to view my saved folders (read-only)")
        self.folder_share_cb.setChecked(bool(self.settings_store.settings.folder_share_enabled))
        self.folder_share_cb.toggled.connect(self._on_folder_share_toggled)
        fc_txt.addWidget(self.folder_share_cb)
        fcl.addLayout(fc_txt, 1)

        fc_right = QVBoxLayout()
        fc_right.setSpacing(6)
        self.student_code_lbl = _lbl(self.settings_store.settings.student_folder_code, "code")
        self.student_code_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        fc_right.addWidget(self.student_code_lbl)
        fc_btns = QHBoxLayout()
        copy_fc = QPushButton("Copy code")
        copy_fc.setProperty("variant", "primary")
        copy_fc.clicked.connect(lambda: (QApplication.clipboard().setText(self.student_code_lbl.text()), self.join_status.setText("Folder code copied to clipboard.")))
        regen_fc = QPushButton("New code")
        regen_fc.clicked.connect(self._regenerate_folder_code)
        fc_btns.addWidget(copy_fc)
        fc_btns.addWidget(regen_fc)
        fc_right.addLayout(fc_btns)
        fcl.addLayout(fc_right)
        lay.addWidget(fc_card)

        # Bottom 2 cards: Tasks for today | Recent notes & files
        bot_row = QHBoxLayout()
        bot_row.setSpacing(16)

        tcard = QFrame()
        tcard.setObjectName("card")
        self.home_task_lay = QVBoxLayout(tcard)
        self.home_task_lay.setContentsMargins(16, 16, 16, 16)
        self.home_task_lay.setSpacing(8)
        bot_row.addWidget(tcard, 1)

        fcard = QFrame()
        fcard.setObjectName("card")
        self.home_file_lay = QVBoxLayout(fcard)
        self.home_file_lay.setContentsMargins(16, 16, 16, 16)
        self.home_file_lay.setSpacing(8)
        bot_row.addWidget(fcard, 1)

        lay.addLayout(bot_row)
        lay.addStretch()
        return p

    def _clear_layout(self, layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
            elif item.layout() is not None:
                self._clear_layout(item.layout())
                item.layout().setParent(None)

    def _refresh_home_cards(self) -> None:
        self._clear_layout(self.home_task_lay)
        th = QHBoxLayout()
        th.addWidget(_lbl("Tasks for today", "section"))
        th.addStretch()
        va = QPushButton("View all")
        va.setProperty("variant", "link")
        va.clicked.connect(lambda: self.navigate("todo"))
        th.addWidget(va)
        self.home_task_lay.addLayout(th)
        todos = self.todo_panel.todos[:4]
        if not todos:
            self.home_task_lay.addWidget(_lbl("No tasks yet. Add one in To-Do.", "muted"))
        else:
            for t in todos:
                cb = QCheckBox(t.get("title", "").replace("&", "&&"))
                cb.setChecked(bool(t.get("is_done")))
                tid = t["id"]
                cb.toggled.connect(lambda v, i=tid: self.todo_panel.toggle_done(i, v))
                self.home_task_lay.addWidget(cb)
        self.home_task_lay.addStretch()

        self._clear_layout(self.home_file_lay)
        fh = QHBoxLayout()
        fh.addWidget(_lbl("Recent notes & files", "section"))
        fh.addStretch()
        vf = QPushButton("View all")
        vf.setProperty("variant", "link")
        vf.clicked.connect(lambda: self.navigate("folders"))
        fh.addWidget(vf)
        self.home_file_lay.addLayout(fh)
        items = self.folders_panel.recent_items(4)
        if not items:
            self.home_file_lay.addWidget(_lbl("No saved notes or files yet.", "muted"))
        else:
            for it in items:
                self.home_file_lay.addWidget(_lbl(it.get("title", "Untitled"), "strong"))
                self.home_file_lay.addWidget(_lbl(f"{it.get('kind', 'note').capitalize()}  •  {it.get('_folder', '')}", "muted"))
                self.home_file_lay.addWidget(_divider())
        self.home_file_lay.addStretch()

    def _build_screen_page(self) -> QWidget:
        wrap = QWidget()
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        hdr = QVBoxLayout()
        hdr.setSpacing(2)
        hdr.addWidget(_lbl("Shared Screen", "title"))
        hdr.addWidget(_lbl("See your teacher's live annotations and manage permissions anytime.", "subhead"))
        lay.addLayout(hdr)

        self.shared_view = RemoteScreenPanel(interactive=False)
        lay.addWidget(self.shared_view, 1)
        return wrap

    def _build_settings_page(self) -> QWidget:
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        lay.addWidget(_lbl("Settings", "title"))
        lay.addWidget(_lbl("Configure your account, downloads, appearance, privacy, and updates.", "subhead"))

        row = QHBoxLayout()
        row.setSpacing(16)
        nav_card = QFrame()
        nav_card.setObjectName("card")
        nav_card.setFixedWidth(200)
        nl = QVBoxLayout(nav_card)
        nl.setContentsMargins(10, 10, 10, 10)
        slist = QListWidget()
        slist.addItems(["Account", "Downloads", "Appearance", "Privacy", "Updates"])
        nl.addWidget(slist, 1)
        row.addWidget(nav_card)

        detail_card = QFrame()
        detail_card.setObjectName("card")
        dl = QVBoxLayout(detail_card)
        dl.setContentsMargins(22, 20, 22, 20)
        dl.setSpacing(14)
        stack = QStackedWidget()

        s_acc = QWidget()
        al = QVBoxLayout(s_acc)
        al.setSpacing(10)
        al.addWidget(_lbl("Account", "section"))
        al.addWidget(_divider())
        self.set_acc_lbl = _lbl("Signed in", "strong", True)
        al.addWidget(self.set_acc_lbl)
        al.addWidget(_lbl("Role: Student", "muted"))
        al.addSpacing(8)
        al.addWidget(_lbl("Your Unique Profile ID", "strong"))
        pid_row = QHBoxLayout()
        self.set_pid_badge = _lbl(self.settings_store.settings.profile_id or self.settings_store.settings.student_folder_code or "STU-PENDING", "code")
        self.set_pid_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        copy_pid_btn = QPushButton("Copy Profile ID")
        copy_pid_btn.setProperty("variant", "primary")
        copy_pid_btn.clicked.connect(lambda: QApplication.clipboard().setText(self.set_pid_badge.text()))
        pid_row.addWidget(self.set_pid_badge)
        pid_row.addWidget(copy_pid_btn)
        pid_row.addStretch()
        al.addLayout(pid_row)
        al.addWidget(_lbl("Share this ID with your teacher so they can find you in Chat or check your shared folders (only when enabled). Sent to your email on registration.", "muted", True))
        al.addStretch()
        stack.addWidget(s_acc)

        # Connection settings hidden from end-user UI (managed via DEFAULT_SERVER_URL / STUDIO_SERVER_URL)
        self.server_url_in = QLineEdit(self.settings_store.settings.server_url)
        self.server_url_in.setVisible(False)

        s_dl = QWidget()
        dll = QVBoxLayout(s_dl)
        dll.addWidget(_lbl("Downloads", "section"))
        dll.addWidget(_divider())
        dll.addWidget(_lbl("Download folder", "strong"))
        drow = QHBoxLayout()
        self.download_in = QLineEdit(str(self.settings_store.settings.resolved_download_dir()))
        br = QPushButton("Browse")
        br.clicked.connect(self._browse_downloads)
        drow.addWidget(self.download_in, 1)
        drow.addWidget(br)
        dll.addLayout(drow)
        dll.addStretch()
        stack.addWidget(s_dl)

        s_app = QWidget()
        apl = QVBoxLayout(s_app)
        apl.addWidget(_lbl("Appearance", "section"))
        apl.addWidget(_divider())
        apl.addWidget(_lbl("UI Theme", "strong"))
        self.theme_box = QComboBox()
        self.theme_box.addItems(THEME_NAMES)
        self.theme_box.setCurrentText(self.settings_store.settings.theme)
        apl.addWidget(self.theme_box, 0, Qt.AlignmentFlag.AlignLeft)
        apl.addStretch()
        stack.addWidget(s_app)

        s_priv = QWidget()
        pl = QVBoxLayout(s_priv)
        pl.addWidget(_lbl("Privacy", "section"))
        pl.addWidget(_divider())
        pl.addWidget(_lbl("Remote access always requires your explicit approval. Screen view and remote control default to OFF.", "subhead", True))
        rev_btn = QPushButton("Review permission dialog")
        rev_btn.clicked.connect(lambda: ConsentApprovalDialog("Teacher", "Permission Preview", self).exec())
        pl.addWidget(rev_btn, 0, Qt.AlignmentFlag.AlignLeft)

        pl.addSpacing(12)
        pl.addWidget(_lbl("Trusted Teachers (Auto-Accept)", "strong"))
        self.trusted_lbl = _lbl("", "muted", True)
        pl.addWidget(self.trusted_lbl)
        revoke_trust_btn = QPushButton("Revoke all trusted teachers")
        revoke_trust_btn.setProperty("variant", "danger")
        revoke_trust_btn.clicked.connect(self._revoke_all_trusted)
        pl.addWidget(revoke_trust_btn, 0, Qt.AlignmentFlag.AlignLeft)
        self._refresh_trusted_label()
        pl.addStretch()
        stack.addWidget(s_priv)

        self.updates_panel = UpdatesSettingsPanel(
            role="student",
            auto_check_enabled=self.settings_store.settings.auto_check_updates,
        )
        stack.addWidget(self.updates_panel)

        slist.currentRowChanged.connect(stack.setCurrentIndex)
        slist.setCurrentRow(0)
        dl.addWidget(stack, 1)

        srow = QHBoxLayout()
        srow.addStretch()
        save_btn = QPushButton("Save settings")
        save_btn.setProperty("variant", "primary")
        save_btn.clicked.connect(self._save_settings)
        srow.addWidget(save_btn)
        dl.addLayout(srow)
        row.addWidget(detail_card, 1)
        lay.addLayout(row, 1)
        return p

    def _connect_signals(self) -> None:
        self.ws.connected.connect(self._on_ws_connected)
        self.ws.message_received.connect(self._on_ws_message)
        self.ws.latency_updated.connect(self.shared_view.set_latency)

        self.shared_view.annotation_op.connect(lambda op: self.ws.send({"type": "annotation_op", "op": op}))
        self.shared_view.annotation_undo.connect(lambda oid: self.ws.send({"type": "annotation_undo", "op_id": oid}))
        self.shared_view.annotation_clear.connect(lambda: self.ws.send({"type": "annotation_clear"}))

        self.whiteboard.op_created.connect(lambda op: self.ws.send({"type": "whiteboard_op", "op": op}))
        self.whiteboard.op_undone.connect(lambda oid: self.ws.send({"type": "whiteboard_undo", "op_id": oid}))
        self.whiteboard.board_cleared.connect(lambda: self.ws.send({"type": "whiteboard_clear"}))

        self.code_editor.send_code_demo.connect(
            lambda title, lang, code: self.ws.send({"type": "code_demo", "title": title, "language": lang, "code": code})
        )
        self.chat_panel.send_chat.connect(lambda body, kind: self.ws.send({"type": "chat_message", "body": body, "message_type": kind}))
        self.chat_panel.send_file_requested.connect(self.file_panel.upload_path)
        self.chat_panel.share_screenshot_requested.connect(lambda: self.navigate("screen"))

        self.todo_panel.tasks_updated.connect(lambda _t: self._refresh_home_cards())
        self.folders_panel.folders_changed.connect(lambda f: (self.todo_panel.set_folders(f), self._refresh_home_cards()))
        self.folders_panel.open_code_in_editor.connect(
            lambda title, lang, code: (self.code_editor.add_tab(title, lang, code), self.navigate("code"))
        )
        self.folders_panel.share_in_chat.connect(self._share_folder_item_to_chat)

    def _toggle_sidebar(self) -> None:
        show = self.sidebar.isHidden()
        self.sidebar.setVisible(show)
        self.menu_btn.setVisible(not show)

    def _share_folder_item_to_chat(self, title: str, content: str) -> None:
        self.chat_panel.send_text_note(title, content)
        self.navigate("chat")

    def _on_authenticated(self, user: dict) -> None:
        self.current_user = user
        disp = user.get("display_name", "Student")
        self.name_in.setText(disp)
        self.side_name_lbl.setText(disp)
        self.side_avatar.setText(_initials(disp))
        pid = (
            user.get("profile_id")
            or self.settings_store.settings.profile_id
            or self.settings_store.settings.student_folder_code
            or generate_local_profile_id("student")
        )
        self.settings_store.settings.profile_id = pid
        self.settings_store.settings.student_folder_code = pid
        self.settings_store.save()
        self.side_pid_lbl.setText(f"ID: {pid}")
        self.set_pid_badge.setText(pid)
        self.student_code_lbl.setText(pid)
        self.set_acc_lbl.setText(f"{disp}  ({user.get('email', '')})")
        self.chat_panel.set_identity(disp, "student")
        self._root_stack.setCurrentIndex(1)
        if self.api.access_token:
            self.folders_panel.refresh_from_server()
            self.todo_panel.refresh_from_server()
            self._sync_student_folder_code()
        self.navigate("connect")

    def _sync_student_folder_code(self) -> None:
        if not self.api.access_token:
            return
        try:
            res = self.api.get_student_code()
            code = res.get("student_folder_code", "")
            enabled = bool(res.get("folder_share_enabled", False))
            if code:
                self.student_code_lbl.setText(code)
                self.side_pid_lbl.setText(f"ID: {code}")
                self.set_pid_badge.setText(code)
                self.settings_store.settings.student_folder_code = code
                self.settings_store.settings.profile_id = code
            self.settings_store.settings.folder_share_enabled = enabled
            self.settings_store.save()
            self.folder_share_cb.blockSignals(True)
            self.folder_share_cb.setChecked(enabled)
            self.folder_share_cb.blockSignals(False)
        except Exception:
            pass

    def _regenerate_folder_code(self) -> None:
        if self.api.access_token:
            try:
                res = self.api.regenerate_student_code()
                code = res.get("student_folder_code", "")
                if code:
                    self.student_code_lbl.setText(code)
                    self.side_pid_lbl.setText(f"ID: {code}")
                    self.set_pid_badge.setText(code)
                    self.settings_store.settings.student_folder_code = code
                    self.settings_store.settings.profile_id = code
                    self.settings_store.save()
                    self.join_status.setText("Generated a new unique folder code. Old code is now invalid.")
                    return
            except Exception:
                pass
        code = generate_local_student_code()
        self.student_code_lbl.setText(code)
        self.side_pid_lbl.setText(f"ID: {code}")
        self.set_pid_badge.setText(code)
        self.settings_store.settings.student_folder_code = code
        self.settings_store.settings.profile_id = code
        self.settings_store.save()
        self.join_status.setText("Generated a new local unique profile & folder ID.")

    def _on_folder_share_toggled(self, enabled: bool) -> None:
        self.settings_store.settings.folder_share_enabled = bool(enabled)
        self.settings_store.save()
        if self.api.access_token:
            try:
                self.api.set_student_folder_sharing(bool(enabled))
            except Exception as exc:
                QMessageBox.warning(self, "Could Not Update Setting", str(exc))
                return
        self.join_status.setText(
            "Folder sharing enabled (read-only) for your unique code." if enabled else "Folder sharing disabled. Your folders are private."
        )

    def _on_quick_guest_joined(self, sess: dict) -> None:
        self._root_stack.setCurrentIndex(1)
        self._prompt_and_connect(sess)

    def _sign_out(self) -> None:
        self._disconnect_now()
        self.api.logout()
        self.current_user = None
        self._root_stack.setCurrentIndex(0)

    def _apply_theme(self, theme: str) -> None:
        self._active_theme = theme
        self.setStyleSheet(build_stylesheet(theme))
        self.update()

    def paintEvent(self, event) -> None:
        if getattr(self, "_active_theme", "glass") == "glass":
            p = QPainter(self)
            paint_glass_backdrop(p, QRectF(self.rect()), dark=False)
            p.end()
        super().paintEvent(event)

    def _set_pill(self, w: QLabel, text: str, role: str) -> None:
        w.setText(text)
        w.setProperty("role", role)
        w.style().unpolish(w)
        w.style().polish(w)

    def _join_with_code(self) -> None:
        name = self.name_in.text().strip()
        code = self.code_in.text().strip().upper()
        if not name or not code:
            QMessageBox.warning(self, "Missing Info", "Enter both your name and the teacher's session code.")
            return
        self.settings_store.settings.last_display_name = name
        self.settings_store.save()
        try:
            if self.api.access_token and self.current_user and self.current_user.get("role") == "student":
                sess = self.api.join_session(code)
            else:
                sess = self.api.guest_join_session(code, name)["session"]
            self._prompt_and_connect(sess)
        except APIError as exc:
            QMessageBox.warning(self, "Could Not Join", str(exc))

    def _refresh_trusted_label(self) -> None:
        if not hasattr(self, "trusted_lbl"):
            return
        ids = list(self.settings_store.settings.trusted_teacher_ids or [])
        names = dict(self.settings_store.settings.trusted_teacher_names or {})
        if not ids:
            self.trusted_lbl.setText("No trusted teachers saved. You will be asked before every session.")
        else:
            labels = [names.get(tid, tid[:8]) for tid in ids]
            self.trusted_lbl.setText(
                f"Auto-approving future sessions for: {', '.join(labels)}. "
                "The red active-control banner always remains visible and you can revoke anytime."
            )

    def _revoke_all_trusted(self) -> None:
        self.settings_store.settings.trusted_teacher_ids = []
        self.settings_store.settings.trusted_teacher_names = {}
        self.settings_store.save()
        self._refresh_trusted_label()
        QMessageBox.information(self, "Trust Revoked", "All trusted teachers were removed. Future sessions will ask for approval.")

    def _prompt_and_connect(self, sess: dict) -> None:
        self.current_session = sess
        tid = str(sess.get("teacher_id") or "")
        tname = str(sess.get("teacher_name") or "Teacher")
        trusted_ids = list(self.settings_store.settings.trusted_teacher_ids or [])

        if tid and tid in trusted_ids:
            # Explicit remembered consent: auto-approve while keeping visible red banner & instant Pause/Stop!
            updated = self.api.approve_session(
                sess["id"],
                approved=True,
                screen_share_allowed=True,
                remote_control_allowed=True,
                whiteboard_student_draw=True,
                file_transfer_allowed=True,
                voice_allowed=False,
            )
            self.current_session = updated
            ws_url = f"{http_to_ws_url(self.api.base_url)}/ws/sessions/{updated['id']}"
            self.ws.start(ws_url, self.api.access_token)
            self.file_panel.set_session(updated["id"])
            self._apply_permission_state()
            self.navigate("screen")
            return

        dlg = ConsentApprovalDialog(tname, sess.get("title", "Coding Lesson"), self)
        if dlg.exec() == ConsentApprovalDialog.DialogCode.Accepted:
            perms = dlg.selected_permissions()
            if perms.get("trust_teacher") and tid and perms["screen"] and perms["control"]:
                if tid not in trusted_ids:
                    trusted_ids.append(tid)
                names = dict(self.settings_store.settings.trusted_teacher_names or {})
                names[tid] = tname
                self.settings_store.settings.trusted_teacher_ids = trusted_ids
                self.settings_store.settings.trusted_teacher_names = names
                self.settings_store.save()
                self._refresh_trusted_label()
            updated = self.api.approve_session(
                sess["id"],
                approved=True,
                screen_share_allowed=perms["screen"],
                remote_control_allowed=perms["control"],
                whiteboard_student_draw=perms["whiteboard"],
                file_transfer_allowed=perms["files"],
                voice_allowed=perms["voice"],
            )
            self.current_session = updated
            ws_url = f"{http_to_ws_url(self.api.base_url)}/ws/sessions/{updated['id']}"
            self.ws.start(ws_url, self.api.access_token)
            self.file_panel.set_session(updated["id"])
            self._apply_permission_state()
            self.navigate("screen")
        else:
            self.api.approve_session(sess["id"], approved=False)
            self.current_session = None
            self.join_status.setText("Connection request declined. No access was granted.")

    def _on_ws_connected(self, msg: dict) -> None:
        self._monitors = list_monitors()
        self.ws.send({"type": "monitor_list", "monitors": self._monitors})
        self.shared_view.update_monitors(self._monitors)
        if msg.get("annotations"):
            self.shared_view.canvas.overlay.set_all_ops(msg["annotations"])
        if msg.get("whiteboard_ops"):
            self.whiteboard.canvas.load_ops(msg["whiteboard_ops"])
        if self.current_session:
            try:
                self.chat_panel.set_peer_status(self.current_session.get("teacher_name", "Teacher") if self.current_session else "Teacher", True)
                self.chat_panel.load_history(self.api.get_chat_history(self.current_session["id"]))
            except Exception:
                pass

    def _apply_permission_state(self) -> None:
        s = self.current_session
        active = bool(s and s.get("status") == "active")
        screen_ok = bool(active and s.get("screen_share_allowed"))
        ctrl_ok = bool(active and s.get("remote_control_allowed"))
        paused = bool(s and s.get("control_paused"))

        self.toggle_ctrl_btn.setEnabled(active and screen_ok)
        self.pause_btn.setEnabled(active and ctrl_ok)
        self.stop_share_btn.setEnabled(active)
        self.disc_btn.setEnabled(active)

        self.toggle_ctrl_btn.setText("Revoke control" if ctrl_ok else "Allow control")
        self.pause_btn.setText("Resume" if paused else "Pause")
        self.stop_share_btn.setText("Stop screen" if screen_ok else "Share screen")

        self.shared_view.set_permissions(screen_ok, ctrl_ok, paused)
        self.whiteboard.set_student_can_draw(bool(s.get("whiteboard_student_draw", True)) if s else True)

        if ctrl_ok and not paused:
            self.safety_banner.setObjectName("dangerCard")
            self.banner_lbl.setText(f"REMOTE CONTROL ACTIVE — {s.get('teacher_name', 'Teacher')} can view & control")
            self.sidebar_status.setText("Control active")
            self.privacy_card.setObjectName("dangerCard")
            self.privacy_title.setText("Remote control is active")
            self.privacy_desc.setText("Your teacher can view and control your mouse and keyboard. Click Pause or Disconnect anytime.")
            self._set_pill(self.privacy_pill, "Remote control active", "dangerPill")
            self.indicator.lbl.setText("Remote Control Active")
            self.indicator.show()
        elif screen_ok:
            self.safety_banner.setObjectName("indigoCard")
            self.banner_lbl.setText(f"Screen sharing active — View only (Control {'paused' if paused else 'off'})")
            self.sidebar_status.setText("Sharing screen")
            self.privacy_card.setObjectName("indigoCard")
            self.privacy_title.setText("Sharing screen (view only)")
            self.privacy_desc.setText("Your teacher can view your screen. Remote mouse and keyboard control is OFF.")
            self._set_pill(self.privacy_pill, "Viewing screen", "live")
            self.indicator.lbl.setText("Screen Sharing (View Only)")
            self.indicator.show()
        elif active:
            self.safety_banner.setObjectName("topbar")
            self.banner_lbl.setText("Connected — screen sharing is OFF (private)")
            self.sidebar_status.setText("Connected (private)")
            self.privacy_card.setObjectName("greenCard")
            self.privacy_title.setText("Your laptop is private")
            self.privacy_desc.setText("Connected to session with screen sharing OFF.")
            self._set_pill(self.privacy_pill, "No screen shared", "live")
            self.indicator.hide()
        else:
            self.safety_banner.setObjectName("topbar")
            self.banner_lbl.setText("Your laptop is private — no teacher connected")
            self.sidebar_status.setText("No remote access")
            self.privacy_card.setObjectName("greenCard")
            self.privacy_title.setText("Your laptop is private")
            self.privacy_desc.setText("No screen is shared, and your teacher cannot see or control your laptop unless you give explicit permission.")
            self._set_pill(self.privacy_pill, "No screen shared", "live")
            self.indicator.hide()

        for w in (self.safety_banner, self.privacy_card):
            w.style().unpolish(w)
            w.style().polish(w)

        if screen_ok:
            self.streamer.start()
        else:
            self.streamer.stop()

    def _toggle_remote_control(self) -> None:
        if not self.current_session:
            return
        cur = bool(self.current_session.get("remote_control_allowed"))
        if not cur:
            if QMessageBox.question(
                self, "Grant Remote Control?",
                "Allow your teacher to move your mouse & type?\nYou can pause or revoke anytime.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            ) != QMessageBox.StandardButton.Yes:
                return
        self.current_session = self.api.update_permissions(self.current_session["id"], remote_control_allowed=not cur, control_paused=False)
        self._apply_permission_state()

    def _toggle_pause_control(self) -> None:
        if not self.current_session:
            return
        cur = bool(self.current_session.get("control_paused"))
        self.current_session = self.api.update_permissions(self.current_session["id"], control_paused=not cur)
        self._apply_permission_state()

    def _toggle_screen_share(self) -> None:
        if not self.current_session:
            return
        cur = bool(self.current_session.get("screen_share_allowed"))
        # Turning off screen share MUST also revoke remote control!
        updates = {"screen_share_allowed": not cur}
        if cur:
            updates["remote_control_allowed"] = False
        self.current_session = self.api.update_permissions(self.current_session["id"], **updates)
        self._apply_permission_state()

    def _disconnect_now(self) -> None:
        self.streamer.stop()
        self.indicator.hide()
        self.chat_panel.set_peer_status("Class Chat", False)
        if self.current_session:
            try:
                self.api.end_session(self.current_session["id"])
            except Exception:
                pass
        self.ws.stop()
        self.current_session = None
        self._apply_permission_state()
        self.navigate("connect")

    def _on_ws_message(self, msg: dict) -> None:
        mtype = msg.get("type", "")
        if mtype == "input_event":
            self.input_ctrl.handle_event(msg)
        elif mtype == "screen_config":
            self.streamer.configure(
                monitor_index=msg.get("monitor_index"),
                fps=msg.get("fps"),
                max_width=msg.get("max_width"),
                quality=msg.get("quality"),
            )
        elif mtype == "permissions_updated":
            if msg.get("session"):
                self.current_session = msg["session"]
                self._apply_permission_state()
        elif mtype == "session_ended":
            self.streamer.stop()
            self.indicator.hide()
            self.chat_panel.set_peer_status("Class Chat", False)
            self.current_session = None
            self.ws.stop()
            self._apply_permission_state()
            QMessageBox.information(self, "Session Ended", "The teaching session has ended.")
        elif mtype == "annotation_op":
            self.shared_view.canvas.overlay.add_remote_op(msg.get("op", {}))
        elif mtype == "annotation_undo":
            self.shared_view.canvas.overlay.remove_remote_op(msg.get("op_id", ""))
        elif mtype == "annotation_clear":
            self.shared_view.canvas.overlay.clear_all(emit_signal=False)
        elif mtype == "whiteboard_op":
            self.whiteboard.canvas.add_op(msg.get("op", {}), emit_signal=False)
        elif mtype == "whiteboard_undo":
            self.whiteboard.canvas.remove_op(msg.get("op_id", ""))
        elif mtype == "whiteboard_clear":
            self.whiteboard.canvas.clear_board()
        elif mtype == "code_demo":
            self.code_editor.receive_code_demo(msg)
            self.navigate("code")
        elif mtype == "chat_message":
            self.chat_panel.append_message(msg.get("message", {}))
        elif mtype == "file_available":
            self.file_panel.refresh_files()

    def _browse_downloads(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Select Download Folder", self.download_in.text())
        if d:
            self.download_in.setText(d)

    def _save_settings(self) -> None:
        url = self.server_url_in.text().strip().rstrip("/")
        self.settings_store.settings.server_url = url
        self.settings_store.settings.theme = self.theme_box.currentText()
        self.settings_store.settings.download_dir = self.download_in.text().strip()
        self.settings_store.settings.auto_check_updates = self.updates_panel.auto_check_cb.isChecked()
        self.settings_store.save()
        self.api.set_server_url(url)
        self.auth_screen.server_in.setText(url)
        self._apply_theme(self.settings_store.settings.theme)
        QMessageBox.information(self, "Settings Saved", "Settings updated successfully.")

    def _test_server(self) -> None:
        self.api.set_server_url(self.server_url_in.text().strip().rstrip("/"))
        try:
            h = self.api.health()
            QMessageBox.information(self, "Server Online", f"Status: {h.get('status')}\nVersion: {h.get('version')}")
        except Exception as exc:
            QMessageBox.warning(self, "Server Unreachable", str(exc))

    def closeEvent(self, event) -> None:
        self.streamer.stop()
        self.indicator.hide()
        self.ws.stop()
        super().closeEvent(event)
