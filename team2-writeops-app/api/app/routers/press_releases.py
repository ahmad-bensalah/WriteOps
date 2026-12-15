"""POST /api/v1/press-releases  ->  202 Accepted (handbook §8.2).

202 = "work started, not finished": the AI takes 20-90 s, so the API answers at once.
Idempotency-Key header: a double click returns the same article instead of creating two.
"""

from fastapi import APIRouter, Depends, Header, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models import User
from app.schemas.articles import GenerationAccepted, PressReleaseIn
from app.security import require_role
from app.services import articles as service

router = APIRouter(prefix="/api/v1/press-releases", tags=["press-releases"])


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=GenerationAccepted)
async def submit(
    pr: PressReleaseIn,
    response: Response,
    user: User = Depends(require_role(*service.WRITER_ROLES)),
    db: AsyncSession = Depends(get_db),
    idem_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
) -> GenerationAccepted:
    article, created = await service.submit(db, user, pr, idem_key)
    if not created:
        response.headers["Idempotent-Replayed"] = "true"
    return GenerationAccepted(
        article_id=article.article_id, execution_id=article.current_execution_id,
        status=article.status, stream_url=f"/api/v1/articles/{article.article_id}/stream")
