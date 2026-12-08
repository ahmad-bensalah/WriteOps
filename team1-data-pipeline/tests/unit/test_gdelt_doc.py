from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx
import pytest

from ingest.gdelt_doc import GdeltError, fetch_entries, parse_articles, run

ARTICLES = {
    "articles": [
        {
            "url": "https://example.com/story?utm_source=gdelt",
            "title": "A &amp; B <b>story</b>",
            "seendate": "20261205183000",
            "domain": "example.com",
            "language": "English",
        },
        {
            "url": "https://example.org/other",
            "title": "Other",
            "seendate": "20261205181500",
            "domain": "example.org",
            "language": "French",
        },
        {"title": "no url", "seendate": "20261205180000"},
    ]
}
START = datetime(2026, 12, 5, 17, 30, tzinfo=UTC)
END = datetime(2026, 12, 5, 18, 30, tzinfo=UTC)


def test_parse_articles_maps_fields_and_skips_rows_without_url() -> None:
    entries = parse_articles(ARTICLES)
    assert len(entries) == 2
    first = entries[0]
    assert first.url == "https://example.com/story?utm_source=gdelt"
    assert first.title == "A & B story"
    assert first.published_at == datetime(2026, 12, 5, 18, 30, tzinfo=UTC)
    assert first.language == "en"
    assert first.feed_id == "example.com"
    assert entries[1].language == "fr"


def test_parse_articles_rejects_payload_without_articles() -> None:
    with pytest.raises(GdeltError):
        parse_articles({"unexpected": []})


def test_fetch_entries_retries_a_429_and_returns_the_next_page() -> None:
    calls: list[httpx.Request] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(429, text="Please limit requests to one every 5 seconds")
        return httpx.Response(200, json=ARTICLES)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    entries = fetch_entries(client, start=START, end=END, sleep=sleeps.append)

    assert len(entries) == 2
    assert sleeps == [5.0]
    params = calls[-1].url.params
    assert params["startdatetime"] == "20261205173000"
    assert params["enddatetime"] == "20261205183000"
    assert params["mode"] == "artlist"


def test_fetch_entries_gives_up_after_repeated_throttling() -> None:
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text="slow down")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(GdeltError, match="still throttled"):
        fetch_entries(client, start=START, end=END, attempts=3, sleep=sleeps.append)
    assert sleeps == [5.0, 10.0]


def test_fetch_entries_does_not_retry_client_errors() -> None:
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text="bad query")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(GdeltError, match="HTTP 400"):
        fetch_entries(client, start=START, end=END, sleep=sleeps.append)
    assert sleeps == []


class RecordingPublisher:
    def __init__(self) -> None:
        self.events: list[dict] = []
        self.flushed = False

    def publish(self, event: dict) -> None:
        self.events.append(event)

    def flush(self) -> None:
        self.flushed = True


def test_run_publishes_normalized_events() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=ARTICLES)

    publisher = RecordingPublisher()
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        read, unique, duplicates, emitted = run(
            client=client,
            publisher=publisher,
            query="sourcelang:english",
            window_minutes=60,
            limit=1,
            now=END,
        )

    assert (read, unique, duplicates, emitted) == (1, 1, 0, 1)
    assert publisher.flushed
    event = publisher.events[0]
    assert event["source"] == "gdelt_doc"
    payload = json.loads(event["payload"])
    assert payload["url"] == "https://example.com/story"
    assert payload["language"] == "en"
    assert payload["summary"] == ""
