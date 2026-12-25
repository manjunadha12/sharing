"""Teaching session lifecycle, explicit student consent, permissions, and history."""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import desc, or_
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import ChatMessage, SessionNote, SessionSnapshot, TeachingSession, User
from app.schemas import (
    ApproveSessionRequest,
    ChatMessageResponse,
    CreateSessionRequest,
    GuestJoinRequest,
    GuestJoinResponse,
    JoinSessionRequest,
    SessionResponse,
    SnapshotCreateRequest,
    SnapshotResponse,
    UpdatePermissionsRequest,
    UserResponse,
)
from app.security import (
    create_token,
    enforce_rate_limit,
    generate_access_code,
    get_client_ip,
    get_current_user,
    hash_password,
    log_audit,
)
from app.ws_manager import room_manager

router = APIRouter(prefix="/api/sessions", tags=["Sessions"])


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def serialize_session(s: TeachingSession) -> SessionResponse:
    teacher_name = s.teacher.display_name if s.teacher else ""
    return SessionResponse(
        id=s.id,
        title=s.title,
        access_code=s.access_code,
        status=s.status,
        teacher_id=s.teacher_id,
        teacher_name=teacher_name,
        student_id=s.student_id,
        student_display_name=s.student_display_name,
        screen_share_allowed=s.screen_share_allowed,
        remote_control_allowed=s.remote_control_allowed,
        control_paused=s.control_paused,
        whiteboard_student_draw=s.whiteboard_student_draw,
        file_transfer_allowed=s.file_transfer_allowed,
        voice_allowed=s.voice_allowed,
        annotation_enabled=s.annotation_enabled,
        created_at=_ensure_utc(s.created_at),
        code_expires_at=_ensure_utc(s.code_expires_at),
        started_at=_ensure_utc(s.started_at),
        ended_at=_ensure_utc(s.ended_at),
        duration_seconds=s.duration_seconds or 0,
    )


def get_authorized_session(db: Session, session_id: str, user: User) -> TeachingSession:
    session = db.query(TeachingSession).filter(TeachingSession.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found.")
    if session.teacher_id != user.id and session.student_id != user.id:
        raise HTTPException(status_code=403, detail="You are not a participant of this session.")
    return session


@router.post("", response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
def create_session(
    payload: CreateSessionRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    enforce_rate_limit(request, "session_create", settings.rate_limit_api_per_min)
    if user.role != "teacher":
        raise HTTPException(status_code=403, detail="Only teacher accounts can create teaching sessions.")

    # Ensure unique temporary access code
    code = generate_access_code()
    for _ in range(10):
        if not db.query(TeachingSession).filter(TeachingSession.access_code == code).first():
            break
        code = generate_access_code()

    expire_mins = payload.code_expire_minutes or settings.session_code_expire_minutes
    now = datetime.now(timezone.utc)
    session = TeachingSession(
        title=payload.title.strip(),
        access_code=code,
        status="waiting",
        teacher_id=user.id,
        code_expires_at=now + timedelta(minutes=expire_mins),
    )
    db.add(session)
    db.commit()
    db.refresh(session)

    log_audit(db, "session_created", f"code={code}", session_id=session.id, user_id=user.id, ip_address=get_client_ip(request))
    return serialize_session(session)


@router.get("", response_model=List[SessionResponse])
def list_sessions(
    search: Optional[str] = Query(default=None, max_length=120),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(TeachingSession).filter(
        or_(TeachingSession.teacher_id == user.id, TeachingSession.student_id == user.id)
    )
    if search:
        pattern = f"%{search.strip()}%"
        q = q.filter(
            or_(
                TeachingSession.title.ilike(pattern),
                TeachingSession.access_code.ilike(pattern),
                TeachingSession.student_display_name.ilike(pattern),
            )
        )
    rows = q.order_by(desc(TeachingSession.created_at)).limit(100).all()
    return [serialize_session(r) for r in rows]


@router.get("/{session_id}", response_model=SessionResponse)
def get_session(
    session_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = get_authorized_session(db, session_id, user)
    return serialize_session(session)


@router.post("/join", response_model=SessionResponse)
async def join_session(
    payload: JoinSessionRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    enforce_rate_limit(request, "session_join", settings.rate_limit_auth_per_min)
    code = payload.access_code.strip().upper().replace(" ", "")
    if len(code) == 8 and "-" not in code:
        code = f"{code[:4]}-{code[4:]}"

    session = db.query(TeachingSession).filter(TeachingSession.access_code == code).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session code not found. Please double-check the code.")

    now = datetime.now(timezone.utc)
    if session.status in ("ended", "expired"):
        raise HTTPException(status_code=410, detail="This teaching session has ended.")
    if session.status == "waiting" and _ensure_utc(session.code_expires_at) < now:
        session.status = "expired"
        db.commit()
        raise HTTPException(status_code=410, detail="This temporary session code has expired.")
    if session.teacher_id == user.id:
        raise HTTPException(status_code=400, detail="You cannot join your own session as a student.")
    if session.student_id and session.student_id != user.id and session.status in ("active", "pending_approval"):
        raise HTTPException(status_code=409, detail="Another student is already connected to this session.")

    # Reset all remote permissions until student explicitly approves!
    session.student_id = user.id
    session.student_display_name = user.display_name
    session.status = "pending_approval"
    session.screen_share_allowed = False
    session.remote_control_allowed = False
    session.control_paused = False
    db.commit()
    db.refresh(session)

    log_audit(db, "student_joined_pending", f"student={user.display_name}", session_id=session.id, user_id=user.id, ip_address=get_client_ip(request))
    serialized = serialize_session(session)
    await room_manager.broadcast(
        session.id,
        {"type": "connection_request", "session": serialized.model_dump(mode="json")},
    )
    return serialized


@router.post("/guest-join", response_model=GuestJoinResponse)
async def guest_join_session(
    payload: GuestJoinRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Allow a student to join directly with a temporary session code and display name."""
    enforce_rate_limit(request, "session_guest_join", settings.rate_limit_auth_per_min)
    code = payload.access_code.strip().upper().replace(" ", "")
    if len(code) == 8 and "-" not in code:
        code = f"{code[:4]}-{code[4:]}"

    session = db.query(TeachingSession).filter(TeachingSession.access_code == code).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session code not found. Please double-check the code.")

    now = datetime.now(timezone.utc)
    if session.status in ("ended", "expired"):
        raise HTTPException(status_code=410, detail="This teaching session has ended.")
    if session.status == "waiting" and _ensure_utc(session.code_expires_at) < now:
        session.status = "expired"
        db.commit()
        raise HTTPException(status_code=410, detail="This temporary session code has expired.")
    if session.student_id and session.status in ("active", "pending_approval"):
        raise HTTPException(status_code=409, detail="Another student is already connected to this session.")

    # Create an ephemeral student identity tied to this session
    guest_suffix = uuid.uuid4().hex[:10]
    guest_user = User(
        email=f"guest_{guest_suffix}@studio.local",
        username=f"student_{guest_suffix}",
        display_name=payload.display_name.strip(),
        role="student",
        password_hash=hash_password(secrets.token_urlsafe(32)),
        last_login_at=now,
    )
    db.add(guest_user)
    db.flush()

    session.student_id = guest_user.id
    session.student_display_name = guest_user.display_name
    session.status = "pending_approval"
    session.screen_share_allowed = False
    session.remote_control_allowed = False
    session.control_paused = False
    db.commit()
    db.refresh(session)
    db.refresh(guest_user)

    access_token, _, _ = create_token(guest_user.id, "student", token_type="access")
    refresh_token, _, _ = create_token(guest_user.id, "student", token_type="refresh")

    serialized = serialize_session(session)
    log_audit(db, "guest_student_joined_pending", f"student={guest_user.display_name}", session_id=session.id, user_id=guest_user.id, ip_address=get_client_ip(request))
    await room_manager.broadcast(
        session.id,
        {"type": "connection_request", "session": serialized.model_dump(mode="json")},
    )
    return GuestJoinResponse(
        session=serialized,
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.access_token_expire_minutes * 60,
        user=UserResponse.model_validate(guest_user),
    )


@router.post("/{session_id}/approve", response_model=SessionResponse)
async def approve_session(
    session_id: str,
    payload: ApproveSessionRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Explicit student approval/rejection endpoint. Teachers CANNOT self-approve."""
    session = get_authorized_session(db, session_id, user)
    if session.student_id != user.id:
        raise HTTPException(
            status_code=403,
            detail="Only the student can approve or reject remote access requests.",
        )

    now = datetime.now(timezone.utc)
    if payload.approved:
        session.status = "active"
        session.started_at = session.started_at or now
        session.screen_share_allowed = payload.screen_share_allowed
        session.remote_control_allowed = payload.remote_control_allowed
        session.control_paused = False
        session.whiteboard_student_draw = payload.whiteboard_student_draw
        session.file_transfer_allowed = payload.file_transfer_allowed
        session.voice_allowed = payload.voice_allowed
        event_type = "session_approved"
    else:
        session.status = "rejected"
        session.screen_share_allowed = False
        session.remote_control_allowed = False
        session.control_paused = True
        session.ended_at = now
        event_type = "session_rejected"

    db.commit()
    db.refresh(session)

    log_audit(
        db,
        event_type,
        f"screen={session.screen_share_allowed},control={session.remote_control_allowed}",
        session_id=session.id,
        user_id=user.id,
        ip_address=get_client_ip(request),
    )
    serialized = serialize_session(session)
    room_manager.update_room_perms(session.id, {
        "status": session.status,
        "screen_share_allowed": bool(session.screen_share_allowed),
        "remote_control_allowed": bool(session.remote_control_allowed),
        "control_paused": bool(session.control_paused),
        "whiteboard_student_draw": bool(session.whiteboard_student_draw),
        "file_transfer_allowed": bool(session.file_transfer_allowed),
        "voice_allowed": bool(session.voice_allowed),
        "annotation_enabled": bool(session.annotation_enabled),
    })
    await room_manager.broadcast(
        session.id,
        {"type": event_type, "session": serialized.model_dump(mode="json")},
    )
    return serialized


@router.patch("/{session_id}/permissions", response_model=SessionResponse)
async def update_permissions(
    session_id: str,
    payload: UpdatePermissionsRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Student can toggle ALL permissions including screen sharing and remote control.
    Teacher can only adjust annotation_enabled or whiteboard_student_draw, never escalate remote access.
    """
    session = get_authorized_session(db, session_id, user)
    is_student = session.student_id == user.id
    is_teacher = session.teacher_id == user.id

    if not is_student:
        # Enforce strict privilege boundary: teacher cannot grant themselves screen/control/voice/file access
        for field_name in ("screen_share_allowed", "remote_control_allowed", "file_transfer_allowed", "voice_allowed"):
            if getattr(payload, field_name) is not None:
                raise HTTPException(
                    status_code=403,
                    detail="Only the student can grant or revoke screen sharing, remote control, file, or voice permissions.",
                )
        if payload.control_paused is False:
            raise HTTPException(
                status_code=403,
                detail="Only the student can resume remote control.",
            )

    if is_student or is_teacher:
        if payload.annotation_enabled is not None:
            session.annotation_enabled = payload.annotation_enabled
        if payload.whiteboard_student_draw is not None and is_teacher:
            session.whiteboard_student_draw = payload.whiteboard_student_draw
        if payload.control_paused is not None:
            session.control_paused = payload.control_paused

    if is_student:
        if payload.screen_share_allowed is not None:
            session.screen_share_allowed = payload.screen_share_allowed
        if payload.remote_control_allowed is not None:
            session.remote_control_allowed = payload.remote_control_allowed
        if payload.file_transfer_allowed is not None:
            session.file_transfer_allowed = payload.file_transfer_allowed
        if payload.voice_allowed is not None:
            session.voice_allowed = payload.voice_allowed
        if payload.whiteboard_student_draw is not None:
            session.whiteboard_student_draw = payload.whiteboard_student_draw

    db.commit()
    db.refresh(session)

    serialized = serialize_session(session)
    log_audit(
        db,
        "permissions_updated",
        f"by={user.role},screen={session.screen_share_allowed},control={session.remote_control_allowed},paused={session.control_paused}",
        session_id=session.id,
        user_id=user.id,
    )
    room_manager.update_room_perms(session.id, {
        "status": session.status,
        "screen_share_allowed": bool(session.screen_share_allowed),
        "remote_control_allowed": bool(session.remote_control_allowed),
        "control_paused": bool(session.control_paused),
        "whiteboard_student_draw": bool(session.whiteboard_student_draw),
        "file_transfer_allowed": bool(session.file_transfer_allowed),
        "voice_allowed": bool(session.voice_allowed),
        "annotation_enabled": bool(session.annotation_enabled),
    })
    await room_manager.broadcast(
        session.id,
        {"type": "permissions_updated", "session": serialized.model_dump(mode="json")},
    )
    return serialized


@router.post("/{session_id}/end", response_model=SessionResponse)
async def end_session(
    session_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = get_authorized_session(db, session_id, user)
    now = datetime.now(timezone.utc)
    if session.status != "ended":
        session.status = "ended"
        session.ended_at = now
        session.screen_share_allowed = False
        session.remote_control_allowed = False
        session.control_paused = True
        if session.started_at:
            started = _ensure_utc(session.started_at)
            session.duration_seconds = max(0, int((now - started).total_seconds()))
        db.commit()
        db.refresh(session)

    serialized = serialize_session(session)
    log_audit(db, "session_ended", f"by={user.role}", session_id=session.id, user_id=user.id)
    await room_manager.broadcast(
        session.id,
        {"type": "session_ended", "ended_by": user.role, "session": serialized.model_dump(mode="json")},
    )
    room_manager.clear_room(session.id)
    return serialized


@router.delete("/{session_id}")
def delete_session(
    session_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = get_authorized_session(db, session_id, user)
    if session.teacher_id != user.id and session.student_id != user.id:
        raise HTTPException(status_code=403, detail="Not permitted to delete this session.")
    room_manager.clear_room(session.id)
    db.delete(session)
    db.commit()
    log_audit(db, "session_deleted", session_id=session_id, user_id=user.id)
    return {"status": "deleted", "session_id": session_id}


@router.get("/{session_id}/messages", response_model=List[ChatMessageResponse])
def get_chat_history(
    session_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_authorized_session(db, session_id, user)
    msgs = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at.asc())
        .limit(500)
        .all()
    )
    return [ChatMessageResponse.model_validate(m) for m in msgs]


@router.post("/{session_id}/snapshots", response_model=SnapshotResponse, status_code=201)
def create_snapshot(
    session_id: str,
    payload: SnapshotCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_authorized_session(db, session_id, user)
    snap = SessionSnapshot(
        session_id=session_id,
        creator_id=user.id,
        kind=payload.kind,
        title=payload.title,
        file_id=payload.file_id,
        data_json=payload.data_json,
    )
    db.add(snap)
    db.commit()
    db.refresh(snap)
    return SnapshotResponse.model_validate(snap)


@router.get("/{session_id}/snapshots", response_model=List[SnapshotResponse])
def list_snapshots(
    session_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    get_authorized_session(db, session_id, user)
    snaps = (
        db.query(SessionSnapshot)
        .filter(SessionSnapshot.session_id == session_id)
        .order_by(desc(SessionSnapshot.created_at))
        .all()
    )
    return [SnapshotResponse.model_validate(s) for s in snaps]


@router.get("/{session_id}/export")
def export_session_material(
    session_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = get_authorized_session(db, session_id, user)
    notes = (
        db.query(SessionNote)
        .filter(
            SessionNote.session_id == session_id,
            or_(SessionNote.is_shared.is_(True), SessionNote.owner_id == user.id),
        )
        .all()
    )
    messages = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )
    snaps = db.query(SessionSnapshot).filter(SessionSnapshot.session_id == session_id).all()
    return {
        "session": serialize_session(session).model_dump(mode="json"),
        "notes": [
            {
                "id": n.id,
                "title": n.title,
                "is_shared": n.is_shared,
                "content_html": n.content_html,
                "content_text": n.content_text,
                "updated_at": _ensure_utc(n.updated_at).isoformat() if n.updated_at else None,
            }
            for n in notes
        ],
        "chat_messages": [ChatMessageResponse.model_validate(m).model_dump(mode="json") for m in messages],
        "snapshots": [SnapshotResponse.model_validate(s).model_dump(mode="json") for s in snaps],
    }
