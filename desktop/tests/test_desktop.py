"""Automated tests for desktop core logic and Qt widgets (runs headless with QT_QPA_PLATFORM=offscreen)."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

DESKTOP_DIR = Path(__file__).resolve().parent.parent
if str(DESKTOP_DIR) not in sys.path:
    sys.path.insert(0, str(DESKTOP_DIR))

from shared.code_runner import basic_format_code, detect_runtimes, execute_code
from shared.config import http_to_ws_url
from shared.crdt_sync import merge_texts
from shared.crypto_utils import decrypt_text, derive_session_key, encrypt_text, sha256_bytes
from shared.file_transfer import format_size, is_file_allowed
from shared.input_control import RemoteInputController


def test_http_to_ws_url():
    assert http_to_ws_url("https://api.example.com/") == "wss://api.example.com"
    assert http_to_ws_url("http://127.0.0.1:8000") == "ws://127.0.0.1:8000"


def test_three_way_merge_preserves_concurrent_edits():
    base = "line 1\nline 2\nline 3\n"
    local = "line 1 EDITED\nline 2\nline 3\n"
    remote = "line 1\nline 2\nline 3 REMOTE\n"
    merged = merge_texts(base, local, remote)
    assert "line 1 EDITED" in merged
    assert "line 3 REMOTE" in merged


def test_three_way_merge_keeps_both_on_conflict():
    base = "def hello():\n    pass\n"
    local = "def hello():\n    return 'teacher'\n"
    remote = "def hello():\n    return 'student'\n"
    merged = merge_texts(base, local, remote)
    assert "teacher" in merged
    assert "student" in merged


def test_aes_gcm_crypto_roundtrip():
    key = derive_session_key("sess-123", "shared-secret")
    token = encrypt_text("secret teaching note", key)
    assert token != "secret teaching note"
    assert decrypt_text(token, key) == "secret teaching note"
    assert len(sha256_bytes(b"hello")) == 64


def test_file_transfer_validation():
    ok, _ = is_file_allowed(Path("lesson1.py"))
    assert ok is True
    bad, msg = is_file_allowed(Path("installer.exe"))
    assert bad is False
    assert "blocked" in msg.lower()
    assert format_size(2048) == "2.0 KB"


def test_code_runner_python_and_sql():
    rt = detect_runtimes()
    assert "Python" in rt
    assert rt["SQL"] == "built-in sqlite3"

    sql_res = execute_code("SQL", "CREATE TABLE t (x INT); INSERT INTO t VALUES (42); SELECT * FROM t;")
    assert sql_res.ok is True
    assert "42" in sql_res.stdout

    py_res = execute_code("Python", "print(2 + 40)")
    assert py_res.ok is True
    assert "42" in py_res.stdout

    formatted = basic_format_code("Python", "x=1   \n\tprint(x)\n\n\n")
    assert "\t" not in formatted
    assert formatted.endswith("\n")


def test_input_controller_blocks_when_not_permitted():
    allowed = False
    ctrl = RemoteInputController(
        is_allowed=lambda: allowed,
        monitor_rect_provider=lambda _i: (0, 0, 1920, 1080),
    )
    assert ctrl.handle_event({"action": "click", "x": 0.5, "y": 0.5}) is False


def test_qt_widgets_and_windows_instantiate():
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        return  # Handled once PySide6 finishes installing

    app = QApplication.instance() or QApplication([])
    from shared.widgets.annotation_overlay import AnnotationOverlayWidget
    from shared.widgets.whiteboard import WhiteboardWidget
    from shared.widgets.code_editor import CodeEditorWidget
    from shared.widgets.whatsapp_chat import WhatsAppChatPanel
    from teacher.app_window import TeacherMainWindow
    from student.app_window import StudentMainWindow

    ov = AnnotationOverlayWidget()
    ov.add_remote_op({"id": "op1", "tool": "pen", "color": "#EF4444", "size": 4, "points": [[0.1, 0.1], [0.5, 0.5]]})
    assert len(ov.ops) == 1
    ov.undo()
    assert len(ov.ops) == 0

    wb = WhiteboardWidget(is_teacher=True)
    wb.canvas.add_op({"id": "w1", "tool": "rect", "color": "#3B82F6", "size": 3, "points": [[10, 10], [80, 60]]})
    assert len(wb.canvas.ops) == 1
    wb.undo()
    assert len(wb.canvas.ops) == 0

    chat_w = WhatsAppChatPanel(role="teacher")
    assert chat_w.msg_input is not None

    ce = CodeEditorWidget(is_teacher=True)
    assert ce.tabs.count() >= 1

    tw = TeacherMainWindow()
    assert len(tw.nav_buttons) == 10
    assert "connect" not in tw.nav_buttons
    assert "notepad" not in tw.nav_buttons
    assert "todo" in tw.nav_buttons and "folders" in tw.nav_buttons and "chat" in tw.nav_buttons
    tw._toggle_sidebar()
    assert tw.sidebar.isHidden() is True
    assert tw.menu_btn.isHidden() is False
    tw._toggle_sidebar()
    assert tw.sidebar.isHidden() is False
    tw.close()

    sw = StudentMainWindow()
    assert len(sw.nav_buttons) == 9
    assert "notepad" not in sw.nav_buttons
    assert "todo" in sw.nav_buttons and "folders" in sw.nav_buttons and "chat" in sw.nav_buttons
    sw._toggle_sidebar()
    assert sw.sidebar.isHidden() is True
    assert sw.menu_btn.isHidden() is False
    sw._toggle_sidebar()
    assert sw.sidebar.isHidden() is False
    assert tw.updates_panel is not None
    assert sw.updates_panel is not None
    sw.close()
    app.processEvents()


def test_updater_version_and_checksum_and_manifest(tmp_path, monkeypatch):
    import hashlib
    from pathlib import Path
    from shared import updater

    assert updater.parse_version("v1.2.10") == (1, 2, 10)
    assert updater.is_newer_version("1.0.1", "1.0.0") is True
    assert updater.is_newer_version("1.0.10", "1.0.2") is True
    assert updater.is_newer_version("1.0.0", "1.0.0") is False
    assert updater.is_newer_version("0.9.9", "1.0.0") is False

    sample = tmp_path / "app.exe"
    sample.write_bytes(b"MZ-test-binary")
    real_sha = hashlib.sha256(b"MZ-test-binary").hexdigest()
    assert updater.verify_sha256(sample, real_sha) is True
    assert updater.verify_sha256(sample, "0" * 64) is False
    assert updater.verify_sha256(sample, "PENDING_BUILD") is False

    class _FakeResp:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    class _FakeClient:
        def __init__(self, payload):
            self._payload = payload

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, *a, **kw):
            return _FakeResp(self._payload)

    manifest = {
        "version": "1.1.0",
        "release_date": "2026-12-25",
        "release_notes": ["Auto-update support"],
        "downloads": {
            "teacher": {
                "filename": "TeacherStudio.exe",
                "url": "https://github.com/manjunadha12/sharing/releases/download/v1.1.0/TeacherStudio.exe",
                "size_bytes": 1024,
                "size_mb": 0.01,
                "sha256": real_sha,
            },
            "student": {
                "filename": "StudentStudio.exe",
                "url": "http://insecure.example.com/StudentStudio.exe",
                "sha256": real_sha,
            },
        },
    }
    monkeypatch.setattr(updater.httpx, "Client", lambda **kw: _FakeClient(manifest))

    t_info = updater.check_for_update("teacher", current_version="1.0.0")
    assert t_info is not None
    assert t_info.version == "1.1.0"
    assert t_info.filename == "TeacherStudio.exe"
    assert updater.check_for_update("teacher", current_version="1.1.0") is None
    # Non-HTTPS URL MUST be rejected
    assert updater.check_for_update("student", current_version="1.0.0") is None

    script = updater.build_apply_script_content(Path(r"C:\App\TeacherStudio.exe"), sample, 12345)
    assert "move /Y" in script and "12345" in script and r"C:\App\TeacherStudio.exe" in script


def test_settings_auto_migrates_stale_localhost(tmp_path, monkeypatch):
    import json
    from shared import config
    from shared.constants import DEFAULT_SERVER_URL

    monkeypatch.delenv("STUDIO_SERVER_URL", raising=False)
    monkeypatch.setattr(config, "get_app_data_dir", lambda app_slug="RemoteCodingStudio": tmp_path)

    cfg_file = tmp_path / "student_settings.json"
    cfg_file.write_text(json.dumps({"server_url": "http://127.0.0.1:8000", "theme": "glass"}), encoding="utf-8")

    store = config.SettingsStore("student_settings.json")
    assert store.settings.server_url == DEFAULT_SERVER_URL
    reloaded = json.loads(cfg_file.read_text(encoding="utf-8"))
    assert reloaded["server_url"] == DEFAULT_SERVER_URL

    # Explicit STUDIO_SERVER_URL env override still works for local development
    monkeypatch.setenv("STUDIO_SERVER_URL", "http://127.0.0.1:8000")
    dev_store = config.SettingsStore("student_settings.json")
    assert dev_store.settings.server_url == "http://127.0.0.1:8000"
