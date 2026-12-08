"""Replay Team 1's real news events into Kafka (Step 9), exactly as Team 1 sends them.

    make replay-news        sends data/team1_sample/news_article_ingested.jsonl to the topic
                            news.article.ingested -> the RAG indexer (make indexer) reads them

Why: in dev we do not run Team 1's whole stack (Flink, Spark, MinIO...). The file holds REAL
events made by Team 1's own poller (scripts/export_team1_sample.py), so the indexer is tested
on their exact format: same envelope, same JSON payload, same Avro schema, same key (doc_id).
Safe to run many times: the indexer overwrites the same chunks (point id = doc_id + chunk_no).
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

from confluent_kafka.schema_registry.avro import AvroSerializer
from confluent_kafka.serialization import MessageField, SerializationContext

from app.kafka import _registry, build_producer

TOPIC = "news.article.ingested"
SCHEMA = ROOT / "schemas" / "avro" / "team1" / "news_article_ingested.avsc"
SAMPLE = ROOT / "data" / "team1_sample" / "news_article_ingested.jsonl"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--file", type=Path, default=SAMPLE)
    args = parser.parse_args()

    serialize = AvroSerializer(_registry(), SCHEMA.read_text(encoding="utf-8"),
                               conf={"auto.register.schemas": False})  # Team 1's schema only
    producer = build_producer("writeops-replay-team1")
    sent = 0
    for line in args.file.read_text(encoding="utf-8").splitlines():
        if not line.startswith("{"):
            continue
        event = json.loads(line)
        key = json.loads(event["payload"])["doc_id"]           # Team 1 keys by doc_id
        value = serialize(event, SerializationContext(TOPIC, MessageField.VALUE))
        producer.produce(TOPIC, key=key.encode(), value=value)
        sent += 1
    left = producer.flush(15)
    print(f"{sent} events sent to {TOPIC} ({left} not confirmed)")
    sys.exit(1 if left else 0)


if __name__ == "__main__":
    main()
