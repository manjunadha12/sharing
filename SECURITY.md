# Security Architecture

## Core Principles

1. **Zero Silent Access:** Every teaching session starts with ALL remote permissions disabled (`screen_share_allowed=False`, `remote_control_allowed=False`).
2. **Dual-Layer Explicit Consent:** The student explicitly approves screen viewing and remote mouse/keyboard control separately in `ConsentApprovalDialog`. Remote control defaults to **unchecked**.
3. **Server-Side Enforcement:** The FastAPI WebSocket router re-queries session permissions on every `input_event` and drops unauthorized input with `control_denied`. Teachers are blocked (`403 Forbidden`) from self-approving or escalating permissions.
4. **Always-Visible Indicators:** While connected, `StudentStudio.exe` displays a persistent top banner and an always-on-top floating status pill with instant **Pause**, **Stop Screen**, and **Disconnect Now** controls.
5. **Protected Desktop Respect:** Windows UAC prompts, lock screens, and Secure Desktop are never bypassed.

## Cryptography & Data Protection

- **Transport:** HTTPS / WSS TLS in production.
- **Passwords:** `bcrypt` hashed (cost factor 12).
- **Authentication:** Short-lived JWT access tokens + rotating refresh tokens with server-side JTI revocation.
- **TURN Credentials:** Time-limited HMAC-SHA1 Coturn credentials (never permanent public secrets).
- **File Transfers:** Chunked upload with SHA-256 integrity verification, dangerous executable extension blocklist, safe filename sanitization, and no automatic execution.
- **Code Execution:** Built-in editor requires explicit confirmation before running code locally with a 10-second timeout and minimal environment.
- **Rate Limiting:** Sliding-window per-IP rate limits protect auth and session-joining endpoints.
