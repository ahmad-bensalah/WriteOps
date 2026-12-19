"""Step 10 integration checks: worker -> real Redis -> API SSE endpoint.

Needs: make dev-up && make migrate && make seed-users   (Postgres + Redis)
The LLM and Qdrant are fakes (same helpers as test_worker.py).
"""

import asyncio
import json

import pytest

from agent.graph import postgres_checkpointer
from app.config import get_settings
from app.routers import stream as stream_router
from tests.integration.test_articles import client_for, submit
from tests.integration.test_worker import (  # noqa: F401  (cleanup = deletes test articles)
    LONG_DRAFT,
    Script,
    cleanup,
    run_press_release,
    worker_for,
)


@pytest.fixture
async def saver():
    async with postgres_checkpointer(get_settings().database_url) as s:
        yield s


def parse_sse(body: str) -> list[dict]:
    """'event: token\\r\\ndata: {...}' blocks -> [{"event", "data"}]"""
    events = []
    for block in body.replace("\r\n", "\n").split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines()
                      if ": " in line and not line.startswith(":"))   # ":" = ping comment
        if "event" in fields:
            events.append({"event": fields["event"], "data": json.loads(fields["data"])})
    return events


def draft_of(events: list[dict]) -> str:
    """What the browser shows: tokens appended, cleared when write starts again."""
    text = ""
    for e in events:
        if e["event"] == "node" and e["data"] == {"node": "write", "status": "started"}:
            text = ""
        elif e["event"] == "token":
            text += e["data"]["t"]
    return text.strip()


async def new_article(client) -> str:
    return (await submit(client))["article_id"]


async def test_browser_connected_before_the_run_gets_the_whole_draft_live(saver):
    sara = await client_for("sara@writeops.dev")
    article_id = await new_article(sara)

    async def browser():
        r = await sara.get(f"/api/v1/articles/{article_id}/stream", timeout=30)
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        assert r.headers["x-accel-buffering"] == "no"
        return parse_sse(r.text)

    watching = asyncio.create_task(browser())
    await asyncio.sleep(0.3)   # the browser is subscribed and waiting
    assert await run_press_release(worker_for(saver, Script()), article_id) == "draft_ready"
    events = await asyncio.wait_for(watching, 10)

    kinds = [e["event"] for e in events]
    assert kinds[0] == "node" and kinds[-1] == "done"
    assert events[-1]["data"] == {"status": "DRAFT_READY"}
    started = [e["data"]["node"] for e in events
               if e["event"] == "node" and e["data"]["status"] == "started"]
    assert started == ["extract", "research", "write", "fact_check", "editorial", "human_review"]
    assert kinds.count("token") > 10                    # word by word, not one block
    assert draft_of(events) == LONG_DRAFT               # same text as saved in the database


async def test_late_browser_gets_done_from_the_database(saver):
    sara = await client_for("sara@writeops.dev")
    article_id = await new_article(sara)
    await run_press_release(worker_for(saver, Script()), article_id)

    r = await sara.get(f"/api/v1/articles/{article_id}/stream")
    assert parse_sse(r.text) == [{"event": "done", "data": {"status": "DRAFT_READY"}}]


async def test_only_writers_can_open_the_stream():
    sara = await client_for("sara@writeops.dev")
    article_id = await new_article(sara)
    lina = await client_for("lina@writeops.dev")            # prompt_reviewer
    assert (await lina.get(f"/api/v1/articles/{article_id}/stream")).status_code == 403
    nobody = await client_for("sara@writeops.dev")
    nobody.headers.pop("Authorization")
    assert (await nobody.get(f"/api/v1/articles/{article_id}/stream")).status_code == 401


async def test_redis_down_gives_503(monkeypatch):
    import redis.asyncio as aioredis

    sara = await client_for("sara@writeops.dev")
    article_id = await new_article(sara)          # QUEUED: there would be something to stream
    dead = aioredis.from_url("redis://localhost:1/0", socket_connect_timeout=0.2)
    monkeypatch.setattr(stream_router, "_redis", dead)
    r = await sara.get(f"/api/v1/articles/{article_id}/stream")
    assert r.status_code == 503
    assert r.headers["content-type"] == "application/problem+json"
