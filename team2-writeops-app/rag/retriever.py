"""The search used by the agent's research node (handbook §14.2 "Query", §14.5).

    retriever = get_retriever()
    chunks = await retriever.search_news("miners pension transfer", language="en", since=...)
    -> 6 chunks: {"chunk_id", "doc_id", "url", "title", "text", "published_at", "score", ...}

How one search works (mode "rerank"):

    query ──► dense vector (meaning) ──► top 30 ──┐
          └─► bm25 vector (words)    ──► top 30 ──┴─► RRF fusion ──► 30 candidates
                                                                         │
                         filters applied INSIDE the search: language, published_at >= now-30d
                                                                         ▼
                                       reranker reads (query, chunk) pairs ──► best 6

RRF (Reciprocal Rank Fusion): score = 1/(k+rank_dense) + 1/(k+rank_bm25). A chunk found high
in BOTH lists wins. No tuning needed; done by Qdrant itself.

Modes (to MEASURE what each part brings, scripts/eval_retrieval.py):
    "dense"   meaning only (naive RAG)
    "hybrid"  dense + bm25 with RRF
    "rerank"  hybrid + reranker (production)

The agent's research node (agent/nodes/research.py) uses it in 2 parts, to judge ONCE per article
instead of once per search (the judge needs ~0.3 s per chunk on CPU: 30 chunks = ~9 s):
    search_news()  each search asked by the LLM -> "hybrid" top 30 (fast, ~50 ms)
    rerank()       at the end: the best 30 candidates of ALL searches, judged once against the
                   article's subject -> best 6. Same "30 -> judge -> 6" rule, 1 judge run.

If Qdrant is down the call raises: the research node catches it and the article is written
"unverified" (T2-AC5).
"""

import asyncio
import time
from datetime import datetime
from functools import cache
from typing import Literal

from qdrant_client import AsyncQdrantClient, models

from app.config import get_settings
from rag.embeddings import Embedder, get_embedder
from rag.rerank import Reranker, get_reranker
from rag.store import DENSE, SPARSE, client

Mode = Literal["dense", "hybrid", "rerank"]
PAYLOAD_KEYS = ("chunk_id", "doc_id", "chunk_no", "url", "title", "text", "language",
                "published_at", "source")


def build_filter(languages: list[str] | None, since: datetime | None) -> models.Filter | None:
    must: list = []
    if languages:
        must.append(models.FieldCondition(key="language", match=models.MatchAny(any=languages)))
    if since:
        must.append(models.FieldCondition(key="published_at",
                                          range=models.DatetimeRange(gte=since)))
    return models.Filter(must=must) if must else None


class QdrantRetriever:
    def __init__(self, qdrant: AsyncQdrantClient, embedder: Embedder,
                 reranker: Reranker | None, *, news: str, guidelines: str,
                 candidates: int = 30, top_k: int = 6, min_score: float | None = None):
        self.qdrant, self.embedder, self.reranker = qdrant, embedder, reranker
        self.min_score = min_score  # judged chunks under this score are off-topic: dropped
        self.news, self.guidelines = news, guidelines
        self.candidates, self.top_k = candidates, top_k

    # --- the Retriever interface used by the agent (agent/tools.py) ---
    async def search_news(self, query: str, *, language: str | None, since: datetime | None,
                          limit: int | None = None) -> list[dict]:
        """Candidates for one search of the LLM: hybrid, NOT judged yet (see rerank())."""
        return await self.search(query, languages=[language] if language else None,
                                 since=since, limit=limit or self.candidates, mode="hybrid")

    async def rerank(self, query: str, chunks: list[dict], top_k: int | None = None) -> list[dict]:
        """The judge: score (query, chunk) pairs together, keep the best top_k that are on topic."""
        top_k = top_k or self.top_k
        if not self.reranker or not chunks:
            return sorted(chunks, key=lambda c: c.get("score", 0), reverse=True)[:top_k]
        started = time.monotonic()
        scores = await asyncio.to_thread(self.reranker.scores, query,
                                         [f"{c.get('title', '')}\n{c.get('text', '')}" for c in chunks])
        judged = [{**c, "retrieval_score": c.get("score"), "score": s}
                  for c, s in zip(chunks, scores, strict=True)]
        judged.sort(key=lambda c: c["score"], reverse=True)
        if self.min_score is not None:
            judged = [c for c in judged if c["score"] >= self.min_score]
        for c in judged:
            c["rerank_ms"] = int((time.monotonic() - started) * 1000)
        return judged[:top_k]

    async def get_guideline(self, topic: str, *, limit: int = 2) -> list[dict]:
        return await self.search(topic, collection=self.guidelines, languages=None, since=None,
                                 limit=limit, mode="hybrid")

    # --- the search itself ---
    async def search(self, query: str, *, languages: list[str] | None, since: datetime | None,
                     limit: int, mode: Mode = "rerank", collection: str | None = None) -> list[dict]:
        started = time.monotonic()
        dense, sparse = await asyncio.to_thread(self._query_vectors, query)
        flt = build_filter(languages, since)
        name = collection or self.news
        if mode == "dense":
            result = await self.qdrant.query_points(name, query=dense, using=DENSE, query_filter=flt,
                                                    limit=self.candidates, with_payload=True)
        else:
            result = await self.qdrant.query_points(
                name,
                prefetch=[models.Prefetch(query=dense, using=DENSE, filter=flt,
                                          limit=self.candidates),
                          models.Prefetch(query=sparse, using=SPARSE, filter=flt,
                                          limit=self.candidates)],
                query=models.FusionQuery(fusion=models.Fusion.RRF),
                limit=self.candidates, with_payload=True)
        hits = [{**{k: p.payload.get(k) for k in PAYLOAD_KEYS},
                 "score": float(p.score), "retrieval_rank": i + 1}
                for i, p in enumerate(result.points)]
        if mode == "rerank":
            hits = await self.rerank(query, hits, top_k=len(hits))
        for h in hits:
            h["mode"] = mode
            h["latency_ms"] = int((time.monotonic() - started) * 1000)
        return hits[:limit]

    def _query_vectors(self, query: str):
        sparse = self.embedder.sparse_query(query)
        return (self.embedder.dense_query(query),
                models.SparseVector(indices=list(sparse.indices), values=list(sparse.values)))


@cache
def get_retriever() -> QdrantRetriever:
    """One per process: loads the models (~3 s) and opens the Qdrant client."""
    s = get_settings()
    return QdrantRetriever(client(), get_embedder(),
                           get_reranker() if s.rag_rerank_enabled else None,
                           news=s.rag_news_collection, guidelines=s.rag_guidelines_collection,
                           candidates=s.rag_candidates, top_k=s.rag_top_k,
                           min_score=s.rag_min_rerank_score)
