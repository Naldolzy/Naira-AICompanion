"""
db.py — Database connection dan session management untuk NAIRA AI
Menggunakan SQLite via SQLAlchemy
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from contextlib import contextmanager

from backend.config import settings
from backend.database.models import Base

# Buat engine SQLite
engine = create_engine(
    f"sqlite:///{settings.SQLITE_DB_PATH}",
    connect_args={"check_same_thread": False},  # Diperlukan untuk FastAPI async
    echo=settings.DEBUG,  # Log SQL query saat debug mode
)

# Session factory
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db() -> None:
    """Inisialisasi database — buat tabel jika belum ada."""
    Base.metadata.create_all(bind=engine)
    print(f"[DB] Database siap di: {settings.SQLITE_DB_PATH}")


@contextmanager
def get_db_session() -> Session:
    """Context manager untuk database session — otomatis close & rollback jika error."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db():
    """FastAPI dependency injection untuk database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
