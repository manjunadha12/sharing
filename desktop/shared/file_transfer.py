"""Background threaded file transfer manager with progress, cancel, and SHA-256 verification."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, Signal

from shared.api_client import APIClient
from shared.constants import FILE_BLOCKED_EXTENSIONS


def format_size(num_bytes: int) -> str:
    n = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024.0
    return f"{num_bytes} B"


def is_file_allowed(path: Path) -> tuple[bool, str]:
    ext = path.suffix.lower()
    if ext in FILE_BLOCKED_EXTENSIONS:
        return False, f"File type '{ext}' is blocked for security. Share source files or zip archives instead."
    return True, ""


class FileTransferTask(QObject):
    progress = Signal(int, int)
    finished = Signal(dict)
    failed = Signal(str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def start_upload(self, api: APIClient, session_id: str, path: Path) -> None:
        def _worker():
            try:
                rec = api.upload_file_chunked(
                    session_id,
                    path,
                    on_progress=lambda cur, tot: self.progress.emit(cur, tot),
                    is_cancelled=lambda: self._cancelled,
                )
                self.finished.emit(rec)
            except Exception as exc:
                self.failed.emit(str(exc))

        threading.Thread(target=_worker, daemon=True).start()

    def start_download(
        self,
        api: APIClient,
        session_id: str,
        file_id: str,
        dest_path: Path,
        expected_sha256: str = "",
    ) -> None:
        def _worker():
            try:
                digest = api.download_file(
                    session_id,
                    file_id,
                    dest_path,
                    expected_sha256=expected_sha256,
                    on_progress=lambda cur, tot: self.progress.emit(cur, tot),
                    is_cancelled=lambda: self._cancelled,
                )
                self.finished.emit({"path": str(dest_path), "sha256": digest})
            except Exception as exc:
                self.failed.emit(str(exc))

        threading.Thread(target=_worker, daemon=True).start()
