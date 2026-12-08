from __future__ import annotations

from datetime import UTC, datetime

import httpx

from ingest.feeds import FeedEntry
from ingest.fulltext import FulltextFetcher, ec_reference, host_allowed


def make_entry(url: str = "https://www.gov.uk/government/news/example") -> FeedEntry:
    return FeedEntry(
        source="gov_uk",
        feed_id="id-1",
        url=url,
        title="Title",
        summary="Summary",
        published_at=datetime(2026, 12, 5, tzinfo=UTC),
        language="en",
    )


def test_host_allowlist_matches_apex_and_subdomains() -> None:
    allowlist = ("gov.uk", "ec.europa.eu")
    assert host_allowed("https://www.gov.uk/a", allowlist)
    assert host_allowed("https://gov.uk/a", allowlist)
    assert host_allowed("https://ec.europa.eu/a", allowlist)
    assert not host_allowed("https://evil.gov.uk.example/a", allowlist)
    assert not host_allowed("https://theguardian.com/a", allowlist)


def test_non_allowlisted_host_is_skipped_without_a_request() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, text="<html></html>")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    outcome = FulltextFetcher(client).fetch("https://theguardian.com/a")
    assert outcome.status == "skipped"
    assert calls == []


def test_robots_denial_prevents_the_article_request() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /\n")
        return httpx.Response(200, text="<html><article>text</article></html>")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    outcome = FulltextFetcher(client).fetch("https://www.gov.uk/government/news/example")
    assert outcome.status == "robots_denied"
    assert calls == ["/robots.txt"]


def test_extracts_text_and_reports_ok(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text="<html><article>Body</article></html>")

    monkeypatch.setattr(
        "ingest.fulltext.trafilatura.extract", lambda *args, **kwargs: "  extracted body  "
    )
    client = httpx.Client(transport=httpx.MockTransport(handler))
    outcome = FulltextFetcher(client).fetch("https://www.gov.uk/government/news/example")
    assert outcome.status == "ok"
    assert outcome.content == "extracted body"
    assert outcome.error is None


def test_truncates_long_content(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text="<html></html>")

    monkeypatch.setattr(
        "ingest.fulltext.trafilatura.extract", lambda *args, **kwargs: "x" * 100_001
    )
    client = httpx.Client(transport=httpx.MockTransport(handler))
    outcome = FulltextFetcher(client).fetch("https://www.gov.uk/government/news/example")
    assert outcome.status == "ok"
    assert len(outcome.content or "") == 100_000
    assert outcome.error == "content truncated at 100000 chars"


def test_http_error_degrades_to_metadata_only(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    outcome = FulltextFetcher(client).fetch("https://www.gov.uk/government/news/example")
    assert outcome.status == "http_error"
    assert outcome.content is None
    assert outcome.error == "HTTP 404"


def test_empty_extraction_is_not_an_error(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text="<html></html>")

    monkeypatch.setattr("ingest.fulltext.trafilatura.extract", lambda *args, **kwargs: None)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    outcome = FulltextFetcher(client).fetch("https://www.gov.uk/government/news/example")
    assert outcome.status == "empty"
    assert outcome.error == "no main text extracted"


def test_enrich_copies_status_and_content_onto_the_entry(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text="<html></html>")

    monkeypatch.setattr("ingest.fulltext.trafilatura.extract", lambda *args, **kwargs: "body")
    client = httpx.Client(transport=httpx.MockTransport(handler))
    entry = FulltextFetcher(client).enrich(make_entry())
    assert entry.fetch_status == "ok"
    assert entry.content == "body"
    assert entry.fetch_error is None
    assert entry.url == "https://www.gov.uk/government/news/example"


def test_ec_reference_maps_detail_urls_to_the_document_api() -> None:
    assert ec_reference("https://ec.europa.eu/commission/presscorner/detail/en/speech_26_2708") == (
        "SPEECH/26/2708",
        "en",
    )
    assert ec_reference("https://ec.europa.eu/commission/presscorner/detail/fr/ip_26_2699") == (
        "IP/26/2699",
        "fr",
    )
    assert ec_reference("https://www.gov.uk/government/news/example") is None


def test_ec_detail_uses_the_document_api_instead_of_the_angular_shell() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path == "/commission/presscorner/api/documents":
            assert request.url.params["reference"] == "SPEECH/26/2708"
            assert request.url.params["language"] == "en"
            return httpx.Response(
                200,
                json={
                    "docuLanguageResource": {
                        "htmlContent": "<p>Dear&nbsp;Ministers,</p><p>Second paragraph.</p>"
                    }
                },
            )
        return httpx.Response(200, text="<html>shell</html>")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    outcome = FulltextFetcher(client).fetch(
        "https://ec.europa.eu/commission/presscorner/detail/en/speech_26_2708"
    )
    assert outcome.status == "ok"
    assert outcome.content == "Dear Ministers,\nSecond paragraph."
    assert "/commission/presscorner/detail/en/speech_26_2708" not in calls


def test_ec_api_failure_falls_back_to_html_extraction(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path == "/commission/presscorner/api/documents":
            return httpx.Response(503)
        return httpx.Response(200, text="<html><article>fallback</article></html>")

    monkeypatch.setattr(
        "ingest.fulltext.trafilatura.extract", lambda *args, **kwargs: "fallback body"
    )
    client = httpx.Client(transport=httpx.MockTransport(handler))
    outcome = FulltextFetcher(client).fetch(
        "https://ec.europa.eu/commission/presscorner/detail/en/speech_26_2708"
    )
    assert outcome.status == "ok"
    assert outcome.content == "fallback body"
