# Installation Guide

## Prerequisites (Windows 10 / 11, 64-bit)

- **Python 3.11+** (ensure *"Add Python to PATH"* is checked)
- **Node.js 18+ / LTS** (for the download website)
- **VS Code** (recommended editor)
- Optional language runtimes for the built-in Code Editor:
  - Java JDK (Temurin 17/21)
  - GCC / G++ (MinGW-w64 or MSYS2)
  - Node.js (also runs JavaScript snippets)
  - SQL uses built-in Python `sqlite3`

## Opening the Project in VS Code

1. Open VS Code.
2. Click **File → Open Folder...** and select `e:\sharing`.
3. Install recommended extensions: **Python**, **Pylance**, **ESLint**.

## Installing Dependencies

### Backend
```powershell
pip install -r backend/requirements.txt pytest
```

### Desktop Applications
```powershell
pip install -r desktop/requirements.txt pytest
```

### Public Website
```powershell
cd website
npm install
```

## Running Locally

1. Terminal 1 (Backend):
   ```powershell
   cd backend
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
   ```
2. Terminal 2 (Teacher App):
   ```powershell
   python desktop/teacher/main.py
   ```
3. Terminal 3 (Student App):
   ```powershell
   python desktop/student/main.py
   ```
4. Terminal 4 (Website):
   ```powershell
   cd website
   npm run dev
   ```
