"""Idempotent Avro producer for ingestion events.

The Kafka producer is configured with enable.idempotence=true and acks=all, so broker-side
retries cannot reorder or duplicate within a session. Application-level replays are handled
downstream: event_id is deterministic, and the silver MERGE collapses repeated events for
the same doc_id.

The topic is the event's `event_type`, and the schema is selected from it. Two event families
exist today: news articles (JSON payload string, shipped first) and press releases (typed
payload record).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol

from confluent_kafka import Producer
from confluent_kafka.schema_registry import SchemaRegistryClient
from confluent_kafka.schema_registry.avro import AvroSerializer
from confluent_kafka.serialization import MessageField, SerializationContext

from ingest.config import Settings
from ingest.dlq import DLQ_TOPIC, publish_failure

SCHEMA_DIR = Path(__file__).resolve().parents[1] / "schemas" / "avro"
SCHEMAS = {
    "news.article.ingested": "news_article_ingested.avsc",
    "press-release.received": "press_release_received.avsc",
    "feedback.received": "feedback_received.avsc",
    "quality.metric.calculated": "quality_metric_calculated.avsc",
}


class PublisherError(RuntimeError):
    """Raised when a message could not be delivered."""


class Publisher(Protocol):
    def publish(self, event: Mapping[str, Any]) -> None: ...

    def flush(self, timeout: float = 30.0) -> None: ...


def _key_for(event: Mapping[str, Any]) -> bytes:
    payload = event["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)
    return str(payload["doc_id"]).encode("utf-8")


class KafkaEventPublisher:
    def __init__(self, settings: Settings) -> None:
        self._registry = SchemaRegistryClient({"url": settings.schema_registry_url})
        self._serializers: dict[str, AvroSerializer] = {}
        self._delivery_errors: list[str] = []
        self.rejected = 0
        self._producer = Producer(
            {
                "bootstrap.servers": settings.bootstrap_servers,
                "client.id": "team1-ingest",
                "enable.idempotence": True,
                "acks": "all",
                "retries": 10,
                "max.in.flight.requests.per.connection": 5,
                "message.timeout.ms": 30_000,
                "linger.ms": 20,
            }
        )

    def _serializer_for(self, event_type: str) -> AvroSerializer:
        if event_type not in self._serializers:
            filename = SCHEMAS.get(event_type)
            if filename is None:
                raise PublisherError(f"no Avro schema registered for event type {event_type!r}")
            self._serializers[event_type] = AvroSerializer(
                self._registry, (SCHEMA_DIR / filename).read_text(encoding="utf-8")
            )
        return self._serializers[event_type]

    def _on_delivery(self, error: Any, message: Any) -> None:
        if error is not None:
            self._delivery_errors.append(str(error))

    def publish(self, event: Mapping[str, Any]) -> None:
        topic = str(event["event_type"])
        try:
            serializer = self._serializer_for(topic)
            context = SerializationContext(topic, MessageField.VALUE)
            value = serializer(dict(event), context)
        except Exception as exc:  # noqa: BLE001 - quarantine, never drop silently
            self.rejected += 1
            try:
                publish_failure(self._producer, dict(event), str(exc))
            except Exception as dlq_exc:  # noqa: BLE001 - surface both failures
                self._delivery_errors.append(f"dlq publish failed: {dlq_exc}")
            return
        self._producer.produce(
            topic,
            key=_key_for(event),
            value=value,
            on_delivery=self._on_delivery,
        )
        # Serve delivery callbacks without blocking the poll loop.
        self._producer.poll(0)

    def flush(self, timeout: float = 30.0) -> None:
        remaining = self._producer.flush(timeout)
        if remaining:
            raise PublisherError(f"{remaining} message(s) were not delivered within {timeout}s")
        if self._delivery_errors:
            raise PublisherError("; ".join(self._delivery_errors[:5]))
        if self.rejected:
            raise PublisherError(f"{self.rejected} event(s) quarantined in {DLQ_TOPIC}")


def build_publisher(settings: Settings) -> KafkaEventPublisher:
    return KafkaEventPublisher(settings)
