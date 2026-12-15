from __future__ import annotations

import json

import pytest

from ingest.config import Settings
from ingest.producer import SCHEMAS, KafkaEventPublisher, PublisherError, _key_for


def test_every_named_event_has_a_schema_file() -> None:
    assert set(SCHEMAS) == {
        "news.article.ingested",
        "press-release.received",
        "feedback.received",
        "quality.metric.calculated",
    }


def test_key_is_the_doc_id_for_string_and_dict_payloads() -> None:
    assert _key_for({"payload": json.dumps({"doc_id": "abc"})}) == b"abc"
    assert _key_for({"payload": {"doc_id": "def"}}) == b"def"


def test_unknown_event_type_fails_fast() -> None:
    publisher = KafkaEventPublisher(Settings.from_env())
    with pytest.raises(PublisherError, match="no Avro schema"):
        publisher._serializer_for("article.reviewed")
