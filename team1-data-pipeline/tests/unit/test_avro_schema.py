import json
from datetime import UTC, datetime
from pathlib import Path

from ingest.events import build_event
from ingest.feeds import FeedEntry

SCHEMA_PATH = (
    Path(__file__).resolve().parents[1].parent / "schemas" / "avro" / "news_article_ingested.avsc"
)


def test_schema_fields_match_the_envelope_builder():
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    entry = FeedEntry(
        source="gov_uk",
        feed_id="tag:example",
        url="https://example.com/a",
        title="Title",
        summary="Summary",
        published_at=datetime(2026, 12, 5, tzinfo=UTC),
        language="en",
    )
    event = build_event(entry, ingested_at=datetime(2026, 12, 5, tzinfo=UTC))
    field_names = [field["name"] for field in schema["fields"]]
    assert field_names == list(event)
    assert schema["name"] == "NewsArticleIngested"
    assert schema["namespace"] == "writeops.events"


def test_payload_field_is_a_string_and_event_id_is_the_dedup_key():
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    fields = {field["name"]: field for field in schema["fields"]}
    assert fields["payload"]["type"] == "string"
    assert fields["event_id"]["type"] == "string"
    assert fields["schema_version"]["default"] == 1
    assert fields["event_time"]["type"] == "long"
    assert fields["ingested_at"]["type"] == "long"
