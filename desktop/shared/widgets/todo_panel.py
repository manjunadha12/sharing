"""Studio Modern UI To-Do Panel matching reference-images/04-productivity-tools.png.

Features real QDateTimeEdit calendar/time picker (normalized to UTC ISO timestamps
for persistence, displayed in local time), priority badges, categories, folder links,
filters, search, inline add bar, and backend + offline local persistence.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Optional

from PySide6.QtCore import QDate, QDateTime, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from shared.api_client import APIClient
from shared.config import get_app_data_dir
from shared.widgets.flow_layout import FlowLayout


def _format_due_local(raw: str) -> str:
    if not raw:
        return "—"
    try:
        dt = QDateTime.fromString(raw, Qt.DateFormat.ISODate)
        if dt.isValid():
            return dt.toLocalTime().toString("dd MMM yyyy, hh:mm AP")
    except Exception:
        pass
    return raw


def _is_due_today(raw: str) -> bool:
    if not raw:
        return False
    try:
        dt = QDateTime.fromString(raw, Qt.DateFormat.ISODate)
        if dt.isValid():
            return dt.toLocalTime().date() == QDate.currentDate()
    except Exception:
        pass
    return raw.startswith(QDate.currentDate().toString("yyyy-MM-dd")) or "today" in raw.lower()


class TodoListPanel(QWidget):
    stats_changed = Signal(int, int)  # done_count, total_count
    tasks_updated = Signal(list)

    def __init__(self, api: APIClient, role: str = "teacher", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.api = api
        self.role = role
        self._store_path = get_app_data_dir() / f"{role}_todos.json"
        self.todos: list[dict] = []
        self.folders: list[dict] = []
        self._current_filter = "All"
        self._load_local()
        self._build_ui()
        self._render_table()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        # Page header
        hdr = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        t = QLabel("To-Do")
        t.setProperty("role", "title")
        sub = QLabel("Manage your class tasks, assignments, and lesson preparation.")
        sub.setProperty("role", "subhead")
        title_col.addWidget(t)
        title_col.addWidget(sub)
        hdr.addLayout(title_col, 1)

        sync_btn = QPushButton("Sync")
        sync_btn.clicked.connect(self.refresh_from_server)
        hdr.addWidget(sync_btn)
        add_focus = QPushButton("+ Add task")
        add_focus.setProperty("variant", "primary")
        add_focus.clicked.connect(lambda: self.title_in.setFocus())
        hdr.addWidget(add_focus)
        root.addLayout(hdr)

        # Main card
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 16, 16, 16)
        cl.setSpacing(12)

        # Filter pills + progress bar
        frow = FlowLayout(h_spacing=8, v_spacing=6)
        self._filter_btns: dict[str, QPushButton] = {}
        for key in ("All", "Today", "Upcoming", "Completed"):
            b = QPushButton(key)
            b.setCheckable(True)
            b.setProperty("variant", "tool")
            b.setChecked(key == "All")
            b.clicked.connect(lambda _c, k=key: self._set_filter(k))
            self._filter_btns[key] = b
            frow.addWidget(b)

        self.summary_lbl = QLabel("0 of 0 completed")
        self.summary_lbl.setProperty("role", "muted")
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setFixedWidth(130)
        frow.addWidget(self.summary_lbl)
        frow.addWidget(self.progress)

        self.search_in = QLineEdit()
        self.search_in.setPlaceholderText("Search tasks…")
        self.search_in.setFixedWidth(200)
        self.search_in.textChanged.connect(self._render_table)
        frow.addWidget(self.search_in)
        cl.addLayout(frow)

        # Inline add task bar with real QDateTimeEdit
        arow = FlowLayout(h_spacing=8, v_spacing=6)
        self.title_in = QLineEdit()
        self.title_in.setPlaceholderText("Add a task (e.g., Prepare lab materials)")
        self.title_in.setMinimumWidth(240)
        self.title_in.returnPressed.connect(self._add_todo)

        self.cat_box = QComboBox()
        self.cat_box.addItems(["Lesson Prep", "Homework", "Code Review", "Follow-up", "Bug Fix", "Personal"])

        self.prio_box = QComboBox()
        self.prio_box.addItems(["medium", "high", "low"])
        self.prio_box.setCurrentText("medium")

        self.due_edit = QDateTimeEdit(QDateTime.currentDateTime().addSecs(3600))
        self.due_edit.setCalendarPopup(True)
        self.due_edit.setDisplayFormat("dd MMM yyyy, hh:mm AP")

        self.folder_box = QComboBox()
        self.folder_box.addItem("No Folder", "")

        add_btn = QPushButton("Add")
        add_btn.setProperty("variant", "primary")
        add_btn.clicked.connect(self._add_todo)

        arow.addWidget(self.title_in)
        arow.addWidget(self.prio_box)
        arow.addWidget(self.due_edit)
        arow.addWidget(self.cat_box)
        arow.addWidget(self.folder_box)
        arow.addWidget(add_btn)
        cl.addLayout(arow)

        # Task table
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Task", "Category", "Priority", "Due date", "Status", "Action"])
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setMinimumHeight(320)
        cl.addWidget(self.table, 1)

        # Bottom row
        brow = QHBoxLayout()
        brow.addStretch()
        clear_btn = QPushButton("Clear completed")
        clear_btn.setProperty("variant", "danger")
        clear_btn.clicked.connect(self._clear_completed)
        brow.addWidget(clear_btn)
        cl.addLayout(brow)

        root.addWidget(card, 1)

    def _set_filter(self, key: str) -> None:
        self._current_filter = key
        for k, b in self._filter_btns.items():
            b.setChecked(k == key)
        self._render_table()

    def set_folders(self, folders: list[dict]) -> None:
        self.folders = folders
        cur = self.folder_box.currentData()
        self.folder_box.clear()
        self.folder_box.addItem("No Folder", "")
        for f in folders:
            self.folder_box.addItem(f["name"], f["id"])
        idx = self.folder_box.findData(cur)
        if idx >= 0:
            self.folder_box.setCurrentIndex(idx)

    def _can_sync(self) -> bool:
        return bool(self.api.access_token)

    def refresh_from_server(self) -> None:
        if not self._can_sync():
            return
        try:
            self.todos = self.api.list_todos()
            self._save_local()
            self._render_table()
        except Exception:
            pass

    def _add_todo(self) -> None:
        title = self.title_in.text().strip()
        if not title:
            self.title_in.setFocus()
            return
        due_iso = self.due_edit.dateTime().toUTC().toString(Qt.DateFormat.ISODate)
        payload = {
            "title": title,
            "notes": "",
            "category": self.cat_box.currentText(),
            "priority": self.prio_box.currentText(),
            "due_date": due_iso,
            "folder_id": self.folder_box.currentData() or None,
        }
        self.title_in.clear()
        if self._can_sync():
            try:
                created = self.api.create_todo(**payload)
                self.todos.insert(0, created)
                self._save_local()
                self._render_table()
                return
            except Exception:
                pass
        local_item = {
            "id": uuid.uuid4().hex[:12],
            "is_done": False,
            "created_at": datetime.now(timezone.utc).isoformat(),
            **payload,
        }
        self.todos.insert(0, local_item)
        self._save_local()
        self._render_table()

    def toggle_done(self, todo_id: str, done: bool) -> None:
        for t in self.todos:
            if t["id"] == todo_id:
                t["is_done"] = done
                break
        if self._can_sync():
            try:
                self.api.update_todo(todo_id, is_done=done)
            except Exception:
                pass
        self._save_local()
        self._render_table()

    def _delete_todo(self, todo_id: str) -> None:
        self.todos = [t for t in self.todos if t["id"] != todo_id]
        if self._can_sync():
            try:
                self.api.delete_todo(todo_id)
            except Exception:
                pass
        self._save_local()
        self._render_table()

    def _clear_completed(self) -> None:
        done_ids = [t["id"] for t in self.todos if t.get("is_done")]
        if not done_ids:
            return
        if QMessageBox.question(self, "Clear Completed", f"Remove {len(done_ids)} completed task(s)?") != QMessageBox.StandardButton.Yes:
            return
        for tid in done_ids:
            if self._can_sync():
                try:
                    self.api.delete_todo(tid)
                except Exception:
                    pass
        self.todos = [t for t in self.todos if not t.get("is_done")]
        self._save_local()
        self._render_table()

    def _render_table(self) -> None:
        total = len(self.todos)
        done_count = sum(1 for t in self.todos if t.get("is_done"))
        pct = int(done_count * 100 / max(1, total)) if total else 0
        self.progress.setValue(pct)
        self.summary_lbl.setText(f"{done_count} / {total} completed")

        today_cnt = sum(1 for t in self.todos if not t.get("is_done") and _is_due_today(t.get("due_date", "")))
        upcoming_cnt = sum(1 for t in self.todos if not t.get("is_done") and not _is_due_today(t.get("due_date", "")))
        self._filter_btns["All"].setText(f"All ({total})")
        self._filter_btns["Today"].setText(f"Today ({today_cnt})")
        self._filter_btns["Upcoming"].setText(f"Upcoming ({upcoming_cnt})")
        self._filter_btns["Completed"].setText(f"Completed ({done_count})")

        q = self.search_in.text().strip().lower()
        self.table.setRowCount(0)
        for t in self.todos:
            is_done = bool(t.get("is_done"))
            due_raw = str(t.get("due_date", ""))
            if self._current_filter == "Completed" and not is_done:
                continue
            if self._current_filter == "Today" and (is_done or not _is_due_today(due_raw)):
                continue
            if self._current_filter == "Upcoming" and (is_done or _is_due_today(due_raw)):
                continue
            if q and q not in t.get("title", "").lower() and q not in t.get("category", "").lower():
                continue

            r = self.table.rowCount()
            self.table.insertRow(r)
            tid = t["id"]
            cb = QCheckBox(t.get("title", "").replace("&", "&&"))
            cb.setChecked(is_done)
            cb.toggled.connect(lambda v, i=tid: self.toggle_done(i, v))
            self.table.setCellWidget(r, 0, cb)

            self.table.setItem(r, 1, QTableWidgetItem(str(t.get("category", "Lesson Prep"))))
            self.table.setItem(r, 2, QTableWidgetItem(str(t.get("priority", "medium")).capitalize()))
            self.table.setItem(r, 3, QTableWidgetItem(_format_due_local(due_raw)))
            self.table.setItem(r, 4, QTableWidgetItem("Completed" if is_done else "Open"))

            del_btn = QPushButton("Delete")
            del_btn.setProperty("variant", "danger")
            del_btn.clicked.connect(lambda _c, i=tid: self._delete_todo(i))
            self.table.setCellWidget(r, 5, del_btn)

        self.stats_changed.emit(done_count, total)
        self.tasks_updated.emit(self.todos)

    def _save_local(self) -> None:
        try:
            self._store_path.write_text(json.dumps(self.todos, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _load_local(self) -> None:
        if not self._store_path.exists():
            return
        try:
            self.todos = json.loads(self._store_path.read_text(encoding="utf-8"))
        except Exception:
            self.todos = []
