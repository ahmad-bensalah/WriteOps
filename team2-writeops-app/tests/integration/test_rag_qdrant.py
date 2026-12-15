"""Step 9 with the REAL Qdrant (make dev-up), a FAKE embedder and a FAKE judge.

The fake models make tests fast (no 2.7 GB models) and predictable: the dense vector is a hash
of the words (same words = close vectors), bm25 = the exact words. What is tested here is OUR
code: collections, ids, idempotent upsert, filters, hybrid query, judge + threshold, Qdrant down.
The real models are measured by `make eval-retrieval`.
"""

import hashlib
import math
import re
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from qdrant_client import AsyncQdrantClient

from rag.indexer import NewsDoc, index_doc
from rag.retriever import QdrantRetriever
from rag.store import WrongVectorSize, ensure_collection

DIM = 32


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def h(word: str, n: int) -> int:
    return int(hashlib.md5(word.encode()).hexdigest(), 16) % n


class FakeEmbedder:
    dense_size = DIM

    def _dense(self, text: str) -> list[float]:
        v = [0.0] * DIM
        for w in words(text):
            v[h(w, DIM)] += 1
        n = math.sqrt(sum(x * x for x in v)) or 1
        return [x / n for x in v]

    def _sparse(self, text: str):
        idx = sorted({h(w, 100_000) for w in words(text)})
        return SimpleNamespace(indices=idx, values=[1.0] * len(idx))

    def dense_documents(self, texts):
        return [self._dense(t) for t in texts]

    def dense_query(self, text):
        return self._dense(text)

    def sparse_documents(self, texts):
        return [self._sparse(t) for t in texts]

    def sparse_query(self, text):
        return self._sparse(text)

    def count_tokens(self, text):
        return len(words(text))


class FakeJudge:
    """Score = number of query words found in the chunk, minus 5 (0 shared words = -5)."""

    def __init__(self):
        self.calls = 0

    def scores(self, query, texts):
        self.calls += 1
        q = set(words(query))
        return [float(len(q & set(words(t))) - 5) for t in texts]


NOW = datetime.now(UTC)
DOCS = [
    NewsDoc("doc-miners", "https://gov.uk/miners", "Pension for former miners",
            "The government transfers 1.2 billion pounds to the Mineworkers Pension Scheme.\n"
            "Thousands of retired coal miners will get higher pensions.", "en",
            (NOW - timedelta(days=2)).isoformat(), "gov_uk", {}),
    NewsDoc("doc-quantum", "https://gov.uk/quantum", "Quantum computers funding",
            "Companies get 140 million pounds to build quantum computers.", "en",
            (NOW - timedelta(days=3)).isoformat(), "gov_uk", {}),
    NewsDoc("doc-old", "https://gov.uk/old", "Old miners story",
            "An old article about coal miners and pensions.", "en",
            (NOW - timedelta(days=90)).isoformat(), "gov_uk", {}),
    NewsDoc("doc-fr", "https://exemple.fr/mineurs", "Retraite des mineurs",
            "Les anciens mineurs de charbon recevront une pension.", "fr",
            (NOW - timedelta(days=1)).isoformat(), "fr_feed", {}),
]


@pytest.fixture
async def qdrant():
    c = AsyncQdrantClient(url="http://localhost:6333", timeout=5)
    name = f"test_news_{uuid.uuid4().hex[:8]}"
    await ensure_collection(c, name, DIM)
    yield c, name
    await c.delete_collection(name)
    await c.close()


async def count(c, name) -> int:
    return (await c.count(name, exact=True)).count


async def test_index_twice_gives_no_duplicates(qdrant):
    c, name = qdrant
    n = await index_doc(c, name, DOCS[0], FakeEmbedder())
    assert n >= 1
    await index_doc(c, name, DOCS[0], FakeEmbedder())
    assert await count(c, name) == n              # same ids -> overwritten, not duplicated


async def test_a_shorter_article_removes_its_old_extra_chunks(qdrant, monkeypatch):
    c, name = qdrant
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "rag_chunk_tokens", 12)
    monkeypatch.setattr(get_settings(), "rag_chunk_overlap", 2)
    long_doc = NewsDoc(**{**DOCS[0].__dict__, "text": "\n".join(
        f"Paragraph {i} talks about coal miners pensions today." for i in range(6))})
    assert await index_doc(c, name, long_doc, FakeEmbedder()) > 2
    short_doc = NewsDoc(**{**DOCS[0].__dict__, "text": "One short paragraph."})
    assert await index_doc(c, name, short_doc, FakeEmbedder()) == 1
    assert await count(c, name) == 1


async def test_collection_made_with_another_model_is_refused(qdrant):
    c, name = qdrant
    with pytest.raises(WrongVectorSize):
        await ensure_collection(c, name, DIM + 1)


async def search_setup(c, name, judge=None, min_score=None):
    for d in DOCS:
        await index_doc(c, name, d, FakeEmbedder())
    return QdrantRetriever(c, FakeEmbedder(), judge, news=name, guidelines=name, candidates=30,
                           top_k=6, min_score=min_score)


@pytest.mark.parametrize("mode", ["dense", "hybrid", "rerank"])
async def test_search_finds_the_right_news_in_every_mode(qdrant, mode):
    c, name = qdrant
    r = await search_setup(c, name, FakeJudge())
    hits = await r.search("Mineworkers Pension Scheme", languages=["en"], since=None, limit=3,
                          mode=mode)
    assert hits[0]["doc_id"] in ("doc-miners", "doc-old")
    assert {"chunk_id", "url", "title", "text", "published_at", "score"} <= set(hits[0])


async def test_filters_language_and_date_are_applied(qdrant):
    c, name = qdrant
    r = await search_setup(c, name)
    hits = await r.search("coal miners pension", languages=["en"],
                          since=NOW - timedelta(days=30), limit=10, mode="hybrid")
    ids = {x["doc_id"] for x in hits}
    assert "doc-old" not in ids          # 90 days old
    assert "doc-fr" not in ids           # French
    assert "doc-miners" in ids
    fr = await r.search("mineurs pension", languages=["fr"], since=None, limit=10, mode="hybrid")
    assert {x["doc_id"] for x in fr} == {"doc-fr"}


async def test_judge_runs_once_and_drops_off_topic_chunks(qdrant):
    c, name = qdrant
    judge = FakeJudge()
    r = await search_setup(c, name, judge, min_score=-3.0)
    candidates = await r.search_news("coal miners pension", language="en", since=None)
    assert judge.calls == 0                      # search_news = hybrid, not judged yet
    best = await r.rerank("coal miners pension higher pensions", candidates, top_k=6)
    assert judge.calls == 1
    assert best and all(x["score"] >= -3.0 for x in best)
    assert "doc-quantum" not in {x["doc_id"] for x in best}   # off topic -> dropped
    assert best[0]["retrieval_score"] is not None


async def test_qdrant_down_raises_so_the_agent_can_say_unverified():
    down = AsyncQdrantClient(url="http://localhost:6399", timeout=1,   # nothing listens here
                             check_compatibility=False)
    r = QdrantRetriever(down, FakeEmbedder(), None, news="x", guidelines="x")
    with pytest.raises(Exception):  # noqa: B017 - any error: the research node catches them all
        await r.search_news("miners", language="en", since=None)
    await down.close()
