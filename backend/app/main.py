"""FastAPI entry point for Remote Coding Teaching Studio backend server."""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.database import init_db
from app.routers import auth, files, notes, releases, sessions, workspace, ws

logging.basicConfig(
    level=logging.INFO if settings.app_env == "production" else logging.DEBUG,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("studio.api")
_db_ready = False
_db_error = ""


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _db_ready, _db_error
    logger.info("Starting %s v%s (env=%s)", settings.app_name, settings.app_version, settings.app_env)
    for attempt in range(1, 6):
        try:
            init_db()
            _db_ready = True
            _db_error = ""
            logger.info("Database initialized successfully on attempt %d.", attempt)
            break
        except Exception as exc:
            _db_error = f"{type(exc).__name__}: {exc}"
            logger.exception("Database init failed (attempt %d/5): %s", attempt, _db_error)
            time.sleep(2)
    yield
    logger.info("Shutting down %s", settings.app_name)


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Secure cloud signalling, session authorization, note/whiteboard sync, and file transfer API for Remote Coding Teaching Studio.",
    lifespan=lifespan,
    docs_url="/docs" if settings.app_env != "production" else None,
    redoc_url="/redoc" if settings.app_env != "production" else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Requested-With"],
)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), camera=(), payment=()"
    if settings.app_env == "production":
        response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains; preload"
    return response


@app.exception_handler(Exception)
async def global_exception_handler(_request: Request, exc: Exception):
    logger.exception("Unhandled server exception: %s", exc)
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})


app.include_router(auth.router)
app.include_router(sessions.router)
app.include_router(notes.router)
app.include_router(files.router)
app.include_router(releases.router)
app.include_router(workspace.router)
app.include_router(ws.router)


@app.get("/", tags=["Health"])
def root():
    return {
        "service": settings.app_name,
        "version": settings.app_version,
        "status": "online",
    }


@app.get("/health", tags=["Health"])
@app.get("/api/health", tags=["Health"])
def health():
    return {
        "status": "ok",
        "version": settings.app_version,
        "env": settings.app_env,
        "db_ready": _db_ready,
        "db_error": "" if _db_ready else _db_error[:200],
        "turn_configured": bool(settings.turn_url_list),
    }
