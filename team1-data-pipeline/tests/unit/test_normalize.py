import hashlib

import pytest

from ingest.normalize import doc_id_for_url, event_id_for, normalize_url


def test_normalize_lowercases_scheme_and_host_and_drops_default_port():
    assert normalize_url("HTTP://Example.COM:80/a") == "http://example.com/a"
    assert normalize_url("https://Example.COM:443/a") == "https://example.com/a"


def test_normalize_keeps_non_default_port():
    assert normalize_url("https://example.com:8443/a") == "https://example.com:8443/a"


def test_normalize_drops_fragment():
    assert normalize_url("https://example.com/a#section") == "https://example.com/a"


def test_normalize_drops_tracking_parameters_and_sorts_query():
    raw = "https://example.com/a?b=2&utm_source=x&a=1&fbclid=abc&utm_medium=y"
    assert normalize_url(raw) == "https://example.com/a?a=1&b=2"


def test_normalize_keeps_repeated_query_values_in_sorted_order():
    assert normalize_url("https://example.com/a?t=b&t=a") == "https://example.com/a?t=a&t=b"


def test_normalize_removes_trailing_slash_but_not_root():
    assert normalize_url("https://example.com/a/") == "https://example.com/a"
    assert normalize_url("https://example.com/") == "https://example.com/"


def test_normalize_rejects_non_http_urls():
    with pytest.raises(ValueError):
        normalize_url("ftp://example.com/file")
    with pytest.raises(ValueError):
        normalize_url("not a url")


def test_doc_id_is_sha256_of_normalized_url_and_is_stable():
    first = doc_id_for_url("https://example.com/a/?utm_source=x")
    second = doc_id_for_url("https://example.com/a")
    assert first == second
    assert first == hashlib.sha256(b"https://example.com/a").hexdigest()


def test_event_id_is_deterministic_for_a_doc_id():
    assert event_id_for("doc") == event_id_for("doc")
    assert event_id_for("doc") != event_id_for("other-doc")
    assert len(event_id_for("doc")) == 64
