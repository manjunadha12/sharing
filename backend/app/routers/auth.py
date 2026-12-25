"""Authentication endpoints: register, login, refresh, logout, profile."""

from __future__ import annotations

import html
import logging
import secrets
import smtplib
import time
import urllib.parse
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Dict

logger = logging.getLogger("studio.auth")

_PROFILE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_unique_profile_id(db: Session, role: str) -> str:
    prefix = "TCH" if str(role).lower() == "teacher" else "STU"
    for _ in range(30):
        p1 = "".join(secrets.choice(_PROFILE_ALPHABET) for _ in range(4))
        p2 = "".join(secrets.choice(_PROFILE_ALPHABET) for _ in range(4))
        candidate = f"{prefix}-{p1}-{p2}"
        exists = db.query(User.id).filter(
            or_(User.profile_id == candidate, User.student_folder_code == candidate)
        ).first()
        if not exists:
            return candidate
    return f"{prefix}-{secrets.token_hex(4).upper()}"


def _ensure_profile_id(db: Session, user: User) -> str:
    if not user.profile_id:
        if user.role == "student" and user.student_folder_code:
            user.profile_id = user.student_folder_code
        else:
            user.profile_id = generate_unique_profile_id(db, user.role)
        if user.role == "student" and not user.student_folder_code:
            user.student_folder_code = user.profile_id
        db.commit()
        db.refresh(user)
    return user.profile_id


def _deliver_email(to_email: str, subject: str, text_body: str, html_body: str) -> None:
    """Deliver email via Resend HTTPS API (recommended on Railway) or Gmail SMTP (587 -> 465 SSL fallback)."""
    api_key = settings.resend_api_key.strip()
    if api_key:
        resp = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "from": settings.resend_from_email.strip() or "onboarding@resend.dev",
                "to": [to_email],
                "subject": subject,
                "text": text_body,
                "html": html_body,
            },
            timeout=12.0,
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Resend API error {resp.status_code}: {resp.text[:200]}")
        return

    if not settings.smtp_user or not settings.smtp_password:
        raise RuntimeError(
            "Email OTP is not configured yet. Set RESEND_API_KEY (recommended on Railway) "
            "or SMTP_USER/SMTP_PASSWORD in server environment variables."
        )

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"{settings.smtp_from_name} <{settings.smtp_user}>"
    msg["To"] = to_email
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")
    password = settings.smtp_password.replace(" ", "")

    last_exc: Exception | None = None
    # Try STARTTLS (587) with fast 6s timeout, then SSL (465) fallback
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=6) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(settings.smtp_user, password)
            server.send_message(msg)
        return
    except Exception as exc:
        last_exc = exc
        logger.warning("SMTP STARTTLS (%s:%s) failed: %s", settings.smtp_host, settings.smtp_port, exc)

    try:
        with smtplib.SMTP_SSL(settings.smtp_host, 465, timeout=6) as server:
            server.login(settings.smtp_user, password)
            server.send_message(msg)
        return
    except Exception as exc:
        logger.warning("SMTP SSL (%s:465) failed: %s", settings.smtp_host, exc)
        raise RuntimeError(
            f"Outbound SMTP blocked or timed out ({last_exc}; SSL: {exc}). "
            "On Railway, add RESEND_API_KEY to send Email OTP over HTTPS."
        ) from exc


def _send_profile_id_email(to_email: str, display_name: str, role: str, profile_id: str) -> bool:
    """Send welcome email containing the newly registered user's unique Profile ID.

    Never blocks or breaks registration if email delivery is unconfigured or unreachable.
    """
    if not settings.resend_api_key.strip() and (not settings.smtp_user or not settings.smtp_password):
        logger.info("Email not configured; skipping Profile ID email for %s (%s)", to_email, profile_id)
        return False
    role_label = "Teacher" if str(role).lower() == "teacher" else "Student"
    subject = f"Welcome to {settings.smtp_from_name} — Your {role_label} Profile ID: {profile_id}"
    text_body = (
        f"Hi {display_name},\n\n"
        f"Your {role_label} account on {settings.smtp_from_name} has been created!\n\n"
        f"Your Unique Profile ID is:\n\n"
        f"    {profile_id}\n\n"
        "You can view this ID anytime inside your Profile / Settings screen. "
        "Share it to connect in Chat or (for students, when enabled) share your folders read-only.\n\n"
        f"— {settings.smtp_from_name}"
    )
    html_body = (
        f"""<!doctype html><html><body style="font-family:'Segoe UI',sans-serif;background:#eef2ff;color:#181b29;padding:24px;">
        <div style="max-width:480px;margin:0 auto;background:#ffffff;border:1px solid #d1d5db;border-radius:14px;padding:28px;">
          <h2 style="margin:0 0 8px;color:#4f46e5;">Welcome, {html.escape(display_name)}!</h2>
          <p style="color:#475569;margin:0 0 18px;">Your <b>{role_label}</b> account on <b>{settings.smtp_from_name}</b> is ready. Save your unique Profile ID:</p>
          <div style="font-size:28px;font-weight:800;letter-spacing:3px;text-align:center;background:#eef2ff;
               border:1.5px solid #c7d2fe;border-radius:10px;padding:14px;color:#312e81;font-family:Consolas,monospace;">{profile_id}</div>
          <p style="color:#64748b;font-size:12.5px;margin:18px 0 0;">This ID is shown in your profile sidebar and Settings. Share it with your teacher or student to connect in Chat.</p>
        </div></body></html>"""
    )
    try:
        _deliver_email(to_email, subject, text_body, html_body)
        return True
    except Exception as exc:
        logger.warning("Failed to send Profile ID email to %s: %s", to_email, exc)
        return False

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import EmailOtp, RevokedToken, User
from app.schemas import (
    LoginRequest,
    OtpRequest,
    OtpVerifyRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.security import (
    bearer_scheme,
    create_token,
    decode_token,
    enforce_rate_limit,
    get_client_ip,
    get_current_user,
    hash_password,
    is_token_revoked,
    log_audit,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

# In-memory short-lived OAuth state store for desktop/browser Google Sign-In
# state -> {role, created_at, status, result}
_GOOGLE_STATES: Dict[str, dict] = {}


def _prune_google_states() -> None:
    cutoff = time.time() - 600
    expired = [k for k, v in _GOOGLE_STATES.items() if v.get("created_at", 0) < cutoff]
    for k in expired:
        _GOOGLE_STATES.pop(k, None)


def _issue_tokens(user: User) -> TokenResponse:
    access_token, _, _ = create_token(user.id, user.role, token_type="access")
    refresh_token, _, _ = create_token(user.id, user.role, token_type="refresh")
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.access_token_expire_minutes * 60,
        user=UserResponse.model_validate(user),
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    enforce_rate_limit(request, "auth_register", settings.rate_limit_auth_per_min)

    existing = (
        db.query(User)
        .filter(or_(User.email == payload.email, User.username == payload.username))
        .first()
    )
    if existing:
        if existing.email == payload.email:
            raise HTTPException(status_code=409, detail="An account with this email already exists.")
        raise HTTPException(status_code=409, detail="This username is already taken.")

    pid = generate_unique_profile_id(db, payload.role)
    user = User(
        email=payload.email,
        username=payload.username,
        display_name=payload.display_name.strip(),
        role=payload.role,
        profile_id=pid,
        student_folder_code=pid if payload.role == "student" else None,
        password_hash=hash_password(payload.password),
        last_login_at=datetime.now(timezone.utc),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    email_sent = _send_profile_id_email(user.email, user.display_name, user.role, user.profile_id)
    log_audit(db, "user_registered", f"role={user.role} profile_id={user.profile_id} email_sent={email_sent}", user_id=user.id, ip_address=get_client_ip(request))
    return _issue_tokens(user)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    enforce_rate_limit(request, "auth_login", settings.rate_limit_auth_per_min)

    ident = payload.identifier.strip().lower()
    user = (
        db.query(User)
        .filter(or_(User.email == ident, User.username == payload.identifier.strip()))
        .first()
    )
    if not user or not verify_password(payload.password, user.password_hash):
        log_audit(db, "login_failed", f"ident={ident[:64]}", ip_address=get_client_ip(request))
        raise HTTPException(status_code=401, detail="Invalid email/username or password.")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="This account has been disabled.")

    _ensure_profile_id(db, user)
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user)

    log_audit(db, "login_success", f"role={user.role}", user_id=user.id, ip_address=get_client_ip(request))
    return _issue_tokens(user)


@router.post("/refresh", response_model=TokenResponse)
def refresh_token(payload: RefreshRequest, request: Request, db: Session = Depends(get_db)):
    enforce_rate_limit(request, "auth_refresh", settings.rate_limit_auth_per_min * 2)
    decoded = decode_token(payload.refresh_token, expected_type="refresh")
    jti = decoded.get("jti", "")
    if jti and is_token_revoked(db, jti):
        raise HTTPException(status_code=401, detail="Refresh token has been revoked.")

    user = db.query(User).filter(User.id == decoded.get("sub"), User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found.")

    # Rotate refresh token
    if jti:
        exp_ts = decoded.get("exp")
        exp_dt = datetime.fromtimestamp(exp_ts, tz=timezone.utc) if exp_ts else datetime.now(timezone.utc)
        db.add(RevokedToken(jti=jti, expires_at=exp_dt))
        db.commit()

    return _issue_tokens(user)


@router.post("/logout")
def logout(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if credentials and credentials.credentials:
        payload = decode_token(credentials.credentials, expected_type="access")
        jti = payload.get("jti")
        exp_ts = payload.get("exp")
        if jti and not is_token_revoked(db, jti):
            exp_dt = datetime.fromtimestamp(exp_ts, tz=timezone.utc) if exp_ts else datetime.now(timezone.utc)
            db.add(RevokedToken(jti=jti, expires_at=exp_dt))
            db.commit()
    log_audit(db, "logout", user_id=user.id)
    return {"status": "logged_out"}


@router.get("/me", response_model=UserResponse)
def get_me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _ensure_profile_id(db, user)
    return UserResponse.model_validate(user)


# --- Google OAuth 2.0 Sign-In ---
@router.get("/google/status")
def google_oauth_status():
    return {
        "configured": bool(settings.google_client_id and settings.google_client_secret),
        "redirect_uri": settings.google_redirect_uri,
    }


@router.get("/google/start")
def google_oauth_start(role: str = Query(default="teacher", pattern=r"^(teacher|student)$")):
    """Create a short-lived Google OAuth 2.0 authorization URL and pollable state token."""
    if not settings.google_client_id or not settings.google_client_secret:
        raise HTTPException(
            status_code=503,
            detail=(
                "Google Sign-In is not configured on this server yet. "
                "Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to backend/.env "
                "(from Google Cloud Console -> APIs & Services -> Credentials)."
            ),
        )
    _prune_google_states()
    state = secrets.token_urlsafe(32)
    _GOOGLE_STATES[state] = {"role": role, "created_at": time.time(), "status": "pending", "result": None}

    params = {
        "client_id": settings.google_client_id.strip(),
        "redirect_uri": settings.google_redirect_uri.strip(),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "online",
        "prompt": "select_account",
    }
    auth_url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params)
    return {"auth_url": auth_url, "state": state}


@router.get("/google/callback", response_class=HTMLResponse)
async def google_oauth_callback(
    code: str = Query(default=""),
    state: str = Query(default=""),
    error: str = Query(default=""),
    db: Session = Depends(get_db),
):
    """Handle Google's OAuth redirect, verify identity, create/link user, and release JWT to poller."""
    entry = _GOOGLE_STATES.get(state)
    if not entry:
        return HTMLResponse(
            "<h2>Invalid or expired sign-in session.</h2><p>Please return to the app and try again.</p>",
            status_code=400,
        )
    if error or not code:
        entry["status"] = "failed"
        entry["error"] = error or "Authorization cancelled."
        return HTMLResponse(
            f"<h2>Google Sign-In Cancelled</h2><p>{error or 'You may close this tab.'}</p>",
            status_code=400,
        )

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            tok_resp = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": settings.google_client_id.strip(),
                    "client_secret": settings.google_client_secret.strip(),
                    "redirect_uri": settings.google_redirect_uri.strip(),
                    "grant_type": "authorization_code",
                },
            )
            if tok_resp.status_code >= 400:
                try:
                    err_body = tok_resp.json()
                    g_err = str(err_body.get("error") or "")
                    g_desc = str(err_body.get("error_description") or "")
                except Exception:
                    g_err, g_desc = "", tok_resp.text[:200]
                logger.warning(
                    "Google token exchange failed: status=%s error=%s desc=%s",
                    tok_resp.status_code, g_err, g_desc,
                )
                detail = f"{g_err}: {g_desc}".strip(": ")
                raise RuntimeError(
                    f"Failed to exchange Google authorization code ({detail})."
                    if detail
                    else "Failed to exchange Google authorization code."
                )
            g_tokens = tok_resp.json()

            userinfo_resp = await client.get(
                "https://openidconnect.googleapis.com/v1/userinfo",
                headers={"Authorization": f"Bearer {g_tokens['access_token']}"},
            )
            if userinfo_resp.status_code >= 400:
                raise RuntimeError("Failed to retrieve Google profile.")
            profile = userinfo_resp.json()

        google_sub = str(profile.get("sub", ""))
        email = str(profile.get("email", "")).strip().lower()
        name = str(profile.get("name") or email.split("@")[0] or "Google User").strip()
        picture = str(profile.get("picture", ""))
        if not google_sub or not email or not profile.get("email_verified", False):
            raise RuntimeError("Google account email must be verified.")

        is_new_google_user = False
        user = db.query(User).filter(or_(User.google_sub == google_sub, User.email == email)).first()
        if user:
            if not user.google_sub:
                user.google_sub = google_sub
            user.auth_provider = "google"
            if picture:
                user.avatar_url = picture
            user.last_login_at = datetime.now(timezone.utc)
        else:
            is_new_google_user = True
            base_username = "".join(c for c in email.split("@")[0] if c.isalnum() or c in "._-")[:24] or "user"
            username = base_username
            while db.query(User).filter(User.username == username).first():
                username = f"{base_username[:18]}_{uuid.uuid4().hex[:5]}"
            pid = generate_unique_profile_id(db, entry["role"])
            user = User(
                email=email,
                username=username,
                display_name=name[:100],
                role=entry["role"],
                profile_id=pid,
                student_folder_code=pid if entry["role"] == "student" else None,
                password_hash=hash_password(secrets.token_urlsafe(32)),
                auth_provider="google",
                google_sub=google_sub,
                avatar_url=picture or None,
                last_login_at=datetime.now(timezone.utc),
            )
            db.add(user)
        db.commit()
        db.refresh(user)
        _ensure_profile_id(db, user)
        if is_new_google_user:
            _send_profile_id_email(user.email, user.display_name, user.role, user.profile_id)

        issued = _issue_tokens(user)
        entry["status"] = "complete"
        entry["result"] = issued.model_dump(mode="json")
        log_audit(db, "google_login_success", f"email={email}", user_id=user.id)

        return HTMLResponse(
            """<!doctype html><html><body style="font-family:'Segoe UI',sans-serif;background:#f4f5f7;color:#111827;
            display:grid;place-items:center;height:100vh;margin:0;text-align:center;">
            <div style="background:#ffffff;border:1px solid #d1d5db;padding:36px 44px;border-radius:14px;">
              <h2 style="color:#111827;margin-top:0;">Signed in with Google!</h2>
              <p style="color:#4b5563;">You can close this browser tab and return to Remote Coding Teaching Studio.</p>
            </div></body></html>"""
        )
    except Exception as exc:
        entry["status"] = "failed"
        entry["error"] = str(exc)
        safe_msg = html.escape(str(exc))
        return HTMLResponse(
            f"<h2>Google Sign-In Failed</h2><p>{safe_msg}</p>",
            status_code=500,
        )


@router.get("/google/poll/{state}")
def google_oauth_poll(state: str):
    """Desktop client polls this endpoint briefly after opening the browser."""
    _prune_google_states()
    entry = _GOOGLE_STATES.get(state)
    if not entry:
        raise HTTPException(status_code=404, detail="Sign-in state expired or not found.")
    if entry["status"] == "pending":
        return {"status": "pending"}
    if entry["status"] == "failed":
        err = entry.get("error", "Google sign-in failed.")
        _GOOGLE_STATES.pop(state, None)
        return {"status": "failed", "error": err}
    result = entry["result"]
    _GOOGLE_STATES.pop(state, None)
    return {"status": "complete", "auth": result}


# --- Email OTP Sign-In (Resend HTTPS API or Gmail SMTP TLS/SSL) ---
def _send_otp_email(to_email: str, code: str) -> None:
    if not settings.resend_api_key.strip() and (not settings.smtp_user or not settings.smtp_password):
        raise HTTPException(
            status_code=503,
            detail=(
                "Email OTP is not configured yet. Set RESEND_API_KEY (recommended on Railway) "
                "or SMTP_USER/SMTP_PASSWORD in server environment variables."
            ),
        )
    subject = f"Your {settings.smtp_from_name} Sign-In Code: {code}"
    text_body = (
        f"Your 6-digit verification code for {settings.smtp_from_name} is:\n\n"
        f"    {code}\n\n"
        f"This code expires in {settings.otp_expire_minutes} minutes.\n"
        "If you did not request this code, you can safely ignore this email."
    )
    html_body = (
        f"""<!doctype html><html><body style="font-family:'Segoe UI',sans-serif;background:#f4f5f7;color:#111827;padding:24px;">
        <div style="max-width:460px;margin:0 auto;background:#ffffff;border:1px solid #d1d5db;border-radius:12px;padding:28px;">
          <h2 style="margin:0 0 10px;color:#111827;">{settings.smtp_from_name}</h2>
          <p style="color:#4b5563;margin:0 0 18px;">Use this one-time code to sign in:</p>
          <div style="font-size:32px;font-weight:800;letter-spacing:8px;text-align:center;background:#f3f4f6;
               border:1px solid #d1d5db;border-radius:10px;padding:14px;color:#111827;">{code}</div>
          <p style="color:#6b7280;font-size:12.5px;margin:18px 0 0;">Expires in {settings.otp_expire_minutes} minutes. Do not share this code with anyone.</p>
        </div></body></html>"""
    )
    try:
        _deliver_email(to_email, subject, text_body, html_body)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed to send OTP email: {exc}") from exc


@router.get("/otp/status")
def otp_status():
    resend_ok = bool(settings.resend_api_key.strip())
    smtp_ok = bool(settings.smtp_user and settings.smtp_password)
    return {
        "configured": resend_ok or smtp_ok,
        "provider": "resend" if resend_ok else ("smtp" if smtp_ok else "none"),
        "smtp_host": settings.smtp_host,
        "smtp_user_set": bool(settings.smtp_user),
        "password_set": bool(settings.smtp_password),
        "resend_configured": resend_ok,
        "expire_minutes": settings.otp_expire_minutes,
    }


@router.post("/otp/request")
def request_email_otp(payload: OtpRequest, request: Request, db: Session = Depends(get_db)):
    enforce_rate_limit(request, "auth_otp_req", max(5, settings.rate_limit_auth_per_min // 2))
    # Invalidate older unused codes for this email
    db.query(EmailOtp).filter(EmailOtp.email == payload.email, EmailOtp.used.is_(False)).update({"used": True})
    code = f"{secrets.randbelow(1_000_000):06d}"
    otp = EmailOtp(
        email=payload.email,
        code_hash=hash_password(code),
        role=payload.role,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=settings.otp_expire_minutes),
    )
    db.add(otp)
    db.commit()

    # Send via SMTP (rolls back/marks used if sending fails)
    try:
        _send_otp_email(payload.email, code)
    except Exception:
        otp.used = True
        db.commit()
        raise

    log_audit(db, "otp_sent", f"email={payload.email}", ip_address=get_client_ip(request))
    return {"status": "sent", "email": payload.email, "expires_in_minutes": settings.otp_expire_minutes}


@router.post("/otp/verify", response_model=TokenResponse)
def verify_email_otp(payload: OtpVerifyRequest, request: Request, db: Session = Depends(get_db)):
    enforce_rate_limit(request, "auth_otp_verify", settings.rate_limit_auth_per_min)
    otp = (
        db.query(EmailOtp)
        .filter(EmailOtp.email == payload.email, EmailOtp.used.is_(False))
        .order_by(EmailOtp.created_at.desc())
        .first()
    )
    if not otp:
        raise HTTPException(status_code=400, detail="No active OTP code found for this email. Request a new code.")

    exp = otp.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < datetime.now(timezone.utc):
        otp.used = True
        db.commit()
        raise HTTPException(status_code=400, detail="This OTP code has expired. Please request a new code.")

    if otp.attempts >= 5:
        otp.used = True
        db.commit()
        raise HTTPException(status_code=429, detail="Too many incorrect attempts. Please request a new OTP code.")

    code_clean = payload.code.strip().replace(" ", "")
    if not verify_password(code_clean, otp.code_hash):
        otp.attempts += 1
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid 6-digit OTP code.")

    otp.used = True
    is_new_otp_user = False
    user = db.query(User).filter(User.email == payload.email).first()
    if user:
        user.last_login_at = datetime.now(timezone.utc)
    else:
        is_new_otp_user = True
        base_username = "".join(c for c in payload.email.split("@")[0] if c.isalnum() or c in "._-")[:24] or "user"
        username = base_username
        while db.query(User).filter(User.username == username).first():
            username = f"{base_username[:18]}_{uuid.uuid4().hex[:5]}"
        disp = payload.display_name.strip() or payload.email.split("@")[0]
        pid = generate_unique_profile_id(db, payload.role)
        user = User(
            email=payload.email,
            username=username,
            display_name=disp[:100],
            role=payload.role,
            profile_id=pid,
            student_folder_code=pid if payload.role == "student" else None,
            password_hash=hash_password(secrets.token_urlsafe(32)),
            auth_provider="otp",
            last_login_at=datetime.now(timezone.utc),
        )
        db.add(user)
    db.commit()
    db.refresh(user)
    _ensure_profile_id(db, user)
    if is_new_otp_user:
        _send_profile_id_email(user.email, user.display_name, user.role, user.profile_id)

    log_audit(db, "otp_login_success", f"email={payload.email}", user_id=user.id, ip_address=get_client_ip(request))
    return _issue_tokens(user)
