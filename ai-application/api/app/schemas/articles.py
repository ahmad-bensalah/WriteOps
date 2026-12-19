"""Input / output shapes for press releases, articles, reviews and feedback (Pydantic).

Input models validate automatically: a wrong field returns 422 with the field name.
"""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Correction taxonomy shared with Team 3 and Team 4 (handbook §16.2)
CorrectionTag = Literal[
    "factual_error", "missing_info", "style", "grammar", "structure", "tone", "other"
]


# --- inputs -------------------------------------------------------------------------------
class PressReleaseIn(BaseModel):
    title: str = Field(min_length=5, max_length=300)
    body: str = Field(min_length=200, max_length=50_000)
    language: str = Field(default="en", pattern="^(en|fr|ar)$")
    target_length_words: int = Field(default=600, ge=150, le=2000)
    section: str | None = Field(default=None, max_length=100)


class DraftUpdate(BaseModel):
    body: str = Field(min_length=1, max_length=100_000)


class ReviewIn(BaseModel):
    decision: Literal["approve", "request_changes"]
    comment: str | None = Field(default=None, max_length=5000)


class RegenerateIn(BaseModel):
    instructions: str | None = Field(default=None, max_length=2000,
                                     examples=["Shorter, and add the date of signing."])


class FeedbackIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    correction_tags: list[CorrectionTag] = Field(default_factory=list, max_length=7)
    comment: str | None = Field(default=None, max_length=5000)


# --- outputs ------------------------------------------------------------------------------
class GenerationAccepted(BaseModel):
    article_id: str
    execution_id: str
    status: str
    stream_url: str


class VersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    version_id: uuid.UUID
    kind: str
    body: str
    word_count: int
    created_at: datetime


class FactCheckOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    claim: str
    verdict: str
    evidence_chunk_ids: list


class ArticleSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    article_id: str
    title: str
    status: str
    language: str
    section: str | None
    owner_id: uuid.UUID
    lock_version: int
    created_at: datetime
    updated_at: datetime


class ArticleOut(ArticleSummary):
    target_length_words: int
    source_text: str
    current_execution_id: str | None
    error: str | None
    review_note: str | None = None           # editor's last comment (approve / request changes)
    latest_version: VersionOut | None = None
    fact_checks: list[FactCheckOut] = []


class ArticlePage(BaseModel):
    items: list[ArticleSummary]
    page: int
    size: int
    total: int


class FeedbackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    feedback_id: uuid.UUID
    article_id: str
    rating: int
    correction_tags: list
    auto_tags: list
    comment: str | None
    created_at: datetime
