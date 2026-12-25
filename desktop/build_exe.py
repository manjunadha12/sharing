"""Build standalone TeacherStudio.exe and StudentStudio.exe using PyInstaller.

Also computes SHA-256 checksums, writes dist/checksums.sha256, and updates website/public/releases.json.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DESKTOP_DIR = ROOT / "desktop"
ASSETS_DIR = DESKTOP_DIR / "assets"
DIST_DIR = ROOT / "dist"
BUILD_DIR = ROOT / "build"
RELEASES_JSON = ROOT / "website" / "public" / "releases.json"

sys.path.insert(0, str(DESKTOP_DIR))
from shared.constants import APP_VERSION as VERSION


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_assets() -> None:
    if not (ASSETS_DIR / "teacher_icon.ico").exists() or not (ASSETS_DIR / "student_icon.ico").exists():
        subprocess.check_call([sys.executable, str(DESKTOP_DIR / "generate_assets.py")])


def build_app(name: str, entry: Path, icon: Path) -> Path:
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        f"--name={name}",
        f"--icon={icon}",
        f"--distpath={DIST_DIR}",
        f"--workpath={BUILD_DIR / name}",
        f"--specpath={BUILD_DIR}",
        f"--paths={DESKTOP_DIR}",
        f"--add-data={ASSETS_DIR};assets",
        "--hidden-import=pynput.keyboard._win32",
        "--hidden-import=pynput.mouse._win32",
        "--hidden-import=mss",
        "--hidden-import=sounddevice",
        "--hidden-import=websockets",
        "--hidden-import=httpx",
        "--hidden-import=PySide6.QtSvg",
        "--hidden-import=PySide6.QtPrintSupport",
        "--exclude-module=pkg_resources",
        "--exclude-module=setuptools",
        "--exclude-module=distutils",
        "--exclude-module=pytest",
        "--exclude-module=_pytest",
        "--exclude-module=IPython",
        "--exclude-module=jedi",
        "--exclude-module=traitlets",
        "--exclude-module=jupyter_core",
        "--exclude-module=jupyter_client",
        "--exclude-module=tkinter",
        "--exclude-module=pyautogui",
        "--exclude-module=pyscreeze",
        "--exclude-module=pymsgbox",
        "--exclude-module=pygetwindow",
        "--exclude-module=mouseinfo",
        "--exclude-module=torch",
        "--exclude-module=tensorflow",
        "--exclude-module=ultralytics",
        "--exclude-module=matplotlib",
        "--exclude-module=scipy",
        "--exclude-module=pandas",
        "--exclude-module=sklearn",
        "--exclude-module=cv2",
        "--exclude-module=PySide6.QtWebEngineCore",
        "--exclude-module=PySide6.QtWebEngineWidgets",
        "--exclude-module=PySide6.QtQuick",
        "--exclude-module=PySide6.QtQml",
        "--exclude-module=PySide6.Qt3DCore",
        str(entry),
    ]
    print(f"\n=== Building {name}.exe ===")
    subprocess.check_call(cmd, cwd=str(ROOT))
    out_exe = DIST_DIR / f"{name}.exe"
    if not out_exe.exists():
        raise FileNotFoundError(f"Expected built executable not found: {out_exe}")
    return out_exe


def main() -> None:
    ensure_assets()
    DIST_DIR.mkdir(parents=True, exist_ok=True)

    teacher_exe = build_app("TeacherStudio", DESKTOP_DIR / "teacher" / "main.py", ASSETS_DIR / "teacher_icon.ico")
    student_exe = build_app("StudentStudio", DESKTOP_DIR / "student" / "main.py", ASSETS_DIR / "student_icon.ico")

    t_sha = sha256_file(teacher_exe)
    s_sha = sha256_file(student_exe)
    t_size = teacher_exe.stat().st_size
    s_size = student_exe.stat().st_size

    checksums_path = DIST_DIR / "checksums.sha256"
    checksums_path.write_text(
        f"{t_sha}  TeacherStudio.exe\n{s_sha}  StudentStudio.exe\n",
        encoding="utf-8",
    )

    # Update website release manifest with real sizes & checksums
    RELEASES_JSON.parent.mkdir(parents=True, exist_ok=True)
    manifest = {
        "version": VERSION,
        "release_date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "windows_compatibility": "Windows 10 / Windows 11 (64-bit)",
        "signed": False,
        "signing_notice": "Unsigned community build. Windows SmartScreen may show 'Windows protected your PC' — verify SHA-256 checksum below, then click 'More info' -> 'Run anyway'.",
        "release_notes": [
            "Full frosted Glassmorphism UI across both Teacher Studio and Student Studio.",
            "Remote-device Home dashboard with real saved devices, groups, filters, and Add Remote Device card.",
            "Pre-configured to connect directly to the live cloud server out of the box.",
            "Unified Profile IDs (TCH-XXXX-XXXX / STU-XXXX-XXXX) shown in sidebar & Settings and emailed automatically on registration.",
            "Split-pane clean Chat with contacts sidebar, Profile ID lookup, file attachments, images, code snippets, and emoji picker.",
            "Consent-gated student folder browsing via unique Student Code, plus live screen sharing, annotations, whiteboard, 8-language code editor, and SHA-256 file transfer.",
        ],
        "downloads": {
            "teacher": {
                "filename": "TeacherStudio.exe",
                "url": f"https://github.com/manjunadha12/sharing/releases/download/v{VERSION}/TeacherStudio.exe",
                "local_path": "dist/TeacherStudio.exe",
                "size_bytes": t_size,
                "size_mb": round(t_size / (1024 * 1024), 2),
                "sha256": t_sha,
            },
            "student": {
                "filename": "StudentStudio.exe",
                "url": f"https://github.com/manjunadha12/sharing/releases/download/v{VERSION}/StudentStudio.exe",
                "local_path": "dist/StudentStudio.exe",
                "size_bytes": s_size,
                "size_mb": round(s_size / (1024 * 1024), 2),
                "sha256": s_sha,
            },
        },
    }
    RELEASES_JSON.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print("\n=== BUILD COMPLETE ===")
    print(f"TeacherStudio.exe : {t_size / (1024*1024):.2f} MB | SHA-256: {t_sha}")
    print(f"StudentStudio.exe : {s_size / (1024*1024):.2f} MB | SHA-256: {s_sha}")
    print(f"Checksums written : {checksums_path}")
    print(f"Manifest updated  : {RELEASES_JSON}")


if __name__ == "__main__":
    main()
