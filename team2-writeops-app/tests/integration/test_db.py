"""Step 2 check: the 7 tables work and the database rules protect the data.

Needs the dev Postgres:  docker compose -f deploy/docker-compose.dev.yml up -d postgres
Each test runs inside a transaction that is rolled back, so nothing stays in the database.
"""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.config import get_settings
from app.models import Article, ArticleVersion, Feedback, User


@pytest.fixture
async def db():
    engine = create_async_engine(get_settings().database_url)
    async with engine.connect() as conn:
        trans = await conn.begin()
        session = AsyncSession(bind=conn, join_transaction_mode="create_savepoint")
        yield session
        await session.close()
        await trans.rollback()  # undo everything the test wrote
    await engine.dispose()


async def _sara_and_article(db: AsyncSession) -> tuple[User, Article]:
    sara = User(email=f"sara-{uuid.uuid4().hex[:6]}@news.tn", full_name="Sara",
                password_hash="x", role="journalist")
    db.add(sara)
    await db.flush()
    article = Article(article_id=f"article-{uuid.uuid4()}", owner_id=sara.id, status="QUEUED",
                      title="Tunisia-Italy solar deal", source_text="The Ministry of Energy...")
    db.add(article)
    await db.flush()
    return sara, article


async def test_save_and_read_article(db):
    sara, article = await _sara_and_article(db)
    db.add(ArticleVersion(article_id=article.article_id, kind="generated",
                          body="Tunisia and Italy signed...", word_count=4))
    await db.flush()

    found = (await db.execute(select(Article).where(Article.owner_id == sara.id))).scalar_one()
    assert found.title == "Tunisia-Italy solar deal"
    assert found.lock_version == 1


async def test_rating_must_be_1_to_5(db):
    sara, article = await _sara_and_article(db)
    db.add(Feedback(article_id=article.article_id, reviewer_id=sara.id, rating=7))
    with pytest.raises(IntegrityError, match="ck_feedback_rating"):
        await db.flush()


async def test_unknown_role_refused(db):
    db.add(User(email="boss@news.tn", full_name="Boss", password_hash="x", role="boss"))
    with pytest.raises(IntegrityError, match="ck_users_role"):
        await db.flush()


async def test_article_needs_real_owner(db):
    db.add(Article(article_id="article-ghost", owner_id=uuid.uuid4(), status="QUEUED",
                   title="Ghost", source_text="..."))
    with pytest.raises(IntegrityError):  # foreign key: owner must exist in users
        await db.flush()
