"""REST API client for Remote Coding Teaching Studio backend."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Callable, Optional

import httpx


class APIError(Exception):
    def __init__(self, message: str, status_code: int = 0) -> None:
        super().__init__(message)
        self.status_code = status_code


class APIClient:
    def __init__(self, base_url: str, timeout: float = 20.0) -> None:
        self.base_url = base_url.strip().rstrip("/")
        self.access_token: str = ""
        self.refresh_token: str = ""
        self.current_user: Optional[dict[str, Any]] = None
        self.timeout = timeout

    def set_server_url(self, url: str) -> None:
        self.base_url = url.strip().rstrip("/")

    def clear_auth(self) -> None:
        self.access_token = ""
        self.refresh_token = ""
        self.current_user = None

    def _headers(self) -> dict[str, str]:
        h: dict[str, str] = {}
        if self.access_token:
            h["Authorization"] = f"Bearer {self.access_token}"
        return h

    def _request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        data: Any = None,
        files: Any = None,
        params: Any = None,
        retry_refresh: bool = True,
        timeout: Optional[float] = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        try:
            with httpx.Client(timeout=timeout or self.timeout) as client:
                resp = client.request(
                    method,
                    url,
                    headers=self._headers(),
                    json=json,
                    data=data,
                    files=files,
                    params=params,
                )
        except httpx.RequestError as exc:
            raise APIError(f"Cannot reach server ({self.base_url}): {exc}") from exc

        if resp.status_code == 401 and retry_refresh and self.refresh_token and not path.startswith("/api/auth/"):
            if self.try_refresh():
                return self._request(
                    method, path, json=json, data=data, files=files, params=params, retry_refresh=False, timeout=timeout
                )

        if resp.status_code >= 400:
            try:
                detail = resp.json().get("detail", resp.text)
            except Exception:
                detail = resp.text or f"HTTP {resp.status_code}"
            raise APIError(str(detail), status_code=resp.status_code)

        if not resp.content:
            return None
        return resp.json()

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health", retry_refresh=False, timeout=6.0)

    # --- Auth ---
    def register(self, email: str, username: str, display_name: str, password: str, role: str) -> dict[str, Any]:
        data = self._request(
            "POST",
            "/api/auth/register",
            json={
                "email": email,
                "username": username,
                "display_name": display_name,
                "password": password,
                "role": role,
            },
            retry_refresh=False,
        )
        self._store_auth(data)
        return data

    def login(self, identifier: str, password: str) -> dict[str, Any]:
        data = self._request(
            "POST",
            "/api/auth/login",
            json={"identifier": identifier, "password": password},
            retry_refresh=False,
        )
        self._store_auth(data)
        return data

    def try_refresh(self) -> bool:
        try:
            data = self._request(
                "POST",
                "/api/auth/refresh",
                json={"refresh_token": self.refresh_token},
                retry_refresh=False,
            )
            self._store_auth(data)
            return True
        except Exception:
            return False

    def logout(self) -> None:
        if self.access_token:
            try:
                self._request("POST", "/api/auth/logout", retry_refresh=False)
            except Exception:
                pass
        self.clear_auth()

    def _store_auth(self, data: dict[str, Any]) -> None:
        self.access_token = data["access_token"]
        self.refresh_token = data["refresh_token"]
        self.current_user = data["user"]

    # --- Sessions ---
    def create_session(self, title: str = "Coding Lesson") -> dict[str, Any]:
        return self._request("POST", "/api/sessions", json={"title": title})

    def list_sessions(self, search: str = "") -> list[dict[str, Any]]:
        params = {"search": search} if search else None
        return self._request("GET", "/api/sessions", params=params)

    def get_session(self, session_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/sessions/{session_id}")

    def join_session(self, access_code: str) -> dict[str, Any]:
        return self._request("POST", "/api/sessions/join", json={"access_code": access_code})

    def guest_join_session(self, access_code: str, display_name: str) -> dict[str, Any]:
        data = self._request(
            "POST",
            "/api/sessions/guest-join",
            json={"access_code": access_code, "display_name": display_name},
            retry_refresh=False,
        )
        self._store_auth(data)
        return data

    def approve_session(
        self,
        session_id: str,
        *,
        approved: bool,
        screen_share_allowed: bool = True,
        remote_control_allowed: bool = False,
        whiteboard_student_draw: bool = True,
        file_transfer_allowed: bool = True,
        voice_allowed: bool = True,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/sessions/{session_id}/approve",
            json={
                "approved": approved,
                "screen_share_allowed": screen_share_allowed,
                "remote_control_allowed": remote_control_allowed,
                "whiteboard_student_draw": whiteboard_student_draw,
                "file_transfer_allowed": file_transfer_allowed,
                "voice_allowed": voice_allowed,
            },
        )

    def update_permissions(self, session_id: str, **kwargs: Any) -> dict[str, Any]:
        payload = {k: v for k, v in kwargs.items() if v is not None}
        return self._request("PATCH", f"/api/sessions/{session_id}/permissions", json=payload)

    def end_session(self, session_id: str) -> dict[str, Any]:
        return self._request("POST", f"/api/sessions/{session_id}/end")

    def delete_session(self, session_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/api/sessions/{session_id}")

    def get_chat_history(self, session_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/sessions/{session_id}/messages")

    def export_session(self, session_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/sessions/{session_id}/export")

    def create_snapshot(self, session_id: str, kind: str, title: str, data_json: str = "") -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/sessions/{session_id}/snapshots",
            json={"kind": kind, "title": title, "data_json": data_json},
        )

    def list_snapshots(self, session_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/sessions/{session_id}/snapshots")

    # --- Notes ---
    def list_notes(self, session_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/sessions/{session_id}/notes")

    def create_note(self, session_id: str, title: str, content_html: str, content_text: str, is_shared: bool) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/sessions/{session_id}/notes",
            json={
                "title": title,
                "content_html": content_html,
                "content_text": content_text,
                "is_shared": is_shared,
            },
        )

    def update_note(self, session_id: str, note_id: str, **kwargs: Any) -> dict[str, Any]:
        return self._request("PUT", f"/api/sessions/{session_id}/notes/{note_id}", json=kwargs)

    def delete_note(self, session_id: str, note_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/api/sessions/{session_id}/notes/{note_id}")

    # --- Files ---
    def list_files(self, session_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/sessions/{session_id}/files")

    def upload_file_chunked(
        self,
        session_id: str,
        file_path: Path,
        *,
        chunk_size: int = 256 * 1024,
        on_progress: Optional[Callable[[int, int], None]] = None,
        is_cancelled: Optional[Callable[[], bool]] = None,
    ) -> dict[str, Any]:
        size = file_path.stat().st_size
        hasher = hashlib.sha256()
        with file_path.open("rb") as f:
            for blk in iter(lambda: f.read(65536), b""):
                hasher.update(blk)
        digest = hasher.hexdigest()

        init = self._request(
            "POST",
            f"/api/sessions/{session_id}/files/init",
            data={
                "filename": file_path.name,
                "size_bytes": str(size),
                "expected_sha256": digest,
            },
        )
        file_id = init["id"]
        offset = 0
        last_rec = init

        with file_path.open("rb") as f:
            while offset < size or size == 0:
                if is_cancelled and is_cancelled():
                    raise APIError("Upload cancelled by user.")
                data = f.read(chunk_size)
                if not data and size > 0:
                    break
                last_rec = self._request(
                    "POST",
                    f"/api/sessions/{session_id}/files/{file_id}/chunk",
                    data={"offset": str(offset)},
                    files={"chunk": (file_path.name, data, "application/octet-stream")},
                    timeout=60.0,
                )
                offset += len(data)
                if on_progress:
                    on_progress(offset, max(size, 1))
                if size == 0:
                    break
        return last_rec

    def download_file(
        self,
        session_id: str,
        file_id: str,
        dest_path: Path,
        *,
        expected_sha256: str = "",
        on_progress: Optional[Callable[[int, int], None]] = None,
        is_cancelled: Optional[Callable[[], bool]] = None,
    ) -> str:
        url = f"{self.base_url}/api/sessions/{session_id}/files/{file_id}/download"
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        hasher = hashlib.sha256()
        received = 0
        with httpx.stream("GET", url, headers=self._headers(), timeout=120.0) as resp:
            if resp.status_code >= 400:
                raise APIError(f"Download failed (HTTP {resp.status_code}).", resp.status_code)
            total = int(resp.headers.get("content-length", "0") or "0")
            server_sha = resp.headers.get("x-file-sha256", "")
            with dest_path.open("wb") as out:
                for chunk in resp.iter_bytes(65536):
                    if is_cancelled and is_cancelled():
                        out.close()
                        dest_path.unlink(missing_ok=True)
                        raise APIError("Download cancelled by user.")
                    out.write(chunk)
                    hasher.update(chunk)
                    received += len(chunk)
                    if on_progress:
                        on_progress(received, total or received)

        actual = hasher.hexdigest()
        check = (expected_sha256 or server_sha).strip().lower()
        if check and actual.lower() != check:
            dest_path.unlink(missing_ok=True)
            raise APIError("File integrity verification failed (SHA-256 mismatch).")
        return actual

    # --- ICE / TURN ---
    def get_ice_servers(self) -> dict[str, Any]:
        return self._request("GET", "/api/rtc/ice-servers")

    # --- Google OAuth 2.0 ---
    def google_status(self) -> dict[str, Any]:
        return self._request("GET", "/api/auth/google/status", retry_refresh=False)

    def google_start(self, role: str = "teacher") -> dict[str, Any]:
        return self._request("GET", "/api/auth/google/start", params={"role": role}, retry_refresh=False)

    def google_poll(self, state: str) -> dict[str, Any]:
        data = self._request("GET", f"/api/auth/google/poll/{state}", retry_refresh=False)
        if data and data.get("status") == "complete" and data.get("auth"):
            self._store_auth(data["auth"])
        return data

    # --- Email OTP Sign-In ---
    def otp_status(self) -> dict[str, Any]:
        return self._request("GET", "/api/auth/otp/status", retry_refresh=False)

    def request_otp(self, email: str, role: str = "teacher") -> dict[str, Any]:
        return self._request("POST", "/api/auth/otp/request", json={"email": email, "role": role}, retry_refresh=False)

    def verify_otp(self, email: str, code: str, role: str = "teacher", display_name: str = "") -> dict[str, Any]:
        data = self._request(
            "POST",
            "/api/auth/otp/verify",
            json={"email": email, "code": code, "role": role, "display_name": display_name},
            retry_refresh=False,
        )
        self._store_auth(data)
        return data

    # --- Workspace Folders & Items ---
    def list_folders(self) -> list[dict[str, Any]]:
        return self._request("GET", "/api/folders")

    def create_folder(self, name: str, description: str = "", color: str = "#6366F1") -> dict[str, Any]:
        return self._request("POST", "/api/folders", json={"name": name, "description": description, "color": color})

    def update_folder(self, folder_id: str, **kwargs: Any) -> dict[str, Any]:
        return self._request("PUT", f"/api/folders/{folder_id}", json=kwargs)

    def delete_folder(self, folder_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/api/folders/{folder_id}")

    def list_folder_items(self, folder_id: str, search: str = "") -> list[dict[str, Any]]:
        params = {"search": search} if search else None
        return self._request("GET", f"/api/folders/{folder_id}/items", params=params)

    def create_folder_item(self, folder_id: str, **kwargs: Any) -> dict[str, Any]:
        return self._request("POST", f"/api/folders/{folder_id}/items", json=kwargs)

    def update_folder_item(self, folder_id: str, item_id: str, **kwargs: Any) -> dict[str, Any]:
        return self._request("PUT", f"/api/folders/{folder_id}/items/{item_id}", json=kwargs)

    def delete_folder_item(self, folder_id: str, item_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/api/folders/{folder_id}/items/{item_id}")

    # --- To-Do List ---
    def list_todos(self, folder_id: str = "") -> list[dict[str, Any]]:
        params = {"folder_id": folder_id} if folder_id else None
        return self._request("GET", "/api/todos", params=params)

    def create_todo(self, **kwargs: Any) -> dict[str, Any]:
        return self._request("POST", "/api/todos", json=kwargs)

    def update_todo(self, todo_id: str, **kwargs: Any) -> dict[str, Any]:
        return self._request("PUT", f"/api/todos/{todo_id}", json=kwargs)

    def delete_todo(self, todo_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/api/todos/{todo_id}")

    # --- Unique Student Folder Code ---
    def get_student_code(self) -> dict[str, Any]:
        return self._request("GET", "/api/student-code")

    def regenerate_student_code(self) -> dict[str, Any]:
        return self._request("POST", "/api/student-code/regenerate")

    def set_student_folder_sharing(self, enabled: bool) -> dict[str, Any]:
        return self._request("PATCH", "/api/student-code/sharing", json={"enabled": bool(enabled)})

    def lookup_student_by_code(self, code: str) -> dict[str, Any]:
        safe = code.strip().upper()
        return self._request("GET", f"/api/student-lookup/{safe}")

    def lookup_student_folders(self, code: str) -> dict[str, Any]:
        safe = code.strip().upper()
        return self._request("GET", f"/api/student-folders/{safe}")
