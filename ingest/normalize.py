"""Canonical URL identity: doc_id = sha256(normalized_url).

Normalization is intentionally conservative: it changes only what is provably not part of
the article identity (case of scheme/host, default ports, fragments, tracking parameters,
query ordering, duplicate slashes, a trailing slash). It never strips www, path segments or
meaningful query parameters, because two different URLs must not collapse into one doc_id.
"""

from __future__ import annotations

import hashlib
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PREFIXES = ("utm_",)
TRACKING_KEYS = frozenset(
    {
        "fbclid",
        "gclid",
        "dclid",
        "msclkid",
        "mc_cid",
        "mc_eid",
        "igshid",
        "yclid",
    }
)
DEFAULT_PORTS = {"http": 80, "https": 443}


def _is_tracking(key: str) -> bool:
    lowered = key.lower()
    return lowered in TRACKING_KEYS or lowered.startswith(TRACKING_PREFIXES)


def normalize_url(raw: str) -> str:
    """Return the canonical form of an absolute http(s) URL.

    Raises ValueError for anything that is not an absolute http(s) URL.
    """
    candidate = raw.strip()
    if not candidate:
        raise ValueError("empty URL")
    try:
        parts = urlsplit(candidate)
        port = parts.port
    except ValueError as exc:
        raise ValueError(f"invalid URL: {raw!r}") from exc

    scheme = parts.scheme.lower()
    if scheme not in DEFAULT_PORTS:
        raise ValueError(f"unsupported URL scheme: {raw!r}")
    if not parts.hostname:
        raise ValueError(f"URL has no host: {raw!r}")
    if parts.username or parts.password:
        raise ValueError(f"URL must not contain credentials: {raw!r}")

    host = parts.hostname.lower().rstrip(".")
    netloc = f"[{host}]" if ":" in host else host
    if port is not None and port != DEFAULT_PORTS[scheme]:
        netloc = f"{netloc}:{port}"

    path = parts.path or "/"
    while "//" in path:
        path = path.replace("//", "/")
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/") or "/"

    query_pairs = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not _is_tracking(key)
    ]
    query_pairs.sort()
    query = urlencode(query_pairs)

    return urlunsplit((scheme, netloc, path, query, ""))


def doc_id_for_url(raw: str) -> str:
    """Compute the stable document identity for a URL."""
    return hashlib.sha256(normalize_url(raw).encode("utf-8")).hexdigest()


def event_id_for(doc_id: str, event_type: str = "news.article.ingested") -> str:
    """Compute the dedup key for an ingestion event.

    The event type is part of the hash so the same document can carry distinct events (for
    example an article and a press release) without one collapsing into the other. Polling
    the same feed twice still produces the same event_id, and downstream MERGE collapses the
    duplicate instead of creating a second row.
    """
    return hashlib.sha256(f"{event_type}:{doc_id}".encode()).hexdigest()
