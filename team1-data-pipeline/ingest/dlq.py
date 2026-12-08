"""The single dead-letter queue: publish rejected events and inspect them.

One `dlq` topic carries every rejected record with enough context to replay it: the original
event, the error, the source and the identity. The consumer is an inspector, not a second
pipeline: it reads from the beginning with a throwaway group, prints per-source and per-error
counts, and never acknowledges anything. That keeps the DLQ count explicit instead of letting
bad records disappear (AGENTS.md §10).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from typing import Any

from confluent_kafka import Consumer, KafkaError, Producer

from ingest.config import Settings

DLQ_TOPIC = "dlq"


def _doc_id(event: dict[str, Any]) -> str | None:
    payload = event.get("payload")
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return None
    if isinstance(payload, dict):
        value = payload.get("doc_id")
        return str(value) if value is not None else None
    return None


def build_dlq_message(
    event: dict[str, Any], error: str, *, when: datetime | None = None
) -> dict[str, Any]:
    failed_at = when or datetime.now(UTC)
    return {
        "failed_at": failed_at.isoformat(),
        "error": error[:500],
        "event_id": event.get("event_id"),
        "event_type": event.get("event_type"),
        "source": event.get("source"),
        "doc_id": _doc_id(event),
        "event": event,
    }


def publish_failure(
    producer: Producer,
    event: dict[str, Any],
    error: str,
    *,
    when: datetime | None = None,
) -> None:
    message = build_dlq_message(event, error, when=when)
    doc_id = message["doc_id"] or message["event_id"] or "unknown"
    producer.produce(
        DLQ_TOPIC,
        key=str(doc_id).encode("utf-8"),
        value=json.dumps(message, ensure_ascii=False, sort_keys=True).encode("utf-8"),
    )
    producer.poll(0)


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    sources = Counter(str(record.get("source") or "unknown") for record in records)
    errors = Counter(str(record.get("error") or "unknown") for record in records)
    return {"messages": len(records), "sources": dict(sources), "errors": dict(errors)}


def consume(
    bootstrap_servers: str,
    *,
    max_messages: int = 500,
    idle_timeout: float = 5.0,
) -> list[dict[str, Any]]:
    group = f"team1-dlq-inspect-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
    consumer = Consumer(
        {
            "bootstrap.servers": bootstrap_servers,
            "group.id": group,
            "client.id": "team1-dlq-inspector",
            "auto.offset.reset": "earliest",
            "enable.auto.commit": False,
        }
    )
    records: list[dict[str, Any]] = []
    try:
        consumer.subscribe([DLQ_TOPIC])
        while len(records) < max_messages:
            message = consumer.poll(idle_timeout)
            if message is None:
                break
            if message.error():
                if message.error().code() == KafkaError._PARTITION_EOF:
                    break
                raise RuntimeError(str(message.error()))
            try:
                records.append(json.loads(message.value()))
            except (TypeError, json.JSONDecodeError):
                records.append({"error": "unparseable dlq record", "source": None})
    finally:
        consumer.close()
    return records


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Inspect the single dlq topic")
    parser.add_argument("--timeout", type=float, default=5.0, help="idle seconds before exit")
    parser.add_argument("--max-messages", type=int, default=500)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = Settings.from_env()
    try:
        records = consume(
            settings.bootstrap_servers,
            max_messages=args.max_messages,
            idle_timeout=args.timeout,
        )
    except Exception as exc:  # noqa: BLE001 - report and exit non-zero
        print(f"dlq: {exc}", file=sys.stderr)
        return 1

    summary = summarize(records)
    print(
        f"dlq: messages={summary['messages']} "
        f"sources={json.dumps(summary['sources'], sort_keys=True)} "
        f"errors={json.dumps(summary['errors'], sort_keys=True)}"
    )
    for record in records:
        print(
            f"- {record.get('event_type')} {record.get('source')} "
            f"{record.get('doc_id') or record.get('event_id')}: {record.get('error')}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
