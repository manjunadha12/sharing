"""WebSocket real-time endpoint: signalling, screen relay, permission-gated input, annotations, whiteboard, notes, chat, audio."""

from __future__ import annotations

import json
import logging
import time
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models import ChatMessage, TeachingSession, User
from app.security import decode_token, is_token_revoked
from app.ws_manager import PeerConnection, room_manager

logger = logging.getLogger("studio.ws")
router = APIRouter(tags=["WebSocket"])


def _authenticate_ws(token: str, session_id: str, db: Session) -> tuple[User, TeachingSession] | tuple[None, None]:
    if not token:
        return None, None
    try:
        payload = decode_token(token, expected_type="access")
    except Exception:
        return None, None
    jti = payload.get("jti", "")
    if jti and is_token_revoked(db, jti):
        return None, None
    user = db.query(User).filter(User.id == payload.get("sub"), User.is_active.is_(True)).first()
    if not user:
        return None, None
    session = db.query(TeachingSession).filter(TeachingSession.id == session_id).first()
    if not session:
        return None, None
    if session.teacher_id != user.id and session.student_id != user.id:
        return None, None
    return user, session


def _refresh_session(db: Session, session_id: str) -> TeachingSession | None:
    db.expire_all()
    return db.query(TeachingSession).filter(TeachingSession.id == session_id).first()


def _get_cached_perms(db: Session, room, session_id: str, ttl: float = 1.0) -> dict[str, Any] | None:
    """Avoid hitting PostgreSQL on every screen frame / mouse move; mutations invalidate instantly."""
    now = time.monotonic()
    if room.cached_perms is not None and (now - room.cached_perms_ts) < ttl:
        return room.cached_perms
    cur = _refresh_session(db, session_id)
    if not cur:
        room.cached_perms = None
        room.cached_perms_ts = now
        return None
    perms = {
        "status": cur.status,
        "screen_share_allowed": bool(cur.screen_share_allowed),
        "remote_control_allowed": bool(cur.remote_control_allowed),
        "control_paused": bool(cur.control_paused),
        "whiteboard_student_draw": bool(cur.whiteboard_student_draw),
        "file_transfer_allowed": bool(cur.file_transfer_allowed),
        "voice_allowed": bool(cur.voice_allowed),
        "annotation_enabled": bool(cur.annotation_enabled),
    }
    room.cached_perms = perms
    room.cached_perms_ts = now
    return perms


@router.websocket("/ws/sessions/{session_id}")
async def session_websocket(websocket: WebSocket, session_id: str):
    token = websocket.query_params.get("token", "")
    if not token:
        auth_header = websocket.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()

    db = SessionLocal()
    try:
        user, session = _authenticate_ws(token, session_id, db)
        if not user or not session:
            await websocket.close(code=4401, reason="Unauthorized or invalid session")
            return

        await websocket.accept()
        role = "teacher" if session.teacher_id == user.id else "student"
        peer = PeerConnection(
            websocket=websocket,
            user_id=user.id,
            display_name=user.display_name,
            role=role,
        )
        room = await room_manager.connect(session_id, peer)

        # Send initial presence + room state catch-up
        await websocket.send_json(
            {
                "type": "connected",
                "session_id": session_id,
                "role": role,
                "user_id": user.id,
                "display_name": user.display_name,
                "presence": room_manager.get_presence(session_id),
                "permissions": {
                    "status": session.status,
                    "screen_share_allowed": session.screen_share_allowed,
                    "remote_control_allowed": session.remote_control_allowed,
                    "control_paused": session.control_paused,
                    "whiteboard_student_draw": session.whiteboard_student_draw,
                    "file_transfer_allowed": session.file_transfer_allowed,
                    "voice_allowed": session.voice_allowed,
                    "annotation_enabled": session.annotation_enabled,
                },
                "annotations": room.annotations[-500:],
                "whiteboard_ops": room.whiteboard_ops[-1000:],
                "active_code_demo": room.active_code_demo,
            }
        )
        await room_manager.broadcast(
            session_id,
            {
                "type": "peer_joined",
                "user_id": user.id,
                "display_name": user.display_name,
                "role": role,
                "presence": room_manager.get_presence(session_id),
            },
            exclude_user_id=user.id,
        )

        while True:
            raw = await websocket.receive_text()
            if len(raw.encode("utf-8")) > settings.max_ws_frame_bytes:
                await websocket.send_json({"type": "error", "detail": "Message exceeds maximum frame size."})
                continue

            try:
                msg: dict[str, Any] = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_json({"type": "error", "detail": "Invalid JSON payload."})
                continue

            mtype = str(msg.get("type", ""))
            if mtype == "ping":
                await websocket.send_json({"type": "pong", "ts": msg.get("ts")})
                continue

            # WebRTC signalling relay (offer / answer / ice)
            if mtype in ("rtc_offer", "rtc_answer", "rtc_ice"):
                msg["from_user_id"] = user.id
                msg["from_role"] = role
                await room_manager.broadcast(session_id, msg, exclude_user_id=user.id)
                continue

            # Screen frame & monitor metadata (ONLY student -> teacher, and ONLY when screen_share_allowed!)
            if mtype in ("screen_frame", "monitor_list", "screen_config"):
                perms = _get_cached_perms(db, room, session_id)
                if not perms or perms["status"] != "active" or not perms["screen_share_allowed"]:
                    continue
                if role == "student":
                    if mtype == "screen_config":
                        room.last_screen_config = msg
                    msg["from_user_id"] = user.id
                    await room_manager.broadcast_to_role(session_id, "teacher", msg)
                elif mtype == "screen_config" and role == "teacher":
                    # Teacher requests monitor/quality adjustment
                    await room_manager.broadcast_to_role(session_id, "student", msg)
                continue

            # Remote mouse/keyboard/clipboard input (STRICTLY server-enforced consent!)
            if mtype == "input_event":
                perms = _get_cached_perms(db, room, session_id)
                if (
                    not perms
                    or perms["status"] != "active"
                    or not perms["remote_control_allowed"]
                    or perms["control_paused"]
                ):
                    await websocket.send_json(
                        {
                            "type": "control_denied",
                            "detail": "Remote control is not currently permitted or is paused by the student.",
                        }
                    )
                    continue
                if role != "teacher":
                    continue
                msg["from_user_id"] = user.id
                await room_manager.broadcast_to_role(session_id, "student", msg)
                continue

            # Live screen annotation overlay
            if mtype == "annotation_op":
                op = msg.get("op")
                if isinstance(op, dict):
                    room.annotations.append(op)
                    if len(room.annotations) > 2000:
                        room.annotations = room.annotations[-1500:]
                msg["from_user_id"] = user.id
                msg["from_role"] = role
                await room_manager.broadcast(session_id, msg, exclude_user_id=user.id)
                continue

            if mtype == "annotation_undo":
                if room.annotations:
                    target_id = msg.get("op_id")
                    if target_id:
                        room.annotations = [a for a in room.annotations if a.get("id") != target_id]
                    else:
                        room.annotations.pop()
                await room_manager.broadcast(session_id, msg, exclude_user_id=user.id)
                continue

            if mtype == "annotation_clear":
                room.annotations.clear()
                await room_manager.broadcast(session_id, msg, exclude_user_id=user.id)
                continue

            if mtype == "annotation_mode":
                msg["from_role"] = role
                await room_manager.broadcast(session_id, msg, exclude_user_id=user.id)
                continue

            # Digital whiteboard
            if mtype == "whiteboard_op":
                cur = _refresh_session(db, session_id)
                if role == "student" and cur and not cur.whiteboard_student_draw:
                    await websocket.send_json({"type": "error", "detail": "Whiteboard drawing is currently view-only for students."})
                    continue
                op = msg.get("op")
                if isinstance(op, dict):
                    room.whiteboard_ops.append(op)
                    if len(room.whiteboard_ops) > 3000:
                        room.whiteboard_ops = room.whiteboard_ops[-2000:]
                msg["from_user_id"] = user.id
                msg["from_role"] = role
                await room_manager.broadcast(session_id, msg, exclude_user_id=user.id)
                continue

            if mtype == "whiteboard_undo":
                if room.whiteboard_ops:
                    target_id = msg.get("op_id")
                    if target_id:
                        room.whiteboard_ops = [w for w in room.whiteboard_ops if w.get("id") != target_id]
                    else:
                        room.whiteboard_ops.pop()
                await room_manager.broadcast(session_id, msg, exclude_user_id=user.id)
                continue

            if mtype == "whiteboard_clear":
                cur = _refresh_session(db, session_id)
                if role == "student" and cur and not cur.whiteboard_student_draw:
                    continue
                room.whiteboard_ops.clear()
                await room_manager.broadcast(session_id, msg, exclude_user_id=user.id)
                continue

            # Live shared note sync
            if mtype in ("note_sync", "note_cursor"):
                msg["from_user_id"] = user.id
                msg["from_name"] = user.display_name
                msg["from_role"] = role
                await room_manager.broadcast(session_id, msg, exclude_user_id=user.id)
                continue

            # Code demonstration broadcast
            if mtype == "code_demo":
                room.active_code_demo = msg
                msg["from_user_id"] = user.id
                msg["from_name"] = user.display_name
                msg["from_role"] = role
                await room_manager.broadcast(session_id, msg, exclude_user_id=user.id)
                continue

            # Chat messages (persisted to database)
            if mtype in ("chat_message", "chat_screenshot"):
                body = str(msg.get("body", ""))[:8000]
                msg_kind = "screenshot" if mtype == "chat_screenshot" else str(msg.get("message_type", "text"))
                if msg_kind not in ("text", "file", "screenshot", "code", "system"):
                    msg_kind = "text"
                chat = ChatMessage(
                    session_id=session_id,
                    sender_id=user.id,
                    sender_name=user.display_name,
                    sender_role=role,
                    message_type=msg_kind,
                    body=body,
                    attachment_file_id=msg.get("attachment_file_id"),
                )
                db.add(chat)
                db.commit()
                db.refresh(chat)
                out_msg = {
                    "type": "chat_message",
                    "message": {
                        "id": chat.id,
                        "session_id": chat.session_id,
                        "sender_id": chat.sender_id,
                        "sender_name": chat.sender_name,
                        "sender_role": chat.sender_role,
                        "message_type": chat.message_type,
                        "body": chat.body,
                        "attachment_file_id": chat.attachment_file_id,
                        "created_at": chat.created_at.isoformat() if chat.created_at else "",
                    },
                }
                # Echo to both sender and receiver for consistent ordering
                await room_manager.broadcast(session_id, out_msg)
                continue

            if mtype == "chat_typing":
                await room_manager.broadcast(
                    session_id,
                    {"type": "chat_typing", "user_id": user.id, "display_name": user.display_name, "is_typing": bool(msg.get("is_typing"))},
                    exclude_user_id=user.id,
                )
                continue

            # Real-time voice audio relay (permission checked)
            if mtype == "audio_chunk":
                cur = _refresh_session(db, session_id)
                if not cur or cur.status != "active" or not cur.voice_allowed:
                    continue
                msg["from_user_id"] = user.id
                msg["from_role"] = role
                await room_manager.broadcast(session_id, msg, exclude_user_id=user.id)
                continue

            # File transfer progress coordination
            if mtype in ("file_progress", "file_cancel"):
                msg["from_user_id"] = user.id
                msg["from_role"] = role
                await room_manager.broadcast(session_id, msg, exclude_user_id=user.id)
                continue

            # Quality / latency feedback
            if mtype == "quality_report":
                msg["from_user_id"] = user.id
                msg["from_role"] = role
                await room_manager.broadcast(session_id, msg, exclude_user_id=user.id)
                continue

    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.warning("WS error in session %s: %s", session_id, exc)
    finally:
        if "user" in locals() and user:
            await room_manager.disconnect(session_id, user.id, websocket)
            await room_manager.broadcast(
                session_id,
                {
                    "type": "peer_left",
                    "user_id": user.id,
                    "display_name": user.display_name,
                    "presence": room_manager.get_presence(session_id),
                },
            )
        db.close()
