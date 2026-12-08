"""What the agent worker writes to the database (Step 8, handbook §9, §12.2, §23).

The worker runs the graph; this module saves the results. Each function is ONE transaction:
the business change + the event in the outbox are saved together, or not at all.

    start_run        QUEUED -> GENERATING, execution row "running"
    draft_ready      graph paused at human_review:
                     version "generated" + fact_checks + execution "awaiting_review"
                     + GENERATING -> DRAFT_READY + events article.generated, agent.execution.completed
    execution_done   graph finished (approved): execution "completed" + agent.execution.completed
    run_failed       a node failed after its retries: -> FAILED + execution "failed" (or
                     "budget_exceeded") + agent.execution.completed

Every function is safe to call twice (a Kafka message can be delivered twice): it first looks
at the current status and does nothing if the work is already done.
"""

import logging
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Article, ArticleVersion, Execution, FactCheck
from app.services import events
from app.services.articles import _move, word_count

log = logging.getLogger("worker.db")


def usage(state: dict, execution_id: str) -> dict:
    """Tokens, cost and writer model of ONE execution, from the calls saved in the state."""
    calls = [c for c in state.get("llm_calls", []) if c.get("execution_id") == execution_id]
    writer = [c["model"] for c in calls if c.get("role") == "writer"]
    return {"input_tokens": sum(c.get("input_tokens", 0) for c in calls),
            "output_tokens": sum(c.get("output_tokens", 0) for c in calls),
            "cost_usd": round(sum(c.get("cost_usd", 0.0) for c in calls), 6),
            "model_name": writer[-1] if writer else None}


async def _execution(db: AsyncSession, article: Article, execution_id: str) -> Execution:
    execution = await db.get(Execution, execution_id)
    if execution is None:
        execution = Execution(execution_id=execution_id, article_id=article.article_id,
                              status="running", prompt_versions={})
        db.add(execution)
        await db.flush()
    return execution


def _fill(execution: Execution, state: dict, latency_ms: int) -> dict:
    u = usage(state, execution.execution_id)
    versions = state.get("prompt_versions", {})
    execution.input_tokens = u["input_tokens"]
    execution.output_tokens = u["output_tokens"]
    execution.cost_usd = Decimal(str(u["cost_usd"]))
    execution.model_name = u["model_name"]
    execution.prompt_versions = versions
    if "article-writer" in versions:
        execution.prompt_version = f"article-writer:{versions['article-writer']}"
    execution.latency_ms = (execution.latency_ms or 0) + latency_ms  # sum of every worker run
    return u


async def start_run(db: AsyncSession, article_id: str, execution_id: str) -> Article | None:
    """Mark the article GENERATING and the execution running. None = article not found."""
    article = await db.get(Article, article_id)
    if article is None:
        return None
    execution = await _execution(db, article, execution_id)
    execution.status = "running"
    execution.error = None
    if article.status == "QUEUED":
        _move(article, "start_generation")
    await db.commit()
    return article


async def draft_ready(db: AsyncSession, article_id: str, execution_id: str, state: dict, *,
                      nodes: list[str], latency_ms: int) -> bool:
    article = await db.get(Article, article_id)
    if article is None or article.status != "GENERATING":
        return False  # already saved (message delivered twice)
    execution = await _execution(db, article, execution_id)
    u = _fill(execution, state, latency_ms)
    execution.status = "awaiting_review"

    draft = state.get("draft", "")
    version = ArticleVersion(article_id=article_id, kind="generated", body=draft,
                             word_count=word_count(draft))
    db.add(version)
    claims = state.get("claims", [])
    await db.execute(delete(FactCheck).where(FactCheck.execution_id == execution_id))
    for c in claims:
        db.add(FactCheck(execution_id=execution_id, claim=c["text"], verdict=c["verdict"],
                         evidence_chunk_ids=c.get("evidence_ids", [])))
    _move(article, "draft_ready")
    article.error = None
    await db.flush()  # gives version.version_id

    events.article_generated(
        db, article, execution_id=execution_id, version_id=str(version.version_id),
        word_count=version.word_count, prompt_versions=state.get("prompt_versions", {}),
        model_name=u["model_name"], fact_check_summary=dict(Counter(c["verdict"] for c in claims)))
    events.agent_execution_completed(
        db, article, execution_id=execution_id, status="awaiting_review", nodes=nodes,
        input_tokens=u["input_tokens"], output_tokens=u["output_tokens"], cost_usd=u["cost_usd"],
        latency_ms=execution.latency_ms, error=None)
    await db.commit()
    return True


async def execution_done(db: AsyncSession, article_id: str, execution_id: str, state: dict, *,
                         nodes: list[str], latency_ms: int) -> bool:
    """finalize: the journalist approved; close the execution."""
    article = await db.get(Article, article_id)
    execution = await db.get(Execution, execution_id)
    if article is None or execution is None or execution.status == "completed":
        return False
    u = _fill(execution, state, latency_ms)
    execution.status = "completed"
    execution.finished_at = datetime.now(UTC)
    events.agent_execution_completed(
        db, article, execution_id=execution_id, status="completed", nodes=nodes,
        input_tokens=u["input_tokens"], output_tokens=u["output_tokens"], cost_usd=u["cost_usd"],
        latency_ms=execution.latency_ms, error=None)
    await db.commit()
    return True


async def run_failed(db: AsyncSession, article_id: str, execution_id: str, state: dict, *,
                     error: str, status: str, nodes: list[str], latency_ms: int) -> bool:
    """status = "failed" or "budget_exceeded". The journalist can retry from the UI."""
    article = await db.get(Article, article_id)
    if article is None or article.status not in ("QUEUED", "GENERATING"):
        return False
    execution = await _execution(db, article, execution_id)
    u = _fill(execution, state, latency_ms)
    execution.status = status
    execution.error = error[:2000]
    execution.finished_at = datetime.now(UTC)
    _move(article, "fail")
    article.error = f"Generation failed ({status}). You can retry."
    events.agent_execution_completed(
        db, article, execution_id=execution_id, status=status, nodes=nodes,
        input_tokens=u["input_tokens"], output_tokens=u["output_tokens"], cost_usd=u["cost_usd"],
        latency_ms=execution.latency_ms, error=error[:2000])
    await db.commit()
    return True
