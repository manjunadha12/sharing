"""TeacherStudio main window redesigned to match Studio_Modern_UI reference boards.

Preserves ALL real backend API/WebSocket connections, auth modes (Google, Email, OTP, Offline),
remote screen/control consent enforcement, notes sync, whiteboard sync, code runner, file transfer,
voice & chat, session history, To-Do list, and Folders Vault.
"""

from __future__ import annotations

import logging
import os
import time
from typing import Optional

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from shared.api_client import APIClient, APIError
from shared.config import SettingsStore, generate_local_profile_id, http_to_ws_url
from shared.constants import APP_VERSION, TEACHER_APP_NAME
from shared.icons import INDIGO, make_brand_badge, make_icon
from shared.theme import THEME_NAMES, build_stylesheet, paint_glass_backdrop
from shared.updater import UpdatesSettingsPanel
from shared.widgets.auth_dialog import ModernAuthScreen
from shared.widgets.code_editor import CodeEditorWidget
from shared.widgets.device_home_panel import DeviceHomePanel
from shared.widgets.file_panel import FileTransferPanel
from shared.widgets.folders_panel import FoldersVaultPanel
from shared.widgets.history_panel import SessionHistoryPanel
from shared.widgets.remote_view import RemoteScreenPanel
from shared.widgets.student_folders_dialog import StudentFoldersViewerDialog
from shared.widgets.todo_panel import TodoListPanel
from shared.widgets.whatsapp_chat import WhatsAppChatPanel
from shared.widgets.whiteboard import WhiteboardWidget
from shared.ws_client import StudioWebSocketClient

logger = logging.getLogger("studio.teacher")

TEACHER_NAV = [
    ("home", "Home", "home"),
    ("screen", "Remote Screen", "screen"),
    ("todo", "To-Do", "check"),
    ("folders", "Folders Vault", "folder"),
    ("whiteboard", "Whiteboard", "pen"),
    ("code", "Code Editor", "code"),
    ("files", "File Transfer", "file"),
    ("chat", "Chat", "chat"),
    ("history", "Session History", "clock"),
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
    parts = [p for p in (name or "T").strip().split() if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    return (parts[0][:2] if parts else "T").upper()


class TeacherMainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.settings_store = SettingsStore("teacher_settings.json")
        self.api = APIClient(self.settings_store.settings.server_url)
        self.ws = StudioWebSocketClient(self)

        self.current_session: Optional[dict] = None
        self.current_user: Optional[dict] = None
        self.nav_buttons: dict[str, QPushButton] = {}
        self.page_indices: dict[str, int] = {}

        self.setWindowTitle(f"{TEACHER_APP_NAME} v{APP_VERSION}")
        self.resize(1440, 900)
        self.setMinimumSize(1024, 700)

        self._root_stack = QStackedWidget()
        self._root_stack.setObjectName("root")
        self.setCentralWidget(self._root_stack)

        self.auth_screen = ModernAuthScreen(self.api, self.settings_store, role="teacher")
        self.auth_screen.authenticated.connect(self._on_authenticated)
        self.auth_screen.server_url_changed.connect(self._on_server_changed)
        self._root_stack.addWidget(self.auth_screen)

        self._dashboard = QWidget()
        self._dashboard.setObjectName("root")
        self._build_dashboard_ui(self._dashboard)
        self._root_stack.addWidget(self._dashboard)
        self._root_stack.setCurrentIndex(0)

        self._connect_signals()
        self._apply_theme(self.settings_store.settings.theme)

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(4000)
        self._poll_timer.timeout.connect(self._poll_session_status)
        self._poll_timer.start()

        if self.settings_store.settings.auto_check_updates and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            QTimer.singleShot(3500, lambda: self.updates_panel.run_check(manual=False))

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
        brand_row.addWidget(_lbl("Teacher Studio", "brand"), 1)
        self.sidebar_hide_btn = QPushButton("☰")
        self.sidebar_hide_btn.setProperty("variant", "tool")
        self.sidebar_hide_btn.setFixedSize(32, 30)
        self.sidebar_hide_btn.setToolTip("Hide sidebar")
        self.sidebar_hide_btn.clicked.connect(self._toggle_sidebar)
        brand_row.addWidget(self.sidebar_hide_btn)
        sl.addLayout(brand_row)
        sl.addWidget(_divider())

        for key, text, ic in TEACHER_NAV:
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
        self.side_avatar = _avatar("T")
        acct_col = QVBoxLayout()
        acct_col.setSpacing(1)
        self.side_name_lbl = _lbl("Not signed in", "strong")
        self.side_email_lbl = _lbl("Offline", "muted")
        self.side_pid_lbl = _lbl("", "muted")
        self.side_pid_lbl.setStyleSheet("font-family:'Consolas',monospace; font-size:10px; color:#4F46E5; font-weight:700; background:transparent;")
        acct_col.addWidget(self.side_name_lbl)
        acct_col.addWidget(self.side_email_lbl)
        acct_col.addWidget(self.side_pid_lbl)
        acct_row.addWidget(self.side_avatar)
        acct_row.addLayout(acct_col, 1)
        sl.addLayout(acct_row)

        signout_btn = QPushButton("  Sign Out")
        signout_btn.setProperty("variant", "nav")
        signout_btn.setIcon(make_icon("logout", "#303749", 17))
        signout_btn.clicked.connect(self._handle_logout)
        sl.addWidget(signout_btn)
        outer.addWidget(self.sidebar)

        # --- Content Area ---
        content = QWidget()
        content.setObjectName("root")
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)

        topbar = QFrame()
        topbar.setObjectName("topbar")
        topbar.setFixedHeight(57)
        tl = QHBoxLayout(topbar)
        tl.setContentsMargins(18, 6, 20, 6)
        tl.setSpacing(10)

        self.menu_btn = QPushButton("☰")
        self.menu_btn.setProperty("variant", "tool")
        self.menu_btn.setFixedSize(34, 32)
        self.menu_btn.setToolTip("Show sidebar")
        self.menu_btn.clicked.connect(self._toggle_sidebar)
        self.menu_btn.setVisible(False)
        tl.addWidget(self.menu_btn)

        self.crumb_lbl = _lbl("Home  /  Teaching workspace", "strong")
        tl.addWidget(self.crumb_lbl)
        tl.addStretch()

        self.conn_pill = _lbl("Offline", "offline")
        tl.addWidget(self.conn_pill)

        self.code_pill = _lbl("", "muted")
        tl.addWidget(self.code_pill)

        self.end_btn = QPushButton("End session")
        self.end_btn.setProperty("variant", "danger")
        self.end_btn.setEnabled(False)
        self.end_btn.clicked.connect(self._end_session)
        tl.addWidget(self.end_btn)

        self.top_avatar = _avatar("T")
        tl.addWidget(self.top_avatar)
        cl.addWidget(topbar)

        self.stack = QStackedWidget()
        cl.addWidget(self.stack, 1)
        outer.addWidget(content, 1)

        # Build all 11 pages inside scrollable containers for clean resize behavior
        self._register_page("home", self._build_home_page(), scroll=True)
        self._register_page("screen", self._build_screen_page(), scroll=False)

        self.todo_panel = TodoListPanel(self.api, role="teacher")
        self._register_page("todo", self.todo_panel, scroll=False)

        self.folders_panel = FoldersVaultPanel(self.api, role="teacher")
        self._register_page("folders", self.folders_panel, scroll=False)
        self.todo_panel.set_folders(self.folders_panel.folders)

        self.whiteboard = WhiteboardWidget(is_teacher=True)
        self._register_page("whiteboard", self.whiteboard, scroll=False)

        self.code_editor = CodeEditorWidget(is_teacher=True)
        self._register_page("code", self.code_editor, scroll=False)

        self.file_panel = FileTransferPanel(self.api, self.settings_store)
        self._register_page("files", self.file_panel, scroll=False)

        self.chat_panel = WhatsAppChatPanel(role="teacher")
        self.chat_panel.set_api(self.api)
        self._register_page("chat", self.chat_panel, scroll=False)

        self.history_panel = SessionHistoryPanel(self.api)
        self._register_page("history", self.history_panel, scroll=False)

        self._register_page("settings", self._build_settings_page(), scroll=True)
        self.navigate("home")

    def _register_page(self, key: str, widget: QWidget, scroll: bool = False) -> None:
        wrap = QWidget()
        wrap.setObjectName("page")
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(24, 20, 24, 20)
        wl.addWidget(widget)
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
        label_text = next((n.replace("&&", "&") for k, n, _ in TEACHER_NAV if k == key), key.title())
        self.crumb_lbl.setText(f"Workspace  /  {label_text}")
        if key == "history":
            self.history_panel.refresh()
        elif key == "files":
            self.file_panel.refresh_files()
        elif key == "todo":
            self.todo_panel.refresh_from_server()
        elif key == "folders":
            self.folders_panel.refresh_from_server()
        elif key == "home":
            self._refresh_home_cards()

    def _build_home_page(self) -> QWidget:
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)

        # Remote-device dashboard matching the user's reference screenshot
        self.device_home = DeviceHomePanel()
        self.device_home.create_session_requested.connect(self._create_session)
        self.device_home.open_session_requested.connect(lambda: self.navigate("screen"))
        self.device_home.refresh_requested.connect(lambda: (self.history_panel.refresh(), self._refresh_home_cards()))
        self.device_home.download_student_requested.connect(self._handle_download_student)
        lay.addWidget(self.device_home)

        # Compact frosted active session strip (replaces removed Live Session tab)
        c_active = QFrame()
        c_active.setObjectName("greenCard")
        bl = QHBoxLayout(c_active)
        bl.setContentsMargins(18, 12, 18, 12)
        bl.setSpacing(12)
        self.home_active_pill = _lbl("No session", "offline")
        bl.addWidget(self.home_active_pill)
        info_col = QVBoxLayout()
        info_col.setSpacing(1)
        self.home_active_title = _lbl("No live session active", "strong")
        self.home_active_meta = _lbl("Click '+ New session' above to generate a temporary share code.", "muted", True)
        info_col.addWidget(self.home_active_title)
        info_col.addWidget(self.home_active_meta)
        bl.addLayout(info_col, 1)
        copy_code_btn = QPushButton("Copy code")
        copy_code_btn.clicked.connect(self._copy_code)
        bl.addWidget(copy_code_btn)
        open_scr_btn = QPushButton("Remote Screen")
        open_scr_btn.setProperty("variant", "primary")
        open_scr_btn.clicked.connect(lambda: self.navigate("screen"))
        bl.addWidget(open_scr_btn)
        lay.addWidget(c_active)

        # Check Student Folder by unique code (consent-gated read-only lookup)
        sf_card = QFrame()
        sf_card.setObjectName("indigoCard")
        sfl = QHBoxLayout(sf_card)
        sfl.setContentsMargins(18, 14, 18, 14)
        sfl.setSpacing(12)
        sf_txt = QVBoxLayout()
        sf_txt.setSpacing(2)
        sf_txt.addWidget(_lbl("Check Student Folder", "section"))
        sf_txt.addWidget(_lbl("Enter your student's unique code (STU-XXXX-XXXX) to browse their shared folders read-only.", "muted", True))
        sfl.addLayout(sf_txt, 1)
        self.student_code_lookup_in = QLineEdit()
        self.student_code_lookup_in.setPlaceholderText("STU-XXXX-XXXX")
        self.student_code_lookup_in.setFixedWidth(185)
        self.student_code_lookup_in.returnPressed.connect(self._check_student_folders)
        sfl.addWidget(self.student_code_lookup_in)
        chk_folder_btn = QPushButton("Check folders")
        chk_folder_btn.setProperty("variant", "primary")
        chk_folder_btn.clicked.connect(lambda: self._check_student_folders())
        sfl.addWidget(chk_folder_btn)
        lay.addWidget(sf_card)

        # Bottom 2 compact cards: Today's tasks | Recent files
        bot_row = QHBoxLayout()
        bot_row.setSpacing(16)

        task_card = QFrame()
        task_card.setObjectName("card")
        self.home_task_lay = QVBoxLayout(task_card)
        self.home_task_lay.setContentsMargins(16, 16, 16, 16)
        self.home_task_lay.setSpacing(8)
        bot_row.addWidget(task_card, 1)

        file_card = QFrame()
        file_card.setObjectName("card")
        self.home_file_lay = QVBoxLayout(file_card)
        self.home_file_lay.setContentsMargins(16, 16, 16, 16)
        self.home_file_lay.setSpacing(8)
        bot_row.addWidget(file_card, 1)

        lay.addLayout(bot_row)
        lay.addStretch()
        return p

    def _handle_download_student(self) -> None:
        from pathlib import Path
        local_exe = Path(__file__).resolve().parent.parent.parent / "dist" / "StudentStudio.exe"
        if local_exe.exists():
            QApplication.clipboard().setText(str(local_exe))
            QMessageBox.information(
                self,
                "Share Student Studio",
                f"Share this executable with your student:\n\n{local_exe}\n\n"
                "(Path copied to your clipboard.)",
            )
            return
        url = f"{self.api.base_url.rstrip('/')}/api/releases/latest"
        QApplication.clipboard().setText(url)
        QMessageBox.information(
            self,
            "Download Student Studio",
            f"Student Studio release info endpoint copied to clipboard:\n\n{url}\n\n"
            "Upload StudentStudio.exe to your GitHub Release or download website to share publicly.",
        )

    def _check_student_folders(self, code_override: str = "") -> None:
        code = (code_override or self.student_code_lookup_in.text()).strip().upper()
        if not code:
            entered, ok = QInputDialog.getText(self, "Check Student Folder", "Enter the student's unique code (STU-XXXX-XXXX):")
            if not ok or not entered.strip():
                return
            code = entered.strip().upper()
            self.student_code_lookup_in.setText(code)
        if not self.api.access_token:
            QMessageBox.warning(
                self,
                "Sign In Required",
                "Sign in to the backend server to look up a student's shared folders using their unique code.",
            )
            return
        try:
            payload = self.api.lookup_student_folders(code)
        except APIError as exc:
            QMessageBox.warning(self, "Cannot Open Student Folders", str(exc))
            return
        dlg = StudentFoldersViewerDialog(payload, self)
        dlg.open_in_code_editor.connect(
            lambda title, lang, content: (self.code_editor.add_tab(title, lang, content), dlg.accept(), self.navigate("code"))
        )
        dlg.share_in_chat.connect(
            lambda title, content: (self.chat_panel.send_text_note(title, content), dlg.accept(), self.navigate("chat"))
        )
        dlg.chat_with_student.connect(
            lambda sname, scode: (self.chat_panel.connect_or_add_contact(sname, scode, online=False), dlg.accept(), self.navigate("chat"))
        )
        # Also auto-add student into Chats sidebar under their real name when looked up by code!
        self.chat_panel.connect_or_add_contact(
            str(payload.get("student_name") or "Student"),
            str(payload.get("student_folder_code") or code),
            online=False,
        )
        dlg.exec()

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
        # Feed real backend sessions into the remote device grid & Chat contacts sidebar
        sessions = getattr(self.history_panel, "_sessions", [])
        self.device_home.set_sessions(sessions, self.current_session)
        self.chat_panel.sync_contacts_from_devices(self.device_home._all_entries())

        # Today's tasks card (real TodoListPanel items)
        self._clear_layout(self.home_task_lay)
        thdr = QHBoxLayout()
        thdr.addWidget(_lbl("Today's tasks", "section"))
        thdr.addStretch()
        at = QPushButton("+ Add task")
        at.setProperty("variant", "link")
        at.clicked.connect(lambda: self.navigate("todo"))
        thdr.addWidget(at)
        self.home_task_lay.addLayout(thdr)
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

        # Recent files / saved folder items (real data)
        self._clear_layout(self.home_file_lay)
        fhdr = QHBoxLayout()
        fhdr.addWidget(_lbl("Recent files", "section"))
        fhdr.addStretch()
        vf = QPushButton("View all")
        vf.setProperty("variant", "link")
        vf.clicked.connect(lambda: self.navigate("folders"))
        fhdr.addWidget(vf)
        self.home_file_lay.addLayout(fhdr)
        rec_items = self.folders_panel.recent_items(3)
        if not rec_items:
            self.home_file_lay.addWidget(_lbl("No saved items yet. Add one in Folders Vault.", "muted"))
        else:
            for it in rec_items:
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
        hdr.addWidget(_lbl("Remote Screen", "title"))
        hdr.addWidget(_lbl("View and annotate a student's screen only with explicit permission.", "subhead"))
        lay.addLayout(hdr)

        row = QHBoxLayout()
        row.setSpacing(14)
        self.remote_panel = RemoteScreenPanel(interactive=True)
        row.addWidget(self.remote_panel, 7)

        # Right Permissions & student sidebar card matching 01-teacher-studio.png
        side = QFrame()
        side.setObjectName("card")
        side.setMinimumWidth(240)
        side.setMaximumWidth(285)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(16, 16, 16, 16)
        sl.setSpacing(10)
        sl.addWidget(_lbl("Student", "section"))
        self.rs_student_lbl = _lbl("Waiting for student…", "strong", True)
        sl.addWidget(self.rs_student_lbl)
        sl.addWidget(_divider())

        sl.addWidget(_lbl("Permissions (consent)", "section"))
        self.rs_perm_screen = _lbl("View screen: Not granted", "offline", True)
        self.rs_perm_ctrl = _lbl("Control screen: Not granted", "offline", True)
        self.rs_perm_pause = _lbl("Sharing status: Inactive", "offline", True)
        sl.addWidget(self.rs_perm_screen)
        sl.addWidget(self.rs_perm_ctrl)
        sl.addWidget(self.rs_perm_pause)
        sl.addWidget(_divider())

        chat_btn = QPushButton("  Open chat")
        chat_btn.setIcon(make_icon("chat", "#303749", 17))
        chat_btn.clicked.connect(lambda: self.navigate("chat"))
        sl.addWidget(chat_btn)
        sl.addStretch()
        row.addWidget(side, 3)

        lay.addLayout(row, 1)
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
        self.settings_list = QListWidget()
        self.settings_list.addItems(["Account", "Downloads", "Appearance", "Privacy", "Updates"])
        nl.addWidget(self.settings_list, 1)
        row.addWidget(nav_card)

        detail_card = QFrame()
        detail_card.setObjectName("card")
        dl = QVBoxLayout(detail_card)
        dl.setContentsMargins(22, 20, 22, 20)
        dl.setSpacing(14)
        stack = QStackedWidget()

        # Account
        s_acc = QWidget()
        al = QVBoxLayout(s_acc)
        al.setSpacing(10)
        al.addWidget(_lbl("Account", "section"))
        al.addWidget(_divider())
        self.set_acc_lbl = _lbl("Signed in", "strong", True)
        al.addWidget(self.set_acc_lbl)
        al.addWidget(_lbl("Role: Teacher", "muted"))
        al.addSpacing(8)
        al.addWidget(_lbl("Your Unique Profile ID", "strong"))
        pid_row = QHBoxLayout()
        self.set_pid_badge = _lbl(self.settings_store.settings.profile_id or "TCH-PENDING", "code")
        self.set_pid_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        copy_pid_btn = QPushButton("Copy Profile ID")
        copy_pid_btn.setProperty("variant", "primary")
        copy_pid_btn.clicked.connect(lambda: QApplication.clipboard().setText(self.set_pid_badge.text()))
        pid_row.addWidget(self.set_pid_badge)
        pid_row.addWidget(copy_pid_btn)
        pid_row.addStretch()
        al.addLayout(pid_row)
        al.addWidget(_lbl("Share this ID so students can connect with you directly in Chat. Sent to your email on registration.", "muted", True))
        al.addStretch()
        stack.addWidget(s_acc)

        # Connection settings hidden from end-user UI (managed via DEFAULT_SERVER_URL / STUDIO_SERVER_URL)
        self.server_url_in = QLineEdit(self.settings_store.settings.server_url)
        self.server_url_in.setVisible(False)

        # Downloads
        s_dl = QWidget()
        dll = QVBoxLayout(s_dl)
        dll.setSpacing(10)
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
        self.autosave_cb = QCheckBox("Auto-save notes locally and sync shared pages")
        self.autosave_cb.setChecked(self.settings_store.settings.auto_save_notes)
        dll.addWidget(self.autosave_cb)
        dll.addStretch()
        stack.addWidget(s_dl)

        # Appearance
        s_app = QWidget()
        apl = QVBoxLayout(s_app)
        apl.setSpacing(10)
        apl.addWidget(_lbl("Appearance", "section"))
        apl.addWidget(_divider())
        apl.addWidget(_lbl("UI Theme", "strong"))
        self.theme_box = QComboBox()
        self.theme_box.addItems(THEME_NAMES)
        self.theme_box.setCurrentText(self.settings_store.settings.theme)
        apl.addWidget(self.theme_box, 0, Qt.AlignmentFlag.AlignLeft)
        apl.addWidget(_lbl("'studio' is the default Indigo + Canvas theme matching the reference boards.", "muted", True))
        apl.addStretch()
        stack.addWidget(s_app)

        # Privacy
        s_priv = QWidget()
        pl = QVBoxLayout(s_priv)
        pl.setSpacing(10)
        pl.addWidget(_lbl("Privacy", "section"))
        pl.addWidget(_divider())
        pl.addWidget(_lbl(
            "Every session starts with screen view and remote control disabled. "
            "Your student must explicitly approve each permission inside Student Studio. "
            "Windows UAC prompts are never bypassed.",
            "subhead", True,
        ))
        pl.addStretch()
        stack.addWidget(s_priv)

        # Updates
        self.updates_panel = UpdatesSettingsPanel(
            role="teacher",
            auto_check_enabled=self.settings_store.settings.auto_check_updates,
        )
        stack.addWidget(self.updates_panel)

        self.settings_list.currentRowChanged.connect(stack.setCurrentIndex)
        self.settings_list.setCurrentRow(0)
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
        self.ws.disconnected.connect(lambda _r: self._set_conn_pill("Disconnected", False))
        self.ws.reconnecting.connect(lambda n: self._set_conn_pill(f"Reconnecting ({n})", False))
        self.ws.latency_updated.connect(self.remote_panel.set_latency)
        self.ws.message_received.connect(self._on_ws_message)

        self.remote_panel.input_event.connect(self.ws.send)
        self.remote_panel.annotation_op.connect(lambda op: self.ws.send({"type": "annotation_op", "op": op}))
        self.remote_panel.annotation_undo.connect(lambda oid: self.ws.send({"type": "annotation_undo", "op_id": oid}))
        self.remote_panel.annotation_clear.connect(lambda: self.ws.send({"type": "annotation_clear"}))
        self.remote_panel.annotation_mode_changed.connect(lambda on: self.ws.send({"type": "annotation_mode", "enabled": on}))
        self.remote_panel.screen_config_requested.connect(self.ws.send)
        self.remote_panel.frame_received.connect(self._maybe_save_home_preview)
        self._last_preview_saved = 0.0

        self.whiteboard.op_created.connect(lambda op: self.ws.send({"type": "whiteboard_op", "op": op}))
        self.whiteboard.op_undone.connect(lambda oid: self.ws.send({"type": "whiteboard_undo", "op_id": oid}))
        self.whiteboard.board_cleared.connect(lambda: self.ws.send({"type": "whiteboard_clear"}))
        self.whiteboard.student_draw_toggled.connect(self._on_wb_perm_toggle)
        self.whiteboard.snapshot_saved.connect(self._save_wb_snapshot)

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
        self.folders_panel.check_student_folder_requested.connect(lambda: self._check_student_folders())
        self.history_panel.sessions_loaded.connect(lambda _s: self._refresh_home_cards())

    def _toggle_sidebar(self) -> None:
        show = self.sidebar.isHidden()
        self.sidebar.setVisible(show)
        self.menu_btn.setVisible(not show)

    def _share_folder_item_to_chat(self, title: str, content: str) -> None:
        self.chat_panel.send_text_note(title, content)
        self.navigate("chat")

    def _on_authenticated(self, user: dict) -> None:
        self.current_user = user
        disp = user.get("display_name", "Teacher")
        email = user.get("email", "")
        ini = _initials(disp)
        self.side_avatar.setText(ini)
        self.top_avatar.setText(ini)
        self.side_name_lbl.setText(disp)
        self.side_email_lbl.setText(email)
        self.set_acc_lbl.setText(f"{disp}  ({email})")
        pid = user.get("profile_id") or self.settings_store.settings.profile_id or generate_local_profile_id("teacher")
        self.settings_store.settings.profile_id = pid
        self.settings_store.save()
        self.side_pid_lbl.setText(f"ID: {pid}")
        self.set_pid_badge.setText(pid)
        self.chat_panel.set_identity(disp, "teacher")
        self._root_stack.setCurrentIndex(1)
        if self.api.access_token:
            self.folders_panel.refresh_from_server()
            self.todo_panel.refresh_from_server()
            self.history_panel.refresh()
            self._set_conn_pill("Online", True)
        else:
            self._set_conn_pill("Offline mode", False)
        self.navigate("home")

    def _on_server_changed(self, url: str) -> None:
        self.server_url_in.setText(url)

    def _handle_logout(self) -> None:
        self.ws.stop()
        self.api.logout()
        self.current_session = None
        self.current_user = None
        self.chat_panel.set_peer_status("Class Chat", False)
        self.end_btn.setEnabled(False)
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

    def _set_pill(self, widget: QLabel, text: str, role: str) -> None:
        widget.setText(text)
        widget.setProperty("role", role)
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _set_conn_pill(self, text: str, is_live: bool) -> None:
        self._set_pill(self.conn_pill, text, "live" if is_live else "offline")

    def _create_session(self, title: str) -> None:
        if not self.api.access_token:
            QMessageBox.warning(self, "Sign In Required", "You are in Offline Mode. Sign out and sign in to create a live session.")
            return
        try:
            sess = self.api.create_session(title or "Coding Lesson")
            self._set_active_session(sess)
            ws_url = f"{http_to_ws_url(self.api.base_url)}/ws/sessions/{sess['id']}"
            self.ws.start(ws_url, self.api.access_token)
            self.file_panel.set_session(sess["id"])
            self.navigate("home")
            QMessageBox.information(
                self, "Session Created",
                f"Share this temporary code with your student:\n\n{sess['access_code']}\n\nWaiting for explicit approval.",
            )
        except APIError as exc:
            QMessageBox.warning(self, "Failed to Create Session", str(exc))

    def _set_active_session(self, sess: dict) -> None:
        self.current_session = sess
        code = sess.get("access_code", "---- ----")
        st = sess.get("status", "waiting")
        student = sess.get("student_display_name") or ""
        screen_ok = bool(sess.get("screen_share_allowed"))
        ctrl_ok = bool(sess.get("remote_control_allowed"))
        paused = bool(sess.get("control_paused"))

        self.code_pill.setText(f"Code: {code}")
        self.end_btn.setEnabled(st not in ("ended", "rejected", "expired"))

        # Home active card
        self.home_active_title.setText(sess.get("title", "Coding Lesson"))
        self.home_active_meta.setText(f"Code: {code}  •  {student or 'Waiting for student'}")
        self._set_pill(self.home_active_pill, "Live" if st == "active" else st.capitalize(), "live" if st == "active" else "offline")
        self.device_home.set_sessions(getattr(self.history_panel, "_sessions", []), sess)
        self.chat_panel.sync_contacts_from_devices(self.device_home._all_entries())
        if student:
            self.chat_panel.set_peer_status(student, st == "active")

        # Remote screen panel & right consent sidebar
        self.remote_panel.set_permissions(screen_ok, ctrl_ok, paused)
        self.rs_student_lbl.setText(student or "Waiting for student…")
        self._set_pill(self.rs_perm_screen, f"View screen: {'Allowed' if screen_ok else 'Not granted'}", "live" if screen_ok else "offline")
        self._set_pill(
            self.rs_perm_ctrl,
            f"Control screen: {'Paused' if paused and ctrl_ok else ('Allowed' if ctrl_ok else 'Not granted')}",
            "live" if (ctrl_ok and not paused) else ("dangerPill" if paused and ctrl_ok else "offline"),
        )
        self._set_pill(self.rs_perm_pause, f"Sharing status: {'Active' if screen_ok else 'Inactive'}", "live" if screen_ok else "offline")

    def _copy_code(self) -> None:
        if self.current_session:
            QApplication.clipboard().setText(self.current_session["access_code"])

    def _poll_session_status(self) -> None:
        if not self.current_session or not self.api.access_token:
            return
        if self.current_session.get("status") in ("ended", "rejected", "expired"):
            return
        try:
            self._set_active_session(self.api.get_session(self.current_session["id"]))
        except Exception:
            pass

    def _on_ws_connected(self, msg: dict) -> None:
        self._set_conn_pill("Live connected", True)
        if msg.get("annotations"):
            self.remote_panel.canvas.overlay.set_all_ops(msg["annotations"])
        if msg.get("whiteboard_ops"):
            self.whiteboard.canvas.load_ops(msg["whiteboard_ops"])
        if self.current_session:
            self.chat_panel.set_peer_status(self.current_session.get("student_display_name") or "Student", self.current_session.get("status") == "active")
            try:
                self.chat_panel.load_history(self.api.get_chat_history(self.current_session["id"]))
            except Exception:
                pass

    def _maybe_save_home_preview(self, jpeg_bytes: bytes) -> None:
        now = time.monotonic()
        if self._last_preview_saved > 0 and (now - self._last_preview_saved) < 10.0:
            return
        self._last_preview_saved = now
        sess = self.current_session or {}
        key = sess.get("access_code") or sess.get("id") or "student"
        self.device_home.save_device_preview(
            key=key,
            jpeg_bytes=jpeg_bytes,
            session_code=str(sess.get("access_code") or ""),
            student_name=str(sess.get("student_display_name") or ""),
        )

    def _on_ws_message(self, msg: dict) -> None:
        mtype = msg.get("type", "")
        if mtype == "screen_frame":
            if not self.isMinimized():
                self.remote_panel.display_frame_message(msg)
        elif mtype == "monitor_list":
            self.remote_panel.update_monitors(msg.get("monitors", []))
        elif mtype in ("connection_request", "session_approved", "session_rejected", "permissions_updated", "session_ended"):
            if msg.get("session"):
                self._set_active_session(msg["session"])
            if mtype == "session_approved":
                self.navigate("screen")
            elif mtype == "session_ended":
                self.ws.stop()
                self.chat_panel.set_peer_status("Class Chat", False)
        elif mtype == "annotation_op":
            self.remote_panel.canvas.overlay.add_remote_op(msg.get("op", {}))
        elif mtype == "annotation_undo":
            self.remote_panel.canvas.overlay.remove_remote_op(msg.get("op_id", ""))
        elif mtype == "annotation_clear":
            self.remote_panel.canvas.overlay.clear_all(emit_signal=False)
        elif mtype == "whiteboard_op":
            self.whiteboard.canvas.add_op(msg.get("op", {}), emit_signal=False)
        elif mtype == "whiteboard_undo":
            self.whiteboard.canvas.remove_op(msg.get("op_id", ""))
        elif mtype == "whiteboard_clear":
            self.whiteboard.canvas.clear_board()
        elif mtype == "code_demo":
            self.code_editor.receive_code_demo(msg)
        elif mtype == "chat_message":
            self.chat_panel.append_message(msg.get("message", {}))
        elif mtype == "file_available":
            self.file_panel.refresh_files()
        elif mtype == "control_denied":
            self._set_pill(self.remote_panel.control_badge, "Control: Denied/Paused", "dangerPill")

    def _on_wb_perm_toggle(self, allowed: bool) -> None:
        if self.current_session and self.api.access_token:
            try:
                self.api.update_permissions(self.current_session["id"], whiteboard_student_draw=allowed)
            except Exception:
                pass

    def _save_wb_snapshot(self, title: str, json_data: str) -> None:
        if self.current_session and self.api.access_token:
            try:
                self.api.create_snapshot(self.current_session["id"], "whiteboard", title, json_data)
            except Exception:
                pass

    def _end_session(self) -> None:
        if not self.current_session:
            return
        try:
            self._set_active_session(self.api.end_session(self.current_session["id"]))
        except Exception:
            pass
        self.ws.stop()
        self.chat_panel.set_peer_status("Class Chat", False)

    def _browse_downloads(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Choose Download Folder", self.download_in.text())
        if d:
            self.download_in.setText(d)

    def _save_settings(self) -> None:
        url = self.server_url_in.text().strip().rstrip("/")
        self.settings_store.settings.server_url = url
        self.settings_store.settings.theme = self.theme_box.currentText()
        self.settings_store.settings.download_dir = self.download_in.text().strip()
        self.settings_store.settings.auto_save_notes = self.autosave_cb.isChecked()
        self.settings_store.settings.auto_check_updates = self.updates_panel.auto_check_cb.isChecked()
        self.settings_store.save()
        self.api.set_server_url(url)
        self.auth_screen.server_in.setText(url)
        self._apply_theme(self.settings_store.settings.theme)
        QMessageBox.information(self, "Settings Saved", "Your preferences have been updated.")

    def _test_server(self) -> None:
        self.api.set_server_url(self.server_url_in.text().strip().rstrip("/"))
        try:
            h = self.api.health()
            QMessageBox.information(
                self, "Server Online",
                f"Connected successfully!\nStatus: {h.get('status')}\nVersion: {h.get('version')}\nTURN configured: {h.get('turn_configured')}",
            )
        except Exception as exc:
            QMessageBox.warning(self, "Connection Failed", str(exc))

    def closeEvent(self, event) -> None:
        self.ws.stop()
        super().closeEvent(event)
