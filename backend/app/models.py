"""Database models for users, teaching sessions, notes, whiteboards, chat, files, and audit logs."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=new_uuid)
    email = Column(String(255), unique=True, nullable=False, index=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    display_name = Column(String(120), nullable=False)
    role = Column(String(16), nullable=False, default="teacher")  # teacher | student
    password_hash = Column(String(255), nullable=False)
    auth_provider = Column(String(24), nullable=False, default="local")  # local | google
    google_sub = Column(String(128), unique=True, nullable=True, index=True)
    avatar_url = Column(String(512), nullable=True)
    student_folder_code = Column(String(24), unique=True, nullable=True, index=True)
    profile_id = Column(String(24), unique=True, nullable=True, index=True)
    folder_share_enabled = Column(Boolean, default=False, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_login_at = Column(DateTime(timezone=True), nullable=True)

    teacher_sessions = relationship(
        "TeachingSession", back_populates="teacher", foreign_keys="TeachingSession.teacher_id"
    )
    student_sessions = relationship(
        "TeachingSession", back_populates="student", foreign_keys="TeachingSession.student_id"
    )


class TeachingSession(Base):
    __tablename__ = "teaching_sessions"

    id = Column(String(36), primary_key=True, default=new_uuid)
    title = Column(String(200), nullable=False, default="Coding Lesson")
    access_code = Column(String(16), unique=True, nullable=False, index=True)
    status = Column(
        String(32), nullable=False, default="waiting"
    )  # waiting | pending_approval | active | rejected | ended | expired

    teacher_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    student_display_name = Column(String(120), nullable=True)

    # Granular explicit student permissions (ALL false/restricted until student approves!)
    screen_share_allowed = Column(Boolean, default=False, nullable=False)
    remote_control_allowed = Column(Boolean, default=False, nullable=False)
    control_paused = Column(Boolean, default=False, nullable=False)
    whiteboard_student_draw = Column(Boolean, default=True, nullable=False)
    file_transfer_allowed = Column(Boolean, default=True, nullable=False)
    voice_allowed = Column(Boolean, default=True, nullable=False)
    annotation_enabled = Column(Boolean, default=False, nullable=False)

    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    code_expires_at = Column(DateTime(timezone=True), nullable=False)
    started_at = Column(DateTime(timezone=True), nullable=True)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    duration_seconds = Column(Integer, default=0, nullable=False)

    teacher = relationship("User", back_populates="teacher_sessions", foreign_keys=[teacher_id])
    student = relationship("User", back_populates="student_sessions", foreign_keys=[student_id])
    notes = relationship("SessionNote", back_populates="session", cascade="all, delete-orphan")
    chat_messages = relationship("ChatMessage", back_populates="session", cascade="all, delete-orphan")
    files = relationship("FileRecord", back_populates="session", cascade="all, delete-orphan")
    snapshots = relationship("SessionSnapshot", back_populates="session", cascade="all, delete-orphan")


class SessionNote(Base):
    __tablename__ = "session_notes"

    id = Column(String(36), primary_key=True, default=new_uuid)
    session_id = Column(
        String(36), ForeignKey("teaching_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    owner_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title = Column(String(200), nullable=False, default="Untitled Note")
    content_html = Column(Text, nullable=False, default="")
    content_text = Column(Text, nullable=False, default="")
    is_shared = Column(Boolean, default=False, nullable=False)  # False = private teacher note
    version = Column(Integer, default=1, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    session = relationship("TeachingSession", back_populates="notes")


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(String(36), primary_key=True, default=new_uuid)
    session_id = Column(
        String(36), ForeignKey("teaching_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sender_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    sender_name = Column(String(120), nullable=False)
    sender_role = Column(String(16), nullable=False)
    message_type = Column(String(24), default="text", nullable=False)  # text | file | screenshot | code | system
    body = Column(Text, nullable=False, default="")
    attachment_file_id = Column(String(36), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    session = relationship("TeachingSession", back_populates="chat_messages")


class FileRecord(Base):
    __tablename__ = "file_records"

    id = Column(String(36), primary_key=True, default=new_uuid)
    session_id = Column(
        String(36), ForeignKey("teaching_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    uploader_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    uploader_name = Column(String(120), nullable=False)
    original_filename = Column(String(255), nullable=False)
    stored_filename = Column(String(255), nullable=False)
    content_type = Column(String(120), default="application/octet-stream", nullable=False)
    size_bytes = Column(Integer, default=0, nullable=False)
    uploaded_bytes = Column(Integer, default=0, nullable=False)
    sha256 = Column(String(64), nullable=False, default="")
    is_complete = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    session = relationship("TeachingSession", back_populates="files")


class SessionSnapshot(Base):
    __tablename__ = "session_snapshots"

    id = Column(String(36), primary_key=True, default=new_uuid)
    session_id = Column(
        String(36), ForeignKey("teaching_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    creator_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    kind = Column(String(32), nullable=False)  # screenshot | annotation | whiteboard
    title = Column(String(200), nullable=False, default="Snapshot")
    file_id = Column(String(36), ForeignKey("file_records.id", ondelete="SET NULL"), nullable=True)
    data_json = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    session = relationship("TeachingSession", back_populates="snapshots")


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"
    __table_args__ = (UniqueConstraint("jti", name="uq_revoked_jti"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    jti = Column(String(64), nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class EmailOtp(Base):
    __tablename__ = "email_otps"

    id = Column(String(36), primary_key=True, default=new_uuid)
    email = Column(String(255), nullable=False, index=True)
    code_hash = Column(String(255), nullable=False)
    role = Column(String(16), nullable=False, default="teacher")
    attempts = Column(Integer, default=0, nullable=False)
    used = Column(Boolean, default=False, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(String(36), nullable=True, index=True)
    user_id = Column(String(36), nullable=True, index=True)
    action = Column(String(64), nullable=False)
    detail = Column(Text, nullable=False, default="")
    ip_address = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class WorkspaceFolder(Base):
    __tablename__ = "workspace_folders"

    id = Column(String(36), primary_key=True, default=new_uuid)
    owner_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    description = Column(String(400), nullable=False, default="")
    color = Column(String(16), nullable=False, default="#6366F1")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    items = relationship("FolderItem", back_populates="folder", cascade="all, delete-orphan")


class FolderItem(Base):
    __tablename__ = "folder_items"

    id = Column(String(36), primary_key=True, default=new_uuid)
    folder_id = Column(String(36), ForeignKey("workspace_folders.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    kind = Column(String(24), nullable=False, default="note")  # note | code | link | checklist | file
    language = Column(String(32), nullable=False, default="Python")
    content = Column(Text, nullable=False, default="")
    tags = Column(String(240), nullable=False, default="")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    folder = relationship("WorkspaceFolder", back_populates="items")


class TodoItem(Base):
    __tablename__ = "todo_items"

    id = Column(String(36), primary_key=True, default=new_uuid)
    owner_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    folder_id = Column(String(36), ForeignKey("workspace_folders.id", ondelete="SET NULL"), nullable=True, index=True)
    title = Column(String(240), nullable=False)
    notes = Column(Text, nullable=False, default="")
    category = Column(String(48), nullable=False, default="Lesson Prep")
    priority = Column(String(16), nullable=False, default="medium")  # high | medium | low
    due_date = Column(String(32), nullable=False, default="")
    is_done = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
