# Troubleshooting Guide

## Connection Issues
- **"Cannot reach server"**: Verify the backend is running (`/health` returns `{"status":"ok"}`) and that the URL in **Settings** matches exactly (`http://` locally, `https://` in cloud).
- **Works on same Wi-Fi but fails over internet**: Configure a TURN server (`TURN_URLS` + `TURN_SHARED_SECRET`) on the backend. Symmetric NATs and mobile hotspots require TURN.
- **WebSocket keeps reconnecting**: Check that your reverse proxy supports WebSocket upgrades (`wss://`) and does not timeout idle connections under 30 seconds.

## Remote Control & Annotations
- **Mouse/keyboard doesn't move on student laptop**:
  1. Confirm the student checked **Allow remote mouse & keyboard control**.
  2. Confirm **Control** is not **Paused**.
  3. Confirm **Annotate** is toggled **OFF** on Teacher Studio.
- **UAC prompt freezes control**: Windows Secure Desktop blocks third-party input by design. Ask the student to click Yes/No directly.

## Code Editor
- **Missing compiler**: Click **Runtimes** in the Code Editor toolbar to view detected tools and exact installation links.

## Audio / Voice
- **No sound**: Verify the correct Microphone and Speaker are selected in **Voice & Chat**, click **Start Voice**, and make sure **Mic: Muted** is toggled to **Mic: Live**.

## Windows SmartScreen Warning
- Unsigned builds may show *"Windows protected your PC"*. Verify the SHA-256 hash matches `releases.json` using:
  ```powershell
  Get-FileHash .\TeacherStudio.exe -Algorithm SHA256
  ```
  Then click **More info → Run anyway**.

## Log Files
Desktop logs are stored in `%APPDATA%\RemoteCodingStudio\logs\` (`teacher_studio.log` and `student_studio.log`).
