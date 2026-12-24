# EXE Build & Release Guide

## Building Locally on Windows

1. Ensure PyInstaller and desktop dependencies are installed:
   ```powershell
   pip install -r desktop/requirements.txt pyinstaller
   ```
2. Run the automated build script:
   ```powershell
   python desktop/build_exe.py
   ```
3. Outputs generated:
   - `dist/TeacherStudio.exe` (one-file 64-bit Windows executable)
   - `dist/StudentStudio.exe` (one-file 64-bit Windows executable)
   - `dist/checksums.sha256` (verified SHA-256 checksums)
   - `website/public/releases.json` (updated with real file sizes & checksums)

## Publishing a Release (Without Committing Large EXEs to Git)

1. Tag and push your release:
   ```powershell
   git tag v1.0.0
   git push origin v1.0.0
   ```
2. GitHub Actions (`.github/workflows/release.yml`) automatically runs tests, builds both EXEs on Windows, and publishes them to **GitHub Releases** with `checksums.sha256`.
3. Update `downloads.teacher.url` and `downloads.student.url` in `website/public/releases.json` with the published release URLs and redeploy the website.

## Code Signing Notice

EXEs built without an EV/OV code-signing certificate are **unsigned**. Never claim an unsigned EXE is signed. If you later acquire a code-signing certificate, sign both EXEs using `signtool.exe` before uploading to GitHub Releases and set `"signed": true` in `releases.json`.
