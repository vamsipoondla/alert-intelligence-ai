"""Database connection and session management."""

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from src.config import PROJECT_ROOT, get_settings

Base = declarative_base()

_engine = None
_SessionLocal = None


def get_engine():
    """Get or create the database engine."""
    global _engine
    if _engine is None:
        settings = get_settings()
        db_url = settings.database.url

        # Handle relative SQLite paths
        if db_url.startswith("sqlite:///") and not db_url.startswith("sqlite:////"):
            relative_path = db_url.replace("sqlite:///", "")
            absolute_path = PROJECT_ROOT / relative_path
            # Ensure parent directory exists
            absolute_path.parent.mkdir(parents=True, exist_ok=True)
            db_url = f"sqlite:///{absolute_path}"

        _engine = create_engine(
            db_url,
            echo=settings.database.echo,
            connect_args={"check_same_thread": False} if "sqlite" in db_url else {},
        )
    return _engine


def get_session_factory() -> sessionmaker:
    """Get the session factory."""
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=get_engine())
    return _SessionLocal


@contextmanager
def get_db() -> Generator[Session, None, None]:
    """Get a database session context manager."""
    session_factory = get_session_factory()
    session = session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_database() -> None:
    """Initialize the database schema."""
    # Import models to ensure they're registered with Base
    from src.storage import models  # noqa: F401

    engine = get_engine()
    Base.metadata.create_all(bind=engine)


def reset_database() -> None:
    """Drop and recreate all tables. Use with caution!"""
    from src.storage import models  # noqa: F401

    engine = get_engine()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
