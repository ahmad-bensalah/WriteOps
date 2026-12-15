"""Step 7 check with the REAL Postgres checkpointer (dev Postgres must run: make dev-up).

Each "worker" below opens its own connection and builds its own graph, like two separate
processes: worker 1 dies in the middle, worker 2 continues from the saved checkpoint.
Then the pause at human_review survives too: a third worker approves and finalizes.
"""

import uuid

import pytest
from langgraph.types import Command

from agent.graph import build_graph, postgres_checkpointer, thread
from app.config import get_settings
from tests.unit.test_agent_graph import FACTCHECK_JSON, START, Script, make


async def test_worker_killed_then_another_worker_resumes_from_postgres():
    url = get_settings().database_url
    article_id = f"art_{uuid.uuid4().hex[:8]}"       # new thread each run: no old checkpoint
    crash = {"on": True}

    def fact_check_answer():
        if crash["on"]:
            raise RuntimeError("worker killed")
        return FACTCHECK_JSON

    script = Script(fact_check=fact_check_answer)
    _, ctx, script, finalized = make(script)
    start = {**START, "article_id": article_id}

    # worker 1: dies during fact_check
    async with postgres_checkpointer(url) as saver:
        graph = build_graph(saver)
        with pytest.raises(RuntimeError):
            await graph.ainvoke(start, thread(article_id), context=ctx)

    # worker 2 (new connection, new graph): continues, does not redo extract/research/write
    crash["on"] = False
    async with postgres_checkpointer(url) as saver:
        graph = build_graph(saver)
        assert (await graph.aget_state(thread(article_id))).next == ("fact_check",)
        result = await graph.ainvoke(None, thread(article_id), context=ctx)
        assert "__interrupt__" in result
    assert script.calls["extract"] == 1 and script.calls["write"] == 1

    # worker 3, "days later": the journalist approves
    async with postgres_checkpointer(url) as saver:
        graph = build_graph(saver)
        result = await graph.ainvoke(Command(resume={"action": "approve"}), thread(article_id),
                                     context=ctx)
    assert result["finalized"] is True
    assert finalized == [article_id]
    assert script.calls["write"] == 1
