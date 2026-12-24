"""Pydantic schemas for request/response validation."""

from __future__ import annotations

from datetime import datetime
from typing import Any, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


# --- Auth ---
class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    username: str = Field(min_length=3, max_length=40, pattern=r"^[a-zA-Z0-9_.-]+$")
    display_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=8, max_length=128)
    role: str = Field(default="teacher")

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        v = v.strip().lower()
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("Please provide a valid email address.")
        return v

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        v = v.strip().lower()
        if v not in ("teacher", "student"):
            raise ValueError("Role must be 'teacher' or 'student'.")
        return v


class LoginRequest(BaseModel):
    identifier: str = Field(min_length=3, max_length=255)  # email or username
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str


class OtpRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    role: str = Field(default="teacher", pattern=r"^(teacher|student)$")

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        v = v.strip().lower()
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("Please provide a valid email address.")
        return v


class OtpVerifyRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    code: str = Field(min_length=6, max_length=8)
    display_name: str = Field(default="", max_length=100)
    role: str = Field(default="teacher", pattern=r"^(teacher|student)$")

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return v.strip().lower()


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    username: str
    display_name: str
    role: str
    profile_id: Optional[str] = None
    auth_provider: str = "local"
    avatar_url: Optional[str] = None
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


# --- Sessions ---
class CreateSessionRequest(BaseModel):
    title: str = Field(default="Coding Lesson", min_length=1, max_length=200)
    code_expire_minutes: Optional[int] = Field(default=None, ge=5, le=120)


class JoinSessionRequest(BaseModel):
    access_code: str = Field(min_length=6, max_length=16)


class GuestJoinRequest(BaseModel):
    access_code: str = Field(min_length=6, max_length=16)
    display_name: str = Field(min_length=1, max_length=80)


class ApproveSessionRequest(BaseModel):
    approved: bool
    screen_share_allowed: bool = True
    remote_control_allowed: bool = False  # Separate explicit consent!
    whiteboard_student_draw: bool = True
    file_transfer_allowed: bool = True
    voice_allowed: bool = True


class UpdatePermissionsRequest(BaseModel):
    screen_share_allowed: Optional[bool] = None
    remote_control_allowed: Optional[bool] = None
    control_paused: Optional[bool] = None
    whiteboard_student_draw: Optional[bool] = None
    file_transfer_allowed: Optional[bool] = None
    voice_allowed: Optional[bool] = None
    annotation_enabled: Optional[bool] = None


class SessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    access_code: str
    status: str
    teacher_id: str
    teacher_name: str = ""
    student_id: Optional[str] = None
    student_display_name: Optional[str] = None
    screen_share_allowed: bool
    remote_control_allowed: bool
    control_paused: bool
    whiteboard_student_draw: bool
    file_transfer_allowed: bool
    voice_allowed: bool
    annotation_enabled: bool
    created_at: datetime
    code_expires_at: datetime
    started_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    duration_seconds: int = 0


class GuestJoinResponse(BaseModel):
    session: SessionResponse
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


# --- Notes ---
class NoteCreateRequest(BaseModel):
    title: str = Field(default="Untitled Note", min_length=1, max_length=200)
    content_html: str = ""
    content_text: str = ""
    is_shared: bool = False


class NoteUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    content_html: Optional[str] = None
    content_text: Optional[str] = None
    is_shared: Optional[bool] = None
    base_version: Optional[int] = None


class NoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    session_id: str
    owner_id: str
    title: str
    content_html: str
    content_text: str
    is_shared: bool
    version: int
    updated_at: datetime
    created_at: datetime


# --- Chat ---
class ChatMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    session_id: str
    sender_id: Optional[str] = None
    sender_name: str
    sender_role: str
    message_type: str
    body: str
    attachment_file_id: Optional[str] = None
    created_at: datetime


# --- Files ---
class FileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    session_id: str
    uploader_id: Optional[str] = None
    uploader_name: str
    original_filename: str
    content_type: str
    size_bytes: int
    uploaded_bytes: int
    sha256: str
    is_complete: bool
    created_at: datetime


# --- Snapshots ---
class SnapshotCreateRequest(BaseModel):
    kind: str = Field(pattern=r"^(screenshot|annotation|whiteboard)$")
    title: str = Field(default="Snapshot", max_length=200)
    file_id: Optional[str] = None
    data_json: Optional[str] = None


class SnapshotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    session_id: str
    kind: str
    title: str
    file_id: Optional[str] = None
    data_json: Optional[str] = None
    created_at: datetime


# --- ICE / RTC ---
class IceServersResponse(BaseModel):
    ice_servers: List[dict[str, Any]]
    turn_configured: bool
    ttl_seconds: int


# --- Workspace Folders & Saved Items ---
class FolderCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=400)
    color: str = Field(default="#6366F1", max_length=16)


class FolderUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=400)
    color: Optional[str] = Field(default=None, max_length=16)


class FolderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_id: str
    name: str
    description: str
    color: str
    item_count: int = 0
    created_at: datetime
    updated_at: datetime


class FolderItemCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    kind: str = Field(default="note", pattern=r"^(note|code|link|checklist|file)$")
    language: str = Field(default="Python", max_length=32)
    content: str = ""
    tags: str = Field(default="", max_length=240)


class FolderItemUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    kind: Optional[str] = Field(default=None, pattern=r"^(note|code|link|checklist|file)$")
    language: Optional[str] = Field(default=None, max_length=32)
    content: Optional[str] = None
    tags: Optional[str] = Field(default=None, max_length=240)
    folder_id: Optional[str] = None


class FolderItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    folder_id: str
    owner_id: str
    title: str
    kind: str
    language: str
    content: str
    tags: str
    created_at: datetime
    updated_at: datetime


# --- To-Do List ---
class TodoCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    notes: str = ""
    category: str = Field(default="Lesson Prep", max_length=48)
    priority: str = Field(default="medium", pattern=r"^(high|medium|low)$")
    due_date: str = Field(default="", max_length=32)
    folder_id: Optional[str] = None


class TodoUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=240)
    notes: Optional[str] = None
    category: Optional[str] = Field(default=None, max_length=48)
    priority: Optional[str] = Field(default=None, pattern=r"^(high|medium|low)$")
    due_date: Optional[str] = Field(default=None, max_length=32)
    is_done: Optional[bool] = None
    folder_id: Optional[str] = None


class TodoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_id: str
    folder_id: Optional[str] = None
    title: str
    notes: str
    category: str
    priority: str
    due_date: str
    is_done: bool
    created_at: datetime
    updated_at: datetime
