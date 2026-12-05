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
SCHEMA_VERSION = 1


def _millis(value: datetime) -> int:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return int(value.astimezone(UTC).timestamp() * 1000)


def build_event(entry: FeedEntry, *, ingested_at: datetime) -> dict[str, Any]:
    """Return one Avro-serializable envelope for a feed entry."""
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
    return {
        "event_id": event_id_for(doc_id),
        "event_type": EVENT_TYPE,
        "event_time": _millis(event_time),
        "ingested_at": _millis(ingested_at),
        "source": entry.source,
        "schema_version": SCHEMA_VERSION,
        "payload": json.dumps(payload, ensure_ascii=False, sort_keys=True),
    }
