"""Studio Modern UI Session History Panel matching reference-images/04-productivity-tools.png."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from shared.api_client import APIClient


class SessionHistoryPanel(QWidget):
    sessions_loaded = Signal(list)

    def __init__(self, api: APIClient, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.api = api
        self._sessions: list[dict] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        hdr = QVBoxLayout()
        hdr.setSpacing(2)
        t = QLabel("Session History")
        t.setProperty("role", "title")
        sub = QLabel("Review past teaching sessions and export class records.")
        sub.setProperty("role", "subhead")
        hdr.addWidget(t)
        hdr.addWidget(sub)
        root.addLayout(hdr)

        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 16, 16, 16)
        cl.setSpacing(12)

        bar = QHBoxLayout()
        self.status_filter = QComboBox()
        self.status_filter.addItems(["All sessions", "Active", "Ended", "Waiting", "Rejected"])
        self.status_filter.currentIndexChanged.connect(self._render_rows)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search by title, code, or student name…")
        self.search_input.returnPressed.connect(self.refresh)
        self.search_input.textChanged.connect(self._render_rows)
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh)
        bar.addWidget(self.status_filter)
        bar.addWidget(self.search_input, 1)
        bar.addWidget(refresh_btn)
        cl.addLayout(bar)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Date", "Topic / Session", "Code", "Student", "Duration", "Status"])
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        cl.addWidget(self.table, 1)

        foot = QHBoxLayout()
        self.count_lbl = QLabel("Showing 0 sessions")
        self.count_lbl.setProperty("role", "muted")
        del_btn = QPushButton("Delete selected")
        del_btn.setProperty("variant", "danger")
        del_btn.clicked.connect(self._delete_selected)
        export_btn = QPushButton("Export selected")
        export_btn.setProperty("variant", "primary")
        export_btn.clicked.connect(self._export_selected)
        foot.addWidget(self.count_lbl)
        foot.addStretch()
        foot.addWidget(del_btn)
        foot.addWidget(export_btn)
        cl.addLayout(foot)

        root.addWidget(card, 1)

    def refresh(self) -> None:
        if not self.api.access_token:
            self._sessions = []
            self._render_rows()
            return
        try:
            self._sessions = self.api.list_sessions()
        except Exception:
            self._sessions = []
        self._render_rows()
        self.sessions_loaded.emit(self._sessions)

    def _render_rows(self) -> None:
        q = self.search_input.text().strip().lower()
        st_flt = self.status_filter.currentText().lower()
        self.table.setRowCount(0)
        shown = 0
        for s in self._sessions:
            st = str(s.get("status", "")).lower()
            if st_flt != "all sessions" and st != st_flt:
                continue
            hay = f"{s.get('title', '')} {s.get('access_code', '')} {s.get('student_display_name', '')}".lower()
            if q and q not in hay:
                continue
            r = self.table.rowCount()
            self.table.insertRow(r)
            dur_s = int(s.get("duration_seconds", 0))
            dur = f"{dur_s // 60} min" if dur_s else "—"
            self.table.setItem(r, 0, QTableWidgetItem(str(s.get("created_at", ""))[:10]))
            self.table.setItem(r, 1, QTableWidgetItem(s.get("title", "")))
            self.table.setItem(r, 2, QTableWidgetItem(s.get("access_code", "")))
            self.table.setItem(r, 3, QTableWidgetItem(s.get("student_display_name") or "—"))
            self.table.setItem(r, 4, QTableWidgetItem(dur))
            self.table.setItem(r, 5, QTableWidgetItem(st.capitalize()))
            self.table.item(r, 0).setData(256, s)
            shown += 1
        self.count_lbl.setText(f"Showing {shown} session(s)")

    def _selected_session(self) -> Optional[dict]:
        row = self.table.currentRow()
        if row >= 0:
            it = self.table.item(row, 0)
            if it:
                return it.data(256)
        return None

    def _export_selected(self) -> None:
        s = self._selected_session()
        if not s:
            QMessageBox.information(self, "Select Session", "Please select a session row first.")
            return
        try:
            bundle = self.api.export_session(s["id"])
        except Exception as exc:
            QMessageBox.warning(self, "Export Failed", str(exc))
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export Teaching Material", f"session_{s['access_code']}.json", "JSON (*.json)")
        if path:
            Path(path).write_text(json.dumps(bundle, indent=2), encoding="utf-8")
            QMessageBox.information(self, "Exported", f"Session material saved to:\n{path}")

    def _delete_selected(self) -> None:
        s = self._selected_session()
        if not s:
            return
        ans = QMessageBox.question(self, "Delete Session", f"Permanently delete '{s.get('title')}' and its data?")
        if ans != QMessageBox.StandardButton.Yes:
            return
        try:
            self.api.delete_session(s["id"])
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, "Delete Failed", str(exc))
