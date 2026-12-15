"""Step 9 - chunking (paragraph-aware, max tokens, overlap) and reading Team 1's news events."""

import itertools
import json

import pytest

from rag.chunking import chunk_text, clean_text, word_counter
from rag.indexer import guideline_docs, parse_news_event
from rag.store import chunk_id, point_id

LANGS = {"en", "fr", "ar"}


def para(n: int, word: str = "word") -> str:
    return " ".join(f"{word}{i}" for i in range(n)) + "."


def test_short_text_is_one_chunk():
    chunks = chunk_text("First paragraph.\nSecond paragraph.", word_counter, max_tokens=50,
                        overlap=10)
    assert len(chunks) == 1
    assert chunks[0].text == "First paragraph.\nSecond paragraph."


def test_paragraphs_are_packed_and_never_cut_when_they_fit():
    text = "\n".join(para(30, f"p{k}w") for k in range(5))   # 5 paragraphs of 31 tokens
    chunks = chunk_text(text, word_counter, max_tokens=100, overlap=10)
    assert len(chunks) > 1
    for c in chunks:
        assert c.tokens <= 100
    # every paragraph is complete inside at least one chunk
    for k in range(5):
        assert any(para(30, f"p{k}w") in c.text for c in chunks)


def test_next_chunk_starts_with_the_end_of_the_previous_one():
    text = "\n".join(para(40, f"p{k}w") for k in range(4))
    chunks = chunk_text(text, word_counter, max_tokens=60, overlap=10)
    for prev, nxt in itertools.pairwise(chunks):
        first_line = nxt.text.split("\n")[0]
        assert prev.text.endswith(first_line)          # the overlap
        assert word_counter(first_line) <= 10


def test_a_giant_paragraph_is_split_into_sentences():
    sentences = " ".join(f"Sentence number {i} is here." for i in range(60))
    chunks = chunk_text(sentences, word_counter, max_tokens=50, overlap=5)
    assert len(chunks) > 3
    assert all(c.tokens <= 50 for c in chunks)
    assert [c.chunk_no for c in chunks] == list(range(len(chunks)))


def test_overlap_must_be_smaller_than_max():
    with pytest.raises(ValueError):
        chunk_text("x", word_counter, max_tokens=10, overlap=10)


def test_clean_text_keeps_paragraphs_drops_extra_spaces():
    assert clean_text("  A   b \n\n\n  C  d  \r\n") == "A b\nC d"


def test_point_ids_are_the_same_every_time():
    assert point_id("doc1", 0) == point_id("doc1", 0)
    assert point_id("doc1", 0) != point_id("doc1", 1)
    assert chunk_id("f85540b05f10abcdef", 3) == "f85540b05f10-3"


# --- Team 1's events (their exact format: payload is a JSON string) -----------------------
def team1_event(**payload) -> dict:
    base = {"doc_id": "d" * 64, "url": "https://www.gov.uk/x", "title": "Title",
            "summary": "Short summary.", "content": "Full text.\nSecond paragraph.",
            "published_at": "2026-12-04T10:00:00+00:00", "language": "en", "feed_id": "gov_uk"}
    return {"event_id": "e1", "event_type": "news.article.ingested", "event_time": 1764842400000,
            "ingested_at": 1764842400000, "source": "gov_uk", "schema_version": 1,
            "payload": json.dumps({**base, **payload})}


def test_team1_event_is_read():
    doc, reason = parse_news_event(team1_event(), LANGS)
    assert reason == ""
    assert doc.text == "Full text.\nSecond paragraph."
    assert doc.language == "en" and doc.source == "gov_uk"
    assert doc.published_at.startswith("2026-12-04")


def test_summary_is_used_when_there_is_no_full_text():
    doc, _ = parse_news_event(team1_event(content=None), LANGS)
    assert doc.text == "Short summary."


@pytest.mark.parametrize(("payload", "reason"), [
    ({"content": None, "summary": ""}, "no text"),
    ({"language": "de"}, "language de not indexed"),
    ({"doc_id": None}, "no doc_id"),
])
def test_events_that_are_skipped(payload, reason):
    doc, why = parse_news_event(team1_event(**payload), LANGS)
    assert doc is None and reason in why


def test_published_at_falls_back_to_event_time():
    doc, _ = parse_news_event(team1_event(published_at=None), LANGS)
    assert doc.published_at.startswith("2025-12-04")


def test_guidelines_are_read_from_data():
    docs = guideline_docs()
    assert {d.extra["topic"] for d in docs} >= {"numbers", "headlines", "quotes"}
    assert all(d.doc_id.startswith("guideline:") and d.text for d in docs)
