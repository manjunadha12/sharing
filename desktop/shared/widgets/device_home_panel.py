"""Remote-device Home dashboard modeled after the user's reference screenshot.

Shows ONLY real saved student devices (stored locally in %APPDATA%/RemoteCodingStudio)
and real backend sessions — never hardcoded placeholder devices or fake IP addresses.
Connecting always launches a permission-based session requiring explicit student approval.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from shared.config import get_app_data_dir, get_local_snapshots_dir
from shared.widgets.flow_layout import FlowLayout


def _paint_monitor_badge(size: int = 64) -> QPixmap:
    """Paint the clean blue Windows-style monitor icon for the Add Remote Device card."""
    scale = 2
    pm = QPixmap(size * scale, size * scale)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    s = float(size * scale)

    # Outer monitor body
    body = QRectF(s * 0.14, s * 0.16, s * 0.72, s * 0.50)
    p.setBrush(QColor("#E6EBF5"))
    p.setPen(QPen(QColor("#B9C4D8"), s * 0.02))
    p.drawRoundedRect(body, s * 0.06, s * 0.06)

    # Screen gradient (clean blue/indigo)
    scr = body.adjusted(s * 0.05, s * 0.05, -s * 0.05, -s * 0.05)
    grad = QLinearGradient(scr.topLeft(), scr.bottomRight())
    grad.setColorAt(0.0, QColor("#38BDF8"))
    grad.setColorAt(0.55, QColor("#3B82F6"))
    grad.setColorAt(1.0, QColor("#5545E8"))
    p.setBrush(grad)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(scr, s * 0.03, s * 0.03)

    # Crisp 4-pane window mark inside the screen
    p.setBrush(QColor(255, 255, 255, 230))
    cx, cy = scr.center().x(), scr.center().y()
    gw, gh, gap = scr.width() * 0.22, scr.height() * 0.22, scr.width() * 0.04
    for dx in (-1, 1):
        for dy in (-1, 1):
            rx = cx + (gap * 0.5 if dx > 0 else -(gw + gap * 0.5))
            ry = cy + (gap * 0.5 if dy > 0 else -(gh + gap * 0.5))
            p.drawRect(QRectF(rx, ry, gw, gh))

    # Monitor stand + base
    p.setBrush(QColor("#94A3B8"))
    p.drawRect(QRectF(s * 0.44, s * 0.66, s * 0.12, s * 0.12))
    base = QPainterPath()
    base.addRoundedRect(QRectF(s * 0.31, s * 0.78, s * 0.38, s * 0.06), s * 0.03, s * 0.03)
    p.setBrush(QColor("#2563EB"))
    p.drawPath(base)
    p.end()

    pm.setDevicePixelRatio(scale)
    return pm


def _paint_preview_placeholder(width: int = 264, height: int = 128, status: str = "offline") -> QPixmap:
    """Clean neutral preview canvas when no permitted screenshot thumbnail exists yet."""
    scale = 2
    pm = QPixmap(width * scale, height * scale)
    pm.fill(QColor("#20222C" if status == "active" else "#ECEFF5"))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    w, h = float(width * scale), float(height * scale)

    # Subtle centered monitor wireframe
    fg = QColor("#CFD7ED") if status == "active" else QColor("#94A3B8")
    p.setPen(QPen(fg, 3.0))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(w * 0.40, h * 0.24, w * 0.20, h * 0.34), 10, 10)
    p.drawLine(QPointF(w * 0.50, h * 0.58), QPointF(w * 0.50, h * 0.68))
    p.drawLine(QPointF(w * 0.44, h * 0.68), QPointF(w * 0.56, h * 0.68))

    p.setPen(fg)
    f = p.font()
    f.setPointSize(16)
    p.setFont(f)
    label = "Session live — click Open" if status == "active" else "No preview captured yet"
    p.drawText(QRectF(0, h * 0.72, w, h * 0.20), Qt.AlignmentFlag.AlignCenter, label)
    p.end()
    pm.setDevicePixelRatio(scale)
    return pm


def _paint_grip_dots(size: int = 14) -> QPixmap:
    scale = 2
    pm = QPixmap(size * scale, size * scale)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setBrush(QColor("#94A3B8"))
    p.setPen(Qt.PenStyle.NoPen)
    r = 1.6 * scale
    for gx in (4, 9):
        for gy in (3, 7, 11):
            p.drawEllipse(QPointF(gx * scale, gy * scale), r, r)
    p.end()
    pm.setDevicePixelRatio(scale)
    return pm


def _format_code(code: str) -> str:
    clean = "".join(ch for ch in str(code).upper() if ch.isalnum())
    if not clean:
        return "— — —"
    return " ".join(clean[i : i + 3] for i in range(0, min(len(clean), 9), 3))


def _format_last_active(raw: str) -> str:
    if not raw:
        return "Not connected yet"
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        now = datetime.now(dt.tzinfo)
        if dt.date() == now.date():
            return f"Today, {dt.strftime('%H:%M:%S')}"
        return dt.strftime("%d %b %Y, %H:%M")
    except Exception:
        return str(raw)[:19].replace("T", " ")


class _DeviceCard(QFrame):
    """Single clean white remote student device card matching the user's screenshot."""

    action_clicked = Signal(dict)
    favorite_toggled = Signal(str, bool)
    group_changed = Signal(str, str)
    rename_requested = Signal(str)
    delete_requested = Signal(str)

    def __init__(self, entry: dict, groups: list[str], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.entry = entry
        self.setObjectName("card")
        self.setFixedSize(296, 338)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.setSpacing(8)

        # Header row: grip | status dot + text | star | more menu
        hdr = QHBoxLayout()
        hdr.setSpacing(6)
        grip = QLabel()
        grip.setPixmap(_paint_grip_dots(14))
        hdr.addWidget(grip)

        status = str(entry.get("status", "offline")).lower()
        dot = QLabel("●")
        dot_color = "#10B981" if status == "active" else ("#5545E8" if status == "waiting" else "#9CA3AF")
        dot.setStyleSheet(f"color:{dot_color}; font-size:12px; background:transparent;")
        hdr.addWidget(dot)

        status_text = "Online" if status == "active" else ("Waiting" if status == "waiting" else "Offline")
        st_lbl = QLabel(status_text)
        st_lbl.setStyleSheet("font-size:12px; font-weight:600; color:#4B5563; background:transparent;")
        hdr.addWidget(st_lbl)
        hdr.addStretch()

        fav = bool(entry.get("favorite", False))
        star_btn = QPushButton("★" if fav else "☆")
        star_btn.setFixedSize(28, 28)
        star_btn.setToolTip("Toggle favorite")
        star_btn.setStyleSheet(
            f"border:0; background:transparent; font-size:16px; padding:0; color:{'#F59E0B' if fav else '#94A3B8'};"
        )
        star_btn.clicked.connect(lambda: self.favorite_toggled.emit(str(entry["id"]), not fav))
        hdr.addWidget(star_btn)

        more_btn = QPushButton("⋮")
        more_btn.setFixedSize(26, 28)
        more_btn.setToolTip("Device options")
        more_btn.setStyleSheet("border:0; background:transparent; font-size:16px; font-weight:700; padding:0; color:#64748B;")
        more_btn.clicked.connect(self._show_menu)
        hdr.addWidget(more_btn)
        lay.addLayout(hdr)

        # Preview area
        prev = QLabel()
        prev.setFixedSize(268, 128)
        prev.setAlignment(Qt.AlignmentFlag.AlignCenter)
        prev.setStyleSheet("border:1px solid rgba(255,255,255,0.75); border-radius:10px; background:rgba(255,255,255,0.35);")
        thumb_path = entry.get("thumbnail_path", "")
        if thumb_path and Path(thumb_path).exists():
            pm = QPixmap(thumb_path).scaled(268, 128, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
            prev.setPixmap(pm)
        else:
            prev.setPixmap(_paint_preview_placeholder(268, 128, status))
        lay.addWidget(prev)

        # Name + code row
        trow = QHBoxLayout()
        trow.setSpacing(6)
        name_lbl = QLabel(str(entry.get("name", "Student Laptop")))
        name_lbl.setStyleSheet("font-size:14px; font-weight:700; color:#181B29; background:transparent;")
        name_lbl.setToolTip(str(entry.get("name", "")))
        code_lbl = QLabel(_format_code(entry.get("code", "")))
        code_lbl.setStyleSheet("font-family:'Consolas', monospace; font-size:12px; color:#8C93A4; background:transparent;")
        trow.addWidget(name_lbl, 1)
        trow.addWidget(code_lbl)
        lay.addLayout(trow)

        # Group row
        grow = QHBoxLayout()
        grow.setSpacing(4)
        grp_btn = QPushButton(f"📁  {entry.get('group') or 'No group'}  ▾")
        grp_btn.setStyleSheet(
            "QPushButton { border:0; background:transparent; color:#64748B; font-size:12px; font-weight:500; padding:1px 2px; text-align:left; }"
            "QPushButton:hover { color:#5545E8; }"
        )
        grp_btn.clicked.connect(lambda: self._pick_group(grp_btn, groups))
        grow.addWidget(grp_btn)
        grow.addStretch()
        lay.addLayout(grow)

        # Metadata (real session status + last active timestamp only — no fake IPs)
        info_text = str(entry.get("subtitle") or ("Remote access requires student approval" if status != "active" else "Live session connected"))
        info_lbl = QLabel(info_text)
        info_lbl.setStyleSheet("font-size:11px; color:#686E80; background:transparent;")
        lay.addWidget(info_lbl)

        active_lbl = QLabel(f"Was active:  {_format_last_active(str(entry.get('last_active', '')))}")
        active_lbl.setStyleSheet("font-size:11px; color:#686E80; background:transparent;")
        lay.addWidget(active_lbl)

        lay.addStretch()

        # Primary action button (permission-based connect — never silent/unattended wake)
        btn_text = "Open Live Session" if status == "active" else "Connect Student"
        act = QPushButton(btn_text)
        if status == "active":
            act.setProperty("variant", "primary")
        else:
            act.setStyleSheet(
                "QPushButton { background:rgba(255,255,255,0.65); color:#3730A3; border:1px solid rgba(99,102,241,0.45); border-radius:10px; padding:8px; font-weight:600; }"
                "QPushButton:hover { background:rgba(255,255,255,0.90); border-color:#4F46E5; }"
            )
        act.clicked.connect(lambda: self.action_clicked.emit(self.entry))
        lay.addWidget(act)

    def _pick_group(self, anchor: QPushButton, groups: list[str]) -> None:
        menu = QMenu(self)
        for g in ["No group"] + [x for x in groups if x and x != "No group"]:
            act = menu.addAction(g)
            act.triggered.connect(lambda _c, grp=g: self.group_changed.emit(str(self.entry["id"]), "" if grp == "No group" else grp))
        menu.addSeparator()
        new_act = menu.addAction("+ New group…")
        new_act.triggered.connect(self._create_group)
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def _create_group(self) -> None:
        name, ok = QInputDialog.getText(self, "New Group", "Group name:")
        if ok and name.strip():
            self.group_changed.emit(str(self.entry["id"]), name.strip())

    def _show_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction("Connect / Start Session").triggered.connect(lambda: self.action_clicked.emit(self.entry))
        menu.addAction("Rename").triggered.connect(lambda: self.rename_requested.emit(str(self.entry["id"])))
        if self.entry.get("source") == "saved":
            menu.addSeparator()
            menu.addAction("Remove from Home").triggered.connect(lambda: self.delete_requested.emit(str(self.entry["id"])))
        menu.exec(self.cursor().pos())


class _AddDeviceCard(QFrame):
    """Exact right-side 'Add Remote Device' CTA card from the user's screenshot."""

    add_clicked = Signal()
    download_clicked = Signal()
    how_it_works_clicked = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.setFixedSize(296, 338)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 30, 24, 22)
        lay.setSpacing(10)
        lay.addStretch()

        icon_lbl = QLabel()
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setPixmap(_paint_monitor_badge(64))
        lay.addWidget(icon_lbl)

        lay.addSpacing(4)
        title = QLabel("Add Remote Device")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size:15px; font-weight:700; color:#181B29; background:transparent;")
        lay.addWidget(title)

        desc = QLabel("Install Student Studio on your student's laptop and connect with their permission.")
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc.setWordWrap(True)
        desc.setStyleSheet("font-size:12px; color:#555D70; background:transparent;")
        lay.addWidget(desc)

        lay.addSpacing(6)
        dl_btn = QPushButton("Download")
        dl_btn.setMinimumWidth(120)
        dl_btn.setStyleSheet(
            "QPushButton { background:rgba(255,255,255,0.68); color:#3730A3; border:1px solid rgba(99,102,241,0.48); border-radius:10px; padding:8px 20px; font-weight:600; }"
            "QPushButton:hover { background:rgba(255,255,255,0.92); border-color:#4F46E5; }"
        )
        dl_btn.clicked.connect(self.download_clicked.emit)
        btn_wrap = QHBoxLayout()
        btn_wrap.addStretch()
        btn_wrap.addWidget(dl_btn)
        btn_wrap.addStretch()
        lay.addLayout(btn_wrap)

        new_sess_btn = QPushButton("+ Add student device / code")
        new_sess_btn.setProperty("variant", "link")
        new_sess_btn.clicked.connect(self.add_clicked.emit)
        lay.addWidget(new_sess_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        lay.addStretch()
        how_btn = QPushButton("▶  How It Works?")
        how_btn.setStyleSheet(
            "QPushButton { border:0; background:transparent; color:#64748B; font-size:12px; font-weight:500; padding:4px; }"
            "QPushButton:hover { color:#5545E8; }"
        )
        how_btn.clicked.connect(self.how_it_works_clicked.emit)
        lay.addWidget(how_btn, alignment=Qt.AlignmentFlag.AlignCenter)


class DeviceHomePanel(QWidget):
    """Searchable Remote Device / Student Sessions grid for Teacher Studio Home."""

    create_session_requested = Signal(str)  # session title
    open_session_requested = Signal()
    refresh_requested = Signal()
    download_student_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._store_path = get_app_data_dir() / "teacher_devices.json"
        self._saved_devices: list[dict] = []
        self._sessions: list[dict] = []
        self._status_filter = "all"  # all | active | offline
        self._view_mode = "grid"  # grid | list
        self._load_local()
        self._build_ui()
        self._render()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        # Toolbar matching screenshot top bar
        tbar = QFrame()
        tbar.setObjectName("card")
        tl = FlowLayout(tbar, margin=10, h_spacing=8, v_spacing=6)

        self.search_in = QLineEdit()
        self.search_in.setPlaceholderText("Search by code, name, group, or status…")
        self.search_in.setMinimumWidth(220)
        self.search_in.setMaximumWidth(340)
        self.search_in.textChanged.connect(self._render)
        tl.addWidget(self.search_in)

        ref_btn = QPushButton("↻")
        ref_btn.setToolTip("Refresh sessions & devices")
        ref_btn.setFixedWidth(36)
        ref_btn.clicked.connect(self.refresh_requested.emit)
        tl.addWidget(ref_btn)

        self.status_btn = QPushButton("● All")
        self.status_btn.setToolTip("Cycle status filter: All / Online / Offline")
        self.status_btn.clicked.connect(self._cycle_status_filter)
        tl.addWidget(self.status_btn)

        self.group_box = QComboBox()
        self.group_box.addItem("Group: All", "all")
        self.group_box.currentIndexChanged.connect(self._render)
        tl.addWidget(self.group_box)

        self.owner_box = QComboBox()
        self.owner_box.addItem("Source: All", "all")
        self.owner_box.addItem("Saved Devices", "saved")
        self.owner_box.addItem("Sessions", "session")
        self.owner_box.currentIndexChanged.connect(self._render)
        tl.addWidget(self.owner_box)

        self.grid_btn = QPushButton("⊞")
        self.grid_btn.setCheckable(True)
        self.grid_btn.setChecked(True)
        self.grid_btn.setFixedWidth(36)
        self.grid_btn.setProperty("variant", "tool")
        self.grid_btn.setToolTip("Grid view")
        self.grid_btn.clicked.connect(lambda: self._set_view("grid"))
        tl.addWidget(self.grid_btn)

        self.list_btn = QPushButton("≡")
        self.list_btn.setCheckable(True)
        self.list_btn.setFixedWidth(36)
        self.list_btn.setProperty("variant", "tool")
        self.list_btn.setToolTip("List view")
        self.list_btn.clicked.connect(lambda: self._set_view("list"))
        tl.addWidget(self.list_btn)

        add_top = QPushButton("+ New session")
        add_top.setProperty("variant", "primary")
        add_top.clicked.connect(lambda: self.create_session_requested.emit("Coding Lesson"))
        tl.addWidget(add_top)

        root.addWidget(tbar)

        # Stacked Grid / List view
        self.view_stack = QStackedWidget()

        self.grid_wrap = QWidget()
        self.grid_flow = FlowLayout(self.grid_wrap, margin=2, h_spacing=16, v_spacing=16)
        self.view_stack.addWidget(self.grid_wrap)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Status", "Device / Student", "Code", "Group", "Last active"])
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.doubleClicked.connect(lambda: self.open_session_requested.emit())
        self.table.setMinimumHeight(280)
        self.view_stack.addWidget(self.table)

        root.addWidget(self.view_stack)

        # Bottom pagination / summary bar matching screenshot
        foot = QFrame()
        foot.setObjectName("DeviceFooter")
        foot.setStyleSheet(
            "QFrame#DeviceFooter { background:transparent; border:none; border-top:1px solid rgba(255,255,255,0.75); }"
            "QFrame#DeviceFooter QLabel { border:none; background:transparent; }"
        )
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(4, 8, 4, 2)
        self.count_lbl = QLabel("0 of 0")
        self.count_lbl.setProperty("role", "muted")
        fl.addWidget(self.count_lbl)
        fl.addStretch()
        fl.addWidget(QLabel("by:"))
        self.page_size_box = QComboBox()
        self.page_size_box.addItems(["10", "20", "50"])
        self.page_size_box.setCurrentText("20")
        self.page_size_box.currentIndexChanged.connect(self._render)
        self.page_size_box.setFixedWidth(72)
        fl.addWidget(self.page_size_box)
        root.addWidget(foot)

    def save_device_preview(self, key: str, jpeg_bytes: bytes, session_code: str = "", student_name: str = "") -> None:
        """Persist a compact preview thumbnail for a saved device or session and refresh Home cards."""
        if not jpeg_bytes:
            return
        safe_key = "".join(c for c in str(key or session_code or "student").upper() if c.isalnum() or c in "-_")[:32] or "student"
        out_path = get_local_snapshots_dir() / f"preview_{safe_key}.jpg"
        try:
            out_path.write_bytes(jpeg_bytes)
        except Exception:
            return
        updated = False
        code_up = str(session_code or "").upper()
        for d in self._saved_devices:
            dc = str(d.get("code", "")).upper()
            dn = str(d.get("name", "")).strip().lower()
            if (code_up and dc == code_up) or (student_name and dn == student_name.strip().lower()) or (safe_key and dc == safe_key):
                d["thumbnail_path"] = str(out_path)
                d["last_active"] = datetime.now().isoformat()
                updated = True
        if updated:
            self._save_devices()
        # Remember latest preview for session cards too
        if not hasattr(self, "_session_thumbs"):
            self._session_thumbs: dict[str, str] = {}
        for k in (code_up, str(key or "").upper()):
            if k:
                self._session_thumbs[k] = str(out_path)
        if student_name:
            self._session_thumbs[student_name.strip().lower()] = str(out_path)
        if self.isVisible():
            self._render()

    def set_sessions(self, sessions: list[dict], active_session: Optional[dict] = None) -> None:
        self._sessions = list(sessions)
        if active_session and not any(s.get("id") == active_session.get("id") for s in self._sessions):
            self._sessions.insert(0, active_session)
        self._sync_groups()
        self._render()

    def _all_entries(self) -> list[dict]:
        merged: list[dict] = []
        seen_codes: set[str] = set()
        for d in self._saved_devices:
            c = str(d.get("code", "")).upper()
            if c:
                seen_codes.add(c)
            merged.append({**d, "source": "saved"})
        for s in self._sessions:
            code = str(s.get("access_code", "")).upper()
            if code and code in seen_codes:
                continue
            thumbs = getattr(self, "_session_thumbs", {})
            sid_key = str(s.get("id", "")).upper()
            sname_key = str(s.get("student_display_name") or "").strip().lower()
            thumb_path = thumbs.get(code) or thumbs.get(sid_key) or thumbs.get(sname_key) or ""
            if not thumb_path:
                cand = get_local_snapshots_dir() / f"preview_{code or sid_key}.jpg"
                if cand.exists():
                    thumb_path = str(cand)
            merged.append(
                {
                    "id": f"sess:{s.get('id', '')}",
                    "name": s.get("student_display_name") or s.get("title") or "Teaching Session",
                    "code": code,
                    "group": s.get("group", ""),
                    "status": str(s.get("status", "offline")).lower(),
                    "last_active": s.get("updated_at") or s.get("created_at") or "",
                    "favorite": False,
                    "thumbnail_path": thumb_path,
                    "subtitle": f"Session: {s.get('title', 'Coding Lesson')}",
                    "source": "session",
                }
            )
        # Favorites first, then online/waiting, then offline
        order = {"active": 0, "waiting": 1, "offline": 2, "ended": 3, "rejected": 4}
        merged.sort(key=lambda x: (0 if x.get("favorite") else 1, order.get(str(x.get("status", "offline")).lower(), 5)))
        return merged

    def _all_groups(self) -> list[str]:
        grps = sorted({str(e.get("group", "")).strip() for e in self._all_entries() if str(e.get("group", "")).strip()})
        return grps

    def _sync_groups(self) -> None:
        cur = self.group_box.currentData()
        self.group_box.blockSignals(True)
        self.group_box.clear()
        self.group_box.addItem("Group: All", "all")
        self.group_box.addItem("No group", "")
        for g in self._all_groups():
            self.group_box.addItem(g, g)
        idx = self.group_box.findData(cur)
        self.group_box.setCurrentIndex(idx if idx >= 0 else 0)
        self.group_box.blockSignals(False)

    def _cycle_status_filter(self) -> None:
        nxt = {"all": "active", "active": "offline", "offline": "all"}[self._status_filter]
        self._status_filter = nxt
        labels = {"all": "● All", "active": "● Online", "offline": "● Offline"}
        colors = {"all": "#4B5563", "active": "#067B55", "offline": "#636A7B"}
        self.status_btn.setText(labels[nxt])
        self.status_btn.setStyleSheet(f"color:{colors[nxt]}; font-weight:600;")
        self._render()

    def _set_view(self, mode: str) -> None:
        self._view_mode = mode
        self.grid_btn.setChecked(mode == "grid")
        self.list_btn.setChecked(mode == "list")
        self.view_stack.setCurrentWidget(self.grid_wrap if mode == "grid" else self.table)
        self._render()

    def _filtered_entries(self) -> list[dict]:
        q = self.search_in.text().strip().lower()
        grp_flt = self.group_box.currentData()
        src_flt = self.owner_box.currentData()
        out = []
        for e in self._all_entries():
            st = str(e.get("status", "offline")).lower()
            if self._status_filter == "active" and st != "active":
                continue
            if self._status_filter == "offline" and st == "active":
                continue
            if grp_flt != "all" and str(e.get("group", "")) != str(grp_flt):
                continue
            if src_flt != "all" and e.get("source") != src_flt:
                continue
            hay = f"{e.get('name', '')} {e.get('code', '')} {e.get('group', '')} {e.get('status', '')} {e.get('subtitle', '')}".lower()
            if q and q not in hay:
                continue
            out.append(e)
        return out

    def _clear_flow(self) -> None:
        while self.grid_flow.count():
            it = self.grid_flow.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _render(self) -> None:
        entries = self._filtered_entries()
        limit = int(self.page_size_box.currentText() or 20)
        shown = entries[:limit]
        groups = self._all_groups()

        # Grid view
        self._clear_flow()
        for e in shown:
            card = _DeviceCard(e, groups)
            card.action_clicked.connect(self._on_card_action)
            card.favorite_toggled.connect(self._on_favorite)
            card.group_changed.connect(self._on_group_changed)
            card.rename_requested.connect(self._on_rename)
            card.delete_requested.connect(self._on_delete)
            self.grid_flow.addWidget(card)

        add_card = _AddDeviceCard()
        add_card.add_clicked.connect(self._add_saved_device)
        add_card.download_clicked.connect(self.download_student_requested.emit)
        add_card.how_it_works_clicked.connect(self._show_how_it_works)
        self.grid_flow.addWidget(add_card)

        # List view
        self.table.setRowCount(0)
        for e in shown:
            r = self.table.rowCount()
            self.table.insertRow(r)
            st = str(e.get("status", "offline")).capitalize()
            self.table.setItem(r, 0, QTableWidgetItem(st))
            self.table.setItem(r, 1, QTableWidgetItem(str(e.get("name", "Student Laptop"))))
            self.table.setItem(r, 2, QTableWidgetItem(_format_code(e.get("code", ""))))
            self.table.setItem(r, 3, QTableWidgetItem(e.get("group") or "No group"))
            self.table.setItem(r, 4, QTableWidgetItem(_format_last_active(str(e.get("last_active", "")))))

        total = len(entries)
        self.count_lbl.setText(f"1 ... {len(shown)} of {total}" if total else "0 of 0")

    def _on_card_action(self, entry: dict) -> None:
        if entry.get("status") == "active":
            self.open_session_requested.emit()
        else:
            title = f"Lesson with {entry.get('name', 'Student')}"
            self.create_session_requested.emit(title)

    def _add_saved_device(self) -> None:
        name, ok = QInputDialog.getText(self, "Add Student Device", "Student or laptop label (e.g., Priya's Laptop):")
        if not ok or not name.strip():
            return
        grp, _ = QInputDialog.getText(self, "Group (Optional)", "Group name (leave blank for 'No group'):")
        dev = {
            "id": uuid.uuid4().hex[:10],
            "name": name.strip(),
            "code": "",
            "group": grp.strip(),
            "status": "offline",
            "last_active": "",
            "favorite": False,
            "subtitle": "Saved student device • requires consent",
        }
        self._saved_devices.insert(0, dev)
        self._save_local()
        self._sync_groups()
        self._render()

    def _on_favorite(self, entry_id: str, fav: bool) -> None:
        for d in self._saved_devices:
            if d["id"] == entry_id:
                d["favorite"] = fav
                self._save_local()
                self._render()
                return
        # If it was a session row, save a lightweight pinned device card locally
        for s in self._sessions:
            if f"sess:{s.get('id', '')}" == entry_id:
                self._saved_devices.insert(
                    0,
                    {
                        "id": uuid.uuid4().hex[:10],
                        "name": s.get("student_display_name") or s.get("title") or "Student Laptop",
                        "code": str(s.get("access_code", "")).upper(),
                        "group": "",
                        "status": str(s.get("status", "offline")).lower(),
                        "last_active": s.get("updated_at") or s.get("created_at") or "",
                        "favorite": True,
                        "subtitle": f"Pinned from session: {s.get('title', '')}",
                    },
                )
                self._save_local()
                self._render()
                return

    def _on_group_changed(self, entry_id: str, grp: str) -> None:
        for d in self._saved_devices:
            if d["id"] == entry_id:
                d["group"] = grp
                self._save_local()
                self._sync_groups()
                self._render()
                return
        # Promote session entry to saved device so group persists locally
        for s in self._sessions:
            if f"sess:{s.get('id', '')}" == entry_id:
                self._saved_devices.insert(
                    0,
                    {
                        "id": uuid.uuid4().hex[:10],
                        "name": s.get("student_display_name") or s.get("title") or "Student Laptop",
                        "code": str(s.get("access_code", "")).upper(),
                        "group": grp,
                        "status": str(s.get("status", "offline")).lower(),
                        "last_active": s.get("updated_at") or s.get("created_at") or "",
                        "favorite": False,
                        "subtitle": f"Session: {s.get('title', '')}",
                    },
                )
                self._save_local()
                self._sync_groups()
                self._render()
                return

    def _on_rename(self, entry_id: str) -> None:
        for d in self._saved_devices:
            if d["id"] == entry_id:
                new_name, ok = QInputDialog.getText(self, "Rename Device", "New label:", text=d.get("name", ""))
                if ok and new_name.strip():
                    d["name"] = new_name.strip()
                    self._save_local()
                    self._render()
                return

    def _on_delete(self, entry_id: str) -> None:
        if QMessageBox.question(self, "Remove Device", "Remove this saved student device from Home?") != QMessageBox.StandardButton.Yes:
            return
        self._saved_devices = [d for d in self._saved_devices if d["id"] != entry_id]
        self._save_local()
        self._sync_groups()
        self._render()

    def _show_how_it_works(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("How It Works")
        dlg.setFixedWidth(440)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(10)
        h = QLabel("Connect safely in 4 steps")
        h.setProperty("role", "section")
        lay.addWidget(h)
        steps = QLabel(
            "1. Share <b>StudentStudio.exe</b> with your student.<br><br>"
            "2. Click <b>+ New session</b> (or <b>Connect Student</b>) to generate a temporary access code.<br><br>"
            "3. Your student opens <b>Student Studio</b>, enters the code, and chooses exactly which permissions to allow "
            "(screen view, remote control, whiteboard, files, voice).<br><br>"
            "4. Nothing is ever accessed silently — your student can pause, revoke, or disconnect anytime."
        )
        steps.setWordWrap(True)
        lay.addWidget(steps)
        close_btn = QPushButton("Got it")
        close_btn.setProperty("variant", "primary")
        close_btn.clicked.connect(dlg.accept)
        lay.addWidget(close_btn, alignment=Qt.AlignmentFlag.AlignRight)
        dlg.exec()

    def _save_local(self) -> None:
        try:
            self._store_path.write_text(json.dumps(self._saved_devices, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _load_local(self) -> None:
        if not self._store_path.exists():
            return
        try:
            data = json.loads(self._store_path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                self._saved_devices = data
        except Exception:
            self._saved_devices = []
