from __future__ import annotations

import json
from datetime import UTC, datetime

from ingest.dlq import build_dlq_message, summarize


def test_dlq_message_keeps_the_event_and_its_identity() -> None:
    event = {
        "event_id": "e1",
        "event_type": "press-release.received",
        "source": "ec_press_corner",
        "payload": {"doc_id": "d1"},
    }
    message = build_dlq_message(event, "schema mismatch", when=datetime(2026, 12, 5, tzinfo=UTC))
    assert message["event_id"] == "e1"
    assert message["doc_id"] == "d1"
    assert message["source"] == "ec_press_corner"
    assert message["error"] == "schema mismatch"
    assert message["failed_at"] == "2026-12-05T00:00:00+00:00"
    assert message["event"] == event


def test_dlq_message_reads_a_json_payload_string() -> None:
    event = {"event_type": "news.article.ingested", "payload": json.dumps({"doc_id": "d2"})}
    assert build_dlq_message(event, "boom")["doc_id"] == "d2"


def test_summarize_counts_messages_by_source_and_error() -> None:
    summary = summarize(
        [
            {"source": "gov_uk", "error": "boom"},
            {"source": "gov_uk", "error": "boom"},
            {"source": None, "error": "other"},
        ]
    )
    assert summary == {
        "messages": 3,
        "sources": {"gov_uk": 2, "unknown": 1},
        "errors": {"boom": 2, "other": 1},
    }
