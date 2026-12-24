"""Comprehensive automated tests for the Remote Coding Teaching Studio backend."""

from __future__ import annotations

import hashlib
import io
import os
import sys
import tempfile
from pathlib import Path

# Configure isolated test environment BEFORE importing app
_tmp = tempfile.mkdtemp(prefix="studio_test_")
os.environ["APP_ENV"] = "test"
os.environ["SECRET_KEY"] = "test-secret-key-for-automated-testing-only-1234567890"
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp, 'test.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(Path(_tmp, "uploads"))
os.environ["TURN_URLS"] = "turn:turn.example.com:3478?transport=udp"
os.environ["TURN_SHARED_SECRET"] = "test-turn-hmac-secret"
os.environ["GOOGLE_CLIENT_ID"] = ""
os.environ["GOOGLE_CLIENT_SECRET"] = ""
os.environ["SMTP_USER"] = ""
os.environ["SMTP_PASSWORD"] = ""
os.environ["RATE_LIMIT_AUTH_PER_MIN"] = "200"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from fastapi.testclient import TestClient

from app.database import init_db
from app.main import app
from app.security import rate_limiter


@pytest.fixture(scope="module")
def client():
    init_db()
    rate_limiter.reset()
    with TestClient(app) as c:
        yield c


def _auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_health_and_security_headers(client: TestClient):
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["turn_configured"] is True
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"


def test_full_auth_and_session_consent_flow(client: TestClient):
    # Register teacher
    t_res = client.post(
        "/api/auth/register",
        json={
            "email": "teacher@example.com",
            "username": "teacher1",
            "display_name": "Prof. Alex",
            "password": "StrongPassword!123",
            "role": "teacher",
        },
    )
    assert t_res.status_code == 201
    teacher_token = t_res.json()["access_token"]
    teacher_refresh = t_res.json()["refresh_token"]

    # Register student
    s_res = client.post(
        "/api/auth/register",
        json={
            "email": "student@example.com",
            "username": "student1",
            "display_name": "Maya",
            "password": "StudentPassword!123",
            "role": "student",
        },
    )
    assert s_res.status_code == 201
    student_token = s_res.json()["access_token"]

    # Refresh token rotation
    ref = client.post("/api/auth/refresh", json={"refresh_token": teacher_refresh})
    assert ref.status_code == 200
    assert ref.json()["access_token"] != teacher_token
    # Old refresh token must be revoked
    ref_old = client.post("/api/auth/refresh", json={"refresh_token": teacher_refresh})
    assert ref_old.status_code == 401

    # Duplicate email rejected
    dup = client.post(
        "/api/auth/register",
        json={
            "email": "teacher@example.com",
            "username": "teacher2",
            "display_name": "Dup",
            "password": "StrongPassword!123",
            "role": "teacher",
        },
    )
    assert dup.status_code == 409

    # Teacher creates session
    cs = client.post(
        "/api/sessions",
        json={"title": "Python Loops Lesson", "code_expire_minutes": 30},
        headers=_auth_header(teacher_token),
    )
    assert cs.status_code == 201
    session = cs.json()
    session_id = session["id"]
    code = session["access_code"]
    assert session["status"] == "waiting"
    assert session["screen_share_allowed"] is False
    assert session["remote_control_allowed"] is False

    # Student joins with temporary code -> pending_approval (no control yet!)
    jn = client.post(
        "/api/sessions/join",
        json={"access_code": code},
        headers=_auth_header(student_token),
    )
    assert jn.status_code == 200
    assert jn.json()["status"] == "pending_approval"
    assert jn.json()["remote_control_allowed"] is False

    # Teacher CANNOT self-approve
    bad_app = client.post(
        f"/api/sessions/{session_id}/approve",
        json={"approved": True, "screen_share_allowed": True, "remote_control_allowed": True},
        headers=_auth_header(teacher_token),
    )
    assert bad_app.status_code == 403

    # Teacher CANNOT escalate remote control permission
    bad_perm = client.patch(
        f"/api/sessions/{session_id}/permissions",
        json={"remote_control_allowed": True},
        headers=_auth_header(teacher_token),
    )
    assert bad_perm.status_code == 403

    # Student explicitly approves screen viewing ONLY first (remote control False)
    app_res = client.post(
        f"/api/sessions/{session_id}/approve",
        json={"approved": True, "screen_share_allowed": True, "remote_control_allowed": False},
        headers=_auth_header(student_token),
    )
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "active"
    assert app_res.json()["screen_share_allowed"] is True
    assert app_res.json()["remote_control_allowed"] is False

    # WebSocket real-time verification: remote input DENIED before student enables remote_control
    with client.websocket_connect(f"/ws/sessions/{session_id}?token={teacher_token}") as t_ws, \
         client.websocket_connect(f"/ws/sessions/{session_id}?token={student_token}") as s_ws:
        t_welcome = t_ws.receive_json()
        s_welcome = s_ws.receive_json()
        assert t_welcome["type"] == "connected"
        assert s_welcome["type"] == "connected"
        # Drain peer_joined on teacher
        pj = t_ws.receive_json()
        assert pj["type"] == "peer_joined"

        # Teacher attempts mouse input -> server must DENY
        t_ws.send_json({"type": "input_event", "action": "click", "x": 0.5, "y": 0.5})
        denied = t_ws.receive_json()
        assert denied["type"] == "control_denied"

        # Student explicitly grants remote control
        perm_ok = client.patch(
            f"/api/sessions/{session_id}/permissions",
            json={"remote_control_allowed": True},
            headers=_auth_header(student_token),
        )
        assert perm_ok.status_code == 200
        # Drain permissions_updated on both sockets
        assert t_ws.receive_json()["type"] == "permissions_updated"
        assert s_ws.receive_json()["type"] == "permissions_updated"

        # Now teacher sends input_event -> student receives it!
        t_ws.send_json({"type": "input_event", "action": "click", "x": 0.4, "y": 0.6})
        got_input = s_ws.receive_json()
        assert got_input["type"] == "input_event"
        assert got_input["action"] == "click"

        # Annotation sync
        t_ws.send_json({"type": "annotation_op", "op": {"id": "a1", "tool": "pen", "points": [[1, 2], [3, 4]]}})
        got_ann = s_ws.receive_json()
        assert got_ann["type"] == "annotation_op"
        assert got_ann["op"]["id"] == "a1"

        # Whiteboard sync
        t_ws.send_json({"type": "whiteboard_op", "op": {"id": "w1", "tool": "rect", "x": 10, "y": 20}})
        got_wb = s_ws.receive_json()
        assert got_wb["type"] == "whiteboard_op"

        # Chat persistence + echo
        t_ws.send_json({"type": "chat_message", "body": "Look at line 12!"})
        t_chat = t_ws.receive_json()
        s_chat = s_ws.receive_json()
        assert t_chat["type"] == "chat_message"
        assert s_chat["message"]["body"] == "Look at line 12!"

        # Student pauses control -> input denied again
        pause_res = client.patch(
            f"/api/sessions/{session_id}/permissions",
            json={"control_paused": True},
            headers=_auth_header(student_token),
        )
        assert pause_res.status_code == 200
        assert t_ws.receive_json()["type"] == "permissions_updated"
        t_ws.send_json({"type": "input_event", "action": "key", "key": "a"})
        assert t_ws.receive_json()["type"] == "control_denied"

    # Notes privacy enforcement
    priv_note = client.post(
        f"/api/sessions/{session_id}/notes",
        json={"title": "Private Prep", "content_text": "Teacher secret outline", "is_shared": False},
        headers=_auth_header(teacher_token),
    )
    assert priv_note.status_code == 201

    shared_note = client.post(
        f"/api/sessions/{session_id}/notes",
        json={"title": "Shared Loops Notes", "content_text": "for i in range(5):", "is_shared": True},
        headers=_auth_header(teacher_token),
    )
    assert shared_note.status_code == 201

    student_notes = client.get(f"/api/sessions/{session_id}/notes", headers=_auth_header(student_token)).json()
    assert len(student_notes) == 1
    assert student_notes[0]["title"] == "Shared Loops Notes"

    teacher_notes = client.get(f"/api/sessions/{session_id}/notes", headers=_auth_header(teacher_token)).json()
    assert len(teacher_notes) == 2

    # File upload + SHA-256 verification + blocked .exe extension
    content = b"print('Hello from Remote Coding Teaching Studio!')\n"
    sha = hashlib.sha256(content).hexdigest()
    up_ok = client.post(
        f"/api/sessions/{session_id}/files",
        files={"file": ("lesson1.py", io.BytesIO(content), "text/x-python")},
        data={"expected_sha256": sha},
        headers=_auth_header(teacher_token),
    )
    assert up_ok.status_code == 201
    file_id = up_ok.json()["id"]
    assert up_ok.json()["sha256"] == sha

    dl = client.get(f"/api/sessions/{session_id}/files/{file_id}/download", headers=_auth_header(student_token))
    assert dl.status_code == 200
    assert dl.content == content
    assert dl.headers["x-file-sha256"] == sha

    up_bad = client.post(
        f"/api/sessions/{session_id}/files",
        files={"file": ("malware.exe", io.BytesIO(b"MZ"), "application/octet-stream")},
        headers=_auth_header(teacher_token),
    )
    assert up_bad.status_code == 400

    # ICE/TURN ephemeral HMAC credentials
    ice = client.get("/api/rtc/ice-servers", headers=_auth_header(teacher_token))
    assert ice.status_code == 200
    assert ice.json()["turn_configured"] is True
    assert any("username" in s and "credential" in s for s in ice.json()["ice_servers"])

    # Export session bundle
    exp = client.get(f"/api/sessions/{session_id}/export", headers=_auth_header(teacher_token))
    assert exp.status_code == 200
    assert len(exp.json()["chat_messages"]) == 1
    assert len(exp.json()["notes"]) == 2

    # End session
    end_res = client.post(f"/api/sessions/{session_id}/end", headers=_auth_header(student_token))
    assert end_res.status_code == 200
    assert end_res.json()["status"] == "ended"
    assert end_res.json()["remote_control_allowed"] is False


def test_guest_student_join_and_reject(client: TestClient):
    t_login = client.post("/api/auth/login", json={"identifier": "teacher1", "password": "StrongPassword!123"})
    assert t_login.status_code == 200
    t_token = t_login.json()["access_token"]

    cs = client.post("/api/sessions", json={"title": "Guest Demo"}, headers=_auth_header(t_token))
    code = cs.json()["access_code"]
    sid = cs.json()["id"]

    gj = client.post("/api/sessions/guest-join", json={"access_code": code, "display_name": "Sara"})
    assert gj.status_code == 200
    guest_token = gj.json()["access_token"]
    assert gj.json()["session"]["status"] == "pending_approval"

    # Guest rejects
    rej = client.post(
        f"/api/sessions/{sid}/approve",
        json={"approved": False},
        headers=_auth_header(guest_token),
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "rejected"


def test_resumable_chunked_file_upload(client: TestClient):
    t_login = client.post("/api/auth/login", json={"identifier": "teacher1", "password": "StrongPassword!123"})
    t_token = t_login.json()["access_token"]
    cs = client.post("/api/sessions", json={"title": "Chunk Test"}, headers=_auth_header(t_token))
    sid = cs.json()["id"]

    data = b"A" * 1024 + b"B" * 1024 + b"C" * 512
    sha = hashlib.sha256(data).hexdigest()

    init = client.post(
        f"/api/sessions/{sid}/files/init",
        data={"filename": "notes.txt", "size_bytes": str(len(data)), "expected_sha256": sha},
        headers=_auth_header(t_token),
    )
    assert init.status_code == 201
    fid = init.json()["id"]

    c1 = client.post(
        f"/api/sessions/{sid}/files/{fid}/chunk",
        data={"offset": "0"},
        files={"chunk": ("part", io.BytesIO(data[:1024]), "application/octet-stream")},
        headers=_auth_header(t_token),
    )
    assert c1.status_code == 200
    assert c1.json()["is_complete"] is False

    c2 = client.post(
        f"/api/sessions/{sid}/files/{fid}/chunk",
        data={"offset": "1024"},
        files={"chunk": ("part", io.BytesIO(data[1024:]), "application/octet-stream")},
        headers=_auth_header(t_token),
    )
    assert c2.status_code == 200
    assert c2.json()["is_complete"] is True
    assert c2.json()["sha256"] == sha


def test_google_oauth_status_and_workspace_folders_todos(client: TestClient):
    # Google OAuth status endpoint (not configured in test env -> clean 503 with guidance)
    gs = client.get("/api/auth/google/status")
    assert gs.status_code == 200
    assert gs.json()["configured"] is False
    gst = client.get("/api/auth/google/start?role=teacher")
    assert gst.status_code == 503

    t_login = client.post("/api/auth/login", json={"identifier": "teacher1", "password": "StrongPassword!123"})
    token = t_login.json()["access_token"]
    h = _auth_header(token)

    # Create Folder
    f = client.post("/api/folders", json={"name": "Algorithms", "description": "Sorting & Search", "color": "#22D3EE"}, headers=h)
    assert f.status_code == 201
    fid = f.json()["id"]

    # Add saved code item inside folder
    it = client.post(
        f"/api/folders/{fid}/items",
        json={"title": "binary_search.py", "kind": "code", "language": "Python", "content": "def bs(): pass", "tags": "search"},
        headers=h,
    )
    assert it.status_code == 201
    iid = it.json()["id"]

    # Folder item count reflects added item
    folders = client.get("/api/folders", headers=h).json()
    assert any(x["id"] == fid and x["item_count"] == 1 for x in folders)

    # Search inside folder
    found = client.get(f"/api/folders/{fid}/items?search=binary", headers=h).json()
    assert len(found) == 1

    # Update & delete item
    up_it = client.put(f"/api/folders/{fid}/items/{iid}", json={"title": "bs_v2.py"}, headers=h)
    assert up_it.status_code == 200
    assert up_it.json()["title"] == "bs_v2.py"

    # To-Do CRUD linked to folder
    td = client.post(
        "/api/todos",
        json={"title": "Prepare recursion quiz", "category": "Lesson Prep", "priority": "high", "due_date": "2026-12-30", "folder_id": fid},
        headers=h,
    )
    assert td.status_code == 201
    tid = td.json()["id"]

    done = client.put(f"/api/todos/{tid}", json={"is_done": True}, headers=h)
    assert done.status_code == 200
    assert done.json()["is_done"] is True

    todos = client.get(f"/api/todos?folder_id={fid}", headers=h).json()
    assert len(todos) == 1

    assert client.delete(f"/api/todos/{tid}", headers=h).status_code == 200
    assert client.delete(f"/api/folders/{fid}/items/{iid}", headers=h).status_code == 200
    assert client.delete(f"/api/folders/{fid}", headers=h).status_code == 200


def test_email_otp_flow_mocked_smtp(client: TestClient, monkeypatch):
    captured = {}

    from app.routers import auth as auth_router

    def _fake_send(to_email: str, code: str) -> None:
        captured["email"] = to_email
        captured["code"] = code

    monkeypatch.setattr(auth_router, "_send_otp_email", _fake_send)

    st = client.get("/api/auth/otp/status")
    assert st.status_code == 200

    req = client.post("/api/auth/otp/request", json={"email": "otp_user@example.com", "role": "teacher"})
    assert req.status_code == 200
    assert captured["email"] == "otp_user@example.com"
    assert len(captured["code"]) == 6

    # Wrong code rejected
    bad = client.post("/api/auth/otp/verify", json={"email": "otp_user@example.com", "code": "000000", "role": "teacher"})
    assert bad.status_code == 401

    # Right code issues valid JWT
    ok = client.post(
        "/api/auth/otp/verify",
        json={"email": "otp_user@example.com", "code": captured["code"], "display_name": "OTP Teacher", "role": "teacher"},
    )
    assert ok.status_code == 200
    assert ok.json()["user"]["email"] == "otp_user@example.com"
    assert ok.json()["user"]["auth_provider"] == "otp"


def test_student_folder_unique_code_consent_flow(client: TestClient):
    s_res = client.post(
        "/api/auth/register",
        json={"email": "stu_fc@example.com", "username": "stufc", "display_name": "Priya", "password": "Password123!", "role": "student"},
    )
    assert s_res.status_code == 201
    t_res = client.post(
        "/api/auth/register",
        json={"email": "tch_fc@example.com", "username": "tchfc", "display_name": "Mentor", "password": "Password123!", "role": "teacher"},
    )
    assert t_res.status_code == 201
    sh = _auth_header(s_res.json()["access_token"])
    th = _auth_header(t_res.json()["access_token"])

    # Create a folder and item on student side
    folder = client.post("/api/folders", json={"name": "Homework", "color": "#5B54F1"}, headers=sh).json()
    client.post(
        f"/api/folders/{folder['id']}/items",
        json={"title": "loops.py", "kind": "code", "language": "Python", "content": "print('hi')"},
        headers=sh,
    )

    # Fetch unique code (sharing MUST default to False!)
    sc = client.get("/api/student-code", headers=sh).json()
    code = sc["student_folder_code"]
    assert code.startswith("STU-")
    assert sc["folder_share_enabled"] is False

    # Lookup endpoint resolves student's display name for Chat even before folder sharing is enabled
    lk = client.get(f"/api/student-lookup/{code}", headers=th)
    assert lk.status_code == 200
    assert lk.json()["display_name"] == "Priya"
    assert lk.json()["folder_share_enabled"] is False

    # Teacher lookup of folders MUST be blocked (403) until student explicitly enables sharing
    denied = client.get(f"/api/student-folders/{code}", headers=th)
    assert denied.status_code == 403

    # Student explicitly enables read-only sharing
    en = client.patch("/api/student-code/sharing", json={"enabled": True}, headers=sh)
    assert en.status_code == 200
    assert en.json()["folder_share_enabled"] is True

    # Teacher can now browse read-only folders using the unique code
    ok = client.get(f"/api/student-folders/{code}", headers=th)
    assert ok.status_code == 200
    data = ok.json()
    assert data["read_only"] is True
    assert data["student_name"] == "Priya"
    assert data["folders"][0]["name"] == "Homework"
    assert data["items_by_folder"][folder["id"]][0]["title"] == "loops.py"

    # Regenerating the code immediately invalidates the old code
    new_sc = client.post("/api/student-code/regenerate", headers=sh).json()
    assert new_sc["student_folder_code"] != code
    assert client.get(f"/api/student-folders/{code}", headers=th).status_code == 404
    assert client.get(f"/api/student-folders/{new_sc['student_folder_code']}", headers=th).status_code == 200


def test_profile_id_assigned_and_emailed_on_register(client: TestClient, monkeypatch):
    sent_emails = []
    from app.routers import auth as auth_router

    def _fake_welcome(to_email: str, display_name: str, role: str, profile_id: str) -> bool:
        sent_emails.append({"email": to_email, "name": display_name, "role": role, "profile_id": profile_id})
        return True

    monkeypatch.setattr(auth_router, "_send_profile_id_email", _fake_welcome)

    t_res = client.post(
        "/api/auth/register",
        json={"email": "pid_tch@example.com", "username": "pidtch", "display_name": "Prof. Rao", "password": "Password123!", "role": "teacher"},
    )
    assert t_res.status_code == 201
    t_pid = t_res.json()["user"]["profile_id"]
    assert t_pid.startswith("TCH-")
    assert sent_emails[-1]["email"] == "pid_tch@example.com"
    assert sent_emails[-1]["profile_id"] == t_pid

    s_res = client.post(
        "/api/auth/register",
        json={"email": "pid_stu@example.com", "username": "pidstu", "display_name": "Ananya", "password": "Password123!", "role": "student"},
    )
    assert s_res.status_code == 201
    s_pid = s_res.json()["user"]["profile_id"]
    assert s_pid.startswith("STU-")
    assert sent_emails[-1]["email"] == "pid_stu@example.com"
    assert sent_emails[-1]["profile_id"] == s_pid

    # Unified ID: student lookup resolves BOTH teacher ID and student ID for Chat!
    sh = _auth_header(s_res.json()["access_token"])
    th = _auth_header(t_res.json()["access_token"])
    assert client.get(f"/api/student-lookup/{t_pid}", headers=sh).json()["display_name"] == "Prof. Rao"
    assert client.get(f"/api/student-lookup/{s_pid}", headers=th).json()["display_name"] == "Ananya"
    # /api/auth/me also includes profile_id
    assert client.get("/api/auth/me", headers=th).json()["profile_id"] == t_pid


def test_normalize_db_url_forces_psycopg2():
    from app.database import _normalize_db_url

    assert (
        _normalize_db_url("postgres://user:pass@host:5432/db")
        == "postgresql+psycopg2://user:pass@host:5432/db"
    )
    assert (
        _normalize_db_url("  postgresql://user:pass@host:5432/db  ")
        == "postgresql+psycopg2://user:pass@host:5432/db"
    )
    assert (
        _normalize_db_url("postgresql+psycopg2://user:pass@host:5432/db")
        == "postgresql+psycopg2://user:pass@host:5432/db"
    )
    assert _normalize_db_url("sqlite:///studio.db") == "sqlite:///studio.db"
