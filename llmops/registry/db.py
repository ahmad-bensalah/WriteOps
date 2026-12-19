"""Registry tables (handbook §16.3) plus the feedback store and an outbox.

SQLite by default for a local demo; Postgres on the shared stack (LLMOPS_DATABASE_URL).
`create_all` is enough for v1: no migrations tool yet (see PROGRESS.md).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class PromptCandidate(Base):
    __tablename__ = "prompt_candidates"
    candidate_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    prompt_name: Mapped[str] = mapped_column(String(100), index=True)
    version: Mapped[int] = mapped_column(Integer)
    baseline_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(30), index=True)
    created_by: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    issue_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    change_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    content: Mapped[dict] = mapped_column(JSON)
    lint_problems: Mapped[list] = mapped_column(JSON, default=list)
    materialized: Mapped[bool] = mapped_column(Boolean, default=False)
    canary_passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)


class EvalRun(Base):
    __tablename__ = "eval_runs"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    candidate_id: Mapped[str] = mapped_column(ForeignKey("prompt_candidates.candidate_id"))
    gates_passed: Mapped[bool] = mapped_column(Boolean)
    dataset_snapshot_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    report: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Approval(Base):
    __tablename__ = "approvals"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    candidate_id: Mapped[str] = mapped_column(ForeignKey("prompt_candidates.candidate_id"))
    reviewer: Mapped[str] = mapped_column(String(100))
    decision: Mapped[str] = mapped_column(String(10))  # approve | reject
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class PromotionAudit(Base):
    __tablename__ = "promotion_audit"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    prompt_name: Mapped[str] = mapped_column(String(100), index=True)
    label: Mapped[str] = mapped_column(String(30))
    version: Mapped[int] = mapped_column(Integer)
    previous_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str] = mapped_column(String(20))  # promotion | rollback
    actor: Mapped[str] = mapped_column(String(100))
    candidate_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class RecurringIssue(Base):
    __tablename__ = "recurring_issues"
    issue_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    label: Mapped[str] = mapped_column(String(30))
    prompt_ref: Mapped[str | None] = mapped_column(String(100), nullable=True)
    size: Mapped[int] = mapped_column(Integer)
    distinct_articles: Mapped[int] = mapped_column(Integer)
    distinct_reviewers: Mapped[int] = mapped_column(Integer)
    weight: Mapped[float] = mapped_column(Float)
    examples: Mapped[list] = mapped_column(JSON, default=list)
    feedback_ids: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open|triaged|closed
    root_cause: Mapped[str | None] = mapped_column(String(20), nullable=True)
    detected_at: Mapped[datetime] = mapped_column(default=utcnow)


class Correction(Base):
    """One feedback.received event, as the analyzer stored it (idempotent on feedback_id)."""

    __tablename__ = "corrections"
    feedback_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    article_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    execution_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewer_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    prompt_ref: Mapped[str | None] = mapped_column(String(100), nullable=True)
    labels: Mapped[dict] = mapped_column(JSON, default=dict)  # label -> weight
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    before: Mapped[str | None] = mapped_column(Text, nullable=True)
    after: Mapped[str | None] = mapped_column(Text, nullable=True)
    edit_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at_ms: Mapped[int] = mapped_column(BigInteger, index=True)


class Outbox(Base):
    """Events are written in the same transaction as the change, then relayed to Kafka."""

    __tablename__ = "outbox"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    event: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(nullable=True)


def make_sessionmaker(database_url: str) -> sessionmaker[Session]:
    args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    engine = create_engine(database_url, connect_args=args, future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(engine, expire_on_commit=False)
