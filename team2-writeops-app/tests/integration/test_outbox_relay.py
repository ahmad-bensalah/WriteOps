"""Step 5 integration checks: outbox rows really reach Redpanda.

Needs: make dev-up && make migrate && make seed-users && make topics
"""

import io
import json
import struct

from confluent_kafka import Consumer, TopicPartition
from confluent_kafka.schema_registry import SchemaRegistryClient
from fastavro import parse_schema, schemaless_reader
from sqlalchemy import select

from app.config import PROJECT_ROOT, get_settings
from app.db import SessionLocal
from app.kafka import build_producer, dlq_topic
from app.models import Outbox
from app.services.events import event_id_for, now_ms
from app.services.outbox_relay import relay_once
from tests.integration.test_articles import (
    cleanup,  # noqa: F401  (autouse: deletes test data)
    client_for,
    created,
    fake_ai_draft,
    submit,
)

TEAM1 = PROJECT_ROOT / "schemas" / "avro" / "team1"


async def relay_all() -> None:
    producer = build_producer("test-relay")
    while sum((await relay_once(producer)).values()):
        pass


async def rows_for(article_id: str) -> list[Outbox]:
    async with SessionLocal() as db:
        res = await db.execute(select(Outbox).where(Outbox.message_key == article_id)
                               .order_by(Outbox.created_at))
        return list(res.scalars())


def read_last(topic: str, key: str) -> list:
    """Messages with this key from the end of every partition (raw Kafka messages)."""
    c = Consumer({"bootstrap.servers": get_settings().kafka_bootstrap, "group.id": "test-step5",
                  "enable.auto.commit": False})
    parts = c.list_topics(topic, timeout=10).topics[topic].partitions
    tps = []
    for p in parts:
        low, high = c.get_watermark_offsets(TopicPartition(topic, p), timeout=10)
        tps.append(TopicPartition(topic, p, max(low, high - 20)))
    c.assign(tps)
    found, empty = [], 0
    while empty < 3:
        m = c.poll(1)
        if m is None:
            empty += 1
        elif not m.error() and m.key() == key.encode():
            found.append(m)
    c.close()
    return found


def decode_with(path, raw: bytes) -> dict:
    """Decode a Confluent-framed Avro message with a READER schema (e.g. Team 1's)."""
    _, schema_id = struct.unpack(">bI", raw[:5])
    reg = SchemaRegistryClient({"url": get_settings().schema_registry_url})
    writer = parse_schema(json.loads(reg.get_schema(schema_id).schema_str))
    return schemaless_reader(io.BytesIO(raw[5:]), writer, parse_schema(json.load(open(path))))


# --------------------------------------------------------------------------------------------
async def test_full_story_events_reach_kafka_and_team1_can_read_them():
    sara, karim = await client_for("sara@writeops.dev"), await client_for("karim@writeops.dev")
    article_id = (await submit(sara))["article_id"]
    await fake_ai_draft(article_id, "Tunisia and Italy signed a solar deal.")
    await sara.get(f"/api/v1/articles/{article_id}")
    await karim.post(f"/api/v1/articles/{article_id}/review", json={"decision": "approve"})
    await karim.post(f"/api/v1/articles/{article_id}/publish")
    await sara.post(f"/api/v1/articles/{article_id}/feedback",
                    json={"rating": 4, "correction_tags": ["style"]})

    await relay_all()

    rows = await rows_for(article_id)
    assert [r.event_type for r in rows] == [
        "press-release.received", "article.reviewed", "article.published", "feedback.received"]
    assert all(r.published_at is not None and r.last_error is None for r in rows)

    # Team 1's own (older) schemas can read what Team 2 wrote
    for topic, file in (("press-release.received", "press_release_received.avsc"),
                        ("article.reviewed", "article_reviewed.avsc"),
                        ("feedback.received", "feedback_received.avsc")):
        [msg] = read_last(topic, article_id)
        event = decode_with(TEAM1 / file, msg.value())
        assert event["source"] == "writeops-api"
        assert event["payload"]["doc_id"] == article_id
    [pub] = read_last("article.published", article_id)
    assert dict(pub.headers())["event_id"].decode() == event_id_for("article.published", article_id)


async def test_bad_event_goes_to_dlq_and_does_not_block_others():
    article_id = f"article-dlq-test-{now_ms()}"
    created.append(article_id)
    bad = {"event_id": event_id_for("feedback.received", article_id),
           "event_type": "feedback.received", "event_time": now_ms(), "ingested_at": now_ms(),
           "source": "writeops-api", "schema_version": 1,
           "payload": {"feedback_id": "f1"}}  # missing required fields
    async with SessionLocal() as db:
        db.add(Outbox(event_id=bad["event_id"], event_type="feedback.received",
                      message_key=article_id, envelope=bad, headers={}))
        await db.commit()

    await relay_all()

    [row] = await rows_for(article_id)
    assert row.published_at is not None and row.last_error == "sent to dlq"
    [msg] = read_last(dlq_topic("feedback.received"), article_id)
    body = json.loads(msg.value())
    assert body["event"]["event_id"] == bad["event_id"]
    assert body["error"].startswith("serialization")
