from datetime import UTC, datetime

from ingest.events import build_event
from ingest.feeds import FeedEntry
from ingest.poll import collect_events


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
