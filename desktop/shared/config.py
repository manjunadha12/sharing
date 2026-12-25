"""Local user configuration, persistent settings, and rotating log setup."""

from __future__ import annotations

import json
import logging
import os
import secrets
from dataclasses import asdict, dataclass, field
from logging.handlers import RotatingFileHandler
from pathlib import Path

from shared.constants import DEFAULT_SERVER_URL


def get_app_data_dir(app_slug: str = "RemoteCodingStudio") -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path.home() / ".config"
    path = base / app_slug
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_default_downloads_dir() -> Path:
    p = Path.home() / "Downloads" / "TeachingStudio"
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_local_notes_dir() -> Path:
    p = get_app_data_dir() / "notes"
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_local_snapshots_dir() -> Path:
    p = get_app_data_dir() / "snapshots"
    p.mkdir(parents=True, exist_ok=True)
    return p


def http_to_ws_url(http_url: str) -> str:
    url = http_url.strip().rstrip("/")
    if url.startswith("https://"):
        return "wss://" + url[len("https://"):]
    if url.startswith("http://"):
        return "ws://" + url[len("http://"):]
    if url.startswith("wss://") or url.startswith("ws://"):
        return url
    return "wss://" + url


def generate_local_student_code() -> str:
    return generate_local_profile_id("student")


def generate_local_profile_id(role: str = "student") -> str:
    prefix = "TCH" if str(role).lower() == "teacher" else "STU"
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    p1 = "".join(secrets.choice(alphabet) for _ in range(4))
    p2 = "".join(secrets.choice(alphabet) for _ in range(4))
    return f"{prefix}-{p1}-{p2}"


@dataclass
class AppSettings:
    server_url: str = DEFAULT_SERVER_URL
    theme: str = "glass"  # glass (frosted glassmorphism default) | studio | light | blue | green | purple | amber | dark
    last_email: str = ""
    last_display_name: str = ""
    download_dir: str = ""
    default_fps: int = 8
    default_quality: int = 62
    default_max_width: int = 1280
    auto_save_notes: bool = True
    annotation_click_through: bool = False
    mic_device: str = ""
    speaker_device: str = ""
    audio_volume: int = 90
    screen_capture_fps: int = 8
    student_folder_code: str = ""
    profile_id: str = ""
    folder_share_enabled: bool = False
    auto_check_updates: bool = True
    trusted_teacher_ids: list = field(default_factory=list)
    trusted_teacher_names: dict = field(default_factory=dict)

    def resolved_download_dir(self) -> Path:
        if self.download_dir:
            p = Path(self.download_dir)
            try:
                p.mkdir(parents=True, exist_ok=True)
                return p
            except Exception:
                pass
        return get_default_downloads_dir()


class SettingsStore:
    def __init__(self, filename: str = "settings.json") -> None:
        self.path = get_app_data_dir() / filename
        self.settings = self.load()

    def load(self) -> AppSettings:
        env_server = os.environ.get("STUDIO_SERVER_URL", "").strip()
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8-sig"))
                valid = {k: v for k, v in data.items() if k in AppSettings.__dataclass_fields__}
                cfg = AppSettings(**valid)
                if env_server:
                    cfg.server_url = env_server
                elif (
                    not cfg.server_url.strip()
                    or cfg.server_url.strip().startswith("http://127.0.0.1")
                    or cfg.server_url.strip().startswith("http://localhost")
                ):
                    # Auto-migrate stale localhost URL left behind by earlier builds
                    cfg.server_url = DEFAULT_SERVER_URL
                    try:
                        self.path.write_text(json.dumps(asdict(cfg), indent=2), encoding="utf-8")
                    except Exception:
                        pass
                return cfg
            except Exception:
                pass
        cfg = AppSettings()
        if env_server:
            cfg.server_url = env_server
        if not cfg.download_dir:
            cfg.download_dir = str(get_default_downloads_dir())
        return cfg

    def save(self) -> None:
        try:
            self.path.write_text(json.dumps(asdict(self.settings), indent=2), encoding="utf-8")
        except Exception:
            logging.getLogger("studio").exception("Failed to save settings to %s", self.path)


def setup_logging(log_name: str = "studio") -> logging.Logger:
    log_dir = get_app_data_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"{log_name}.log"

    logger = logging.getLogger("studio")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        fh = RotatingFileHandler(log_file, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8")
        fh.setFormatter(fmt)
        logger.addHandler(fh)
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        logger.addHandler(sh)
    return logger
