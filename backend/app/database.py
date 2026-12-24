"""SQLAlchemy database engine and session management (PostgreSQL / SQLite)."""

from __future__ import annotations

from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

from app.config import settings


def _normalize_db_url(url: str) -> str:
    # Render/Railway supply postgres:// or postgresql://.
    # Force psycopg2 driver because requirements.txt installs psycopg2-binary (not psycopg v3),
    # and SQLAlchemy 2.1+ defaults bare postgresql:// to the psycopg dialect.
    url = url.strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg2://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg2://" + url[len("postgresql://") :]
    return url


DATABASE_URL = _normalize_db_url(settings.database_url)
is_sqlite = DATABASE_URL.startswith("sqlite")

connect_args = {"check_same_thread": False} if is_sqlite else {}
engine_kwargs = {"connect_args": connect_args, "pool_pre_ping": True}
if not is_sqlite:
    engine_kwargs["pool_size"] = 10
    engine_kwargs["max_overflow"] = 20

engine = create_engine(DATABASE_URL, **engine_kwargs)

if is_sqlite:
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from app import models  # noqa: F401
    Base.metadata.create_all(bind=engine)
    # Lightweight additive column check for existing SQLite databases
    if is_sqlite:
        with engine.begin() as conn:
            cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(users)").fetchall()}
            if "auth_provider" not in cols:
                conn.exec_driver_sql("ALTER TABLE users ADD COLUMN auth_provider VARCHAR(24) NOT NULL DEFAULT 'local'")
            if "google_sub" not in cols:
                conn.exec_driver_sql("ALTER TABLE users ADD COLUMN google_sub VARCHAR(128)")
            if "avatar_url" not in cols:
                conn.exec_driver_sql("ALTER TABLE users ADD COLUMN avatar_url VARCHAR(512)")
            if "student_folder_code" not in cols:
                conn.exec_driver_sql("ALTER TABLE users ADD COLUMN student_folder_code VARCHAR(24)")
            if "profile_id" not in cols:
                conn.exec_driver_sql("ALTER TABLE users ADD COLUMN profile_id VARCHAR(24)")
            if "folder_share_enabled" not in cols:
                conn.exec_driver_sql("ALTER TABLE users ADD COLUMN folder_share_enabled BOOLEAN NOT NULL DEFAULT 0")
    # Backfill profile_id for any pre-existing accounts
    import secrets
    from app.models import User
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    with SessionLocal() as db:
        missing = db.query(User).filter((User.profile_id.is_(None)) | (User.profile_id == "")).all()
        if missing:
            for u in missing:
                if u.role == "student" and u.student_folder_code:
                    u.profile_id = u.student_folder_code
                else:
                    prefix = "TCH" if u.role == "teacher" else "STU"
                    candidate = ""
                    for _ in range(30):
                        p1 = "".join(secrets.choice(alphabet) for _ in range(4))
                        p2 = "".join(secrets.choice(alphabet) for _ in range(4))
                        c = f"{prefix}-{p1}-{p2}"
                        if not db.query(User.id).filter((User.profile_id == c) | (User.student_folder_code == c)).first():
                            candidate = c
                            break
                    u.profile_id = candidate or f"{prefix}-{secrets.token_hex(4).upper()}"
                    if u.role == "student" and not u.student_folder_code:
                        u.student_folder_code = u.profile_id
            db.commit()
