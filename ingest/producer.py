"""Idempotent Avro producer for ingestion events.

The Kafka producer is configured with enable.idempotence=true and acks=all, so broker-side
retries cannot reorder or duplicate within a session. Application-level replays are handled
downstream: event_id is deterministic, and the silver MERGE collapses repeated events for
the same doc_id.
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

SCHEMA_PATH = (
    Path(__file__).resolve().parents[1] / "schemas" / "avro" / "news_article_ingested.avsc"
)


class PublisherError(RuntimeError):
    """Raised when a message could not be delivered."""


class Publisher(Protocol):
    def publish(self, event: Mapping[str, Any]) -> None: ...

    def flush(self, timeout: float = 30.0) -> None: ...


def _key_for(event: Mapping[str, Any]) -> bytes:
    payload = json.loads(str(event["payload"]))
    return str(payload["doc_id"]).encode("utf-8")


class KafkaEventPublisher:
    def __init__(self, settings: Settings) -> None:
        registry = SchemaRegistryClient({"url": settings.schema_registry_url})
        serializer = AvroSerializer(registry, SCHEMA_PATH.read_text(encoding="utf-8"))
        self._topic = settings.topic
        self._serializer = serializer
        self._delivery_errors: list[str] = []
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

    def _on_delivery(self, error: Any, message: Any) -> None:
        if error is not None:
            self._delivery_errors.append(str(error))

    def publish(self, event: Mapping[str, Any]) -> None:
        key = _key_for(event)
        context = SerializationContext(self._topic, MessageField.VALUE)
        self._producer.produce(
            self._topic,
            key=key,
            value=self._serializer(dict(event), context),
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


def build_publisher(settings: Settings) -> KafkaEventPublisher:
    return KafkaEventPublisher(settings)
