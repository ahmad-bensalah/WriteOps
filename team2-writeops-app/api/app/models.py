"""The 7 tables of the writeops_app database (handbook §9).

    users ──owns──► articles ──has──► article_versions
                        ├──► executions ──► fact_checks
                        └──► feedback
    outbox  (events waiting to be sent to Kafka)
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

# Allowed values (also enforced by the database with CHECK constraints)
ROLES = ("journalist", "editor", "admin", "prompt_reviewer")
ARTICLE_STATUSES = (
    "QUEUED", "GENERATING", "DRAFT_READY", "IN_REVIEW",
    "CHANGES_REQUESTED", "APPROVED", "PUBLISHED", "FAILED",
)
VERSION_KINDS = ("generated", "edited", "published")
VERDICTS = ("supported", "unsupported", "contradicted", "unverified")  # unverified = RAG down


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class User(Base):
    """Who can log in, and what they may do (role)."""

    __tablename__ = "users"
    __table_args__ = (CheckConstraint(_in("role", ROLES), name="ck_users_role"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))  # never the plain password
    role: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Article(Base):
    """One article: the press release it comes from and its current status."""

    __tablename__ = "articles"
    __table_args__ = (
        CheckConstraint(_in("status", ARTICLE_STATUSES), name="ck_articles_status"),
        CheckConstraint(_in("source_type", ("press_release", "gdelt")), name="ck_articles_source"),
        # same user + same Idempotency-Key = same article (a double click creates only one)
        UniqueConstraint("owner_id", "idempotency_key", name="uq_articles_owner_idem"),
    )

    article_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[str] = mapped_column(String(32), index=True)
    source_type: Mapped[str] = mapped_column(String(32), default="press_release")
    title: Mapped[str] = mapped_column(String(300))
    source_text: Mapped[str] = mapped_column(Text)  # the press release body
    language: Mapped[str] = mapped_column(String(8), default="en")
    target_length_words: Mapped[int] = mapped_column(Integer, default=600)
    section: Mapped[str | None] = mapped_column(String(100))
    idempotency_key: Mapped[str | None] = mapped_column(String(128))
    current_execution_id: Mapped[str | None] = mapped_column(String(64))
    lock_version: Mapped[int] = mapped_column(Integer, default=1)  # optimistic locking (If-Match)
    error: Mapped[str | None] = mapped_column(Text)
    review_note: Mapped[str | None] = mapped_column(Text)  # editor's last review comment (11.5)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ArticleVersion(Base):
    """Every version of the text. We keep generated, edited and published (Team 3 compares them)."""

    __tablename__ = "article_versions"
    __table_args__ = (CheckConstraint(_in("kind", VERSION_KINDS), name="ck_versions_kind"),)

    version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    article_id: Mapped[str] = mapped_column(ForeignKey("articles.article_id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    body: Mapped[str] = mapped_column(Text)
    word_count: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Execution(Base):
    """One AI run of the LangGraph agent: model, prompt versions, tokens, cost, time.

    execution_id is also the Langfuse trace ID, so Team 3 can join feedback with traces.
    """

    __tablename__ = "executions"

    execution_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    article_id: Mapped[str] = mapped_column(ForeignKey("articles.article_id"), index=True)
    prompt_version: Mapped[str | None] = mapped_column(String(100))  # e.g. "article-writer:3"
    prompt_versions: Mapped[dict] = mapped_column(JSONB, default=dict)  # all prompts used
    model_name: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(32), default="running")
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 6), default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FactCheck(Base):
    """One claim found in the draft and its verdict against the sources."""

    __tablename__ = "fact_checks"
    __table_args__ = (CheckConstraint(_in("verdict", VERDICTS), name="ck_fact_checks_verdict"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    execution_id: Mapped[str] = mapped_column(ForeignKey("executions.execution_id"), index=True)
    claim: Mapped[str] = mapped_column(Text)
    verdict: Mapped[str] = mapped_column(String(16))
    evidence_chunk_ids: Mapped[list] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Feedback(Base):
    """Structured feedback from the journalist/editor: rating 1-5, tags, the edit."""

    __tablename__ = "feedback"
    __table_args__ = (CheckConstraint("rating BETWEEN 1 AND 5", name="ck_feedback_rating"),)

    feedback_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    article_id: Mapped[str] = mapped_column(ForeignKey("articles.article_id"), index=True)
    reviewer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    rating: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(Text)
    correction_tags: Mapped[list] = mapped_column(JSONB, default=list)  # chosen by the human
    auto_tags: Mapped[list] = mapped_column(JSONB, default=list)  # suggested by Team 4 classifier
    original_text: Mapped[str | None] = mapped_column(Text)  # AI draft
    edited_text: Mapped[str | None] = mapped_column(Text)  # human version
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Outbox(Base):
    """Events waiting to be sent to Kafka (transactional outbox, handbook §8.3).

    The event is written in the SAME transaction as the business change.
    A relay sends it later and fills published_at.
    event_id is deterministic (sha256 of type + entity id), so Team 1 can remove duplicates.
    """

    __tablename__ = "outbox"

    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True)  # = Kafka topic
    message_key: Mapped[str] = mapped_column(String(128))  # Kafka key (article_id)
    envelope: Mapped[dict] = mapped_column(JSONB)  # the full event
    headers: Mapped[dict] = mapped_column(JSONB, default=dict)  # e.g. trace context
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
