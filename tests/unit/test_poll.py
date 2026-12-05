from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import httpx

from ingest.events import build_event
from ingest.feeds import FeedEntry
from ingest.poll import collect_events, run


def entry(url: str, feed_id: str = "id-1") -> FeedEntry:
    return FeedEntry(
        source="gov_uk",
        feed_id=feed_id,
        url=url,
        title="Title",
        summary="Summary",
        published_at=datetime(2026, 12, 5, tzinfo=UTC),
        language="en",
    )


def test_collect_events_drops_a_repeated_url_inside_one_run():
    now = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
    entries = [
        entry("https://example.com/a?utm_source=one"),
        entry("https://example.com/a", feed_id="id-2"),
        entry("https://example.com/b"),
    ]
    seen: set[str] = set()
    events, duplicates = collect_events(entries, ingested_at=now, seen=seen)

    assert len(events) == 2
    assert duplicates == 1
    assert len({event["event_id"] for event in events}) == 2


def test_collect_events_is_stable_across_replays():
    now = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
    first, _ = collect_events([entry("https://example.com/a")], ingested_at=now, seen=set())
    second, _ = collect_events([entry("https://example.com/a")], ingested_at=now, seen=set())
    assert first == second
    assert (
        build_event(entry("https://example.com/a"), ingested_at=now)["event_id"]
        == (first[0]["event_id"])
    )


class RecordingPublisher:
    def __init__(self) -> None:
        self.events: list[dict] = []
        self.flushed = False

    def publish(self, event: dict) -> None:
        self.events.append(event)

    def flush(self, timeout: float = 30.0) -> None:
        self.flushed = True


class StubFulltext:
    def enrich(self, item: FeedEntry) -> FeedEntry:
        return replace(item, content="body", fetch_status="ok", fetch_error=None)


def test_run_enriches_entries_and_counts_fulltext_outcomes() -> None:
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "ec_press_corner.xml"
    payload = fixture.read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=payload)

    publisher = RecordingPublisher()
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        stats, failures = run(
            ["ec_press_corner"],
            client=client,
            publisher=publisher,
            limit=None,
            fulltext=StubFulltext(),
        )

    assert failures == []
    assert len(stats) == 1
    assert stats[0].fulltext_ok == stats[0].emitted == 10
    assert stats[0].fulltext_failed == 0
    assert publisher.flushed
    assert len(publisher.events) == 10
    assert all('"content": "body"' in event["payload"] for event in publisher.events)
    assert all('"fetch_status": "ok"' in event["payload"] for event in publisher.events)
