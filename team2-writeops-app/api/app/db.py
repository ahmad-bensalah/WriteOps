"""Database connection (async SQLAlchemy + asyncpg).

Async = while one request waits for PostgreSQL, the API keeps serving other requests
(handbook §8.1: never block the event loop).

- engine        : the connection pool to PostgreSQL
- SessionLocal  : creates a "session" (one unit of work / transaction)
- get_db        : FastAPI dependency, gives each request its own session and closes it after
"""

from collections.abc import AsyncIterator
from typing import ClassVar

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings


class Base(DeclarativeBase):
    """Parent class of every table in models.py."""

    # After INSERT/UPDATE, read back values the database made itself (created_at, updated_at)
    # in the same statement (RETURNING), so the API can return them without another query.
    __mapper_args__: ClassVar[dict] = {"eager_defaults": True}


engine = create_async_engine(get_settings().database_url, pool_size=10, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session
