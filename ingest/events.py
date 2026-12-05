"""Build the Avro envelope for a news.article.ingested event.

The envelope is stable across event types. The payload is a JSON string for Phase 1 so the
bronze table can land one event type without waiting for the full twelve-schema set; Phase 2
replaces it with typed payload records and BACKWARD compatibility checks.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from ingest.feeds import FeedEntry
from ingest.normalize import doc_id_for_url, event_id_for, normalize_url

EVENT_TYPE = "news.article.ingested"
PRESS_RELEASE_EVENT_TYPE = "press-release.received"
FEEDBACK_EVENT_TYPE = "feedback.received"
QUALITY_EVENT_TYPE = "quality.metric.calculated"
SCHEMA_VERSION = 1


def _millis(value: datetime) -> int:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return int(value.astimezone(UTC).timestamp() * 1000)


def _envelope(
    *,
    event_id: str,
    event_type: str,
    event_time: datetime,
    ingested_at: datetime,
    source: str,
    payload: Any,
) -> dict[str, Any]:
    return {
        "event_id": event_id,
        "event_type": event_type,
        "event_time": _millis(event_time),
        "ingested_at": _millis(ingested_at),
        "source": source,
        "schema_version": SCHEMA_VERSION,
        "payload": payload,
    }


def build_event(entry: FeedEntry, *, ingested_at: datetime) -> dict[str, Any]:
    """Return one Avro-serializable envelope for a feed entry (JSON payload string)."""
    doc_id = doc_id_for_url(entry.url)
    url = normalize_url(entry.url)
    event_time = entry.published_at or ingested_at
    payload = {
        "doc_id": doc_id,
        "url": url,
        "title": entry.title,
        "summary": entry.summary,
        "published_at": entry.published_at.isoformat() if entry.published_at else None,
        "language": entry.language,
        "section": entry.section,
        "feed_id": entry.feed_id,
        "content": entry.content,
        "fetch_status": entry.fetch_status,
        "fetch_error": entry.fetch_error,
    }
    return _envelope(
        event_id=event_id_for(doc_id),
        event_type=EVENT_TYPE,
        event_time=event_time,
        ingested_at=ingested_at,
        source=entry.source,
        payload=json.dumps(payload, ensure_ascii=False, sort_keys=True),
    )


def build_press_release_event(entry: FeedEntry, *, ingested_at: datetime) -> dict[str, Any]:
    """Return a typed press-release event; its schema is press_release_received.avsc."""
    doc_id = doc_id_for_url(entry.url)
    event_time = entry.published_at or ingested_at
    payload = {
        "doc_id": doc_id,
        "url": normalize_url(entry.url),
        "title": entry.title,
        "body": entry.content,
        "published_at": entry.published_at.isoformat() if entry.published_at else None,
        "language": entry.language,
        "organization": None,
        "feed_id": entry.feed_id,
        "fetch_status": entry.fetch_status,
        "fetch_error": entry.fetch_error,
    }
    return _envelope(
        event_id=event_id_for(doc_id, event_type=PRESS_RELEASE_EVENT_TYPE),
        event_type=PRESS_RELEASE_EVENT_TYPE,
        event_time=event_time,
        ingested_at=ingested_at,
        source=entry.source,
        payload=payload,
    )


FEEDBACK_EVENT_TYPE = "feedback.received"


def build_feedback_event(
    *,
    feedback_id: str,
    doc_id: str,
    article_id: str | None,
    created_at: datetime,
    correction_type: str,
    original_text: str,
    corrected_text: str,
    comment: str | None,
    reviewer_id: str | None,
    ingested_at: datetime,
) -> dict[str, Any]:
    """Return a typed feedback event (feedback_received.avsc)."""
    payload = {
        "feedback_id": feedback_id,
        "article_id": article_id,
        "doc_id": doc_id,
        "created_at": _millis(created_at),
        "correction_type": correction_type,
        "original_text": original_text,
        "corrected_text": corrected_text,
        "comment": comment,
        "reviewer_id": reviewer_id,
    }
    return _envelope(
        event_id=event_id_for(feedback_id, event_type=FEEDBACK_EVENT_TYPE),
        event_type=FEEDBACK_EVENT_TYPE,
        event_time=created_at,
        ingested_at=ingested_at,
        source="seed" if reviewer_id == "seed" else "review_ui",
        payload=payload,
    )


def build_quality_metric_event(
    *,
    metric_id: str,
    article_id: str,
    doc_id: str | None,
    calculated_at: datetime,
    quality_score: float,
    model_version: str,
    dimensions: dict[str, float] | None,
    ingested_at: datetime,
    source: str = "seed",
) -> dict[str, Any]:
    """Return a typed quality-metric event (quality_metric_calculated.avsc).

    Scores are 0-1 by contract; rejecting an out-of-range value here keeps a percentage
    from ever reaching the gold aggregates.
    """
    if not 0.0 <= quality_score <= 1.0:
        raise ValueError(f"quality_score must be within 0..1, got {quality_score}")
    payload = {
        "metric_id": metric_id,
        "article_id": article_id,
        "doc_id": doc_id,
        "calculated_at": _millis(calculated_at),
        "quality_score": quality_score,
        "model_version": model_version,
        "dimensions": dimensions,
    }
    return _envelope(
        event_id=event_id_for(metric_id, event_type=QUALITY_EVENT_TYPE),
        event_type=QUALITY_EVENT_TYPE,
        event_time=calculated_at,
        ingested_at=ingested_at,
        source=source,
        payload=payload,
    )
