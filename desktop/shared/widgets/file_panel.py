"""Studio Modern UI File Transfer Panel matching reference-images/03-collaboration-tools.png."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from shared.api_client import APIClient
from shared.config import SettingsStore
from shared.file_transfer import FileTransferTask, format_size, is_file_allowed


class DropZone(QFrame):
    file_dropped = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("indigoCard")
        self.setAcceptDrops(True)
        self.setMinimumHeight(76)
        lay = QVBoxLayout(self)
        lbl = QLabel("Drag & drop files here to share securely  •  SHA-256 verified  •  Executables blocked")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setProperty("role", "subhead")
        lay.addWidget(lbl)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        for url in event.mimeData().urls():
            if url.isLocalFile():
                self.file_dropped.emit(url.toLocalFile())


class FileTransferPanel(QWidget):
    files_updated = Signal(list)

    def __init__(self, api: APIClient, settings_store: SettingsStore, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.api = api
        self.settings_store = settings_store
        self.session_id: Optional[str] = None
        self._active_task: Optional[FileTransferTask] = None
        self._files: list[dict] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        hdr = QHBoxLayout()
        tc = QVBoxLayout()
        tc.setSpacing(2)
        t = QLabel("File Transfer")
        t.setProperty("role", "title")
        sub = QLabel("Exchange lesson files securely with SHA-256 integrity verification.")
        sub.setProperty("role", "subhead")
        tc.addWidget(t)
        tc.addWidget(sub)
        hdr.addLayout(tc, 1)

        dir_btn = QPushButton("Download folder")
        dir_btn.clicked.connect(self._choose_download_dir)
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh_files)
        send_btn = QPushButton("Upload file")
        send_btn.setProperty("variant", "primary")
        send_btn.clicked.connect(self._pick_and_upload)
        hdr.addWidget(dir_btn)
        hdr.addWidget(refresh_btn)
        hdr.addWidget(send_btn)
        root.addLayout(hdr)

        main_card = QFrame()
        main_card.setObjectName("card")
        ml = QVBoxLayout(main_card)
        ml.setContentsMargins(16, 16, 16, 16)
        ml.setSpacing(12)

        self.drop_zone = DropZone()
        self.drop_zone.file_dropped.connect(self.upload_path)
        ml.addWidget(self.drop_zone)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Name", "Size", "Sender", "SHA-256", "Action"])
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        ml.addWidget(self.table, 1)

        self.dir_lbl = QLabel(f"Downloads saved to: {self.settings_store.settings.resolved_download_dir()}")
        self.dir_lbl.setProperty("role", "muted")
        ml.addWidget(self.dir_lbl)
        root.addWidget(main_card, 1)

        # Transfer Queue card
        queue_card = QFrame()
        queue_card.setObjectName("card")
        ql = QVBoxLayout(queue_card)
        ql.setContentsMargins(16, 14, 16, 14)
        ql.setSpacing(8)
        ql.addWidget(QLabel("Transfer queue"))
        qrow = QHBoxLayout()
        self.prog_lbl = QLabel("No active transfers. Select or drop a file to upload.")
        self.prog_lbl.setProperty("role", "muted")
        self.progress = QProgressBar()
        self.progress.setValue(0)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setProperty("variant", "danger")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel_active)
        qrow.addWidget(self.prog_lbl, 2)
        qrow.addWidget(self.progress, 2)
        qrow.addWidget(self.cancel_btn)
        ql.addLayout(qrow)
        root.addWidget(queue_card)

    def set_session(self, session_id: Optional[str]) -> None:
        self.session_id = session_id
        if session_id:
            self.refresh_files()
        else:
            self._files = []
            self.table.setRowCount(0)
            self.files_updated.emit([])

    def _choose_download_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Select Download Directory", str(self.settings_store.settings.resolved_download_dir()))
        if d:
            self.settings_store.settings.download_dir = d
            self.settings_store.save()
            self.dir_lbl.setText(f"Downloads saved to: {d}")

    def _pick_and_upload(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select File to Share")
        if path:
            self.upload_path(path)

    def upload_path(self, path_str: str) -> None:
        if not self.session_id:
            QMessageBox.warning(self, "No Active Session", "Connect to a teaching session before sharing files.")
            return
        p = Path(path_str)
        if not p.exists():
            return
        ok, err = is_file_allowed(p)
        if not ok:
            QMessageBox.warning(self, "Blocked File Type", err)
            return
        if self._active_task is not None:
            QMessageBox.information(self, "Busy", "Wait for the current transfer to finish or cancel it first.")
            return

        task = FileTransferTask(self)
        self._active_task = task
        self.cancel_btn.setEnabled(True)
        self.prog_lbl.setText(f"Uploading {p.name}…")
        self.progress.setValue(0)
        task.progress.connect(lambda cur, tot: self.progress.setValue(int(cur * 100 / max(1, tot))))
        task.finished.connect(self._on_upload_done)
        task.failed.connect(self._on_transfer_failed)
        task.start_upload(self.api, self.session_id, p)

    def _on_upload_done(self, rec: dict) -> None:
        self._active_task = None
        self.cancel_btn.setEnabled(False)
        self.progress.setValue(100)
        self.prog_lbl.setText(f"Uploaded {rec.get('original_filename')} (SHA-256 verified)")
        self.refresh_files()

    def _on_download_done(self, res: dict) -> None:
        self._active_task = None
        self.cancel_btn.setEnabled(False)
        self.progress.setValue(100)
        self.prog_lbl.setText("Download verified")
        QMessageBox.information(
            self, "Download Complete",
            f"File saved securely (NOT auto-executed):\n{res['path']}\n\nSHA-256:\n{res['sha256']}",
        )

    def _on_transfer_failed(self, msg: str) -> None:
        self._active_task = None
        self.cancel_btn.setEnabled(False)
        self.prog_lbl.setText(f"Error: {msg}")
        QMessageBox.warning(self, "Transfer Failed", msg)

    def _cancel_active(self) -> None:
        if self._active_task:
            self._active_task.cancel()
            self.prog_lbl.setText("Cancelling…")

    def refresh_files(self) -> None:
        if not self.session_id:
            return
        try:
            self._files = self.api.list_files(self.session_id)
        except Exception:
            return
        self.table.setRowCount(0)
        for rec in self._files:
            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setItem(row, 0, QTableWidgetItem(rec.get("original_filename", "")))
            self.table.setItem(row, 1, QTableWidgetItem(format_size(int(rec.get("size_bytes", 0)))))
            self.table.setItem(row, 2, QTableWidgetItem(rec.get("uploader_name", "")))
            sha = rec.get("sha256", "")
            self.table.setItem(row, 3, QTableWidgetItem(f"{sha[:18]}…" if sha else "Pending"))
            dl_btn = QPushButton("Download")
            dl_btn.setProperty("variant", "primary")
            dl_btn.setEnabled(bool(rec.get("is_complete")))
            dl_btn.clicked.connect(lambda _c, r=rec: self._download_record(r))
            self.table.setCellWidget(row, 4, dl_btn)
        self.files_updated.emit(self._files)

    def _download_record(self, rec: dict) -> None:
        if not self.session_id or self._active_task is not None:
            return
        dest = self.settings_store.settings.resolved_download_dir() / rec["original_filename"]
        task = FileTransferTask(self)
        self._active_task = task
        self.cancel_btn.setEnabled(True)
        self.prog_lbl.setText(f"Downloading {rec['original_filename']}…")
        self.progress.setValue(0)
        task.progress.connect(lambda cur, tot: self.progress.setValue(int(cur * 100 / max(1, tot))))
        task.finished.connect(self._on_download_done)
        task.failed.connect(self._on_transfer_failed)
        task.start_download(self.api, self.session_id, rec["id"], dest, expected_sha256=rec.get("sha256", ""))
