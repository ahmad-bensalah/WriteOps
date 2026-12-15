"""Build events in Team 1's format and write them to the outbox (handbook §8.3, §17).

Envelope = Team 1's 6 fields (team1-data-pipeline/schemas/avro/envelope.avsc):
    event_id, event_type, event_time (epoch ms), ingested_at (epoch ms), source, schema_version
Payload  = Team 1's required fields for that event + Team 2's extra fields (optional for them).

event_id is deterministic: sha256("<event_type>:<entity id>"). The same business fact always
gets the same id, so Team 1 (and any consumer) can drop duplicates.

This module only WRITES to the outbox table, inside the caller's transaction.
Step 5 adds the relay that sends outbox rows to Kafka.
"""

import hashlib
import time
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Article, Outbox

SOURCE = "writeops-api"
SCHEMA_VERSION = 1


def now_ms() -> int:
    return int(time.time() * 1000)


def event_id_for(event_type: str, entity_id: str) -> str:
    return hashlib.sha256(f"{event_type}:{entity_id}".encode()).hexdigest()


def _envelope(event_type: str, entity_id: str, payload: dict) -> dict:
    t = now_ms()
    return {
        "event_id": event_id_for(event_type, entity_id),
        "event_type": event_type,
        "event_time": t,
        "ingested_at": t,
        "source": SOURCE,
        "schema_version": SCHEMA_VERSION,
        "payload": payload,
    }


def _add(db: AsyncSession, envelope: dict, key: str) -> dict:
    db.add(Outbox(event_id=envelope["event_id"], event_type=envelope["event_type"],
                  message_key=key, envelope=envelope, headers={}))
    return envelope


# --- one builder per event ----------------------------------------------------------------
def press_release_received(db: AsyncSession, article: Article, *, retry_of: str | None = None):
    """Journalist submitted (or retried) -> the agent worker starts a generation."""
    payload = {
        # Team 1 required fields (press_release_received.avsc)
        "doc_id": article.article_id,
        "url": f"writeops://articles/{article.article_id}",
        "title": article.title,
        "body": article.source_text,
        "published_at": None,
        "language": article.language,
        "organization": None,
        "feed_id": SOURCE,
        "fetch_status": "provided",
        "fetch_error": None,
        # Team 2 fields
        "article_id": article.article_id,
        "execution_id": article.current_execution_id,
        "owner_id": str(article.owner_id),
        "target_length_words": article.target_length_words,
        "section": article.section,
    }
    entity = article.article_id if retry_of is None else f"{article.article_id}:retry:{retry_of}"
    return _add(db, _envelope("press-release.received", entity, payload), article.article_id)


def article_reviewed(db: AsyncSession, article: Article, *, review_id: str, reviewer_id: str,
                     decision: str, notes: str | None, edit_ratio: float):
    payload = {
        # Team 1 required fields (article_reviewed.avsc); decision is approved|rejected there
        "review_id": review_id,
        "article_id": article.article_id,
        "doc_id": article.article_id,
        "reviewed_at": now_ms(),
        "reviewer_id": reviewer_id,
        "decision": "approved" if decision == "approve" else "rejected",
        "notes": notes,
        # Team 2 fields
        "execution_id": article.current_execution_id,
        "edit_ratio": edit_ratio,
    }
    return _add(db, _envelope("article.reviewed", review_id, payload), article.article_id)


def article_published(db: AsyncSession, article: Article, *, version_id: str, published_by: str,
                      word_count: int, prompt_version: str | None):
    payload = {
        "article_id": article.article_id,
        "doc_id": article.article_id,
        "execution_id": article.current_execution_id,
        "version_id": version_id,
        "title": article.title,
        "published_by": published_by,
        "published_at": now_ms(),
        "word_count": word_count,
        "prompt_version": prompt_version,
    }
    # entity = article_id -> exactly one article.published per article (T2-AC3)
    return _add(db, _envelope("article.published", article.article_id, payload),
                article.article_id)


def feedback_received(db: AsyncSession, article: Article, *, feedback_id: str, reviewer_id: str,
                      rating: int, tags: list[str], auto_tags: list, comment: str | None,
                      original_text: str | None, edited_text: str | None,
                      prompt_version: str | None):
    payload = {
        # Team 1 required fields (feedback_received.avsc)
        "feedback_id": feedback_id,
        "article_id": article.article_id,
        "doc_id": article.article_id,
        "created_at": now_ms(),
        "correction_type": tags[0] if tags else "other",
        "original_text": original_text,
        "corrected_text": edited_text or "",
        "comment": comment,
        "reviewer_id": reviewer_id,
        # Team 2 fields (handbook §17.1)
        "execution_id": article.current_execution_id,
        "rating": rating,
        "correction_tags": tags,
        "auto_tags": auto_tags,
        "edited_text": edited_text,
        "prompt_version": prompt_version,
    }
    return _add(db, _envelope("feedback.received", feedback_id, payload), article.article_id)


def article_generated(db: AsyncSession, article: Article, *, execution_id: str, version_id: str,
                      word_count: int, prompt_versions: dict, model_name: str | None,
                      fact_check_summary: dict):
    """The agent paused at human_review with a new draft (Step 8)."""
    payload = {
        "article_id": article.article_id,
        "execution_id": execution_id,
        "version_id": version_id,
        "word_count": word_count,
        "prompt_versions": {k: str(v) for k, v in prompt_versions.items()},  # Avro map<string>
        "model_name": model_name,
        "fact_check_summary": fact_check_summary,
    }
    # one draft per execution (a regeneration is a new execution)
    return _add(db, _envelope("article.generated", execution_id, payload), article.article_id)


def agent_execution_completed(db: AsyncSession, article: Article, *, execution_id: str,
                              status: str, nodes: list[str], input_tokens: int,
                              output_tokens: int, cost_usd: float, latency_ms: int,
                              error: str | None):
    """An agent run ended: awaiting_review | completed | failed | budget_exceeded (Step 8)."""
    payload = {
        "article_id": article.article_id,
        "execution_id": execution_id,
        "status": status,
        "nodes": nodes,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cost_usd": float(cost_usd),
        "latency_ms": latency_ms,
        "langfuse_trace_id": execution_id,
        "error": error,
    }
    # lock_version: a failed run can be retried and fail again -> a new, distinct event
    entity = f"{execution_id}:{status}:{article.lock_version}"
    return _add(db, _envelope("agent.execution.completed", entity, payload), article.article_id)


def regeneration_requested(db: AsyncSession, article: Article, *, previous_execution_id: str | None,
                           instructions: str | None, requested_by: str):
    """Team 2 internal command for the agent worker: rewrite the draft (Step 8)."""
    payload = {
        "article_id": article.article_id,
        "execution_id": article.current_execution_id,
        "previous_execution_id": previous_execution_id,
        "instructions": instructions,
        "requested_by": requested_by,
        "requested_at": now_ms(),
    }
    return _add(db, _envelope("article.regeneration-requested", article.current_execution_id,
                              payload), article.article_id)


def new_id() -> str:
    return str(uuid.uuid4())
