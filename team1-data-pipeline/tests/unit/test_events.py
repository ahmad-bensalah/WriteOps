import json
from datetime import UTC, datetime

from ingest.events import EVENT_TYPE, SCHEMA_VERSION, build_event
from ingest.feeds import FeedEntry
from ingest.normalize import doc_id_for_url, event_id_for


def make_entry(**overrides) -> FeedEntry:
    values = {
        "source": "gov_uk",
        "feed_id": "tag:www.gov.uk,2005:/government/news/example",
        "url": "https://www.gov.uk/government/news/example?utm_source=feed",
        "title": "Example article",
        "summary": "A short summary.",
        "published_at": datetime(2026, 12, 5, 9, 30, tzinfo=UTC),
        "language": "en",
        "section": None,
    }
    values.update(overrides)
    return FeedEntry(**values)


def test_build_event_uses_the_avro_envelope_shape():
    ingested_at = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
    event = build_event(make_entry(), ingested_at=ingested_at)
    assert set(event) == {
        "event_id",
        "event_type",
        "event_time",
        "ingested_at",
        "source",
        "schema_version",
        "payload",
    }
    assert event["event_type"] == EVENT_TYPE
    assert event["schema_version"] == SCHEMA_VERSION
    assert event["source"] == "gov_uk"
    assert event["ingested_at"] == int(ingested_at.timestamp() * 1000)
    assert event["event_time"] == int(datetime(2026, 12, 5, 9, 30, tzinfo=UTC).timestamp() * 1000)


def test_payload_is_json_with_identity_and_content():
    event = build_event(make_entry(), ingested_at=datetime(2026, 12, 5, 10, 0, tzinfo=UTC))
    payload = json.loads(event["payload"])
    assert payload["doc_id"] == doc_id_for_url("https://www.gov.uk/government/news/example")
    assert payload["url"] == "https://www.gov.uk/government/news/example"
    assert payload["title"] == "Example article"
    assert payload["summary"] == "A short summary."
    assert payload["published_at"] == "2026-12-05T09:30:00+00:00"
    assert payload["language"] == "en"
    assert payload["content"] is None
    assert payload["fetch_status"] == "not_attempted"
    assert payload["fetch_error"] is None


def test_event_id_is_derived_from_doc_id():
    event = build_event(make_entry(), ingested_at=datetime(2026, 12, 5, 10, 0, tzinfo=UTC))
    assert event["event_id"] == event_id_for(
        doc_id_for_url("https://www.gov.uk/government/news/example")
    )


def test_missing_published_at_falls_back_to_ingested_at_for_event_time():
    ingested_at = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
    event = build_event(make_entry(published_at=None), ingested_at=ingested_at)
    assert event["event_time"] == int(ingested_at.timestamp() * 1000)
    payload = json.loads(event["payload"])
    assert payload["published_at"] is None


def test_press_release_event_is_typed_and_has_its_own_event_id() -> None:
    from ingest.events import PRESS_RELEASE_EVENT_TYPE, build_press_release_event

    ingested_at = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
    entry = make_entry(content="Release body.", fetch_status="ok")
    event = build_press_release_event(entry, ingested_at=ingested_at)
    assert event["event_type"] == PRESS_RELEASE_EVENT_TYPE
    assert isinstance(event["payload"], dict)
    assert event["payload"]["body"] == "Release body."
    assert event["payload"]["organization"] is None
    assert event["payload"]["doc_id"] == doc_id_for_url(entry.url)
    assert event["event_id"] != build_event(entry, ingested_at=ingested_at)["event_id"]
    assert event["event_id"] == event_id_for(
        doc_id_for_url(entry.url), event_type=PRESS_RELEASE_EVENT_TYPE
    )


def test_press_release_event_is_stable_across_replays() -> None:
    from ingest.events import build_press_release_event

    now = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
    first = build_press_release_event(make_entry(), ingested_at=now)
    second = build_press_release_event(make_entry(), ingested_at=now)
    assert first == second
