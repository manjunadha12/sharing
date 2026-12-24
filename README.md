# Remote Coding Teaching Studio

A complete, production-ready remote coding education platform consisting of three connected products:

1. **TeacherStudio.exe** (PySide6 Windows desktop app) — 10-section dashboard for live remote screen viewing & permission-based control, digital pen annotations directly over VS Code, rich-text Digital Notepad (Private & Shared), zoomable Whiteboard, 8-language Code Editor, SHA-256 verified File Transfer, Live Voice & Chat, and Session History.
2. **StudentStudio.exe** (PySide6 Windows desktop app) — Consent-first companion app with explicit teacher identity & permission approval dialog, separate Screen Viewing vs Remote Control toggles, always-visible safety banner & floating indicator pill, pause/stop/disconnect buttons, and live collaborative tools.
3. **Public Download Website** (React + Vite) — Modern download portal displaying version, file size, Windows compatibility, SHA-256 checksums, SmartScreen guidance, setup guide, security overview, and support.

Backed by a **FastAPI + WebSocket + PostgreSQL/SQLite + Coturn STUN/TURN** cloud server.

## Project Structure

```
sharing/
├── backend/              # FastAPI server, auth, sessions, WS signalling, file transfer, TURN HMAC, tests
├── desktop/
│   ├── shared/           # API/WS client, screen capture, input guard, audio, crypto, merge sync, UI widgets
│   ├── teacher/          # TeacherStudio.exe entrypoint & 10-section dashboard
│   ├── student/          # StudentStudio.exe entrypoint & consent-first companion app
│   ├── assets/           # App icons (.ico) & studio logo (.png)
│   ├── tests/            # Automated desktop & widget tests
│   └── build_exe.py      # PyInstaller builder + SHA-256 + releases.json updater
├── website/              # React + Vite public download website
├── coturn/               # Example hardened Coturn TURN config
├── .github/workflows/    # CI/CD: test, build EXEs on Windows, publish GitHub Releases
├── render.yaml           # Render deployment blueprint (FastAPI + PostgreSQL)
├── railway.json          # Railway deployment config
└── docker-compose.yml    # Full local stack (PostgreSQL + Coturn + FastAPI)
```

## Quick Start (Local Development)

1. **Start the Backend:**
   ```powershell
   cd backend
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
   ```
   Health check: http://127.0.0.1:8000/health

2. **Run Teacher & Student Desktop Apps:**
   ```powershell
   python desktop/teacher/main.py
   python desktop/student/main.py
   ```

3. **Run the Download Website:**
   ```powershell
   cd website
   npm install
   npm run dev
   ```
   Open http://localhost:5173

4. **Run Automated Tests:**
   ```powershell
   pytest backend/tests -v
   pytest desktop/tests -v
   ```

## Documentation Index

- [INSTALLATION.md](INSTALLATION.md) — Beginner-friendly setup & VS Code instructions
- [DEVELOPMENT.md](DEVELOPMENT.md) — Architecture, modules, and contributing guide
- [DEPLOYMENT.md](DEPLOYMENT.md) — Render/Railway backend, Coturn TURN, Vercel/Netlify website
- [EXE_BUILD_GUIDE.md](EXE_BUILD_GUIDE.md) — Building & publishing `TeacherStudio.exe` and `StudentStudio.exe`
- [USER_GUIDE.md](USER_GUIDE.md) — Step-by-step teaching workflow
- [SECURITY.md](SECURITY.md) — Consent model, encryption, and safety guarantees
- [TROUBLESHOOTING.md](TROUBLESHOOTING.md) — Common issues & fixes
