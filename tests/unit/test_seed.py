from __future__ import annotations

from datetime import UTC, datetime

import pytest

from ingest.seed import (
    QUALITY_MODEL,
    SEED_DATE,
    TAXONOMY,
    feedback_id_for,
    metric_id_for,
    ordered_articles,
    quality_metric_events,
    seed_events,
)

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def article(doc_id: str, content: str | None = "Body text.") -> dict:
    return {"doc_id": doc_id, "content": content, "title": f"Title {doc_id}"}


def test_one_deterministic_event_per_unique_article() -> None:
    events = seed_events(
        [article("a"), article("a"), article("b", content=None), article("c")],
        ingested_at=NOW,
    )
    assert len(events) == 2
    assert [event["payload"]["doc_id"] for event in events] == ["a", "c"]
    first = events[0]
    assert first["event_type"] == "feedback.received"
    assert first["event_id"] == seed_events([article("a")], ingested_at=NOW)[0]["event_id"]


def test_seeded_dates_taxonomy_and_reviewer_are_fixed() -> None:
    events = seed_events([article(f"doc-{i}") for i in range(9)], ingested_at=NOW)
    payloads = [event["payload"] for event in events]
    assert payloads[0]["created_at"] == int(SEED_DATE.timestamp() * 1000)
    assert payloads[1]["created_at"] == int((SEED_DATE.replace(day=2)).timestamp() * 1000)
    assert [payload["correction_type"] for payload in payloads[:8]] == [
        TAXONOMY[index % len(TAXONOMY)] for index in range(8)
    ]
    assert all(payload["reviewer_id"] == "seed" for payload in payloads)
    assert all("not a human label" in payload["comment"] for payload in payloads)


def test_corrected_text_equals_original_and_is_capped() -> None:
    long_text = "x" * 9000
    payload = seed_events([article("a", content=long_text)], ingested_at=NOW)[0]["payload"]
    assert payload["corrected_text"] == payload["original_text"]
    assert len(payload["original_text"]) == 4000


def test_limit_and_feedback_id_shape() -> None:
    events = seed_events([article(f"doc-{i}") for i in range(5)], ingested_at=NOW, limit=2)
    assert len(events) == 2
    assert len(feedback_id_for("doc-0")) == 32
    assert feedback_id_for("doc-0") != feedback_id_for("doc-1")


@pytest.mark.parametrize("missing", [None, ""])
def test_article_without_content_is_skipped(missing: str | None) -> None:
    assert seed_events([article("a", content=missing)], ingested_at=NOW) == []


def test_quality_metrics_are_deterministic_and_bounded() -> None:
    articles = [article("a"), article("a"), article("b")]
    events = quality_metric_events(articles, ingested_at=NOW)
    assert len(events) == 2
    payloads = [event["payload"] for event in events]
    assert [payload["article_id"] for payload in payloads] == ["a", "b"]
    assert all(0.0 <= payload["quality_score"] <= 1.0 for payload in payloads)
    assert payloads[0]["calculated_at"] == int(SEED_DATE.replace(hour=12).timestamp() * 1000)
    assert payloads[0]["metric_id"] == metric_id_for("a")
    assert payloads[0]["model_version"] == QUALITY_MODEL
    assert payloads[0]["dimensions"]["coherence"] == 0.45


def test_quality_metric_id_is_stable() -> None:
    first = quality_metric_events([article("a")], ingested_at=NOW)[0]
    second = quality_metric_events([article("a")], ingested_at=NOW)[0]
    assert first["event_id"] == second["event_id"]
    assert len(metric_id_for("a")) == 32


def test_seed_order_is_independent_of_input_order() -> None:
    forward = seed_events([article("a"), article("b")], ingested_at=NOW)
    backward = seed_events([article("b"), article("a")], ingested_at=NOW)
    assert [event["payload"]["doc_id"] for event in backward] == ["a", "b"]
    assert [event["payload"]["created_at"] for event in backward] == [
        event["payload"]["created_at"] for event in forward
    ]
    assert [item["doc_id"] for item in ordered_articles([article("b"), article("a")])] == [
        "a",
        "b",
    ]
