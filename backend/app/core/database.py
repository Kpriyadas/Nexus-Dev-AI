"""Database engine and session management for PostgreSQL + pgvector."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

engine = create_engine(settings.database_url, pool_pre_ping=True, future=True)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@contextmanager
def get_session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db() -> None:
    """Create tables and enable the pgvector extension."""
    from app.models import Base

    with engine.begin() as conn:
        try:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        except Exception as exc:
            raise RuntimeError(
                "pgvector extension is not available on this PostgreSQL server. "
                "Install it (https://github.com/pgvector/pgvector) or run the "
                "docker-compose.yml database, then retry."
            ) from exc
        Base.metadata.create_all(conn)
    logger.info("Database initialized (tables ensured, pgvector enabled)")
