"""Full-text enrichment with a licence and robots guard.

GDELT metadata alone cannot train a writing model, but most publisher bodies are not
licensed for reuse. This module therefore fetches only URLs whose host is explicitly
allowlisted, asks robots.txt first, and degrades to a metadata-only row on every failure:
a blocked or broken fetch must never stop the pipeline (AGENTS.md §7).

Statuses: ok, skipped (host not allowlisted), robots_denied, http_error, empty, error.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from html import unescape
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx
import trafilatura

from ingest.feeds import FeedEntry

DEFAULT_ALLOWLIST = ("ec.europa.eu", "commission.europa.eu", "gov.uk", "www.gov.uk")
MAX_CONTENT_CHARS = 100_000
_TAG = re.compile(r"<[^>]+>")
_EC_DETAIL = re.compile(
    r"/presscorner/detail/(?P<lang>[a-z]{2})/(?P<type>[a-z]+)_(?P<year>\d{2})_(?P<number>\d+)"
)
EC_DOCUMENT_API = "https://ec.europa.eu/commission/presscorner/api/documents"


def ec_reference(url: str) -> tuple[str, str] | None:
    """Map an EC Press Corner detail URL to its API reference and language."""
    match = _EC_DETAIL.search(urlsplit(url).path)
    if not match:
        return None
    reference = f"{match['type'].upper()}/{match['year']}/{match['number']}"
    return reference, match["lang"]


def _html_to_text(html: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", html)
    text = re.sub(r"(?i)</p\s*>|<br\s*/?>", "\n", text)
    text = unescape(_TAG.sub(" ", text))
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


@dataclass(frozen=True, slots=True)
class FetchOutcome:
    status: str
    content: str | None = None
    error: str | None = None


def host_allowed(url: str, allowlist: tuple[str, ...]) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return any(host == allowed or host.endswith("." + allowed) for allowed in allowlist)


def _clean_error(exc: BaseException) -> str:
    text = _TAG.sub(" ", str(exc))
    return " ".join(text.split())[:300] or exc.__class__.__name__


class FulltextFetcher:
    """Fetch and extract article text, caching robots.txt decisions per origin."""

    def __init__(
        self,
        client: httpx.Client,
        *,
        allowlist: tuple[str, ...] = DEFAULT_ALLOWLIST,
        user_agent: str = "team1-data-ingest/0.1 (WriteOps data plane)",
    ) -> None:
        self.client = client
        self.allowlist = tuple(item.strip().lower() for item in allowlist if item.strip())
        self.user_agent = user_agent
        self._robots: dict[str, bool] = {}

    def _robots_allows(self, url: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            parser = RobotFileParser()
            try:
                response = self.client.get(
                    f"{origin}/robots.txt", headers={"User-Agent": self.user_agent}
                )
            except httpx.HTTPError:
                self._robots[origin] = False
            else:
                if response.status_code >= 500:
                    self._robots[origin] = False
                elif response.status_code >= 400:
                    self._robots[origin] = True
                else:
                    parser.parse(response.text.splitlines())
                    self._robots[origin] = parser.can_fetch(self.user_agent, url)
        return self._robots[origin]

    def _fetch_ec_api(self, url: str) -> str | None:
        """EC detail pages are an Angular shell; the document API carries the real text."""
        parsed = ec_reference(url)
        if parsed is None:
            return None
        reference, language = parsed
        try:
            response = self.client.get(
                EC_DOCUMENT_API,
                params={"reference": reference, "language": language},
                headers={"User-Agent": self.user_agent, "Accept": "application/json"},
            )
        except httpx.HTTPError:
            return None
        if response.status_code >= 400:
            return None
        try:
            data = response.json()
        except ValueError:
            return None
        document = data.get("docuLanguageResource") or {}
        html = document.get("htmlContent")
        if not html:
            return None
        return _html_to_text(html) or None

    def _ok(self, text: str) -> FetchOutcome:
        if len(text) > MAX_CONTENT_CHARS:
            return FetchOutcome(
                "ok", content=text[:MAX_CONTENT_CHARS], error="content truncated at 100000 chars"
            )
        return FetchOutcome("ok", content=text)

    def fetch(self, url: str) -> FetchOutcome:
        if not host_allowed(url, self.allowlist):
            return FetchOutcome("skipped", error="host not allowlisted")
        if not self._robots_allows(url):
            return FetchOutcome("robots_denied", error="robots.txt disallows this agent")
        api_text = self._fetch_ec_api(url)
        if api_text:
            return self._ok(api_text)
        try:
            response = self.client.get(
                url,
                headers={
                    "User-Agent": self.user_agent,
                    "Accept": "text/html,application/xhtml+xml",
                },
            )
        except httpx.HTTPError as exc:
            return FetchOutcome("error", error=_clean_error(exc))
        if response.status_code >= 400:
            return FetchOutcome("http_error", error=f"HTTP {response.status_code}")
        try:
            text = trafilatura.extract(
                response.text,
                url=url,
                include_comments=False,
                include_tables=False,
            )
        except Exception as exc:  # noqa: BLE001 - extraction must not stop the pipeline
            return FetchOutcome("error", error=_clean_error(exc))
        if not text or not text.strip():
            return FetchOutcome("empty", error="no main text extracted")
        return self._ok(text.strip())

    def enrich(self, entry: FeedEntry) -> FeedEntry:
        outcome = self.fetch(entry.url)
        return replace(
            entry,
            content=outcome.content,
            fetch_status=outcome.status,
            fetch_error=outcome.error,
        )
