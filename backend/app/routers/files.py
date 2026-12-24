"""Secure file transfer API with chunked/resumable upload, SHA-256 verification, and type validation."""

from __future__ import annotations

import hashlib
import os
import uuid
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Header, UploadFile, status
from fastapi.responses import FileResponse as FastAPIFileResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import FileRecord, User
from app.routers.sessions import get_authorized_session
from app.schemas import FileResponse
from app.security import get_current_user, log_audit, sanitize_filename
from app.ws_manager import room_manager

router = APIRouter(prefix="/api/sessions/{session_id}/files", tags=["Files"])

# Block executable/script binaries that could be abused if user accidentally opened them.
# (Code files like .py, .js, .c, .cpp, .java, .html, .css, .sql, .txt, .md, .pdf, images, zips are allowed.)
BLOCKED_EXTENSIONS = {
    ".exe", ".msi", ".bat", ".cmd", ".com", ".scr", ".pif", ".vbs", ".vbe",
    ".wsf", ".wsh", ".ps1", ".reg", ".hta", ".cpl", ".dll", ".sys",
}


def _validate_extension(filename: str) -> None:
    ext = Path(filename).suffix.lower()
    if ext in BLOCKED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File type '{ext}' is blocked for security reasons. Zip or share source files instead.",
        )


def _compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


@router.get("", response_model=List[FileResponse])
def list_files(
    session_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_authorized_session(db, session_id, user)
    rows = (
        db.query(FileRecord)
        .filter(FileRecord.session_id == session_id)
        .order_by(FileRecord.created_at.desc())
        .all()
    )
    return [FileResponse.model_validate(r) for r in rows]


@router.post("", response_model=FileResponse, status_code=status.HTTP_201_CREATED)
async def upload_file(
    session_id: str,
    file: UploadFile = File(...),
    expected_sha256: Optional[str] = Form(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = get_authorized_session(db, session_id, user)
    if not session.file_transfer_allowed:
        raise HTTPException(status_code=403, detail="File transfers are disabled for this session.")

    original_name = sanitize_filename(file.filename or "upload.bin")
    _validate_extension(original_name)

    session_dir = Path(settings.upload_dir) / session_id
    session_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}_{original_name}"
    dest = session_dir / stored_name

    total_bytes = 0
    hasher = hashlib.sha256()
    try:
        with dest.open("wb") as out:
            while True:
                chunk = await file.read(65536)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > settings.max_file_size_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File exceeds maximum allowed size of {settings.max_file_size_mb} MB.",
                    )
                hasher.update(chunk)
                out.write(chunk)
    except Exception:
        if dest.exists():
            dest.unlink(missing_ok=True)
        raise

    digest = hasher.hexdigest()
    if expected_sha256 and expected_sha256.strip().lower() != digest.lower():
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="File integrity check failed (SHA-256 mismatch).")

    rec = FileRecord(
        session_id=session_id,
        uploader_id=user.id,
        uploader_name=user.display_name,
        original_filename=original_name,
        stored_filename=stored_name,
        content_type=file.content_type or "application/octet-stream",
        size_bytes=total_bytes,
        uploaded_bytes=total_bytes,
        sha256=digest,
        is_complete=True,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)

    serialized = FileResponse.model_validate(rec)
    log_audit(db, "file_uploaded", f"name={original_name},size={total_bytes},sha256={digest[:12]}", session_id=session_id, user_id=user.id)
    await room_manager.broadcast(
        session_id,
        {"type": "file_available", "file": serialized.model_dump(mode="json")},
        exclude_user_id=user.id,
    )
    return serialized


@router.post("/init", response_model=FileResponse, status_code=201)
def init_resumable_upload(
    session_id: str,
    filename: str = Form(...),
    size_bytes: int = Form(...),
    content_type: str = Form(default="application/octet-stream"),
    expected_sha256: str = Form(default=""),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Initialize a chunked resumable file upload."""
    session = get_authorized_session(db, session_id, user)
    if not session.file_transfer_allowed:
        raise HTTPException(status_code=403, detail="File transfers are disabled for this session.")
    if size_bytes < 0 or size_bytes > settings.max_file_size_bytes:
        raise HTTPException(status_code=413, detail=f"File size must be between 0 and {settings.max_file_size_mb} MB.")

    safe_name = sanitize_filename(filename)
    _validate_extension(safe_name)

    session_dir = Path(settings.upload_dir) / session_id
    session_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}_{safe_name}"
    (session_dir / stored_name).touch()

    rec = FileRecord(
        session_id=session_id,
        uploader_id=user.id,
        uploader_name=user.display_name,
        original_filename=safe_name,
        stored_filename=stored_name,
        content_type=content_type,
        size_bytes=size_bytes,
        uploaded_bytes=0,
        sha256=expected_sha256.strip().lower(),
        is_complete=False,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return FileResponse.model_validate(rec)


@router.post("/{file_id}/chunk", response_model=FileResponse)
async def upload_chunk(
    session_id: str,
    file_id: str,
    offset: int = Form(...),
    chunk: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_authorized_session(db, session_id, user)
    rec = db.query(FileRecord).filter(FileRecord.id == file_id, FileRecord.session_id == session_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail="File record not found.")
    if rec.uploader_id != user.id:
        raise HTTPException(status_code=403, detail="Only the uploader can append chunks.")
    if rec.is_complete:
        return FileResponse.model_validate(rec)

    data = await chunk.read()
    dest = Path(settings.upload_dir) / session_id / rec.stored_filename
    if offset < 0 or offset > rec.uploaded_bytes:
        raise HTTPException(status_code=409, detail=f"Invalid offset {offset}; expected <= {rec.uploaded_bytes}.")

    with dest.open("r+b") as f:
        f.seek(offset)
        f.write(data)
        f.truncate(offset + len(data))

    rec.uploaded_bytes = offset + len(data)
    if rec.uploaded_bytes > settings.max_file_size_bytes:
        dest.unlink(missing_ok=True)
        db.delete(rec)
        db.commit()
        raise HTTPException(status_code=413, detail="File exceeds maximum allowed size.")

    if rec.uploaded_bytes >= rec.size_bytes:
        actual_hash = _compute_sha256(dest)
        if rec.sha256 and rec.sha256 != actual_hash:
            dest.unlink(missing_ok=True)
            db.delete(rec)
            db.commit()
            raise HTTPException(status_code=400, detail="SHA-256 integrity verification failed.")
        rec.sha256 = actual_hash
        rec.is_complete = True

    db.commit()
    db.refresh(rec)
    serialized = FileResponse.model_validate(rec)
    if rec.is_complete:
        await room_manager.broadcast(
            session_id,
            {"type": "file_available", "file": serialized.model_dump(mode="json")},
            exclude_user_id=user.id,
        )
    return serialized


@router.get("/{file_id}/download")
def download_file(
    session_id: str,
    file_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_authorized_session(db, session_id, user)
    rec = db.query(FileRecord).filter(FileRecord.id == file_id, FileRecord.session_id == session_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail="File not found.")
    if not rec.is_complete:
        raise HTTPException(status_code=409, detail="File upload is not yet complete.")

    path = Path(settings.upload_dir) / session_id / rec.stored_filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="Stored file missing from server.")

    return FastAPIFileResponse(
        path=str(path),
        filename=rec.original_filename,
        media_type="application/octet-stream",
        headers={
            "X-File-SHA256": rec.sha256,
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/{file_id}")
def delete_file(
    session_id: str,
    file_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_authorized_session(db, session_id, user)
    rec = db.query(FileRecord).filter(FileRecord.id == file_id, FileRecord.session_id == session_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail="File not found.")
    if rec.uploader_id != user.id:
        raise HTTPException(status_code=403, detail="Only the uploader can delete this file.")

    path = Path(settings.upload_dir) / session_id / rec.stored_filename
    if path.exists():
        path.unlink(missing_ok=True)
    db.delete(rec)
    db.commit()
    return {"status": "deleted", "file_id": file_id}
