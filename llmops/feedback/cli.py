"""Feedback CLI.

python -m feedback.cli consume [--max N]   read feedback.received into `corrections`
python -m feedback.cli detect [--days 14]  find recurring issues, store them, print them
python -m feedback.cli seed [--to db|kafka] LLMOPS-AC3 seed (10 corrections, 4 articles)
"""

from __future__ import annotations

import argparse
import json
import logging

from sqlalchemy import select

from feedback import consumer, issues, seed
from registry.db import Correction, RecurringIssue, make_sessionmaker
from shared.config import WRITEOPS_ROOT, get_settings
from shared.events import now_ms
from shared.langfuse_client import FakeScores, get_scores

FEEDBACK_SCHEMA = WRITEOPS_ROOT / "ai-application/schemas/avro/feedback_received.avsc"


def _consume(args: argparse.Namespace) -> int:
    settings = get_settings()
    consumer.run(
        settings,
        make_sessionmaker(settings.database_url),
        get_scores(settings),
        max_messages=args.max,
    )
    return 0


def _detect(args: argparse.Namespace) -> int:
    settings = get_settings()
    sessions = make_sessionmaker(settings.database_url)
    with sessions() as db:
        rows = [
            {
                "feedback_id": c.feedback_id,
                "article_id": c.article_id,
                "reviewer_id": c.reviewer_id,
                "prompt_ref": c.prompt_ref,
                "labels": c.labels,
                "before": c.before,
                "after": c.after,
                "created_at_ms": c.created_at_ms,
            }
            for c in db.scalars(select(Correction)).all()
        ]
        found = issues.detect(rows, window_end_ms=now_ms(), window_days=args.days)
        for issue in found:
            row = db.get(RecurringIssue, issue.issue_id) or RecurringIssue(issue_id=issue.issue_id)
            row.label, row.prompt_ref, row.size = issue.label, issue.prompt_ref, issue.size
            row.distinct_articles = issue.distinct_articles
            row.distinct_reviewers = issue.distinct_reviewers
            row.weight, row.examples = issue.weight, issue.examples
            row.feedback_ids = issue.feedback_ids
            db.merge(row)
        db.commit()
    print(f"detect: {len(rows)} correction(s) scanned, {len(found)} recurring issue(s)")
    for i in found:
        print(
            f"  {i.issue_id} label={i.label} prompt={i.prompt_ref} size={i.size} "
            f"articles={i.distinct_articles} reviewers={i.distinct_reviewers} "
            f"numbers_share={i.numbers_share}"
        )
    return 0


def _seed(args: argparse.Namespace) -> int:
    settings = get_settings()
    evs = seed.events()
    if args.to == "db":
        sessions = make_sessionmaker(settings.database_url)
        new = 0
        with sessions() as db:
            for ev in evs:
                new += consumer.handle(ev, db, FakeScores())
        print(f"seed: {new} new correction(s) stored ({len(evs) - new} already there)")
        return 0
    from confluent_kafka import Producer
    from confluent_kafka.schema_registry import SchemaRegistryClient
    from confluent_kafka.schema_registry.avro import AvroSerializer
    from confluent_kafka.serialization import MessageField, SerializationContext

    serializer = AvroSerializer(
        SchemaRegistryClient({"url": settings.schema_registry_url}), FEEDBACK_SCHEMA.read_text()
    )
    producer = Producer(
        {
            "bootstrap.servers": settings.kafka_bootstrap_servers,
            "enable.idempotence": True,
            "acks": "all",
        }
    )
    for ev in evs:
        value = serializer(ev, SerializationContext(consumer.TOPIC, MessageField.VALUE))
        producer.produce(consumer.TOPIC, key=ev["payload"]["article_id"].encode(), value=value)
    left = producer.flush(30)
    print(f"seed: {len(evs)} event(s) sent to {consumer.TOPIC}, {left} undelivered")
    return 1 if left else 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    parser = argparse.ArgumentParser(prog="feedback.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("consume")
    c.add_argument("--max", type=int, help="stop after N messages or at the end of the topic")
    c.set_defaults(func=_consume)
    d = sub.add_parser("detect")
    d.add_argument("--days", type=int, default=14)
    d.set_defaults(func=_detect)
    s = sub.add_parser("seed")
    s.add_argument("--to", choices=("db", "kafka"), default="db")
    s.set_defaults(func=_seed)
    p = sub.add_parser("show", help="print stored issues as JSON")
    p.set_defaults(func=_show)
    args = parser.parse_args(argv)
    return args.func(args)


def _show(args: argparse.Namespace) -> int:
    settings = get_settings()
    with make_sessionmaker(settings.database_url)() as db:
        rows = db.scalars(select(RecurringIssue)).all()
        print(
            json.dumps(
                [
                    {
                        "issue_id": r.issue_id,
                        "label": r.label,
                        "size": r.size,
                        "prompt_ref": r.prompt_ref,
                        "status": r.status,
                        "examples": r.examples,
                    }
                    for r in rows
                ],
                indent=2,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
