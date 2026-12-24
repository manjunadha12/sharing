"""Personal Workspace API: Persistent Folders, Saved Items Vault, and To-Do List."""

from __future__ import annotations

from datetime import datetime, timezone
import secrets
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import FolderItem, TodoItem, User, WorkspaceFolder
from app.schemas import (
    FolderCreateRequest,
    FolderItemCreateRequest,
    FolderItemResponse,
    FolderItemUpdateRequest,
    FolderResponse,
    FolderUpdateRequest,
    TodoCreateRequest,
    TodoResponse,
    TodoUpdateRequest,
)
from app.security import get_current_user

router = APIRouter(prefix="/api", tags=["Workspace"])


def _serialize_folder(db: Session, f: WorkspaceFolder) -> FolderResponse:
    count = db.query(func.count(FolderItem.id)).filter(FolderItem.folder_id == f.id).scalar() or 0
    return FolderResponse(
        id=f.id,
        owner_id=f.owner_id,
        name=f.name,
        description=f.description,
        color=f.color,
        item_count=int(count),
        created_at=f.created_at,
        updated_at=f.updated_at,
    )


# --- Folders ---
@router.get("/folders", response_model=List[FolderResponse])
def list_folders(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(WorkspaceFolder)
        .filter(WorkspaceFolder.owner_id == user.id)
        .order_by(desc(WorkspaceFolder.updated_at))
        .all()
    )
    return [_serialize_folder(db, r) for r in rows]


@router.post("/folders", response_model=FolderResponse, status_code=status.HTTP_201_CREATED)
def create_folder(
    payload: FolderCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    folder = WorkspaceFolder(
        owner_id=user.id,
        name=payload.name.strip(),
        description=payload.description.strip(),
        color=payload.color.strip() or "#6366F1",
    )
    db.add(folder)
    db.commit()
    db.refresh(folder)
    return _serialize_folder(db, folder)


@router.put("/folders/{folder_id}", response_model=FolderResponse)
def update_folder(
    folder_id: str,
    payload: FolderUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    folder = db.query(WorkspaceFolder).filter(WorkspaceFolder.id == folder_id, WorkspaceFolder.owner_id == user.id).first()
    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found.")
    if payload.name is not None:
        folder.name = payload.name.strip()
    if payload.description is not None:
        folder.description = payload.description.strip()
    if payload.color is not None:
        folder.color = payload.color.strip()
    folder.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(folder)
    return _serialize_folder(db, folder)


@router.delete("/folders/{folder_id}")
def delete_folder(folder_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    folder = db.query(WorkspaceFolder).filter(WorkspaceFolder.id == folder_id, WorkspaceFolder.owner_id == user.id).first()
    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found.")
    db.delete(folder)
    db.commit()
    return {"status": "deleted", "folder_id": folder_id}


# --- Folder Items ---
@router.get("/folders/{folder_id}/items", response_model=List[FolderItemResponse])
def list_folder_items(
    folder_id: str,
    search: Optional[str] = Query(default=None, max_length=120),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    folder = db.query(WorkspaceFolder).filter(WorkspaceFolder.id == folder_id, WorkspaceFolder.owner_id == user.id).first()
    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found.")
    q = db.query(FolderItem).filter(FolderItem.folder_id == folder_id, FolderItem.owner_id == user.id)
    if search:
        pat = f"%{search.strip()}%"
        q = q.filter(FolderItem.title.ilike(pat) | FolderItem.content.ilike(pat) | FolderItem.tags.ilike(pat))
    return [FolderItemResponse.model_validate(i) for i in q.order_by(desc(FolderItem.updated_at)).all()]


@router.post("/folders/{folder_id}/items", response_model=FolderItemResponse, status_code=status.HTTP_201_CREATED)
def create_folder_item(
    folder_id: str,
    payload: FolderItemCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    folder = db.query(WorkspaceFolder).filter(WorkspaceFolder.id == folder_id, WorkspaceFolder.owner_id == user.id).first()
    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found.")
    item = FolderItem(
        folder_id=folder_id,
        owner_id=user.id,
        title=payload.title.strip(),
        kind=payload.kind,
        language=payload.language,
        content=payload.content,
        tags=payload.tags.strip(),
    )
    folder.updated_at = datetime.now(timezone.utc)
    db.add(item)
    db.commit()
    db.refresh(item)
    return FolderItemResponse.model_validate(item)


@router.put("/folders/{folder_id}/items/{item_id}", response_model=FolderItemResponse)
def update_folder_item(
    folder_id: str,
    item_id: str,
    payload: FolderItemUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = db.query(FolderItem).filter(
        FolderItem.id == item_id, FolderItem.folder_id == folder_id, FolderItem.owner_id == user.id
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found.")
    if payload.title is not None:
        item.title = payload.title.strip()
    if payload.kind is not None:
        item.kind = payload.kind
    if payload.language is not None:
        item.language = payload.language
    if payload.content is not None:
        item.content = payload.content
    if payload.tags is not None:
        item.tags = payload.tags.strip()
    if payload.folder_id is not None:
        target = db.query(WorkspaceFolder).filter(WorkspaceFolder.id == payload.folder_id, WorkspaceFolder.owner_id == user.id).first()
        if not target:
            raise HTTPException(status_code=404, detail="Destination folder not found.")
        item.folder_id = target.id
    item.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(item)
    return FolderItemResponse.model_validate(item)


@router.delete("/folders/{folder_id}/items/{item_id}")
def delete_folder_item(
    folder_id: str,
    item_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = db.query(FolderItem).filter(
        FolderItem.id == item_id, FolderItem.folder_id == folder_id, FolderItem.owner_id == user.id
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found.")
    db.delete(item)
    db.commit()
    return {"status": "deleted", "item_id": item_id}


# --- To-Do List ---
@router.get("/todos", response_model=List[TodoResponse])
def list_todos(
    folder_id: Optional[str] = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(TodoItem).filter(TodoItem.owner_id == user.id)
    if folder_id:
        q = q.filter(TodoItem.folder_id == folder_id)
    rows = q.order_by(TodoItem.is_done.asc(), desc(TodoItem.created_at)).all()
    return [TodoResponse.model_validate(r) for r in rows]


@router.post("/todos", response_model=TodoResponse, status_code=status.HTTP_201_CREATED)
def create_todo(
    payload: TodoCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    todo = TodoItem(
        owner_id=user.id,
        folder_id=payload.folder_id or None,
        title=payload.title.strip(),
        notes=payload.notes,
        category=payload.category.strip() or "Lesson Prep",
        priority=payload.priority,
        due_date=payload.due_date.strip(),
        is_done=False,
    )
    db.add(todo)
    db.commit()
    db.refresh(todo)
    return TodoResponse.model_validate(todo)


@router.put("/todos/{todo_id}", response_model=TodoResponse)
def update_todo(
    todo_id: str,
    payload: TodoUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    todo = db.query(TodoItem).filter(TodoItem.id == todo_id, TodoItem.owner_id == user.id).first()
    if not todo:
        raise HTTPException(status_code=404, detail="To-do item not found.")
    if payload.title is not None:
        todo.title = payload.title.strip()
    if payload.notes is not None:
        todo.notes = payload.notes
    if payload.category is not None:
        todo.category = payload.category.strip()
    if payload.priority is not None:
        todo.priority = payload.priority
    if payload.due_date is not None:
        todo.due_date = payload.due_date.strip()
    if payload.is_done is not None:
        todo.is_done = payload.is_done
    if payload.folder_id is not None:
        todo.folder_id = payload.folder_id or None
    todo.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(todo)
    return TodoResponse.model_validate(todo)


@router.delete("/todos/{todo_id}")
def delete_todo(todo_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    todo = db.query(TodoItem).filter(TodoItem.id == todo_id, TodoItem.owner_id == user.id).first()
    if not todo:
        raise HTTPException(status_code=404, detail="To-do item not found.")
    db.delete(todo)
    db.commit()
    return {"status": "deleted", "todo_id": todo_id}


# --- Unique Student Folder Code & Consent-Gated Read-Only Lookup ---
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _generate_student_code(db: Session) -> str:
    for _ in range(30):
        part1 = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(4))
        part2 = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(4))
        code = f"STU-{part1}-{part2}"
        if not db.query(User.id).filter(User.student_folder_code == code).first():
            return code
    return f"STU-{secrets.token_hex(4).upper()}"


def _normalize_student_code(raw: str) -> str:
    cleaned = "".join(ch for ch in raw.upper() if ch.isalnum())
    if cleaned.startswith("STU") and len(cleaned) == 11:
        return f"STU-{cleaned[3:7]}-{cleaned[7:11]}"
    if len(cleaned) == 8:
        return f"STU-{cleaned[:4]}-{cleaned[4:]}"
    return raw.strip().upper()


class FolderShareToggleRequest(BaseModel):
    enabled: bool


@router.get("/student-code")
def get_student_code(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not user.student_folder_code:
        user.student_folder_code = user.profile_id or _generate_student_code(db)
        if not user.profile_id:
            user.profile_id = user.student_folder_code
        db.commit()
        db.refresh(user)
    return {
        "student_folder_code": user.student_folder_code,
        "profile_id": user.profile_id or user.student_folder_code,
        "folder_share_enabled": bool(user.folder_share_enabled),
    }


@router.post("/student-code/regenerate")
def regenerate_student_code(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    new_code = _generate_student_code(db)
    user.student_folder_code = new_code
    if user.role == "student":
        user.profile_id = new_code
    db.commit()
    db.refresh(user)
    return {
        "student_folder_code": user.student_folder_code,
        "profile_id": user.profile_id or user.student_folder_code,
        "folder_share_enabled": bool(user.folder_share_enabled),
    }


@router.patch("/student-code/sharing")
def set_student_folder_sharing(
    payload: FolderShareToggleRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not user.student_folder_code:
        user.student_folder_code = _generate_student_code(db)
    user.folder_share_enabled = bool(payload.enabled)
    db.commit()
    db.refresh(user)
    return {
        "student_folder_code": user.student_folder_code,
        "folder_share_enabled": bool(user.folder_share_enabled),
    }


@router.get("/student-lookup/{code}")
def lookup_student_by_code(
    code: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Resolve a student or teacher Profile ID (STU-/TCH-XXXX-XXXX) to their display name for Chat."""
    norm = _normalize_student_code(code)
    from sqlalchemy import or_
    target = db.query(User).filter(or_(User.profile_id == norm, User.student_folder_code == norm)).first()
    if not target:
        raise HTTPException(status_code=404, detail=f"No account found with Profile ID '{norm}'.")
    return {
        "student_id": target.id,
        "display_name": target.display_name,
        "role": target.role,
        "profile_id": target.profile_id or target.student_folder_code or norm,
        "student_folder_code": target.student_folder_code or target.profile_id or norm,
        "folder_share_enabled": bool(target.folder_share_enabled),
    }


@router.get("/student-folders/{code}")
def lookup_student_folders(
    code: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    norm = _normalize_student_code(code)
    student = db.query(User).filter(User.student_folder_code == norm).first()
    if not student:
        raise HTTPException(status_code=404, detail=f"No student found with code '{norm}'.")
    if not student.folder_share_enabled:
        raise HTTPException(
            status_code=403,
            detail="Folder sharing is turned OFF by this student. Ask them to enable 'Allow teacher to view my saved folders' in Student Studio.",
        )
    folders = (
        db.query(WorkspaceFolder)
        .filter(WorkspaceFolder.owner_id == student.id)
        .order_by(desc(WorkspaceFolder.updated_at))
        .all()
    )
    items_by_folder: dict[str, list[dict]] = {}
    folder_list: list[dict] = []
    for f in folders:
        rows = (
            db.query(FolderItem)
            .filter(FolderItem.folder_id == f.id, FolderItem.owner_id == student.id)
            .order_by(desc(FolderItem.updated_at))
            .all()
        )
        folder_list.append(
            {
                "id": f.id,
                "name": f.name,
                "description": f.description,
                "color": f.color,
                "item_count": len(rows),
            }
        )
        items_by_folder[f.id] = [
            {
                "id": i.id,
                "folder_id": i.folder_id,
                "title": i.title,
                "kind": i.kind,
                "language": i.language,
                "content": i.content,
                "tags": i.tags,
                "updated_at": i.updated_at.isoformat() if i.updated_at else "",
            }
            for i in rows
        ]
    return {
        "student_name": student.display_name,
        "student_folder_code": student.student_folder_code,
        "read_only": True,
        "folders": folder_list,
        "items_by_folder": items_by_folder,
    }
