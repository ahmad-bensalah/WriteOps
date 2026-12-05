"""GDELT DOC 2.0 adapter with quota-aware backoff.

GDELT returns metadata only (URL, title, seen time, domain, language), which is enough for
the ingestion envelope; article bodies are a separate, licence-gated concern. The API is
rate limited per source IP without a published quota, and this VM sits behind a shared NAT,
so a 429 is normal rather than exceptional: retry with a gap of at least five seconds, and
fail the run (non-zero exit) if the window cannot be fetched.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from html import unescape
from typing import Any

import httpx

from ingest.config import Settings
from ingest.feeds import FeedEntry
from ingest.poll import USER_AGENT, collect_events
from ingest.producer import Publisher, build_publisher

API_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
DEFAULT_QUERY = "sourcelang:english"
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
MIN_BACKOFF_SECONDS = 5.0

_LANGUAGE_CODES = {
    "english": "en",
    "french": "fr",
    "german": "de",
    "spanish": "es",
    "italian": "it",
    "portuguese": "pt",
    "arabic": "ar",
    "chinese": "zh",
    "russian": "ru",
    "japanese": "ja",
    "korean": "ko",
}
_TAG = re.compile(r"<[^>]+>")


class GdeltError(RuntimeError):
    """The DOC API could not be read for this window."""


def _clean(value: str | None) -> str:
    return " ".join(_TAG.sub(" ", unescape(value or "")).split())


def _parse_seendate(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    except ValueError:
        return None


def _language_code(value: str | None) -> str:
    if not value:
        return "en"
    return _LANGUAGE_CODES.get(value.strip().lower(), value.strip().lower())


def parse_articles(payload: dict[str, Any], *, source: str = "gdelt_doc") -> list[FeedEntry]:
    """Convert an `artlist` response into feed entries, skipping unusable rows."""
    articles = payload.get("articles")
    if not isinstance(articles, list):
        raise GdeltError("response has no articles list")
    entries: list[FeedEntry] = []
    for article in articles:
        if not isinstance(article, dict):
            continue
        url = article.get("url")
        if not isinstance(url, str) or not url:
            continue
        domain = article.get("domain")
        entries.append(
            FeedEntry(
                source=source,
                feed_id=domain.strip() if isinstance(domain, str) and domain else "gdelt",
                url=url,
                title=_clean(article.get("title")),
                summary="",
                published_at=_parse_seendate(article.get("seendate")),
                language=_language_code(article.get("language")),
            )
        )
    return entries


def fetch_entries(
    client: httpx.Client,
    *,
    query: str = DEFAULT_QUERY,
    start: datetime,
    end: datetime,
    maxrecords: int = 250,
    attempts: int = 4,
    sleep: Callable[[float], None] = time.sleep,
) -> list[FeedEntry]:
    """Fetch one time window, retrying rate limits with a minimum five-second gap."""
    params = {
        "query": query,
        "mode": "artlist",
        "format": "json",
        "maxrecords": str(maxrecords),
        "sort": "datedesc",
        "startdatetime": start.astimezone(UTC).strftime("%Y%m%d%H%M%S"),
        "enddatetime": end.astimezone(UTC).strftime("%Y%m%d%H%M%S"),
    }
    last_error = ""
    for attempt in range(attempts):
        response = client.get(API_URL, params=params, headers={"User-Agent": USER_AGENT})
        if response.status_code == 200:
            try:
                return parse_articles(response.json())
            except (json.JSONDecodeError, GdeltError) as exc:
                raise GdeltError(f"unreadable DOC response: {exc}") from exc
        last_error = f"HTTP {response.status_code}: {response.text.strip()[:120]}"
        if response.status_code not in RETRY_STATUSES:
            raise GdeltError(f"DOC request failed with {last_error}")
        if attempt + 1 < attempts:
            sleep(MIN_BACKOFF_SECONDS * (2**attempt))
    raise GdeltError(f"DOC still throttled after {attempts} attempts ({last_error})")


def run(
    *,
    client: httpx.Client,
    publisher: Publisher | None,
    query: str,
    window_minutes: int,
    limit: int | None,
    now: datetime | None = None,
) -> tuple[int, int, int, int]:
    """Fetch one rolling window and publish it; returns read, unique, duplicates, emitted."""
    ingested_at = now or datetime.now(UTC)
    end = ingested_at
    start = end - timedelta(minutes=window_minutes)
    entries = fetch_entries(client, query=query, start=start, end=end)
    if limit is not None:
        entries = entries[:limit]
    events, duplicates = collect_events(entries, ingested_at=ingested_at, seen=set())
    if publisher is None:
        for event in events:
            print(json.dumps(event, ensure_ascii=False))
    else:
        for event in events:
            publisher.publish(event)
        publisher.flush()
    return len(entries), len(events), duplicates, len(events)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Poll the GDELT DOC 2.0 API.")
    parser.add_argument("--query", default=DEFAULT_QUERY, help="GDELT query string")
    parser.add_argument("--window-minutes", type=int, default=60, help="rolling window")
    parser.add_argument("--limit", type=int, default=None, help="max records to emit")
    parser.add_argument("--dry-run", action="store_true", help="print events, do not publish")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    publisher = None if args.dry_run else build_publisher(Settings.from_env())
    try:
        with httpx.Client(timeout=30.0, follow_redirects=True) as client:
            read, unique, duplicates, emitted = run(
                client=client,
                publisher=publisher,
                query=args.query,
                window_minutes=args.window_minutes,
                limit=args.limit,
            )
    except Exception as exc:  # noqa: BLE001 - the scheduler needs a clear non-zero exit
        print(f"gdelt_doc: {exc}", file=sys.stderr)
        return 1
    print(f"gdelt_doc: read={read} unique={unique} duplicates={duplicates} emitted={emitted}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
