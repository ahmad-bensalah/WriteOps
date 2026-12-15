"""Ingestion adapters: fetch licence-clean feeds and emit typed events."""

from ingest.events import (
    EVENT_TYPE,
    FEEDBACK_EVENT_TYPE,
    PRESS_RELEASE_EVENT_TYPE,
    QUALITY_EVENT_TYPE,
    SCHEMA_VERSION,
    build_event,
    build_feedback_event,
    build_press_release_event,
    build_quality_metric_event,
)
from ingest.feeds import FeedEntry, FeedParseError, parse_feed
from ingest.normalize import doc_id_for_url, event_id_for, normalize_url

__all__ = [
    "EVENT_TYPE",
    "FEEDBACK_EVENT_TYPE",
    "PRESS_RELEASE_EVENT_TYPE",
    "QUALITY_EVENT_TYPE",
    "SCHEMA_VERSION",
    "FeedEntry",
    "FeedParseError",
    "build_event",
    "build_feedback_event",
    "build_press_release_event",
    "build_quality_metric_event",
    "doc_id_for_url",
    "event_id_for",
    "normalize_url",
    "parse_feed",
]
