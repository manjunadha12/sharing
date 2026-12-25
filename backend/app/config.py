"""Environment-driven configuration for the Remote Coding Teaching Studio backend."""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Remote Coding Teaching Studio API"
    app_version: str = "1.0.0"
    app_env: str = "development"  # development | production | test

    # Security - set SECRET_KEY in production via environment variable
    secret_key: str = ""
    access_token_expire_minutes: int = 60
    refresh_token_expire_days: int = 7
    session_code_expire_minutes: int = 30
    session_max_duration_hours: int = 8

    # Database (PostgreSQL in production, SQLite fallback locally)
    database_url: str = f"sqlite:///{(BASE_DIR / 'studio.db').as_posix()}"

    # CORS (comma-separated origins)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    # File storage
    upload_dir: str = str(BASE_DIR / "uploads")
    max_file_size_mb: int = 50
    max_ws_frame_bytes: int = 2 * 1024 * 1024  # 2 MB per WS message

    # Rate limiting (requests per window)
    rate_limit_auth_per_min: int = 20
    rate_limit_api_per_min: int = 180

    # WebRTC STUN / TURN
    stun_urls: str = "stun:stun.l.google.com:19302,stun:stun1.l.google.com:19302"
    turn_urls: str = ""  # e.g. turn:turn.yourdomain.com:3478?transport=udp,turns:turn.yourdomain.com:5349?transport=tcp
    turn_shared_secret: str = ""  # Coturn use-auth-secret value
    turn_username: str = ""  # Optional static username (managed TURN providers)
    turn_credential: str = ""  # Optional static credential (managed TURN providers)
    turn_ttl_seconds: int = 3600

    # Google OAuth 2.0 (optional — set in .env to enable real Google Sign-In)
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://127.0.0.1:8000/api/auth/google/callback"

    # SMTP Email OTP Sign-In (set in .env — e.g., Gmail App Password)
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from_name: str = "Remote Coding Teaching Studio"
    # Optional HTTPS Email API (recommended on Railway where outbound SMTP 587/465 is blocked)
    resend_api_key: str = ""
    resend_from_email: str = "Remote Coding Teaching Studio <onboarding@resend.dev>"
    otp_expire_minutes: int = 10

    # Optional release manifest path
    releases_manifest_path: str = str(BASE_DIR.parent / "website" / "public" / "releases.json")

    def model_post_init(self, __context) -> None:
        if not self.secret_key:
            env_secret = os.environ.get("SECRET_KEY", "")
            if env_secret:
                self.secret_key = env_secret
            elif self.app_env == "production":
                raise RuntimeError("SECRET_KEY environment variable must be set in production!")
            else:
                # Ephemeral key for local dev/tests; persists only for process lifetime
                self.secret_key = secrets.token_urlsafe(48)

        Path(self.upload_dir).mkdir(parents=True, exist_ok=True)

    @property
    def cors_origin_list(self) -> List[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        return origins or ["http://localhost:5173"]

    @property
    def stun_url_list(self) -> List[str]:
        return [u.strip() for u in self.stun_urls.split(",") if u.strip()]

    @property
    def turn_url_list(self) -> List[str]:
        return [u.strip() for u in self.turn_urls.split(",") if u.strip()]

    @property
    def max_file_size_bytes(self) -> int:
        return self.max_file_size_mb * 1024 * 1024


settings = Settings()
