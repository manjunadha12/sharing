"""WebRTC ICE/STUN/TURN configuration & release metadata endpoints."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from app.config import settings
from app.models import User
from app.schemas import IceServersResponse
from app.security import get_current_user
from app.turn_service import build_ice_servers

router = APIRouter(tags=["RTC & Releases"])


@router.get("/api/rtc/ice-servers", response_model=IceServersResponse)
def get_ice_servers(user: User = Depends(get_current_user)):
    servers, turn_configured = build_ice_servers(user.id)
    return IceServersResponse(
        ice_servers=servers,
        turn_configured=turn_configured,
        ttl_seconds=settings.turn_ttl_seconds,
    )


@router.get("/api/releases/latest")
def get_latest_release():
    manifest_path = Path(settings.releases_manifest_path)
    if manifest_path.exists():
        try:
            return json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Failed to read release manifest: {exc}")
    return {
        "version": settings.app_version,
        "release_date": "2026-12-23",
        "downloads": {
            "teacher": {
                "filename": "TeacherStudio.exe",
                "url": "",
                "sha256": "",
                "size_bytes": 0,
            },
            "student": {
                "filename": "StudentStudio.exe",
                "url": "",
                "sha256": "",
                "size_bytes": 0,
            },
        },
        "notes": "Build TeacherStudio.exe and StudentStudio.exe using desktop/build_exe.py to populate checksums.",
    }
