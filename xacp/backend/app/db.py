"""Async DB engine and session factory (spec §2, §3)."""

import asyncpg  # noqa: F401  (ensure driver importable for postgres URLs)
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import settings
from app.core.base import Base

# Import models so they register on Base.metadata (needed for create_all / Alembic).
import app.models  # noqa: F401,E402

engine = create_async_engine(
    settings.database_url,
    pool_size=settings.database_pool_size,
    max_overflow=settings.database_max_overflow,
    pool_pre_ping=True,
    echo=False,
)

SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncSession:
    """FastAPI dependency yielding an async DB session.

    Commits on success, rolls back on any exception raised by the handler.
    """
    async with SessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def dispose_engine() -> None:
    await engine.dispose()
