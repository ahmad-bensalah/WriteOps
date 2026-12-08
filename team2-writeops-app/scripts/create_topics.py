"""Create Kafka topics and register Avro schemas (Step 5, handbook §17).

Run:  uv run python scripts/create_topics.py --team1-baseline     (dev, empty Redpanda)
      uv run python scripts/create_topics.py                      (real Team 1 stack)

What it does, in order:
  1. Topics  - Team 1's 5 topics (only if missing: in the real stack Team 1 already made them),
               Team 2's 4 new topics, and one "<topic>.dlq" for every topic Team 2 produces.
  2. Baseline (--team1-baseline) - register Team 1's own schemas first, as if Team 1 had run.
  3. Team 2 schemas - set BACKWARD compatibility, ask the registry "is this compatible?",
               then register. If Team 2 ever broke Team 1's contract, the registry says no here.

Names follow Team 1: topic = event_type, subject = "<topic>-value" (TopicNameStrategy).
Safe to run many times: existing topics and identical schemas are left as they are.
"""

import argparse
import sys
from pathlib import Path

from confluent_kafka.admin import AdminClient, NewTopic
from confluent_kafka.schema_registry import Schema, SchemaRegistryClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
from app.config import get_settings

SCHEMA_DIR = Path(__file__).resolve().parents[1] / "schemas" / "avro"

# topic -> partitions. Team 1's list is copied from their Makefile ("make topics").
TEAM1_TOPICS = {"news.article.ingested": 3, "press-release.received": 3,
                "feedback.received": 3, "article.reviewed": 3, "dlq": 1}
TEAM2_NEW_TOPICS = {"article.generated": 3, "article.published": 3,
                    "agent.execution.completed": 3,
                    "article.regeneration-requested": 3}  # Team 2 internal (Step 8)

# Every topic Team 2 writes to -> its schema file. Each one also gets "<topic>.dlq".
TEAM2_PRODUCES = {
    "press-release.received": "press_release_received.avsc",
    "article.reviewed": "article_reviewed.avsc",
    "feedback.received": "feedback_received.avsc",
    "article.generated": "article_generated.avsc",
    "article.published": "article_published.avsc",
    "agent.execution.completed": "agent_execution_completed.avsc",
    "article.regeneration-requested": "article_regeneration_requested.avsc",
}
TEAM1_SCHEMAS = {
    "news.article.ingested": "news_article_ingested.avsc",
    "press-release.received": "press_release_received.avsc",
    "feedback.received": "feedback_received.avsc",
    "article.reviewed": "article_reviewed.avsc",
}


def create_topics(admin: AdminClient) -> None:
    wanted = {**TEAM1_TOPICS, **TEAM2_NEW_TOPICS, **{f"{t}.dlq": 1 for t in TEAM2_PRODUCES}}
    existing = set(admin.list_topics(timeout=10).topics)
    missing = [NewTopic(name, num_partitions=p, replication_factor=1)
               for name, p in wanted.items() if name not in existing]
    for name in sorted(set(wanted) & existing):
        print(f"  topic {name:32} exists")
    if not missing:
        return
    for name, future in admin.create_topics(missing).items():
        future.result()  # raises if creation failed
        print(f"  topic {name:32} created")


def register(registry: SchemaRegistryClient, topic: str, path: Path, check: bool) -> None:
    subject = f"{topic}-value"
    schema = Schema(path.read_text(encoding="utf-8"), "AVRO")
    if check:
        registry.set_compatibility(subject, "BACKWARD")
        if subject in registry.get_subjects() and not registry.test_compatibility(subject, schema):
            sys.exit(f"  {subject}: NOT backward compatible with the registered schema - stopping")
    schema_id = registry.register_schema(subject, schema)
    version = registry.lookup_schema(subject, schema).version
    print(f"  {subject:38} id={schema_id:<3} version={version}  ({path.relative_to(SCHEMA_DIR)})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--team1-baseline", action="store_true",
                        help="dev only: register Team 1's schemas before Team 2's")
    args = parser.parse_args()
    settings = get_settings()

    print(f"1. Topics on {settings.kafka_bootstrap}")
    create_topics(AdminClient({"bootstrap.servers": settings.kafka_bootstrap}))

    registry = SchemaRegistryClient({"url": settings.schema_registry_url})
    if args.team1_baseline:
        print("2. Team 1 baseline schemas")
        for topic, file in TEAM1_SCHEMAS.items():
            register(registry, topic, SCHEMA_DIR / "team1" / file, check=False)
    print("3. Team 2 schemas (BACKWARD check first)")
    for topic, file in TEAM2_PRODUCES.items():
        register(registry, topic, SCHEMA_DIR / file, check=True)


if __name__ == "__main__":
    main()
