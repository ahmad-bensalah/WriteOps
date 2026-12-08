"""POST /api/v1/articles/{id}/feedback  -  structured feedback: rating 1-5, tags, comment.
GET  /api/v1/articles/{id}/suggested-tags  -  Team 4 classifier's guess, to pre-select tags (Step 12).

Saved in the feedback table with the AI draft and the human version, plus a
feedback.received event in the outbox (Team 1 stores it, Team 3 analyses it).
"""

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models import User
from app.schemas.articles import FeedbackIn, FeedbackOut
from app.security import require_role
from app.services import articles as service

router = APIRouter(prefix="/api/v1/articles", tags=["feedback"])


@router.post("/{article_id}/feedback", response_model=FeedbackOut,
             status_code=status.HTTP_201_CREATED)
async def give_feedback(article_id: str, data: FeedbackIn,
                        user: User = Depends(require_role(*service.WRITER_ROLES)),
                        db: AsyncSession = Depends(get_db)):
    article = await service.load_for(db, user, article_id)  # owner or editor/admin
    return await service.add_feedback(db, user, article, data)


class SuggestedTags(BaseModel):
    tags: list[dict]   # [{label, confidence, model_version}]; [] if no edit or classifier down


@router.get("/{article_id}/suggested-tags", response_model=SuggestedTags)
async def suggested_tags(article_id: str,
                         user: User = Depends(require_role(*service.WRITER_ROLES)),
                         db: AsyncSession = Depends(get_db)) -> SuggestedTags:
    """What kind of correction the human made (AI draft -> current text), says Team 4's model.
    500 ms max; classifier down -> empty list (the form then simply has no pre-selected tags)."""
    article = await service.load_for(db, user, article_id)
    return SuggestedTags(tags=await service.suggested_tags(db, article))
