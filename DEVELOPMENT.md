# Development Guide

## Architecture Overview

- **Backend (`backend/app/`)**: FastAPI REST + WebSocket server with SQLAlchemy ORM (`PostgreSQL` in production, `SQLite` locally), rotating JWT authentication, sliding-window rate limiting, Coturn HMAC-SHA1 ephemeral TURN credentials, and strict server-side permission enforcement for remote input events.
- **Desktop (`desktop/shared/`)**: Shared PySide6 framework powering both `TeacherStudio` and `StudentStudio`.
  - `api_client.py` — Authenticated REST client with automatic refresh-token rotation and chunked SHA-256 file transfer.
  - `ws_client.py` — Threaded WebSocket client with auto-reconnection, heartbeat ping/pong, and latency telemetry.
  - `screen_capture.py` — Multi-monitor `mss` capture with adaptive resolution/FPS/JPEG quality.
  - `input_control.py` — Permission-guarded OS mouse/keyboard controller (`pynput` with `pyautogui` fallback).
  - `audio_engine.py` — Real-time voice capture & playback via `sounddevice` with noise gate, volume, and mute controls.
  - `crdt_sync.py` — Three-way line merge preventing lost edits during simultaneous shared note editing.
  - `code_runner.py` — Local runtime detection and timeout-limited execution with explicit user approval.
  - `widgets/` — `annotation_overlay.py`, `whiteboard.py`, `notepad.py`, `code_editor.py`, `remote_view.py`, `file_panel.py`, `chat_voice.py`, `history_panel.py`.
- **Website (`website/`)**: React + Vite SPA reading dynamic release info and SHA-256 checksums from `public/releases.json`.

## Running Tests

```powershell
# Backend tests (auth, sessions, consent boundary, WS sync, notes privacy, chunked files, TURN HMAC)
pytest backend/tests -v

# Desktop tests (merge sync, crypto, file checks, code runner, consent guard, Qt widgets)
pytest desktop/tests -v
```
