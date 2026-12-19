"""feedback.received consumer (group llmops-feedback-analyzer).

For each event:
  1. store it in `corrections` (idempotent on feedback_id: a replay changes nothing)
  2. send the journalist rating to Langfuse as score `journalist_rating` on the article's trace
     (trace id derived from execution_id exactly like the agent does; LLMOPS-AC2)
  3. commit the Kafka offset only after the database commit (at-least-once)

The event schema is the AI application's feedback_received.avsc (data platform fields + app
fields). Events from the data platform seed have no execution_id and no rating: they are
stored but get no Langfuse score.
"""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from feedback.diff import edit_ratio
from feedback.weighting import weighted_labels
from registry.db import Correction
from shared.langfuse_client import Scores

log = logging.getLogger("llmops.feedback")
TOPIC = "feedback.received"


def handle(event: dict, db: Session, scores: Scores) -> bool:
    """Store one event. Returns False when it was already stored (replay)."""
    p = event["payload"]
    if db.get(Correction, p["feedback_id"]) is not None:
        return False
    before = p.get("original_text")
    after = p.get("edited_text") or p.get("corrected_text")
    labels = weighted_labels(p)
    db.add(
        Correction(
            feedback_id=p["feedback_id"],
            article_id=p.get("article_id") or p.get("doc_id"),
            execution_id=p.get("execution_id"),
            reviewer_id=p.get("reviewer_id"),
            prompt_ref=p.get("prompt_version"),
            labels=labels,
            rating=p.get("rating"),
            before=before,
            after=after,
            edit_ratio=edit_ratio(before, after) if before and after else None,
            created_at_ms=int(p.get("created_at") or event.get("event_time") or 0),
        )
    )
    db.commit()
    if p.get("execution_id") and p.get("rating") is not None:
        scores.score(
            p["execution_id"],
            "journalist_rating",
            float(p["rating"]),
            ",".join(sorted(labels)) or None,
        )
    return True


def run(settings, sessions, scores: Scores, *, max_messages: int | None = None) -> int:  # noqa: ANN001
    from confluent_kafka import Consumer
    from confluent_kafka.schema_registry import SchemaRegistryClient
    from confluent_kafka.schema_registry.avro import AvroDeserializer
    from confluent_kafka.serialization import MessageField, SerializationContext

    deserialize = AvroDeserializer(SchemaRegistryClient({"url": settings.schema_registry_url}))
    consumer = Consumer(
        {
            "bootstrap.servers": settings.kafka_bootstrap_servers,
            "group.id": settings.feedback_group_id,
            "auto.offset.reset": "earliest",
            "enable.auto.commit": False,
        }
    )
    consumer.subscribe([TOPIC])
    seen = stored = 0
    try:
        while max_messages is None or seen < max_messages:
            msg = consumer.poll(1.0)
            if msg is None:
                if max_messages is not None:
                    break  # drained: a bounded run stops at the end of the topic
                continue
            if msg.error():
                log.warning("kafka error: %s", msg.error())
                continue
            event = deserialize(msg.value(), SerializationContext(TOPIC, MessageField.VALUE))
            with sessions() as db:
                stored += handle(event, db, scores)
            consumer.commit(message=msg, asynchronous=False)
            seen += 1
    finally:
        consumer.close()
        if hasattr(scores, "flush"):
            scores.flush()
    log.info("feedback: %d message(s), %d new correction(s)", seen, stored)
    return stored
