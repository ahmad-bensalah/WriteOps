"""Database queries for articles, versions and fact checks."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Article, ArticleVersion, Execution, FactCheck


async def get(db: AsyncSession, article_id: str) -> Article | None:
    return await db.get(Article, article_id)


async def get_by_idempotency_key(db: AsyncSession, owner_id: uuid.UUID, key: str) -> Article | None:
    result = await db.execute(
        select(Article).where(Article.owner_id == owner_id, Article.idempotency_key == key))
    return result.scalar_one_or_none()


async def list_page(db: AsyncSession, *, owner_id: uuid.UUID | None, status: str | None,
                    page: int, size: int) -> tuple[list[Article], int]:
    query = select(Article)
    if owner_id is not None:  # journalists see only their own articles
        query = query.where(Article.owner_id == owner_id)
    if status:
        query = query.where(Article.status == status)
    total = await db.scalar(select(func.count()).select_from(query.subquery()))
    rows = await db.execute(
        query.order_by(Article.created_at.desc()).offset((page - 1) * size).limit(size))
    return list(rows.scalars()), total or 0


async def versions(db: AsyncSession, article_id: str) -> list[ArticleVersion]:
    rows = await db.execute(select(ArticleVersion).where(ArticleVersion.article_id == article_id)
                            .order_by(ArticleVersion.created_at))
    return list(rows.scalars())


async def latest_version(db: AsyncSession, article_id: str,
                         kind: str | None = None) -> ArticleVersion | None:
    query = select(ArticleVersion).where(ArticleVersion.article_id == article_id)
    if kind:
        query = query.where(ArticleVersion.kind == kind)
    rows = await db.execute(query.order_by(ArticleVersion.created_at.desc()).limit(1))
    return rows.scalar_one_or_none()


async def fact_checks(db: AsyncSession, execution_id: str | None) -> list[FactCheck]:
    if not execution_id:
        return []
    rows = await db.execute(select(FactCheck).where(FactCheck.execution_id == execution_id))
    return list(rows.scalars())


async def writer_prompt_version(db: AsyncSession, execution_id: str | None) -> str | None:
    """The writer prompt used by this execution, e.g. "article-writer:1" (for Team 3)."""
    if not execution_id:
        return None
    execution = await db.get(Execution, execution_id)
    return execution.prompt_version if execution else None
