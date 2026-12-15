"""Seed deterministic demo feedback from already-ingested articles.

Real corrections come from the Team 2/3 review UI. Until that exists, the gold tables need a
non-empty, clearly-labelled demo path, so this tool consumes news.article.ingested from the
beginning of the topic and emits one feedback.received event per article.

The seeded labels are NOT human corrections: reviewer_id is "seed" and the comment says so.
Use them to exercise the pipeline, never to benchmark a model.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from confluent_kafka import KafkaError
from confluent_kafka.deserializing_consumer import DeserializingConsumer as Consumer
from confluent_kafka.schema_registry import SchemaRegistryClient
from confluent_kafka.schema_registry.avro import AvroDeserializer

from ingest.config import Settings
from ingest.events import (
    FEEDBACK_EVENT_TYPE,
    QUALITY_EVENT_TYPE,
    build_feedback_event,
    build_quality_metric_event,
)
from ingest.producer import Publisher, build_publisher

TOPIC = "news.article.ingested"
TAXONOMY = ("factual_error", "missing_info", "style", "grammar", "structure", "tone", "other")
# Fixed anchor keeps demo timestamps (and therefore the gold split) reproducible.
SEED_DATE = datetime(2026, 11, 1, 9, 0, tzinfo=UTC)
MAX_ORIGINAL_CHARS = 4000
QUALITY_MODEL = "seed-heuristic-v1"


def feedback_id_for(doc_id: str) -> str:
    return hashlib.sha256(f"seed-feedback:{doc_id}".encode()).hexdigest()[:32]


def ordered_articles(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate by doc_id and sort, so seed dates do not depend on Kafka order."""
    unique: dict[str, dict[str, Any]] = {}
    for article in articles:
        doc_id = article.get("doc_id")
        if doc_id and doc_id not in unique:
            unique[str(doc_id)] = article
    return [unique[doc_id] for doc_id in sorted(unique)]


def seed_events(
    articles: list[dict[str, Any]], *, ingested_at: datetime, limit: int | None = None
) -> list[dict[str, Any]]:
    """Build one deterministic feedback event per unique article, oldest seed date first."""
    events: list[dict[str, Any]] = []
    for article in ordered_articles(articles):
        doc_id = article.get("doc_id")
        content = article.get("content")
        if not doc_id or not content:
            continue
        index = len(events)
        if limit is not None and index >= limit:
            break
        correction_type = TAXONOMY[index % len(TAXONOMY)]
        created_at = SEED_DATE + timedelta(days=index)
        original = content[:MAX_ORIGINAL_CHARS]
        events.append(
            build_feedback_event(
                feedback_id=feedback_id_for(doc_id),
                doc_id=doc_id,
                article_id=None,
                created_at=created_at,
                correction_type=correction_type,
                original_text=original,
                corrected_text=original,
                comment="seed demo correction - not a human label",
                reviewer_id="seed",
                ingested_at=ingested_at,
            )
        )
    return events


def metric_id_for(doc_id: str) -> str:
    return hashlib.sha256(f"seed-metric:{doc_id}".encode()).hexdigest()[:32]


def quality_metric_events(
    articles: list[dict[str, Any]], *, ingested_at: datetime, limit: int | None = None
) -> list[dict[str, Any]]:
    """Build one deterministic quality metric per unique article.

    Team 2 has not assigned article_id yet, so the demo uses doc_id in both fields; the
    dimension values are derived from the article's position, never from its text.
    """
    events: list[dict[str, Any]] = []
    for article in ordered_articles(articles):
        doc_id = article.get("doc_id")
        if not doc_id:
            continue
        index = len(events)
        if limit is not None and index >= limit:
            break
        calculated_at = SEED_DATE.replace(hour=12) + timedelta(days=index)
        score = round(0.5 + (index % 5) * 0.1, 2)
        events.append(
            build_quality_metric_event(
                metric_id=metric_id_for(doc_id),
                article_id=doc_id,
                doc_id=doc_id,
                calculated_at=calculated_at,
                quality_score=score,
                model_version=QUALITY_MODEL,
                dimensions={
                    "coherence": round(score - 0.05, 2),
                    "style": round(min(score + 0.05, 1.0), 2),
                },
                ingested_at=ingested_at,
            )
        )
    return events


def article_payloads(
    bootstrap: str, schema_registry: str, *, max_messages: int, idle_timeout: float
) -> list[dict]:
    deserializer = AvroDeserializer(SchemaRegistryClient({"url": schema_registry}))
    consumer = Consumer(
        {
            "bootstrap.servers": bootstrap,
            "group.id": f"team1-seed-{int(time.time())}",
            "auto.offset.reset": "earliest",
            "enable.auto.commit": False,
            "value.deserializer": deserializer,
        }
    )
    consumer.subscribe([TOPIC])
    payloads: list[dict] = []
    try:
        idle_deadline = time.monotonic() + idle_timeout
        while len(payloads) < max_messages and time.monotonic() < idle_deadline:
            message = consumer.poll(0.5)
            if message is None:
                continue
            if message.error():
                if message.error().code() == KafkaError._PARTITION_EOF:
                    continue
                raise RuntimeError(message.error())
            idle_deadline = time.monotonic() + idle_timeout
            try:
                payloads.append(json.loads(message.value()["payload"]))
            except (KeyError, TypeError, json.JSONDecodeError):
                continue
    finally:
        consumer.close()
    return payloads


def run(*, limit: int | None, dry_run: bool) -> int:
    settings = Settings.from_env()
    payloads = article_payloads(
        settings.bootstrap_servers,
        settings.schema_registry_url,
        max_messages=(limit or 50) * 4,
        idle_timeout=4.0,
    )
    events = seed_events(payloads, ingested_at=datetime.now(UTC), limit=limit)
    metrics = quality_metric_events(payloads, ingested_at=datetime.now(UTC), limit=limit)
    if dry_run:
        for event in events:
            payload = event["payload"]
            print(
                f"seed: feedback doc_id={payload['doc_id']} type={payload['correction_type']} "
                f"created_at={payload['created_at']}"
            )
        for event in metrics:
            payload = event["payload"]
            print(
                f"seed: metric doc_id={payload['doc_id']} score={payload['quality_score']} "
                f"calculated_at={payload['calculated_at']}"
            )
        print(f"seed: feedback={len(events)} quality={len(metrics)} (dry run)")
        return 0

    publisher: Publisher = build_publisher(settings)
    for event in [*events, *metrics]:
        publisher.publish(event)
    publisher.flush()
    print(
        f"seed: feedback={len(events)} topic={FEEDBACK_EVENT_TYPE} "
        f"quality={len(metrics)} topic={QUALITY_EVENT_TYPE}"
    )
    if not events:
        print("seed: no articles found; run `make ingest` first")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    return run(limit=args.limit, dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
