"""Step 7 check: run the agent on a sample press release with the REAL free models.

    make agent-demo                       # extract -> research -> write -> fact_check -> editorial
                                          # then stops at human_review (state saved in Postgres)
    make agent-demo ARGS="--approve"      # same, then approve -> finalize

About 5-8 short LLM calls (free tiers). With the RAG (Step 9: make replay-news + make indexer
first), the agent searches Team 1's news in Qdrant and the fact-check can cite them.
RAG_ENABLED=false (or Qdrant stopped) -> written without news, claims "unverified".
Use LLM_PROVIDER=fake to run without any key.
"""

import argparse
import asyncio
import json
import sys
import textwrap
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langgraph.types import Command

from agent.graph import build_graph, postgres_checkpointer, thread
from agent.llm import get_llm, new_tracker
from agent.prompts_client import get_prompt_client
from agent.state import AgentContext
from agent.worker import default_retriever
from app.config import PROJECT_ROOT, get_settings

COLOR = {"supported": "\033[32m", "unsupported": "\033[33m", "contradicted": "\033[31m",
         "unverified": "\033[33m"}


def show(title: str, body: str) -> None:
    print(f"\n\033[1m=== {title} ===\033[0m\n{body}")


async def main(file: Path, approve: bool) -> None:
    sample = json.loads(file.read_text())
    article_id = f"demo_{uuid.uuid4().hex[:8]}"
    ctx = AgentContext(llm=get_llm(), prompts=get_prompt_client(), retriever=default_retriever(),
                       tracker=new_tracker())
    start = {"article_id": article_id, "execution_id": f"exe_{uuid.uuid4().hex[:8]}", **sample}

    async with postgres_checkpointer(get_settings().database_url) as saver:
        graph = build_graph(saver)
        result = await graph.ainvoke(start, thread(article_id), context=ctx)

        show("Facts (extract)", "\n".join(f"- {f}" for f in result.get("facts", [])))
        show("Related news (research)", "\n".join(
            f"[{c['chunk_id']}] {c.get('score', 0):6.2f}  {c.get('title', '')[:70]}  {c.get('url', '')}"
            for c in result.get("retrieved_chunks", [])) or "(none)")
        show("Draft (write)", textwrap.fill(result.get("draft", ""), 100, replace_whitespace=False))
        show("Claims (fact_check)", "\n".join(
            f"{COLOR[c['verdict']]}{c['verdict']:<13}\033[0m {c['text']}  {c['evidence_ids']}"
            for c in result.get("claims", [])) or "(none)")
        show("Editorial issues", "\n".join(result.get("editorial_issues", [])) or "(none)")
        show("Warnings", "\n".join(result.get("warnings", [])) or "(none)")
        show("LLM calls", "\n".join(
            f"{c['node']:<11} {c['model']:<45} in={c['input_tokens']:<5} out={c['output_tokens']:<5}"
            f" {c['latency_ms']} ms{'  (fallback)' if c['fallback_used'] else ''}"
            for c in result.get("llm_calls", [])))
        state = await graph.aget_state(thread(article_id))
        show("Graph", f"article_id={article_id}  writes={result.get('revision_count')}  "
                      f"paused before: {state.next}  cost=${ctx.tracker.cost_usd}")

        if approve:
            result = await graph.ainvoke(Command(resume={"action": "approve"}), thread(article_id),
                                         context=ctx)
            show("Approved", f"finalized={result.get('finalized')}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--file", type=Path, default=PROJECT_ROOT / "data/sample_press_release.json")
    parser.add_argument("--approve", action="store_true", help="approve after the pause")
    args = parser.parse_args()
    asyncio.run(main(args.file, args.approve))
