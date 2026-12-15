"""Step 9 - GET /api/v1/retrieval/search (for Team 3's Ragas evaluation), with a fake retriever."""

import pytest
from httpx import ASGITransport, AsyncClient

import rag.retriever
from app.main import app
from tests.integration.test_articles import client_for


class FakeSearch:
    def __init__(self, fail=False):
        self.fail, self.calls = fail, []

    async def search(self, query, *, languages, since, limit, mode):
        self.calls.append({"query": query, "languages": languages, "since": since,
                           "limit": limit, "mode": mode})
        if self.fail:
            raise ConnectionError("qdrant down")
        return [{"chunk_id": "abc-0", "doc_id": "abc", "url": "https://gov.uk/x", "title": "T",
                 "text": "miners pension", "published_at": "2026-12-04T10:00:00+00:00",
                 "language": "en", "score": 4.2, "latency_ms": 12}]


@pytest.fixture
def fake(monkeypatch):
    f = FakeSearch()
    monkeypatch.setattr(rag.retriever, "get_retriever", lambda: f)
    return f


async def test_search_returns_ranked_chunks_with_sources(fake):
    lina = await client_for("lina@writeops.dev")          # Team 3's role: prompt_reviewer
    r = await lina.get("/api/v1/retrieval/search",
                       params={"q": "miners pension", "k": 3, "mode": "hybrid", "days": 0})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["results"][0] == {"rank": 1, "chunk_id": "abc-0", "doc_id": "abc",
                                  "url": "https://gov.uk/x", "title": "T",
                                  "text": "miners pension",
                                  "published_at": "2026-12-04T10:00:00+00:00",
                                  "language": "en", "score": 4.2}
    assert fake.calls[0] == {"query": "miners pension", "languages": ["en"], "since": None,
                             "limit": 3, "mode": "hybrid"}


async def test_default_is_the_production_pipeline_last_30_days(fake):
    sara = await client_for("sara@writeops.dev")
    r = await sara.get("/api/v1/retrieval/search", params={"q": "miners"})
    assert r.status_code == 200
    assert fake.calls[0]["mode"] == "rerank" and fake.calls[0]["limit"] == 6
    assert fake.calls[0]["since"] is not None


async def test_login_is_required():
    anon = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    r = await anon.get("/api/v1/retrieval/search", params={"q": "miners"})
    assert r.status_code == 401


async def test_bad_parameters_give_422(fake):
    sara = await client_for("sara@writeops.dev")
    assert (await sara.get("/api/v1/retrieval/search", params={"q": "m"})).status_code == 422
    r = await sara.get("/api/v1/retrieval/search", params={"q": "miners", "mode": "magic"})
    assert r.status_code == 422


async def test_qdrant_down_gives_503(monkeypatch):
    monkeypatch.setattr(rag.retriever, "get_retriever", lambda: FakeSearch(fail=True))
    sara = await client_for("sara@writeops.dev")
    r = await sara.get("/api/v1/retrieval/search", params={"q": "miners"})
    assert r.status_code == 503
    assert "retrieval unavailable" in r.json()["detail"]
