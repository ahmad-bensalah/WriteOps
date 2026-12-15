"""GET /api/v1/retrieval/search - the RAG search as an endpoint (Step 9, handbook §14.6).

For Team 3: they send their evaluation questions here and run Ragas on the answers
(context precision, context recall). Also usable by the web UI ("related news" panel).

    GET /api/v1/retrieval/search?q=miners pension&language=en&days=30&k=6&mode=rerank

mode = dense | hybrid | rerank (default: the production pipeline, hybrid + reranker).
Qdrant down -> 503 (the agent itself never fails on it: it writes "unverified").
The first call loads the local models (~6 s); then they stay in memory.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.config import get_settings
from app.models import ROLES, User
from app.problems import Problem
from app.security import require_role

router = APIRouter(prefix="/api/v1/retrieval", tags=["retrieval"])


class Hit(BaseModel):
    rank: int
    chunk_id: str
    doc_id: str
    url: str | None
    title: str | None
    text: str
    published_at: str | None
    language: str | None
    score: float


class SearchOut(BaseModel):
    query: str
    mode: str
    language: str | None
    since: datetime | None
    latency_ms: int
    results: list[Hit]


@router.get("/search", response_model=SearchOut)
async def search(
    q: str = Query(min_length=2, max_length=300, description="the question"),
    language: str | None = Query(default="en", pattern="^(en|fr|ar)$",
                                 description="language filter (en, fr, ar)"),
    days: int = Query(default=30, ge=0, le=3650, description="only news from the last N days; 0 = all"),
    k: int = Query(default=6, ge=1, le=30),
    mode: Literal["dense", "hybrid", "rerank"] = "rerank",
    _user: User = Depends(require_role(*ROLES)),
) -> SearchOut:
    if not get_settings().rag_enabled:
        raise Problem(503, "retrieval is disabled (RAG_ENABLED=false)")
    from rag.retriever import get_retriever  # imported here: the API starts without the models

    since = datetime.now(UTC) - timedelta(days=days) if days else None
    try:
        retriever = await asyncio.to_thread(get_retriever)
        hits = await retriever.search(q, languages=[language] if language else None, since=since,
                                      limit=k, mode=mode)
    except Exception as e:
        raise Problem(503, f"retrieval unavailable: {type(e).__name__}") from e
    return SearchOut(
        query=q, mode=mode, language=language, since=since,
        latency_ms=hits[0]["latency_ms"] if hits else 0,
        results=[Hit(rank=i + 1, **{f: h.get(f) for f in Hit.model_fields if f != "rank"})
                 for i, h in enumerate(hits)])
