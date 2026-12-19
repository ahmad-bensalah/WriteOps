"""Kafka helpers: one producer + one Avro serializer per topic (handbook §17).

Producer settings are the same as Team 1's (ingest/producer.py):
  enable.idempotence + acks=all -> the broker never stores the same message twice from a retry,
  and a message counts as sent only when every replica has it.

Serializers use the schema files in schemas/avro/ and do NOT auto-register:
the schema must already be in the registry (`make topics`). So a wrong event cannot
silently create a new schema version that breaks Team 1.
"""

from functools import cache
from pathlib import Path

from confluent_kafka import Producer
from confluent_kafka.schema_registry import SchemaRegistryClient
from confluent_kafka.schema_registry.avro import AvroSerializer

from app.config import PROJECT_ROOT, get_settings

SCHEMA_DIR = PROJECT_ROOT / "schemas" / "avro"

# topic (= event_type) -> schema file. Same list as scripts/create_topics.py.
SCHEMA_FILES = {
    "press-release.received": "press_release_received.avsc",
    "article.reviewed": "article_reviewed.avsc",
    "feedback.received": "feedback_received.avsc",
    "article.generated": "article_generated.avsc",
    "article.published": "article_published.avsc",
    "agent.execution.completed": "agent_execution_completed.avsc",
    "article.regeneration-requested": "article_regeneration_requested.avsc",  # Team 2 internal
}


def dlq_topic(topic: str) -> str:
    return f"{topic}.dlq"


def build_producer(client_id: str = "writeops-outbox-relay") -> Producer:
    return Producer({
        "bootstrap.servers": get_settings().kafka_bootstrap,
        "client.id": client_id,
        "enable.idempotence": True,
        "acks": "all",
        "linger.ms": 5,
        "message.timeout.ms": 10_000,  # give up on one delivery after 10 s -> counted as error
    })


@cache
def _registry() -> SchemaRegistryClient:
    return SchemaRegistryClient({"url": get_settings().schema_registry_url})


@cache
def serializer_for(topic: str) -> AvroSerializer:
    file = SCHEMA_FILES.get(topic)
    if file is None:
        raise KeyError(f"no Avro schema for topic {topic!r}")
    return AvroSerializer(_registry(), Path(SCHEMA_DIR / file).read_text(encoding="utf-8"),
                          conf={"auto.register.schemas": False})
