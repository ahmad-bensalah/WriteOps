"""Step 7 - the LangGraph agent, with a fake LLM and a fake retriever (no key, no network).

The fake LLM answers by node: it looks at the system prompt to know who is calling.
The checkpointer is in memory here; tests/integration/test_agent_checkpoint.py uses Postgres.
"""

import json

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from agent.graph import build_graph, thread
from agent.llm import new_tracker
from agent.llm.fake import FakeLLM
from agent.prompts_client import PromptClient
from agent.state import AgentContext
from app.config import PROJECT_ROOT

SOURCE = ("Tunisia and Italy signed a EUR 200 million agreement on 3 December 2026 to build "
          "the ELMED undersea power cable, with a capacity of 600 MW.")
DRAFT = ("Tunisia and Italy sign EUR 200 million deal for ELMED power cable\n\n"
         "Tunisia and Italy signed a EUR 200 million agreement to build the ELMED undersea cable. "
         "The cable will carry 600 MW between the two countries.")
DRAFT_WORDS = len(DRAFT.split())
CHUNKS = [
    {"chunk_id": "c_1", "doc_id": "d1", "url": "https://news.example/elmed", "title": "ELMED cable",
     "text": "The ELMED interconnector between Tunisia and Italy will carry 600 MW.", "score": 0.9},
    {"chunk_id": "c_2", "doc_id": "d2", "url": "https://news.example/eu", "title": "EU funding",
     "text": "The EU supports the Tunisia-Italy cable.", "score": 0.7},
]

EXTRACT_JSON = json.dumps({"facts": ["Tunisia and Italy signed a EUR 200 million agreement.",
                                     "The ELMED cable capacity is 600 MW."],
                           "entities": [{"name": "Tunisia", "type": "country"},
                                        {"name": "Italy", "type": "country"}]})
FACTCHECK_JSON = json.dumps({"claims": [
    {"claim": "Tunisia and Italy signed a EUR 200 million agreement", "verdict": "supported",
     "evidence_ids": ["source"]},
    {"claim": "The cable will carry 600 MW", "verdict": "supported",
     "evidence_ids": ["source", "c_1"]},
]})


def who(messages) -> str:
    system = messages[0]["content"]
    for marker, node in (("extract facts", "extract"), ("background research", "research"),
                         ("fact-checker", "fact_check"), ("copy editor", "editorial"),
                         ("news writer", "write")):
        if marker in system:
            return node
    raise AssertionError(f"unknown prompt: {system[:80]}")


class Script:
    """Answers per node; every answer can be changed by a test. Counts calls per node."""

    def __init__(self, **overrides):
        self.calls: dict[str, int] = {}
        self.answers = {"extract": EXTRACT_JSON, "write": DRAFT, "fact_check": FACTCHECK_JSON,
                        "editorial": '{"issues": []}', **overrides}
        self.searches = [{"name": "search_news", "arguments": {"query": "ELMED Tunisia Italy"}},
                         {"name": "get_guideline", "arguments": {"topic": "numbers"}}]

    def __call__(self, role, messages, tools):
        node = who(messages)
        self.calls[node] = self.calls.get(node, 0) + 1
        if node == "research":
            already = any(m["role"] == "tool" for m in messages)
            if already:
                return "done", []
            return "", [{"id": f"t{i}", **c} for i, c in enumerate(self.searches)]
        answer = self.answers[node]
        return answer() if callable(answer) else answer


class FakeRetriever:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.queries: list[str] = []

    async def search_news(self, query, *, language, since, limit=6):
        if self.fail:
            raise ConnectionError("qdrant is down")
        self.queries.append(query)
        return CHUNKS

    async def get_guideline(self, topic, *, limit=2):
        if self.fail:
            raise ConnectionError("qdrant is down")
        return [{"chunk_id": "g_1", "title": "Numbers", "text": "Never round numbers.", "score": 1}]


def make(script=None, retriever="ok", **ctx_args):
    script = script or Script()
    if retriever == "ok":
        retriever = FakeRetriever()
    finalized = []

    async def on_finalize(state):
        finalized.append(state["article_id"])

    ctx = AgentContext(llm=FakeLLM(responder=script), prompts=PromptClient(PROJECT_ROOT / "prompts"),
                       retriever=retriever, tracker=new_tracker(), on_finalize=on_finalize,
                       **ctx_args)
    return build_graph(InMemorySaver()), ctx, script, finalized


START = {"article_id": "art_1", "execution_id": "exe_1", "title": "Tunisia-Italy cable deal",
         "source_text": SOURCE, "language": "en", "target_length_words": DRAFT_WORDS}


async def test_full_run_stops_at_human_review():
    graph, ctx, _script, finalized = make()
    result = await graph.ainvoke(START, thread("art_1"), context=ctx)

    assert "__interrupt__" in result                      # paused, waiting for the journalist
    state = await graph.aget_state(thread("art_1"))
    assert state.next == ("human_review",)
    assert result["facts"][1] == "The ELMED cable capacity is 600 MW."
    assert [c["chunk_id"] for c in result["retrieved_chunks"]] == ["c_1", "c_2", "g_1"]
    assert result["retrieved_chunks"][0]["url"] == "https://news.example/elmed"
    assert result["draft"] == DRAFT
    assert [c["verdict"] for c in result["claims"]] == ["supported", "supported"]
    assert result["claims"][1]["evidence_ids"] == ["source", "c_1"]
    assert result["prompt_versions"] == {"article-extract": 1, "news-research": 1,
                                         "article-writer": 1, "fact-checker": 1,
                                         "editorial-review": 1}
    assert {c["node"] for c in result["llm_calls"]} == {"extract", "research", "write",
                                                         "fact_check", "editorial"}
    assert finalized == []


async def test_approve_resumes_and_finalizes():
    graph, ctx, script, finalized = make()
    await graph.ainvoke(START, thread("art_1"), context=ctx)
    result = await graph.ainvoke(Command(resume={"action": "approve"}), thread("art_1"),
                                 context=ctx)
    assert result["finalized"] is True
    assert result["human_decision"] == "approve"
    assert finalized == ["art_1"]
    assert script.calls["write"] == 1                     # nothing was redone


async def test_regenerate_rewrites_with_the_journalists_instructions():
    graph, ctx, script, finalized = make()
    await graph.ainvoke(START, thread("art_1"), context=ctx)
    result = await graph.ainvoke(
        Command(resume={"action": "regenerate", "instructions": "Add the date of signing."}),
        thread("art_1"), context=ctx)
    assert "__interrupt__" in result                      # back to review with a new draft
    assert script.calls["write"] == 2
    writer_prompt = [m for m in ctx.llm.received if who(m) == "write"][-1][-1]["content"]
    assert "Journalist: Add the date of signing." in writer_prompt
    assert finalized == []


async def test_editorial_loop_stops_after_max_revisions():
    script = Script(editorial='{"issues": ["Headline is too long."]}')  # never satisfied
    graph, ctx, script, _ = make(script)
    result = await graph.ainvoke(START, thread("art_1"), context=ctx)
    assert "__interrupt__" in result
    assert script.calls["write"] == 2                     # 1 draft + 1 correction, then human
    assert result["revision_count"] == 2
    assert result["editorial_issues"] == ["Headline is too long."]


async def test_length_check_is_done_by_code():
    graph, ctx, _script, _ = make()
    result = await graph.ainvoke({**START, "target_length_words": 600}, thread("art_1"),
                                 context=ctx)
    assert any("target is about 600 words" in i for i in result["editorial_issues"])


async def test_qdrant_down_gives_unverified_claims():
    script = Script(fact_check=json.dumps({"claims": [
        {"claim": "Tunisia and Italy signed a deal", "verdict": "supported", "evidence_ids": ["source"]},
        {"claim": "It is the largest cable in Africa", "verdict": "unsupported", "evidence_ids": []},
    ]}))
    graph, ctx, script, _ = make(script, retriever=FakeRetriever(fail=True))
    result = await graph.ainvoke(START, thread("art_1"), context=ctx)
    assert result["rag_unavailable"] is True
    assert result["retrieved_chunks"] == []
    assert [c["verdict"] for c in result["claims"]] == ["supported", "unverified"]
    assert any("unavailable" in w for w in result["warnings"])
    assert "__interrupt__" in result                      # the article is still written


async def test_no_retriever_configured_also_works():
    graph, ctx, _script, _ = make(retriever=None)
    result = await graph.ainvoke(START, thread("art_1"), context=ctx)
    assert result["rag_unavailable"] is True
    assert result["draft"] == DRAFT


async def test_invented_evidence_is_removed():
    script = Script(fact_check=json.dumps({"claims": [
        {"claim": "The cable costs EUR 1 billion", "verdict": "supported", "evidence_ids": ["c_99"]},
        {"claim": "The capacity is 500 MW", "verdict": "contradicted", "evidence_ids": ["c_1"]},
    ]}))
    graph, ctx, script, _ = make(script)
    result = await graph.ainvoke(START, thread("art_1"), context=ctx)
    assert result["claims"][0] == {"text": "The cable costs EUR 1 billion",
                                   "verdict": "unsupported", "evidence_ids": []}
    assert result["claims"][1]["verdict"] == "contradicted"
    assert any("2 claim(s) not supported" in w for w in result["warnings"])


async def test_fact_check_degraded_is_never_silent():
    graph, ctx, script, _ = make(Script(fact_check="sorry, I cannot do that"))
    result = await graph.ainvoke(START, thread("art_1"), context=ctx)
    assert result["claims"] == []
    assert "Fact-check degraded: the claims were NOT verified." in result["warnings"]
    assert script.calls["fact_check"] == 2                # 1 try + 1 repair


async def test_research_makes_at_most_4_tool_calls():
    script = Script()
    script.searches = [{"name": "search_news", "arguments": {"query": f"query {i}"}}
                       for i in range(6)]
    retriever = FakeRetriever()
    graph, ctx, script, _ = make(script, retriever=retriever)
    await graph.ainvoke(START, thread("art_1"), context=ctx)
    assert retriever.queries == ["query 0", "query 1", "query 2", "query 3"]


async def test_bad_tool_arguments_are_refused():
    script = Script()
    script.searches = [{"name": "search_news", "arguments": {"query": ""}},   # too short
                       {"name": "delete_everything", "arguments": {}}]
    retriever = FakeRetriever()
    graph, ctx, script, _ = make(script, retriever=retriever)
    result = await graph.ainvoke(START, thread("art_1"), context=ctx)
    assert retriever.queries == []                        # nothing was run
    research_msgs = [m for m in ctx.llm.received if who(m) == "research"][-1]
    tool_answers = [m["content"] for m in research_msgs if m["role"] == "tool"]
    assert all(a.startswith("Error:") for a in tool_answers)
    assert result["rag_unavailable"] is False


async def test_crash_then_resume_does_not_redo_finished_steps():
    """T2-AC2 in memory: the run dies in fact_check; the next run continues from there."""
    crash = {"on": True}

    def fact_check_answer():
        if crash["on"]:
            raise RuntimeError("worker killed")
        return FACTCHECK_JSON

    graph, ctx, script, _ = make(Script(fact_check=fact_check_answer))
    with pytest.raises(RuntimeError, match="worker killed"):
        await graph.ainvoke(START, thread("art_1"), context=ctx)
    state = await graph.aget_state(thread("art_1"))
    assert state.next == ("fact_check",)                  # extract, research, write are saved

    crash["on"] = False
    result = await graph.ainvoke(None, thread("art_1"), context=ctx)  # None = continue
    assert "__interrupt__" in result
    assert script.calls == {"extract": 1, "research": 2, "write": 1, "fact_check": 2,
                            "editorial": 1}


async def test_unknown_review_action_is_refused():
    graph, ctx, _script, _ = make()
    await graph.ainvoke(START, thread("art_1"), context=ctx)
    with pytest.raises(ValueError, match="unknown review action"):
        await graph.ainvoke(Command(resume={"action": "publish_now"}), thread("art_1"),
                            context=ctx)
