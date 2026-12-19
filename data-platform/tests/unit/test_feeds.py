from datetime import UTC, datetime
from pathlib import Path

import pytest

from ingest.feeds import FeedParseError, parse_feed

FIXTURES = Path(__file__).parents[1] / "fixtures"


def load(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def test_parses_ec_press_corner_rss():
    entries = parse_feed(load("ec_press_corner.xml"), source="ec_press_corner")
    assert len(entries) == 10
    first = entries[0]
    assert first.source == "ec_press_corner"
    assert first.language == "en"
    assert first.title.startswith("Remarks by Commissioner Kubilius")
    assert first.url == "https://ec.europa.eu/commission/presscorner/detail/en/speech_26_2708"
    assert first.feed_id == first.url
    assert first.published_at == datetime(2026, 12, 4, 20, 0, 16, tzinfo=UTC)
    assert first.section == "SPACE"
    assert first.summary.startswith("European Commission Speech Brussels, 04 Dec 2026")


def test_parses_gov_uk_atom_feed():
    entries = parse_feed(load("gov_uk_news.atom"), source="gov_uk")
    assert len(entries) == 20
    first = entries[0]
    assert first.source == "gov_uk"
    assert first.language == "en"
    assert first.feed_id == (
        "tag:www.gov.uk,2005:/government/speeches/"
        "speech-by-blaise-metreweli-chief-of-sis-5-december-2026"
    )
    assert first.url == (
        "https://www.gov.uk/government/speeches/"
        "speech-by-blaise-metreweli-chief-of-sis-5-december-2026"
    )
    assert first.title == "Speech by Blaise Metreweli, Chief of SIS, 5 December 2026"
    assert first.published_at == datetime(2026, 12, 5, 10, 41, tzinfo=UTC)
    assert first.summary.startswith("Blaise Metreweli, Chief of the Secret Intelligence Service")


def test_strips_html_and_collapses_whitespace_in_atom_summary():
    payload = b"""<?xml version="1.0" encoding="utf-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <id>tag:example,2026:1</id>
        <title>Title</title>
        <link rel="alternate" href="https://example.com/a"/>
        <updated>2026-12-05T10:00:00+00:00</updated>
        <summary type="html">&lt;p&gt;Hello &amp;amp; &lt;b&gt;world&lt;/b&gt;
        again&lt;/p&gt;</summary>
      </entry>
    </feed>"""
    entry = parse_feed(payload, source="test")[0]
    assert entry.summary == "Hello & world again"


def test_missing_optional_fields_are_none():
    payload = b"""<?xml version="1.0"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <id>tag:example,2026:2</id>
        <title>Only a title</title>
        <link rel="alternate" href="https://example.com/b"/>
      </entry>
    </feed>"""
    entry = parse_feed(payload, source="test")[0]
    assert entry.published_at is None
    assert entry.summary == ""
    assert entry.section is None


def test_rejects_unknown_xml_root():
    with pytest.raises(FeedParseError):
        parse_feed(b"<html><body>not a feed</body></html>", source="test")


def test_rejects_unparseable_xml():
    with pytest.raises(FeedParseError):
        parse_feed(b"<rss><channel>", source="test")
