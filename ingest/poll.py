"""Fetch feeds, normalize entries and publish ingestion events.

Phase 1 runs one pass per invocation; scheduling is a host cron/systemd concern (PLAN §2).
Every failure is reported and produces a non-zero exit status so a scheduler can notice it.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

from ingest.config import Settings
from ingest.events import build_event, build_press_release_event
from ingest.feeds import SOURCES, FeedEntry, parse_feed
from ingest.fulltext import FulltextFetcher
from ingest.producer import Publisher, build_publisher

USER_AGENT = "team1-data-ingest/0.1 (WriteOps data plane)"

# Source-specific event builders. gov.uk publishes news articles; the EC Press Corner
# publishes press releases, which carry a typed Avro payload.
BUILDERS: dict[str, Callable[..., dict[str, Any]]] = {
    "ec_press_corner": build_press_release_event,
}


@dataclass(slots=True)
class SourceStats:
    source: str
    read: int = 0
    unique: int = 0
    duplicates: int = 0
    emitted: int = 0
    fulltext_ok: int = 0
    fulltext_failed: int = 0
    fulltext_skipped: int = 0


def fetch_feed(client: httpx.Client, url: str) -> bytes:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml",
    }
    response = client.get(url, headers=headers)
    response.raise_for_status()
    return response.content


def collect_events(
    entries: Iterable[FeedEntry],
    *,
    ingested_at: datetime,
    seen: set[str],
    builder: Callable[..., dict[str, Any]] = build_event,
) -> tuple[list[dict[str, Any]], int]:
    """Build events, dropping entries whose event_id was already produced in this run."""
    events: list[dict[str, Any]] = []
    duplicates = 0
    for entry in entries:
        event = builder(entry, ingested_at=ingested_at)
        if event["event_id"] in seen:
            duplicates += 1
            continue
        seen.add(event["event_id"])
        events.append(event)
    return events, duplicates


def run(
    source_names: list[str],
    *,
    client: httpx.Client,
    publisher: Publisher | None,
    limit: int | None,
    now: datetime | None = None,
    fulltext: FulltextFetcher | None = None,
) -> tuple[list[SourceStats], list[str]]:
    ingested_at = now or datetime.now(UTC)
    seen: set[str] = set()
    all_stats: list[SourceStats] = []
    failures: list[str] = []

    for name in source_names:
        source = SOURCES[name]
        stats = SourceStats(source=name)
        try:
            payload = fetch_feed(client, source.url)
            entries = parse_feed(payload, source=name, language=source.language)
            if limit is not None:
                entries = entries[:limit]
            stats.read = len(entries)
            if fulltext is not None:
                enriched: list[FeedEntry] = []
                for entry in entries:
                    entry = fulltext.enrich(entry)
                    if entry.fetch_status == "ok":
                        stats.fulltext_ok += 1
                    elif entry.fetch_status == "skipped":
                        stats.fulltext_skipped += 1
                    else:
                        stats.fulltext_failed += 1
                    enriched.append(entry)
                entries = enriched
            builder = BUILDERS.get(name, build_event)
            events, stats.duplicates = collect_events(
                entries, ingested_at=ingested_at, seen=seen, builder=builder
            )
            stats.unique = len(events)
            if publisher is None:
                for event in events:
                    print(json.dumps(event, ensure_ascii=False))
            else:
                for event in events:
                    publisher.publish(event)
            stats.emitted = len(events)
        except Exception as exc:  # noqa: BLE001 - one bad feed must not hide the others
            failures.append(f"{name}: {exc}")
        all_stats.append(stats)

    if publisher is not None:
        publisher.flush()
    return all_stats, failures


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Poll licence-clean feeds into Redpanda.")
    parser.add_argument(
        "--source",
        choices=["all", *SOURCES],
        default="all",
        help="feed adapter to run (default: all)",
    )
    parser.add_argument("--limit", type=int, default=None, help="max entries per source")
    parser.add_argument(
        "--dry-run", action="store_true", help="print events to stdout instead of publishing"
    )
    parser.add_argument(
        "--no-fulltext",
        action="store_true",
        help="skip article body extraction (metadata-only events)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    source_names = list(SOURCES) if args.source == "all" else [args.source]

    publisher = None if args.dry_run else build_publisher(Settings.from_env())
    with httpx.Client(timeout=20.0, follow_redirects=True) as client:
        fulltext = None if args.no_fulltext else FulltextFetcher(client)
        stats, failures = run(
            source_names,
            client=client,
            publisher=publisher,
            limit=args.limit,
            fulltext=fulltext,
        )

    for item in stats:
        fulltext_note = ""
        if fulltext is not None:
            fulltext_note = (
                f" fulltext_ok={item.fulltext_ok} fulltext_failed={item.fulltext_failed}"
                f" fulltext_skipped={item.fulltext_skipped}"
            )
        print(
            f"{item.source}: read={item.read} unique={item.unique} "
            f"duplicates={item.duplicates} emitted={item.emitted}{fulltext_note}"
        )
    for failure in failures:
        print(f"error: {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
