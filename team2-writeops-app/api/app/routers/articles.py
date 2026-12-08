"""Article endpoints (handbook §18).

GET   /api/v1/articles?status=&page=      list (journalist: own articles only)
GET   /api/v1/articles/{id}               article + latest version + fact checks (ETag header)
PATCH /api/v1/articles/{id}/draft         save edits (If-Match required)
POST  /api/v1/articles/{id}/review        editor: approve | request_changes
POST  /api/v1/articles/{id}/publish       editor: publish an approved article
GET   /api/v1/articles/{id}/versions      history: generated / edited / published
POST  /api/v1/articles/{id}/retry         owner: restart a FAILED generation
POST  /api/v1/articles/{id}/regenerate    owner: the agent rewrites the draft (202)
"""

from fastapi import APIRouter, Depends, Header, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models import User
from app.repositories import articles as repo
from app.schemas.articles import (
    ArticleOut,
    ArticlePage,
    ArticleSummary,
    DraftUpdate,
    RegenerateIn,
    ReviewIn,
    VersionOut,
)
from app.security import require_role
from app.services import articles as service

router = APIRouter(prefix="/api/v1/articles", tags=["articles"])

can_read = require_role(*service.WRITER_ROLES)
can_review = require_role(*service.REVIEWER_ROLES)


def _etag(response: Response, lock_version: int) -> None:
    response.headers["ETag"] = f'"{lock_version}"'


async def _full(db: AsyncSession, article) -> ArticleOut:
    out = ArticleOut.model_validate(article)
    latest = await repo.latest_version(db, article.article_id)
    out.latest_version = latest and VersionOut.model_validate(latest)
    out.fact_checks = await repo.fact_checks(db, article.current_execution_id)
    return out


@router.get("", response_model=ArticlePage)
async def list_articles(
    status: str | None = Query(default=None, max_length=32),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    user: User = Depends(can_read), db: AsyncSession = Depends(get_db),
) -> ArticlePage:
    owner = None if user.role in service.REVIEWER_ROLES else user.id
    items, total = await repo.list_page(db, owner_id=owner, status=status, page=page, size=size)
    return ArticlePage(items=[ArticleSummary.model_validate(a) for a in items],
                       page=page, size=size, total=total)


@router.get("/{article_id}", response_model=ArticleOut)
async def get_article(article_id: str, response: Response, user: User = Depends(can_read),
                      db: AsyncSession = Depends(get_db)) -> ArticleOut:
    article = await service.load_for(db, user, article_id)
    await service.open_if_owner(db, user, article)
    _etag(response, article.lock_version)
    return await _full(db, article)


@router.patch("/{article_id}/draft", response_model=ArticleOut)
async def save_draft(article_id: str, update: DraftUpdate, response: Response,
                     if_match: str | None = Header(default=None, alias="If-Match"),
                     user: User = Depends(can_read), db: AsyncSession = Depends(get_db)):
    article = await service.load_for(db, user, article_id)
    await service.save_draft(db, user, article, update, if_match)
    _etag(response, article.lock_version)
    return await _full(db, article)


@router.post("/{article_id}/review", response_model=ArticleOut)
async def review(article_id: str, data: ReviewIn, response: Response,
                 user: User = Depends(can_review), db: AsyncSession = Depends(get_db)):
    article = await service.load_for(db, user, article_id)
    await service.review(db, user, article, data)
    _etag(response, article.lock_version)
    return await _full(db, article)


@router.post("/{article_id}/publish", response_model=ArticleOut)
async def publish(article_id: str, response: Response,
                  user: User = Depends(can_review), db: AsyncSession = Depends(get_db)):
    article = await service.load_for(db, user, article_id)
    await service.publish(db, user, article)
    _etag(response, article.lock_version)
    return await _full(db, article)


@router.get("/{article_id}/versions", response_model=list[VersionOut])
async def versions(article_id: str, user: User = Depends(can_read),
                   db: AsyncSession = Depends(get_db)):
    article = await service.load_for(db, user, article_id)
    return await repo.versions(db, article.article_id)


@router.post("/{article_id}/retry", response_model=ArticleOut, status_code=202)
async def retry(article_id: str, response: Response, user: User = Depends(can_read),
                db: AsyncSession = Depends(get_db)):
    article = await service.load_for(db, user, article_id)
    await service.retry(db, user, article)
    _etag(response, article.lock_version)
    return await _full(db, article)


@router.post("/{article_id}/regenerate", response_model=ArticleOut, status_code=202)
async def regenerate(article_id: str, response: Response, data: RegenerateIn | None = None,
                     user: User = Depends(can_read), db: AsyncSession = Depends(get_db)):
    """202: the agent worker rewrites the draft in the background (with the instructions)."""
    article = await service.load_for(db, user, article_id)
    await service.regenerate(db, user, article, data.instructions if data else None)
    _etag(response, article.lock_version)
    return await _full(db, article)
