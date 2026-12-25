"""In-app automatic updater for TeacherStudio.exe and StudentStudio.exe.

Checks the published releases.json manifest over HTTPS, verifies the downloaded
executable's SHA-256 checksum strictly before applying, and swaps the running
Windows EXE cleanly using a detached helper script that relaunches the app.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional

import httpx
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from shared.config import get_app_data_dir
from shared.constants import (
    APP_VERSION,
    DEFAULT_RELEASES_PAGE_URL,
    DEFAULT_UPDATE_MANIFEST_URL,
)

logger = logging.getLogger("studio")


def get_updates_dir() -> Path:
    p = get_app_data_dir() / "updates"
    p.mkdir(parents=True, exist_ok=True)
    return p


def parse_version(raw: str) -> tuple[int, ...]:
    cleaned = str(raw or "").strip().lstrip("vV")
    parts = [int(m) for m in re.findall(r"\d+", cleaned)]
    return tuple(parts) if parts else (0,)


def is_newer_version(remote_version: str, current_version: str = APP_VERSION) -> bool:
    rv = list(parse_version(remote_version))
    cv = list(parse_version(current_version))
    length = max(len(rv), len(cv))
    rv.extend([0] * (length - len(rv)))
    cv.extend([0] * (length - len(cv)))
    return tuple(rv) > tuple(cv)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_sha256(path: Path, expected_sha256: str) -> bool:
    expected = str(expected_sha256 or "").strip().lower()
    if not expected or expected == "pending_build" or len(expected) != 64:
        return False
    return sha256_file(path).lower() == expected


@dataclass
class UpdateInfo:
    role: str
    version: str
    current_version: str
    release_date: str
    filename: str
    url: str
    size_bytes: int = 0
    size_mb: float = 0.0
    sha256: str = ""
    release_notes: List[str] = field(default_factory=list)


def check_for_update(
    role: str,
    manifest_url: str = DEFAULT_UPDATE_MANIFEST_URL,
    current_version: str = APP_VERSION,
    timeout: float = 8.0,
) -> Optional[UpdateInfo]:
    """Fetch releases.json and return UpdateInfo if a newer HTTPS release exists."""
    role_key = str(role).lower().strip()
    if role_key not in ("teacher", "student"):
        raise ValueError(f"Unsupported role for update check: {role}")

    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        resp = client.get(manifest_url, headers={"Cache-Control": "no-cache"})
        resp.raise_for_status()
        data = resp.json()

    remote_version = str(data.get("version") or "").strip()
    if not remote_version or not is_newer_version(remote_version, current_version):
        return None

    dl = (data.get("downloads") or {}).get(role_key) or {}
    url = str(dl.get("url") or "").strip()
    if not url.startswith("https://"):
        logger.warning("Ignoring non-HTTPS update URL: %s", url)
        return None

    expected_sha = str(dl.get("sha256") or "").strip().lower()
    if len(expected_sha) != 64:
        logger.warning("Ignoring update without valid SHA-256 checksum for %s", role_key)
        return None

    filename = str(dl.get("filename") or f"{role_key.title()}Studio.exe").strip()
    # Guard against path traversal in manifest filename
    filename = Path(filename).name
    if not filename.lower().endswith(".exe"):
        logger.warning("Ignoring non-EXE update filename: %s", filename)
        return None

    notes = data.get("release_notes") or []
    return UpdateInfo(
        role=role_key,
        version=remote_version,
        current_version=current_version,
        release_date=str(data.get("release_date") or ""),
        filename=filename,
        url=url,
        size_bytes=int(dl.get("size_bytes") or 0),
        size_mb=float(dl.get("size_mb") or 0.0),
        sha256=expected_sha,
        release_notes=[str(n) for n in notes if str(n).strip()],
    )


def download_update(
    info: UpdateInfo,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    timeout: float = 120.0,
) -> Path:
    """Download update EXE with progress and strictly verify SHA-256 checksum."""
    if not info.url.startswith("https://"):
        raise ValueError("Refusing to download update over non-HTTPS URL.")

    updates_dir = get_updates_dir()
    part_path = updates_dir / f"{info.filename}.part"
    final_path = updates_dir / info.filename

    for p in (part_path, final_path):
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass

    hasher = hashlib.sha256()
    downloaded = 0

    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            with client.stream("GET", info.url) as resp:
                resp.raise_for_status()
                total = int(resp.headers.get("content-length") or info.size_bytes or 0)
                with part_path.open("wb") as out:
                    for chunk in resp.iter_bytes(chunk_size=131072):
                        if cancel_event and cancel_event.is_set():
                            raise RuntimeError("Update cancelled.")
                        if not chunk:
                            continue
                        out.write(chunk)
                        hasher.update(chunk)
                        downloaded += len(chunk)
                        if progress_cb:
                            progress_cb(downloaded, total)
    except Exception:
        if part_path.exists():
            try:
                part_path.unlink()
            except OSError:
                pass
        raise

    actual_sha = hasher.hexdigest().lower()
    if actual_sha != info.sha256.lower():
        try:
            part_path.unlink()
        except OSError:
            pass
        raise RuntimeError(
            "SHA-256 checksum verification failed! The downloaded file was deleted for safety."
        )

    part_path.replace(final_path)
    return final_path


def build_apply_script_content(current_exe: Path, new_exe: Path, pid: int) -> str:
    """Generate a Windows cmd helper that waits for exit, replaces EXE, and relaunches."""
    cur = str(current_exe)
    new = str(new_exe)
    return "\r\n".join([
        "@echo off",
        "setlocal",
        f'set "TARGET={cur}"',
        f'set "NEWFILE={new}"',
        f'set "PID={int(pid)}"',
        "set /a TRIES=0",
        ":waitloop",
        'tasklist /FI "PID eq %PID%" 2>NUL | find "%PID%" >NUL',
        "if not errorlevel 1 (",
        "    set /a TRIES+=1",
        "    if %TRIES% GEQ 40 goto do_replace",
        "    timeout /t 1 /nobreak >NUL",
        "    goto waitloop",
        ")",
        ":do_replace",
        "set /a MTRIES=0",
        ":moveloop",
        'move /Y "%NEWFILE%" "%TARGET%" >NUL 2>&1',
        "if errorlevel 1 (",
        "    set /a MTRIES+=1",
        "    if %MTRIES% GEQ 20 goto launch_fail",
        "    timeout /t 1 /nobreak >NUL",
        "    goto moveloop",
        ")",
        'start "" "%TARGET%"',
        'del "%~f0" >NUL 2>&1',
        "exit /b 0",
        ":launch_fail",
        'echo Update failed to replace "%TARGET%" because it is still in use. Please close it and run "%NEWFILE%".',
        "pause",
        "exit /b 1",
    ]) + "\r\n"


def apply_windows_update_and_restart(
    new_exe: Path,
    current_exe: Optional[Path] = None,
    pid: Optional[int] = None,
) -> Path:
    """Launch detached Windows updater script to replace running EXE and relaunch."""
    if os.name != "nt":
        raise RuntimeError("Automatic in-place EXE replacement is only supported on Windows.")
    target = current_exe or Path(sys.executable)
    script_path = get_updates_dir() / "apply_update.cmd"
    script_path.write_text(
        build_apply_script_content(target, new_exe, pid or os.getpid()),
        encoding="utf-8",
    )
    creationflags = 0x00000008 | 0x08000000  # DETACHED_PROCESS | CREATE_NO_WINDOW
    subprocess.Popen(
        ["cmd.exe", "/c", str(script_path)],
        close_fds=True,
        creationflags=creationflags,
    )
    return script_path


class UpdateDialog(QDialog):
    """Polished in-app update dialog with progress bar and SHA-256 verification."""

    _progress_sig = Signal(int, int)
    _done_sig = Signal(str)
    _error_sig = Signal(str)

    def __init__(self, info: UpdateInfo, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.info = info
        self._cancel = threading.Event()
        self._is_frozen = bool(getattr(sys, "frozen", False))

        self.setWindowTitle(f"Update Available — v{info.version}")
        self.setMinimumWidth(460)
        self.setModal(True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)

        title = QLabel(f"New Update Available: v{info.version}")
        title.setProperty("role", "title")
        lay.addWidget(title)

        size_txt = f"{info.size_mb:.1f} MB" if info.size_mb else "Unknown size"
        meta = QLabel(
            f"Installed: v{info.current_version}   →   New: v{info.version}   •   {size_txt}"
            + (f"   •   {info.release_date}" if info.release_date else "")
        )
        meta.setProperty("role", "subhead")
        meta.setWordWrap(True)
        lay.addWidget(meta)

        if info.release_notes:
            notes_card = QFrame()
            notes_card.setObjectName("card")
            nl = QVBoxLayout(notes_card)
            nl.setContentsMargins(14, 12, 14, 12)
            nl.setSpacing(5)
            hdr = QLabel("What's New")
            hdr.setProperty("role", "strong")
            nl.addWidget(hdr)
            for item in info.release_notes[:6]:
                row = QLabel(f"•  {item}")
                row.setWordWrap(True)
                row.setProperty("role", "muted")
                nl.addWidget(row)
            lay.addWidget(notes_card)

        self.status_lbl = QLabel(
            "Ready to download and verify with SHA-256."
            if self._is_frozen
            else "Running from source (dev mode). Click Download to grab the new EXE."
        )
        self.status_lbl.setProperty("role", "muted")
        self.status_lbl.setWordWrap(True)
        lay.addWidget(self.status_lbl)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setVisible(False)
        lay.addWidget(self.progress)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.later_btn = QPushButton("Later")
        self.later_btn.clicked.connect(self._on_later)
        self.update_btn = QPushButton(
            "Update & Restart" if self._is_frozen else "Download Update"
        )
        self.update_btn.setProperty("variant", "primary")
        self.update_btn.clicked.connect(self._start_update)
        btn_row.addWidget(self.later_btn)
        btn_row.addWidget(self.update_btn)
        lay.addLayout(btn_row)

        self._progress_sig.connect(self._on_progress)
        self._done_sig.connect(self._on_done)
        self._error_sig.connect(self._on_error)

    def _on_later(self) -> None:
        self._cancel.set()
        self.reject()

    def _start_update(self) -> None:
        if not self._is_frozen or os.name != "nt":
            QDesktopServices.openUrl(QUrl(self.info.url or DEFAULT_RELEASES_PAGE_URL))
            self.accept()
            return

        self.update_btn.setEnabled(False)
        self.later_btn.setText("Cancel")
        self.progress.setVisible(True)
        self.progress.setValue(0)
        self.status_lbl.setText(f"Downloading {self.info.filename}...")

        def _worker() -> None:
            try:
                path = download_update(
                    self.info,
                    progress_cb=lambda d, t: self._progress_sig.emit(d, t),
                    cancel_event=self._cancel,
                )
                self._done_sig.emit(str(path))
            except Exception as exc:
                self._error_sig.emit(str(exc))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_progress(self, downloaded: int, total: int) -> None:
        d_mb = downloaded / (1024 * 1024)
        if total > 0:
            pct = min(100, int(downloaded * 100 / total))
            t_mb = total / (1024 * 1024)
            self.progress.setValue(pct)
            self.status_lbl.setText(f"Downloading {d_mb:.1f} / {t_mb:.1f} MB ({pct}%)...")
        else:
            self.status_lbl.setText(f"Downloading {d_mb:.1f} MB...")

    def _on_done(self, exe_path_str: str) -> None:
        self.progress.setValue(100)
        self.status_lbl.setText("SHA-256 verified! Installing update and restarting...")
        try:
            apply_windows_update_and_restart(Path(exe_path_str))
            self.accept()
            app = QApplication.instance()
            if app is not None:
                app.quit()
        except Exception as exc:
            self._on_error(f"Downloaded & verified, but failed to launch updater: {exc}")

    def _on_error(self, msg: str) -> None:
        self.update_btn.setEnabled(True)
        self.later_btn.setText("Close")
        self.progress.setVisible(False)
        self.status_lbl.setText(f"Update failed: {msg}")
        if "cancelled" not in msg.lower():
            QMessageBox.warning(self, "Update Failed", msg)


class UpdatesSettingsPanel(QWidget):
    """Reusable 'Updates' tab for Settings in both Teacher & Student apps."""

    _check_done = Signal(object, str, bool)  # (UpdateInfo | None, error_str, manual)

    def __init__(
        self,
        role: str,
        auto_check_enabled: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.role = role
        self._check_done.connect(self._on_check_done)

        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        hdr = QLabel("Updates")
        hdr.setProperty("role", "section")
        lay.addWidget(hdr)

        div = QFrame()
        div.setObjectName("divider")
        div.setFixedHeight(1)
        lay.addWidget(div)

        ver_lbl = QLabel(f"Installed Version:  v{APP_VERSION}")
        ver_lbl.setProperty("role", "strong")
        lay.addWidget(ver_lbl)

        desc = QLabel(
            "Updates are checked securely over HTTPS and verified with SHA-256 "
            "before replacing the app automatically — no need to re-download from the website."
        )
        desc.setProperty("role", "muted")
        desc.setWordWrap(True)
        lay.addWidget(desc)

        self.auto_check_cb = QCheckBox("Automatically check for updates on launch")
        self.auto_check_cb.setChecked(bool(auto_check_enabled))
        lay.addWidget(self.auto_check_cb)

        btn_row = QHBoxLayout()
        self.check_btn = QPushButton("Check for Updates")
        self.check_btn.setProperty("variant", "primary")
        self.check_btn.clicked.connect(lambda: self.run_check(manual=True))
        self.open_site_btn = QPushButton("Open Download Site")
        self.open_site_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(DEFAULT_RELEASES_PAGE_URL))
        )
        btn_row.addWidget(self.check_btn)
        btn_row.addWidget(self.open_site_btn)
        btn_row.addStretch()
        lay.addLayout(btn_row)

        self.status_lbl = QLabel("Not checked yet in this session.")
        self.status_lbl.setProperty("role", "muted")
        self.status_lbl.setWordWrap(True)
        lay.addWidget(self.status_lbl)

        lay.addStretch()

    def run_check(self, manual: bool = False) -> None:
        if manual:
            self.check_btn.setEnabled(False)
            self.status_lbl.setText("Checking for updates...")

        def _worker() -> None:
            try:
                info = check_for_update(self.role)
                self._check_done.emit(info, "", manual)
            except Exception as exc:
                self._check_done.emit(None, str(exc), manual)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_check_done(self, info: Optional[UpdateInfo], error: str, manual: bool) -> None:
        self.check_btn.setEnabled(True)
        if error:
            self.status_lbl.setText(f"Could not check for updates: {error}")
            if manual:
                QMessageBox.warning(self, "Update Check Failed", f"Could not reach update server:\n{error}")
            return

        if info is None:
            self.status_lbl.setText(f"You're up to date (v{APP_VERSION}).")
            if manual:
                QMessageBox.information(
                    self, "Up to Date", f"You are running the latest version (v{APP_VERSION})."
                )
            return

        self.status_lbl.setText(f"Update available: v{info.version} (installed: v{APP_VERSION}).")
        dlg = UpdateDialog(info, self.window())
        dlg.exec()
