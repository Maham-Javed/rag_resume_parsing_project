from collections.abc import Generator, Iterator
from contextlib import contextmanager
from functools import lru_cache

from fastapi import HTTPException, status
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Create and cache the SQLAlchemy engine with production-grade pooling."""
    settings = get_settings()
    db_url = settings.sqlalchemy_database_url
    if not db_url:
        raise RuntimeError(
            "DATABASE_URL is not configured. Set DATABASE_URL in backend/.env."
        )

    engine_kwargs: dict = {
        "echo": settings.db_echo,
        "pool_pre_ping": True,
        "future": True,
    }

    if db_url.startswith("postgresql"):
        engine_kwargs.update(
            {
                "pool_size": settings.db_pool_size,
                "max_overflow": settings.db_max_overflow,
                "pool_recycle": settings.db_pool_recycle,
            }
        )
        # Supabase PgBouncer transaction pooler does not support server-side prepared statements
        if settings.is_transaction_pooler:
            engine_kwargs["connect_args"] = {"prepare_threshold": None}

    return create_engine(db_url, **engine_kwargs)


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    """Return a cached SQLAlchemy sessionmaker bound to the active engine."""
    return sessionmaker(
        bind=get_engine(),
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a request-scoped SQLAlchemy session."""
    try:
        session_factory = get_session_factory()
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc

    db = session_factory()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    """Transactional context manager for background tasks and CLI scripts."""
    db = get_session_factory()()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def check_database_connection() -> dict:
    """Verify PostgreSQL connectivity via SQLAlchemy and report current Alembic revision."""
    settings = get_settings()
    if not settings.sqlalchemy_database_url:
        return {
            "connected": False,
            "reason": "DATABASE_URL is not configured.",
        }

    try:
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            revision = None
            try:
                rev_row = conn.execute(
                    text("SELECT version_num FROM public.alembic_version LIMIT 1")
                ).fetchone()
                revision = rev_row[0] if rev_row else None
            except Exception:
                revision = None
        return {"connected": True, "alembic_revision": revision}
    except Exception as exc:
        return {"connected": False, "reason": str(exc)}


def dispose_engine() -> None:
    """Dispose the SQLAlchemy connection pool and reset caches (used on shutdown/tests)."""
    if get_engine.cache_info().currsize:
        get_engine().dispose()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
