"""Step 8 integration checks: the agent worker with the REAL database and Postgres checkpoints.

Needs: make dev-up && make migrate && make seed-users
The events are the real ones the API wrote to the outbox; we give them to worker.handle()
(exactly what the Kafka loop does after reading a message). The LLM and Qdrant are fakes.
tests/integration/test_worker_kafka.py checks the Kafka loop itself.
"""

import pytest
from sqlalchemy import delete, select

from agent.graph import build_graph, postgres_checkpointer
from agent.llm.fake import FakeLLM
from agent.prompts_client import PromptClient
from agent.worker import AgentWorker
from app.config import PROJECT_ROOT, get_settings
from app.db import SessionLocal
from app.models import Article, ArticleVersion, Execution, FactCheck, Feedback, Outbox
from tests.integration.test_articles import PRESS_RELEASE, client_for, created, submit
from tests.unit.test_agent_graph import DRAFT, FACTCHECK_JSON, FakeRetriever, who
from tests.unit.test_agent_graph import Script as _Script

# a fake draft as long as the press release asks (else editorial asks for a rewrite)
FILLER = " The project was presented to the press in Tunis." * 60
LONG_DRAFT = (DRAFT + FILLER)
LONG_DRAFT = " ".join(LONG_DRAFT.split(" ")[:PRESS_RELEASE["target_length_words"]])


def Script(**answers) -> _Script:  # same name as the unit-test Script, on purpose
    return _Script(**{"write": LONG_DRAFT, **answers})


@pytest.fixture(scope="module", autouse=True)
async def cleanup():
    yield
    async with SessionLocal() as db:
        execs = select(Execution.execution_id).where(Execution.article_id.in_(created))
        await db.execute(delete(FactCheck).where(FactCheck.execution_id.in_(execs)))
        for model, col in ((Execution, Execution.article_id), (Outbox, Outbox.message_key),
                           (Feedback, Feedback.article_id),
                           (ArticleVersion, ArticleVersion.article_id),
                           (Article, Article.article_id)):
            await db.execute(delete(model).where(col.in_(created)))
        await db.commit()


@pytest.fixture
async def saver():
    async with postgres_checkpointer(get_settings().database_url) as s:
        yield s


def worker_for(saver, script: Script, **llm_args) -> AgentWorker:
    return AgentWorker(build_graph(saver), llm=FakeLLM(responder=script, **llm_args),
                       prompts=PromptClient(PROJECT_ROOT / "prompts"),
                       retriever_factory=FakeRetriever)


async def last_event(article_id: str, event_type: str) -> dict:
    async with SessionLocal() as db:
        rows = await db.execute(select(Outbox.envelope).where(
            Outbox.message_key == article_id, Outbox.event_type == event_type)
            .order_by(Outbox.created_at.desc()).limit(1))
        return rows.scalar_one()


async def event_types(article_id: str) -> list[str]:
    async with SessionLocal() as db:
        rows = await db.execute(select(Outbox.event_type).where(Outbox.message_key == article_id)
                                .order_by(Outbox.created_at))
        return list(rows.scalars())


async def article(article_id: str) -> Article:
    async with SessionLocal() as db:
        return await db.get(Article, article_id)


async def execution(execution_id: str) -> Execution:
    async with SessionLocal() as db:
        return await db.get(Execution, execution_id)


async def new_article() -> str:
    sara = await client_for("sara@writeops.dev")
    return (await submit(sara))["article_id"]


async def run_press_release(worker: AgentWorker, article_id: str) -> str:
    return await worker.handle("press-release.received",
                               await last_event(article_id, "press-release.received"))


# --------------------------------------------------------------------------------------------
async def test_press_release_becomes_a_draft(saver):
    article_id = await new_article()
    script = Script()
    outcome = await run_press_release(worker_for(saver, script), article_id)

    assert outcome == "draft_ready"
    a = await article(article_id)
    assert a.status == "DRAFT_READY"
    async with SessionLocal() as db:
        versions = (await db.execute(select(ArticleVersion).where(
            ArticleVersion.article_id == article_id))).scalars().all()
        claims = (await db.execute(select(FactCheck).where(
            FactCheck.execution_id == a.current_execution_id))).scalars().all()
    assert [(v.kind, v.body) for v in versions] == [("generated", LONG_DRAFT)]
    assert sorted(c.verdict for c in claims) == ["supported", "supported"]
    e = await execution(a.current_execution_id)
    assert e.status == "awaiting_review"
    assert e.prompt_version == "article-writer:1"
    assert e.model_name == "fake/writer"
    assert e.input_tokens > 0 and e.output_tokens > 0
    assert await event_types(article_id) == ["press-release.received", "article.generated",
                                             "agent.execution.completed"]
    generated = (await last_event(article_id, "article.generated"))["payload"]
    assert generated["fact_check_summary"] == {"supported": 2}
    completed = (await last_event(article_id, "agent.execution.completed"))["payload"]
    assert completed["status"] == "awaiting_review"
    assert completed["nodes"] == ["extract", "research", "write", "fact_check", "editorial"]


async def test_same_message_twice_does_nothing(saver):
    article_id = await new_article()
    script = Script()
    worker = worker_for(saver, script)
    await run_press_release(worker, article_id)
    calls = dict(script.calls)
    assert (await run_press_release(worker, article_id)).startswith("skip")
    assert script.calls == calls                          # no LLM call
    assert (await event_types(article_id)).count("article.generated") == 1


async def test_event_from_another_source_is_skipped(saver):
    article_id = await new_article()
    envelope = {**await last_event(article_id, "press-release.received"), "source": "team1-feeds"}
    outcome = await worker_for(saver, Script()).handle("press-release.received", envelope)
    assert outcome == "skip: not from writeops-api"
    assert (await article(article_id)).status == "QUEUED"


class WorkerKilled(BaseException):
    """Like `kill -9`: not an error the worker can catch, the process just stops."""


async def test_worker_killed_mid_run_resumes_without_redoing_nodes(saver):
    """T2-AC2: the worker dies during fact_check; Kafka delivers the message again."""
    article_id = await new_article()
    alive = {"yes": False}

    def fact_check():
        if not alive["yes"]:
            raise WorkerKilled
        return FACTCHECK_JSON

    script = Script(fact_check=fact_check)
    with pytest.raises(WorkerKilled):
        await run_press_release(worker_for(saver, script), article_id)
    assert (await article(article_id)).status == "GENERATING"   # offset not committed

    alive["yes"] = True                                          # a new worker starts
    outcome = await run_press_release(worker_for(saver, script), article_id)
    assert outcome == "draft_ready"
    assert script.calls["extract"] == 1 and script.calls["write"] == 1   # not redone
    assert (await article(article_id)).status == "DRAFT_READY"


async def test_failed_node_then_retry_continues_from_the_failed_node(saver):
    article_id = await new_article()
    broken = {"yes": True}

    def fact_check():
        if broken["yes"]:
            raise RuntimeError("all 3 providers are down")
        return FACTCHECK_JSON

    script = Script(fact_check=fact_check)
    assert await run_press_release(worker_for(saver, script), article_id) == "failed"
    a = await article(article_id)
    assert a.status == "FAILED"
    e = await execution(a.current_execution_id)
    assert e.status == "failed" and "all 3 providers are down" in e.error
    failed = (await last_event(article_id, "agent.execution.completed"))["payload"]
    assert failed["status"] == "failed"

    broken["yes"] = False
    sara = await client_for("sara@writeops.dev")
    r = await sara.post(f"/api/v1/articles/{article_id}/retry")
    assert r.status_code == 202, r.text
    assert await run_press_release(worker_for(saver, script), article_id) == "draft_ready"
    assert script.calls["extract"] == 1 and script.calls["write"] == 1


async def test_budget_exceeded_stops_the_run(saver):
    article_id = await new_article()
    script = Script()
    outcome = await run_press_release(worker_for(saver, script, cost_per_call=0.3), article_id)
    assert outcome == "budget_exceeded"
    a = await article(article_id)
    assert a.status == "FAILED"
    assert (await execution(a.current_execution_id)).status == "budget_exceeded"


async def test_editor_approves_then_the_graph_finalizes(saver):
    article_id = await new_article()
    script = Script()
    worker = worker_for(saver, script)
    await run_press_release(worker, article_id)
    sara = await client_for("sara@writeops.dev")
    karim = await client_for("karim@writeops.dev")
    await sara.get(f"/api/v1/articles/{article_id}")           # the owner opens it: IN_REVIEW
    r = await karim.post(f"/api/v1/articles/{article_id}/review", json={"decision": "approve"})
    assert r.status_code == 200, r.text

    outcome = await worker.handle("article.reviewed", await last_event(article_id,
                                                                       "article.reviewed"))
    assert outcome == "completed"
    a = await article(article_id)
    e = await execution(a.current_execution_id)
    assert e.status == "completed" and e.finished_at is not None
    done = (await last_event(article_id, "agent.execution.completed"))["payload"]
    assert done["status"] == "completed"
    assert script.calls["write"] == 1                          # nothing was redone

    r = await karim.post(f"/api/v1/articles/{article_id}/publish")
    assert r.status_code == 200, r.text
    published = (await last_event(article_id, "article.published"))["payload"]
    assert published["prompt_version"] == "article-writer:1"   # from the executions table
    # the approval delivered twice -> nothing more
    assert (await worker.handle("article.reviewed", await last_event(
        article_id, "article.reviewed"))).startswith("skip")


async def test_regenerate_gives_a_new_draft_in_a_new_execution(saver):
    article_id = await new_article()
    script = Script()
    worker = worker_for(saver, script)
    await run_press_release(worker, article_id)
    first_exe = (await article(article_id)).current_execution_id

    sara = await client_for("sara@writeops.dev")
    r = await sara.post(f"/api/v1/articles/{article_id}/regenerate",
                        json={"instructions": "Add the date of signing."})
    assert r.status_code == 202, r.text
    a = await article(article_id)
    assert a.status == "QUEUED" and a.current_execution_id != first_exe

    outcome = await worker.handle("article.regeneration-requested",
                                  await last_event(article_id, "article.regeneration-requested"))
    assert outcome == "draft_ready"
    assert script.calls["write"] == 2 and script.calls["extract"] == 1
    writer_prompt = [m for m in worker.llm.received if who(m) == "write"][-1][-1]["content"]
    assert "Journalist: Add the date of signing." in writer_prompt
    a = await article(article_id)
    assert a.status == "DRAFT_READY"
    assert (await execution(first_exe)).status == "awaiting_review"
    assert (await execution(a.current_execution_id)).status == "awaiting_review"
    assert (await event_types(article_id)).count("article.generated") == 2
    # the first press release, delivered again now, belongs to an old execution
    assert (await run_press_release(worker, article_id)).startswith("skip")


async def test_regenerate_rules():
    article_id = await new_article()                            # still QUEUED
    sara = await client_for("sara@writeops.dev")
    karim = await client_for("karim@writeops.dev")
    r = await sara.post(f"/api/v1/articles/{article_id}/regenerate")
    assert r.status_code == 409                                 # no draft yet
    r = await karim.post(f"/api/v1/articles/{article_id}/regenerate")
    assert r.status_code == 403                                 # not the owner
