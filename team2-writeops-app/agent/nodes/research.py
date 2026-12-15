"""Node 2 - research: find related news + editorial guidelines (handbook §12, §13.2, §14).

How it works (tool calling, max 4 tool calls):
    1. The fast model reads the facts and ASKS for searches: search_news("ELMED cable Tunisia").
       Writing its own short queries = "query rewriting" (better than searching the whole text).
    2. Our code validates the arguments and runs the search (Retriever: Qdrant in Step 9).
    3. The model sees the top 5 results of each search; it may ask again (max 4 calls), or stop.
    4. The judge (reranker), ONCE: the best 30 candidates of all searches are scored against
       the article's subject (title + main facts); we keep the best 6 news chunks
       (+ up to 2 guideline chunks), with their URL and chunk_id.
       Once per article, not once per search: the judge needs ~9 s for 30 chunks on CPU.

Qdrant down (or not configured) -> rag_unavailable=True, the article is still written, and the
fact-check marks claims "unverified" (T2-AC5). We never block the journalist.
"""

import json
import logging
from datetime import UTC, datetime, timedelta

from langgraph.runtime import Runtime

from agent.nodes import bullet, call_counter, new_calls
from agent.state import AgentContext, ArticleState
from agent.tools import TOOLS, run_tool

log = logging.getLogger("agent.research")
TOP_NEWS = 6
TOP_GUIDELINES = 2
CANDIDATES = 30      # given to the judge
SHOWN_TO_MODEL = 5   # results of one search the model reads
RAG_DOWN = "Related news search is unavailable: facts could not be checked against the news."


def _short(chunks: list[dict]) -> str:
    """What the model sees from a search: enough to decide if it needs another one."""
    return json.dumps([{"chunk_id": c["chunk_id"], "title": c.get("title", ""),
                        "text": c.get("text", "")[:300]} for c in chunks], ensure_ascii=False)


def _collect(found: dict[str, dict], chunks: list[dict], kind: str) -> None:
    """Keep each chunk once (found by 2 searches -> keep its best score)."""
    for c in chunks:
        old = found.get(c["chunk_id"])
        if old is None or c.get("score", 0) > old.get("score", 0):
            found[c["chunk_id"]] = {**c, "kind": kind}


def _subject(state: ArticleState) -> str:
    """What the judge compares the chunks with: the article's title + its main facts."""
    facts = " ".join(state.get("facts", [])[:3])
    return f"{state.get('title', '')}. {facts}"[:600]


async def research(state: ArticleState, runtime: Runtime[AgentContext]) -> dict:
    ctx = runtime.context
    start = call_counter(ctx)
    prompt = ctx.prompts.get("news-research", label=ctx.prompt_label)
    base = {"prompt_versions": {prompt.name: prompt.version}}
    if ctx.retriever is None:
        return base | {"retrieved_chunks": [], "rag_unavailable": True, "warnings": [RAG_DOWN]}

    language = state.get("language", "en")
    entities = ", ".join(e["name"] for e in state.get("entities", []))
    messages = prompt.compile(title=state.get("title", ""), facts=bullet(state.get("facts", [])),
                              entities=entities or "(none)", max_calls=ctx.max_tool_calls)
    found: dict[str, dict] = {}   # chunk_id -> chunk (a chunk found twice is kept once)
    tool_calls_done = 0
    try:
        while tool_calls_done < ctx.max_tool_calls:
            resp = await ctx.llm.generate("fast", messages, tools=TOOLS, tracker=ctx.tracker,
                                          max_tokens=prompt.config.get("max_tokens"))
            if not resp.tool_calls:
                break  # the model has enough
            messages.append({"role": "assistant", "content": resp.text or None, "tool_calls": [
                {"id": tc["id"], "type": "function",
                 "function": {"name": tc["name"], "arguments": json.dumps(tc["arguments"])}}
                for tc in resp.tool_calls]})
            for tc in resp.tool_calls:
                if tool_calls_done >= ctx.max_tool_calls:
                    content = "Tool call limit reached."
                else:
                    tool_calls_done += 1
                    try:
                        chunks = await run_tool(ctx.retriever, tc["name"], tc["arguments"],
                                                language=language)
                        kind = "guideline" if tc["name"] == "get_guideline" else "news"
                        _collect(found, chunks, kind)
                        content = _short(chunks[:SHOWN_TO_MODEL])
                    except ValueError as e:  # bad arguments: tell the model, it can fix them
                        content = f"Error: {e}"
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": content})
        if not found and tool_calls_done == 0:
            # the model did not search at all: one plain search with the title
            _collect(found, await ctx.retriever.search_news(
                state.get("title") or state["source_text"][:200], language=language,
                since=datetime.now(UTC) - timedelta(days=30)), "news")
        by_score = sorted(found.values(), key=lambda c: c.get("score", 0), reverse=True)
        news = [c for c in by_score if c["kind"] == "news"][:CANDIDATES]
        guides = [c for c in by_score if c["kind"] == "guideline"][:TOP_GUIDELINES]
        judge = getattr(ctx.retriever, "rerank", None)
        news = await judge(_subject(state), news, TOP_NEWS) if judge else news[:TOP_NEWS]
    except Exception as e:  # noqa: BLE001 - Qdrant down, timeout, ... -> continue without RAG
        log.warning("retrieval failed, continuing without RAG", extra={"error": str(e)})
        return base | {"retrieved_chunks": [], "rag_unavailable": True, "warnings": [RAG_DOWN],
                       "errors": [f"research: {type(e).__name__}: {e}"],
                       "llm_calls": new_calls(ctx, start, "research", state)}

    return base | {"retrieved_chunks": news + guides, "rag_unavailable": False,
                   "llm_calls": new_calls(ctx, start, "research", state)}
