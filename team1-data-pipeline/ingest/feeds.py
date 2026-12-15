"""Parse RSS 2.0 and Atom feeds into a single FeedEntry shape.

Only the fields needed by the ingestion contract are extracted. Parsing is done with the
standard library so the adapter has no XML dependency; the summary is treated as untrusted
markup and reduced to plain text.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from html import unescape

ATOM_NS = "{http://www.w3.org/2005/Atom}"
_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")


class FeedParseError(ValueError):
    """Raised when a payload is not a supported, well-formed feed."""


@dataclass(frozen=True, slots=True)
class FeedEntry:
    source: str
    feed_id: str
    url: str
    title: str
    summary: str
    published_at: datetime | None
    language: str
    section: str | None = None
    content: str | None = None
    fetch_status: str = "not_attempted"
    fetch_error: str | None = None


@dataclass(frozen=True, slots=True)
class FeedSource:
    name: str
    url: str
    language: str = "en"


SOURCES: dict[str, FeedSource] = {
    "ec_press_corner": FeedSource(
        name="ec_press_corner",
        url="https://ec.europa.eu/commission/presscorner/api/rss?language=en",
    ),
    "gov_uk": FeedSource(
        name="gov_uk",
        url="https://www.gov.uk/search/news-and-communications.atom",
    ),
}


def _clean_text(value: str | None) -> str:
    if not value:
        return ""
    without_tags = _TAG_RE.sub(" ", unescape(value))
    return _WHITESPACE_RE.sub(" ", unescape(without_tags)).strip()


def _parse_rfc822(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _parse_iso8601(value: str | None) -> datetime | None:
    if not value:
        return None
    candidate = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child_text(element: ET.Element, name: str) -> str | None:
    child = element.find(name)
    if child is None or child.text is None:
        return None
    return child.text.strip()


def _atom_link(entry: ET.Element) -> str | None:
    fallback = None
    for link in entry.findall(f"{ATOM_NS}link"):
        href = link.get("href")
        if not href:
            continue
        if link.get("rel") in (None, "alternate"):
            return href.strip()
        fallback = fallback or href.strip()
    return fallback


def _section_from_category(value: str | None) -> str | None:
    if not value:
        return None
    if "=" in value:
        return value.split("=", 1)[1].strip() or None
    return value.strip() or None


def _parse_rss(root: ET.Element, source: str, language: str) -> list[FeedEntry]:
    channel = root.find("channel")
    if channel is None:
        raise FeedParseError("RSS feed has no channel")
    entries: list[FeedEntry] = []
    for item in channel.findall("item"):
        url = _clean_text(_child_text(item, "link"))
        if not url:
            continue
        guid = _clean_text(_child_text(item, "guid")) or url
        entries.append(
            FeedEntry(
                source=source,
                feed_id=guid,
                url=url,
                title=_clean_text(_child_text(item, "title")),
                summary=_clean_text(_child_text(item, "description")),
                published_at=_parse_rfc822(_child_text(item, "pubDate")),
                language=language,
                section=_section_from_category(_child_text(item, "category")),
            )
        )
    return entries


def _parse_atom(root: ET.Element, source: str, language: str) -> list[FeedEntry]:
    entries: list[FeedEntry] = []
    for entry in root.findall(f"{ATOM_NS}entry"):
        url = _atom_link(entry)
        if not url:
            continue
        feed_id = _clean_text(entry.findtext(f"{ATOM_NS}id")) or url
        entries.append(
            FeedEntry(
                source=source,
                feed_id=feed_id,
                url=url,
                title=_clean_text(entry.findtext(f"{ATOM_NS}title")),
                summary=_clean_text(entry.findtext(f"{ATOM_NS}summary")),
                published_at=_parse_iso8601(
                    entry.findtext(f"{ATOM_NS}published") or entry.findtext(f"{ATOM_NS}updated")
                ),
                language=language,
            )
        )
    return entries


def parse_feed(payload: bytes, *, source: str, language: str = "en") -> list[FeedEntry]:
    """Parse an RSS or Atom payload. Raises FeedParseError on malformed input."""
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as exc:
        raise FeedParseError(f"invalid XML: {exc}") from exc

    root_name = _local_name(root.tag)
    if root_name == "rss":
        return _parse_rss(root, source, language)
    if root_name == "feed":
        return _parse_atom(root, source, language)
    raise FeedParseError(f"unsupported feed root element: {root_name!r}")
