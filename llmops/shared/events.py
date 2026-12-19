"""Event envelope and publishers.

The envelope is the data platform's (data-platform/schemas/avro/envelope.avsc): six fields
repeated at the top of every event, times in UTC epoch milliseconds, and a deterministic
`event_id = sha256(event_type + ":" + entity_id)` so a replay collapses in silver.

Publishers:
  LogPublisher    prints events (EVENTS_BACKEND=log, tests, no Kafka)
  KafkaPublisher  Avro + Schema Registry on the data platform's Redpanda (EVENTS_BACKEND=kafka)
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol

from shared.config import ROOT, WRITEOPS_ROOT, Settings

log = logging.getLogger("llmops.events")

SCHEMA_VERSION = 1

SCHEMAS: dict[str, Path] = {
    "prompt.candidate.created": ROOT / "schemas/avro/prompt_candidate_created.avsc",
    "prompt.candidate.evaluated": ROOT / "schemas/avro/prompt_candidate_evaluated.avsc",
    "prompt.version.promoted": ROOT / "schemas/avro/prompt_version_promoted.avsc",
    # Owned by the data platform: LLMOps emits it with the existing payload, never a fork.
    "quality.metric.calculated": WRITEOPS_ROOT
    / "data-platform/schemas/avro/quality_metric_calculated.avsc",
}

# Kafka message key per event type (keeps one entity on one partition).
KEY_FIELD = {
    "prompt.candidate.created": "candidate_id",
    "prompt.candidate.evaluated": "candidate_id",
    "prompt.version.promoted": "prompt_name",
    "quality.metric.calculated": "article_id",
}


def now_ms() -> int:
    return int(time.time() * 1000)


def event_id(event_type: str, entity_id: str) -> str:
    return hashlib.sha256(f"{event_type}:{entity_id}".encode()).hexdigest()


def envelope(
    event_type: str,
    entity_id: str,
    payload: Mapping[str, Any],
    *,
    source: str,
    event_time: int | None = None,
) -> dict[str, Any]:
    if event_type not in SCHEMAS:
        raise ValueError(f"unknown event type {event_type!r}")
    stamp = now_ms()
    return {
        "event_id": event_id(event_type, entity_id),
        "event_type": event_type,
        "event_time": event_time if event_time is not None else stamp,
        "ingested_at": stamp,
        "source": source,
        "schema_version": SCHEMA_VERSION,
        "payload": dict(payload),
    }


class Publisher(Protocol):
    def publish(self, event: Mapping[str, Any]) -> None: ...

    def flush(self, timeout: float = 30.0) -> None: ...


class LogPublisher:
    """Keeps events in memory and logs them. Used by tests and EVENTS_BACKEND=log."""

    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def publish(self, event: Mapping[str, Any]) -> None:
        self.events.append(dict(event))
        log.info("event %s", json.dumps(event, default=str)[:500])

    def flush(self, timeout: float = 30.0) -> None:
        return None


class KafkaPublisher:
    """Avro producer with the topic = event_type rule, idempotent and acks=all."""

    def __init__(self, settings: Settings) -> None:
        from confluent_kafka import Producer
        from confluent_kafka.schema_registry import SchemaRegistryClient
        from confluent_kafka.schema_registry.avro import AvroSerializer

        registry = SchemaRegistryClient({"url": settings.schema_registry_url})
        self._serializers = {
            t: AvroSerializer(registry, p.read_text()) for t, p in SCHEMAS.items() if p.exists()
        }
        self._producer = Producer(
            {
                "bootstrap.servers": settings.kafka_bootstrap_servers,
                "enable.idempotence": True,
                "acks": "all",
            }
        )
        self._errors: list[str] = []

    def _report(self, err, msg) -> None:  # noqa: ANN001  (confluent callback)
        if err is not None:
            self._errors.append(str(err))

    def publish(self, event: Mapping[str, Any]) -> None:
        from confluent_kafka.serialization import MessageField, SerializationContext

        topic = event["event_type"]
        serializer = self._serializers.get(topic)
        if serializer is None:
            raise ValueError(f"no schema file for {topic}")
        key = str(event["payload"].get(KEY_FIELD[topic]) or event["event_id"])
        value = serializer(dict(event), SerializationContext(topic, MessageField.VALUE))
        self._producer.produce(topic, key=key.encode(), value=value, on_delivery=self._report)
        self._producer.poll(0)

    def flush(self, timeout: float = 30.0) -> None:
        left = self._producer.flush(timeout)
        if left or self._errors:
            raise RuntimeError(f"kafka delivery failed: {left} pending, errors={self._errors}")


def get_publisher(settings: Settings) -> Publisher:
    if settings.events_backend == "kafka":
        return KafkaPublisher(settings)
    if settings.events_backend == "log":
        return LogPublisher()
    raise ValueError(f"EVENTS_BACKEND={settings.events_backend!r}: use 'kafka' or 'log'")
