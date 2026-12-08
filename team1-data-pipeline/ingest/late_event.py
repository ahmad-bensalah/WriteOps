"""Inject an out-of-order (late) feedback event for the T1-AC3 drill.

The event's created_at is before the gold cutoff, but it is published after the seed events
that span the cutoff. A batch MERGE must still place it in the train split. There is no Flink
window over feedback, so "allowed lateness" has no side-output to configure: lateness is
handled at the curated boundary, where event time decides the partition and ingestion time
only decides which version of a row wins.
"""

from __future__ import annotations

import argparse
import hashlib
from datetime import UTC, datetime

from ingest.config import Settings
from ingest.events import build_feedback_event
from ingest.producer import build_publisher
from ingest.seed import MAX_ORIGINAL_CHARS, article_payloads

LATE_CREATED_AT = datetime(2026, 11, 10, 9, 0, tzinfo=UTC)


def late_feedback_id_for(doc_id: str) -> str:
    return hashlib.sha256(f"late-feedback:{doc_id}".encode()).hexdigest()[:32]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    articles = [
        payload
        for payload in article_payloads(
            settings.bootstrap_servers,
            settings.schema_registry_url,
            max_messages=50,
            idle_timeout=5.0,
        )
        if payload.get("doc_id") and payload.get("content")
    ]
    if not articles:
        print("late-event: no ingested article with content found", flush=True)
        return 1

    article = articles[0]
    doc_id = str(article["doc_id"])
    original = str(article["content"])[:MAX_ORIGINAL_CHARS]
    event = build_feedback_event(
        feedback_id=late_feedback_id_for(doc_id),
        doc_id=doc_id,
        article_id=doc_id,
        created_at=LATE_CREATED_AT,
        correction_type="style",
        original_text=original,
        corrected_text=f"{original} [late correction]",
        comment="late-event drill: published after eval rows, dated before the cutoff",
        reviewer_id="late-drill",
        ingested_at=datetime.now(UTC),
    )

    if args.dry_run:
        print(f"late-event: dry-run event_id={event['event_id']} doc_id={doc_id}")
        return 0

    publisher = build_publisher(settings)
    publisher.publish(event)
    publisher.flush()
    print(
        f"late-event: published feedback_id={late_feedback_id_for(doc_id)} "
        f"doc_id={doc_id} created_at={LATE_CREATED_AT.isoformat()}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
