"""Safe local code execution & runtime detection with explicit user approval and resource limits."""

from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import webbrowser
from dataclasses import dataclass
from pathlib import Path

MAX_OUTPUT_CHARS = 30_000
DEFAULT_TIMEOUT_SECONDS = 10


@dataclass
class ExecutionResult:
    ok: bool
    stdout: str
    stderr: str
    exit_code: int
    runtime_info: str = ""
    install_hint: str = ""


INSTALL_HINTS = {
    "Python": "Install Python 3.11+ from https://www.python.org/downloads/ and check 'Add Python to PATH'.",
    "Java": "Install OpenJDK (Temurin 17/21) from https://adoptium.net/ and ensure 'java' and 'javac' are in PATH.",
    "C": "Install GCC via MinGW-w64 / MSYS2 (https://www.msys2.org/) or 'winget install BrechtSanders.WinLibs.POSIX.UCRT'.",
    "C++": "Install G++ via MinGW-w64 / MSYS2 (https://www.msys2.org/) or 'winget install BrechtSanders.WinLibs.POSIX.UCRT'.",
    "JavaScript": "Install Node.js LTS from https://nodejs.org/ and ensure 'node' is in PATH.",
    "SQL": "Built-in Python sqlite3 engine is used (no extra installation required).",
    "HTML": "Opens safely in your default web browser (no compiler required).",
    "CSS": "Previewed with HTML in your default web browser.",
}


def detect_runtimes() -> dict[str, str]:
    python_bin = sys.executable if not getattr(sys, "frozen", False) else (shutil.which("python") or shutil.which("py") or "")
    return {
        "Python": python_bin or "",
        "Java": shutil.which("javac") or "",
        "C": shutil.which("gcc") or "",
        "C++": shutil.which("g++") or "",
        "JavaScript": shutil.which("node") or "",
        "SQL": "built-in sqlite3",
        "HTML": "browser",
        "CSS": "browser",
    }


def _safe_env() -> dict[str, str]:
    # Minimal environment to limit accidental leakage of secrets
    keep = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATHEXT", "COMSPEC", "HOME", "LANG")
    return {k: v for k, v in os.environ.items() if k.upper() in keep}


def _run_subprocess(cmd: list[str], cwd: str, timeout: int = DEFAULT_TIMEOUT_SECONDS) -> ExecutionResult:
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            env=_safe_env(),
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=creationflags,
        )
        return ExecutionResult(
            ok=proc.returncode == 0,
            stdout=proc.stdout[:MAX_OUTPUT_CHARS],
            stderr=proc.stderr[:MAX_OUTPUT_CHARS],
            exit_code=proc.returncode,
            runtime_info=cmd[0],
        )
    except subprocess.TimeoutExpired:
        return ExecutionResult(
            ok=False,
            stdout="",
            stderr=f"Execution timed out after {timeout} seconds (safety limit).",
            exit_code=-1,
            runtime_info=cmd[0],
        )
    except Exception as exc:
        return ExecutionResult(
            ok=False,
            stdout="",
            stderr=str(exc),
            exit_code=-1,
            runtime_info=cmd[0],
        )


def execute_code(language: str, code: str, timeout: int = DEFAULT_TIMEOUT_SECONDS) -> ExecutionResult:
    runtimes = detect_runtimes()

    if language == "SQL":
        try:
            conn = sqlite3.connect(":memory:")
            conn.row_factory = sqlite3.Row
            out_lines: list[str] = []
            # Execute statement by statement so SELECT results display cleanly
            statements = [s.strip() for s in code.split(";") if s.strip()]
            for stmt in statements:
                cur = conn.execute(stmt)
                if cur.description:
                    headers = [d[0] for d in cur.description]
                    out_lines.append(" | ".join(headers))
                    out_lines.append("-" * max(10, len(out_lines[-1])))
                    for row in cur.fetchall():
                        out_lines.append(" | ".join(str(v) for v in row))
                    out_lines.append("")
                else:
                    out_lines.append(f"OK ({cur.rowcount} row(s) affected)")
            conn.commit()
            conn.close()
            return ExecutionResult(ok=True, stdout="\n".join(out_lines), stderr="", exit_code=0, runtime_info="sqlite3 (in-memory)")
        except Exception as exc:
            return ExecutionResult(ok=False, stdout="", stderr=str(exc), exit_code=1, runtime_info="sqlite3 (in-memory)")

    if language in ("HTML", "CSS"):
        tmp_dir = Path(tempfile.mkdtemp(prefix="studio_html_"))
        html_file = tmp_dir / "preview.html"
        if language == "CSS":
            content = f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{code}</style></head><body><h1>CSS Preview</h1><p>Sample paragraph text.</p><button>Sample Button</button></body></html>"
        else:
            content = code
        html_file.write_text(content, encoding="utf-8")
        webbrowser.open(html_file.as_uri())
        return ExecutionResult(ok=True, stdout=f"Opened preview in browser:\n{html_file}", stderr="", exit_code=0, runtime_info="browser")

    runtime = runtimes.get(language, "")
    if not runtime:
        return ExecutionResult(
            ok=False,
            stdout="",
            stderr=f"{language} runtime was not found on this computer.",
            exit_code=-1,
            install_hint=INSTALL_HINTS.get(language, ""),
        )

    with tempfile.TemporaryDirectory(prefix="studio_run_") as tmp_dir:
        tmp = Path(tmp_dir)
        if language == "Python":
            src = tmp / "main.py"
            src.write_text(code, encoding="utf-8")
            return _run_subprocess([runtime, "-I", str(src)], tmp_dir, timeout)

        if language == "JavaScript":
            src = tmp / "main.js"
            src.write_text(code, encoding="utf-8")
            return _run_subprocess([runtime, str(src)], tmp_dir, timeout)

        if language == "C":
            src = tmp / "main.c"
            exe = tmp / ("main.exe" if os.name == "nt" else "main")
            src.write_text(code, encoding="utf-8")
            comp = _run_subprocess([runtime, str(src), "-o", str(exe)], tmp_dir, timeout)
            if not comp.ok:
                return comp
            return _run_subprocess([str(exe)], tmp_dir, timeout)

        if language == "C++":
            src = tmp / "main.cpp"
            exe = tmp / ("main.exe" if os.name == "nt" else "main")
            src.write_text(code, encoding="utf-8")
            comp = _run_subprocess([runtime, "-std=c++17", str(src), "-o", str(exe)], tmp_dir, timeout)
            if not comp.ok:
                return comp
            return _run_subprocess([str(exe)], tmp_dir, timeout)

        if language == "Java":
            # Detect public class name or default to Main
            import re
            m = re.search(r"public\s+class\s+(\w+)", code)
            cls_name = m.group(1) if m else "Main"
            src = tmp / f"{cls_name}.java"
            src.write_text(code, encoding="utf-8")
            comp = _run_subprocess([runtime, str(src)], tmp_dir, timeout)
            if not comp.ok:
                return comp
            java_bin = shutil.which("java") or "java"
            return _run_subprocess([java_bin, "-cp", tmp_dir, cls_name], tmp_dir, timeout)

    return ExecutionResult(ok=False, stdout="", stderr=f"Unsupported language: {language}", exit_code=-1)


def basic_format_code(language: str, code: str) -> str:
    """Lightweight deterministic formatter (tabs->spaces, trailing whitespace, clean EOF)."""
    lines = [ln.rstrip().replace("\t", "    ") for ln in code.replace("\r\n", "\n").split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines) + "\n"
