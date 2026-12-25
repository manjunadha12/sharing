"""Studio Modern UI Auth Screen matching reference-images/02-student-studio.png.

Preserves ALL real authentication flows:
- Email & Password Sign In
- Google OAuth 2.0 browser flow (real backend polling)
- Email OTP 6-digit verification (real Gmail SMTP backend)
- Account Registration
- Student Quick Session Code join
- Offline Mode (local Notes, To-Do & Folders)
"""

from __future__ import annotations

import webbrowser
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from shared.api_client import APIClient, APIError
from shared.config import SettingsStore
from shared.constants import APP_VERSION
from shared.icons import INDIGO, make_google_icon, make_icon


def _make_label(text: str, role: str | None = None, wrap: bool = False) -> QLabel:
    lbl = QLabel(text)
    lbl.setTextFormat(Qt.TextFormat.PlainText)
    if role:
        lbl.setProperty("role", role)
    lbl.setWordWrap(wrap)
    return lbl


class ModernAuthScreen(QWidget):
    """Split-pane Studio Modern UI auth screen wired to real APIClient methods."""

    authenticated = Signal(dict)
    quick_guest_joined = Signal(dict)
    server_url_changed = Signal(str)

    def __init__(
        self,
        api: APIClient,
        settings_store: SettingsStore,
        role: str = "teacher",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("root")
        self.api = api
        self.settings_store = settings_store
        self.role = role
        self.app_name = "Teacher Studio" if role == "teacher" else "Student Studio"
        self._google_state = ""
        self._poll_attempts = 0

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(2000)
        self._poll_timer.timeout.connect(self._poll_google)

        self._build_ui()

    def _build_ui(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(32, 32, 32, 32)
        outer.setSpacing(24)

        # --- Left Indigo Hero Card ---
        hero = QFrame()
        hero.setObjectName("indigoCard")
        hero.setMinimumWidth(330)
        hl = QVBoxLayout(hero)
        hl.setContentsMargins(36, 40, 36, 40)
        hl.setSpacing(14)
        hl.addStretch()

        logo = QLabel()
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setPixmap(make_icon("cap", INDIGO, 96).pixmap(96, 96))
        hl.addWidget(logo)

        h_title = _make_label(self.app_name, "title")
        h_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hl.addWidget(h_title)

        h_desc = _make_label(
            "Live sessions, remote screen annotations, whiteboard, code editor, notes, to-do lists and folders.",
            "subhead",
            wrap=True,
        )
        h_desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hl.addWidget(h_desc)

        hl.addSpacing(14)
        for text, ic in [
            ("Dual-layer student consent & privacy", "shield"),
            ("Google Sign-In, Email OTP & JWT auth", "check"),
            ("Live pen annotations over VS Code", "pen"),
            ("Real-time shared notes & folders", "folder"),
        ]:
            row_w = QWidget()
            rl = QHBoxLayout(row_w)
            rl.setContentsMargins(16, 2, 16, 2)
            rl.setSpacing(10)
            il = QLabel()
            il.setPixmap(make_icon(ic, INDIGO, 17).pixmap(17, 17))
            rl.addWidget(il)
            rl.addWidget(_make_label(text, "subhead"), 1)
            hl.addWidget(row_w)

        hl.addStretch()
        ver = _make_label(f"Version {APP_VERSION}", "muted")
        ver.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hl.addWidget(ver)
        outer.addWidget(hero, 4)

        # --- Right Auth Card ---
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(36, 30, 36, 26)
        cl.setSpacing(12)
        cl.addStretch()

        cl.addWidget(_make_label(f"Sign In to {self.app_name}", "title"))
        cl.addWidget(_make_label("Choose your preferred sign-in method.", "muted"))

        self.tabs = QTabWidget()

        # Tab 0: Sign In (Email/Password + Google)
        p_login = QWidget()
        ll = QVBoxLayout(p_login)
        ll.setContentsMargins(18, 16, 18, 16)
        ll.setSpacing(9)
        ll.addWidget(_make_label("Email or username", "strong"))
        self.login_ident = QLineEdit(self.settings_store.settings.last_email)
        self.login_ident.setPlaceholderText("Enter your email or username")
        ll.addWidget(self.login_ident)

        ll.addWidget(_make_label("Password", "strong"))
        self.login_pass = QLineEdit()
        self.login_pass.setPlaceholderText("Enter your password")
        self.login_pass.setEchoMode(QLineEdit.EchoMode.Password)
        self.login_pass.returnPressed.connect(self._do_login)
        ll.addWidget(self.login_pass)

        login_btn = QPushButton("Sign In")
        login_btn.setProperty("variant", "primary")
        login_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        login_btn.clicked.connect(self._do_login)
        ll.addWidget(login_btn)

        or_row = QHBoxLayout()
        d1 = QFrame()
        d1.setFixedHeight(1)
        d1.setStyleSheet("background:#DDE1EB; border:none;")
        d2 = QFrame()
        d2.setFixedHeight(1)
        d2.setStyleSheet("background:#DDE1EB; border:none;")
        or_row.addWidget(d1, 1)
        or_row.addWidget(_make_label("  or  ", "muted"))
        or_row.addWidget(d2, 1)
        ll.addLayout(or_row)

        self.google_btn = QPushButton("  Sign in with Google")
        self.google_btn.setObjectName("GoogleBtn")
        self.google_btn.setIcon(make_google_icon(18))
        self.google_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.google_btn.clicked.connect(self._start_google_login)
        ll.addWidget(self.google_btn)
        self.tabs.addTab(p_login, "Sign In")

        # Tab 1: Email OTP
        p_otp = QWidget()
        ol = QVBoxLayout(p_otp)
        ol.setContentsMargins(18, 16, 18, 16)
        ol.setSpacing(9)
        ol.addWidget(_make_label("Email address", "strong"))
        self.otp_email = QLineEdit(self.settings_store.settings.last_email)
        self.otp_email.setPlaceholderText("Enter your email address")
        ol.addWidget(self.otp_email)

        send_otp_btn = QPushButton("Send 6-digit OTP")
        send_otp_btn.clicked.connect(self._do_send_otp)
        ol.addWidget(send_otp_btn)

        ol.addWidget(_make_label("Verification code", "strong"))
        self.otp_code = QLineEdit()
        self.otp_code.setPlaceholderText("6-digit verification code")
        self.otp_code.setMaxLength(6)
        self.otp_code.setValidator(QIntValidator(0, 999999, self.otp_code))
        ol.addWidget(self.otp_code)

        verify_otp_btn = QPushButton("Verify OTP && Sign In")
        verify_otp_btn.setProperty("variant", "primary")
        verify_otp_btn.clicked.connect(self._do_verify_otp)
        ol.addWidget(verify_otp_btn)
        ol.addStretch()
        self.tabs.addTab(p_otp, "Email OTP")

        # Tab 2: Register
        p_reg = QWidget()
        rl = QVBoxLayout(p_reg)
        rl.setContentsMargins(18, 14, 18, 14)
        rl.setSpacing(8)
        self.reg_name = QLineEdit()
        self.reg_name.setPlaceholderText("Full name")
        self.reg_email = QLineEdit()
        self.reg_email.setPlaceholderText("Email address")
        self.reg_user = QLineEdit()
        self.reg_user.setPlaceholderText("Username (letters, numbers, _ . -)")
        self.reg_pass = QLineEdit()
        self.reg_pass.setPlaceholderText("Password (min 8 characters)")
        self.reg_pass.setEchoMode(QLineEdit.EchoMode.Password)
        reg_btn = QPushButton(f"Create {self.role.title()} Account")
        reg_btn.setProperty("variant", "primary")
        reg_btn.clicked.connect(self._do_register)
        for w in (self.reg_name, self.reg_email, self.reg_user, self.reg_pass, reg_btn):
            rl.addWidget(w)
        self.tabs.addTab(p_reg, "Register")

        # Tab 3: Student Session Code (Student only)
        if self.role == "student":
            p_guest = QWidget()
            gl = QVBoxLayout(p_guest)
            gl.setContentsMargins(18, 16, 18, 16)
            gl.setSpacing(9)
            gl.addWidget(_make_label("Your name", "strong"))
            self.guest_name = QLineEdit(self.settings_store.settings.last_display_name)
            self.guest_name.setPlaceholderText("Enter your display name")
            gl.addWidget(self.guest_name)
            gl.addWidget(_make_label("Session code", "strong"))
            self.guest_code = QLineEdit()
            self.guest_code.setPlaceholderText("Enter session code (e.g., XXXX-XXXX)")
            gl.addWidget(self.guest_code)
            guest_btn = QPushButton("Join session  →")
            guest_btn.setProperty("variant", "primary")
            guest_btn.clicked.connect(self._do_guest_join)
            gl.addWidget(guest_btn)
            gl.addStretch()
            self.tabs.addTab(p_guest, "Session code")

        cl.addWidget(self.tabs)

        # Offline + compact Server URL row
        bottom_row = QHBoxLayout()
        offline_btn = QPushButton("Continue offline (local notes, to-do && folders)")
        offline_btn.setProperty("variant", "link")
        offline_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        offline_btn.clicked.connect(self._continue_offline)
        bottom_row.addWidget(offline_btn)
        bottom_row.addStretch()
        cl.addLayout(bottom_row)

        srv_widget = QWidget()
        srv_row = QHBoxLayout(srv_widget)
        srv_row.setContentsMargins(0, 0, 0, 0)
        srv_row.addWidget(_make_label("Server:", "muted"))
        self.server_in = QLineEdit(self.settings_store.settings.server_url)
        self.server_in.setPlaceholderText("https://remote-coding-teaching-studio-api-production.up.railway.app")
        save_srv = QPushButton("Set")
        save_srv.clicked.connect(self._save_server)
        srv_row.addWidget(self.server_in, 1)
        srv_row.addWidget(save_srv)
        srv_widget.setVisible(False)
        cl.addWidget(srv_widget)

        self.status_lbl = _make_label("", "muted", wrap=True)
        cl.addWidget(self.status_lbl)
        cl.addStretch()

        outer.addWidget(card, 5)

    def _save_server(self) -> None:
        url = self.server_in.text().strip().rstrip("/")
        if not url:
            return
        self.settings_store.settings.server_url = url
        self.settings_store.save()
        self.api.set_server_url(url)
        self.server_url_changed.emit(url)

    def _do_send_otp(self) -> None:
        self._save_server()
        email = self.otp_email.text().strip()
        if not email:
            QMessageBox.warning(self, "Missing Email", "Please enter your email address first.")
            return
        try:
            self.api.request_otp(email, role=self.role)
            self.status_lbl.setText(f"6-digit OTP sent to {email}. Check your inbox.")
            QMessageBox.information(self, "OTP Sent", f"A 6-digit verification code was sent to:\n{email}")
        except APIError as exc:
            self.status_lbl.setText(str(exc))
            QMessageBox.warning(self, "OTP Error", str(exc))

    def _do_verify_otp(self) -> None:
        self._save_server()
        email = self.otp_email.text().strip()
        code = self.otp_code.text().strip()
        if not email or not code:
            QMessageBox.warning(self, "Missing Info", "Enter both your email and the 6-digit OTP code.")
            return
        try:
            data = self.api.verify_otp(email, code, role=self.role)
            user = data["user"]
            self.settings_store.settings.last_email = user.get("email", "")
            self.settings_store.save()
            self.authenticated.emit(user)
        except APIError as exc:
            self.status_lbl.setText(str(exc))
            QMessageBox.warning(self, "Verification Failed", str(exc))

    def _start_google_login(self) -> None:
        self._save_server()
        try:
            data = self.api.google_start(role=self.role)
            self._google_state = data["state"]
            self._poll_attempts = 0
            webbrowser.open(data["auth_url"])
            self.status_lbl.setText("Browser opened — complete Google Sign-In to continue.")
            self.google_btn.setEnabled(False)
            self._poll_timer.start()
        except APIError as exc:
            QMessageBox.information(self, "Google Sign-In", str(exc))

    def _poll_google(self) -> None:
        self._poll_attempts += 1
        if self._poll_attempts > 90:
            self._poll_timer.stop()
            self.google_btn.setEnabled(True)
            self.status_lbl.setText("Google sign-in timed out. Please try again.")
            return
        try:
            res = self.api.google_poll(self._google_state)
            st = res.get("status")
            if st == "complete":
                self._poll_timer.stop()
                self.google_btn.setEnabled(True)
                user = self.api.current_user or {}
                self.settings_store.settings.last_email = user.get("email", "")
                self.settings_store.save()
                self.authenticated.emit(user)
            elif st == "failed":
                self._poll_timer.stop()
                self.google_btn.setEnabled(True)
                self.status_lbl.setText(f"Google sign-in failed: {res.get('error', '')}")
        except Exception:
            pass

    def _do_login(self) -> None:
        self._save_server()
        ident = self.login_ident.text().strip()
        pw = self.login_pass.text()
        if not ident or not pw:
            self.status_lbl.setText("Please enter your email/username and password.")
            return
        try:
            data = self.api.login(ident, pw)
            user = data["user"]
            if self.role == "teacher" and user.get("role") != "teacher":
                self.api.clear_auth()
                QMessageBox.warning(self, "Wrong Account Role", "Please sign in with a Teacher account.")
                return
            self.settings_store.settings.last_email = user["email"]
            self.settings_store.save()
            self.authenticated.emit(user)
        except APIError as exc:
            self.status_lbl.setText(str(exc))
            QMessageBox.warning(self, "Sign In Failed", str(exc))

    def _do_register(self) -> None:
        self._save_server()
        try:
            data = self.api.register(
                email=self.reg_email.text().strip(),
                username=self.reg_user.text().strip(),
                display_name=self.reg_name.text().strip(),
                password=self.reg_pass.text(),
                role=self.role,
            )
            user = data["user"]
            pid = user.get("profile_id", "")
            self.settings_store.settings.last_email = user["email"]
            if pid:
                self.settings_store.settings.profile_id = pid
                if self.role == "student":
                    self.settings_store.settings.student_folder_code = pid
            self.settings_store.save()
            if pid:
                QMessageBox.information(
                    self,
                    "Account Created!",
                    f"Welcome, {user.get('display_name', '')}!\n\n"
                    f"Your Unique Profile ID is:\n\n    {pid}\n\n"
                    f"We have also sent this ID to {user['email']}.\n"
                    "You can view or copy it anytime in your Profile & Settings.",
                )
            self.authenticated.emit(user)
        except APIError as exc:
            self.status_lbl.setText(str(exc))
            QMessageBox.warning(self, "Registration Failed", str(exc))

    def _do_guest_join(self) -> None:
        self._save_server()
        name = self.guest_name.text().strip()
        code = self.guest_code.text().strip().upper()
        if not name or not code:
            QMessageBox.warning(self, "Missing Info", "Enter both your name and the session code.")
            return
        try:
            data = self.api.guest_join_session(code, name)
            self.settings_store.settings.last_display_name = name
            self.settings_store.save()
            self.quick_guest_joined.emit(data["session"])
        except APIError as exc:
            QMessageBox.warning(self, "Join Failed", str(exc))

    def _continue_offline(self) -> None:
        offline_user = {
            "id": "offline",
            "display_name": self.settings_store.settings.last_display_name
            or ("Teacher" if self.role == "teacher" else "Student"),
            "email": "offline@local",
            "role": self.role,
            "auth_provider": "offline",
        }
        self.authenticated.emit(offline_user)
