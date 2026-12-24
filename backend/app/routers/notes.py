"""Notes API with strict Private vs Shared enforcement and optimistic versioning."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import SessionNote, User
from app.routers.sessions import get_authorized_session
from app.schemas import NoteCreateRequest, NoteResponse, NoteUpdateRequest
from app.security import get_current_user
from app.ws_manager import room_manager

router = APIRouter(prefix="/api/sessions/{session_id}/notes", tags=["Notes"])


@router.get("", response_model=List[NoteResponse])
def list_notes(
    session_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_authorized_session(db, session_id, user)
    notes = (
        db.query(SessionNote)
        .filter(
            SessionNote.session_id == session_id,
            or_(SessionNote.is_shared.is_(True), SessionNote.owner_id == user.id),
        )
        .order_by(SessionNote.updated_at.desc())
        .all()
    )
    return [NoteResponse.model_validate(n) for n in notes]


@router.post("", response_model=NoteResponse, status_code=status.HTTP_201_CREATED)
async def create_note(
    session_id: str,
    payload: NoteCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_authorized_session(db, session_id, user)
    note = SessionNote(
        session_id=session_id,
        owner_id=user.id,
        title=payload.title.strip(),
        content_html=payload.content_html,
        content_text=payload.content_text,
        is_shared=payload.is_shared,
        version=1,
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    serialized = NoteResponse.model_validate(note)
    if note.is_shared:
        await room_manager.broadcast(
            session_id,
            {"type": "note_created", "note": serialized.model_dump(mode="json")},
            exclude_user_id=user.id,
        )
    return serialized


@router.put("/{note_id}", response_model=NoteResponse)
async def update_note(
    session_id: str,
    note_id: str,
    payload: NoteUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_authorized_session(db, session_id, user)
    note = (
        db.query(SessionNote)
        .filter(SessionNote.id == note_id, SessionNote.session_id == session_id)
        .first()
    )
    if not note:
        raise HTTPException(status_code=404, detail="Note not found.")
    if not note.is_shared and note.owner_id != user.id:
        raise HTTPException(status_code=403, detail="You cannot edit another user's private note.")

    if payload.title is not None:
        note.title = payload.title.strip()
    if payload.content_html is not None:
        note.content_html = payload.content_html
    if payload.content_text is not None:
        note.content_text = payload.content_text
    if payload.is_shared is not None and note.owner_id == user.id:
        note.is_shared = payload.is_shared
    note.version = (note.version or 1) + 1
    note.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(note)

    serialized = NoteResponse.model_validate(note)
    if note.is_shared:
        await room_manager.broadcast(
            session_id,
            {"type": "note_updated", "note": serialized.model_dump(mode="json"), "updated_by": user.id},
            exclude_user_id=user.id,
        )
    return serialized


@router.delete("/{note_id}")
async def delete_note(
    session_id: str,
    note_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_authorized_session(db, session_id, user)
    note = (
        db.query(SessionNote)
        .filter(SessionNote.id == note_id, SessionNote.session_id == session_id)
        .first()
    )
    if not note:
        raise HTTPException(status_code=404, detail="Note not found.")
    if note.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Only the note creator can delete this note.")

    was_shared = note.is_shared
    db.delete(note)
    db.commit()
    if was_shared:
        await room_manager.broadcast(
            session_id,
            {"type": "note_deleted", "note_id": note_id},
            exclude_user_id=user.id,
        )
    return {"status": "deleted", "note_id": note_id}
