"""Node 4 - fact_check: split the draft into claims and check each one (handbook §12, §13.1).

For each claim the fast model gives a verdict and the evidence it used:
    supported     evidence found: "source" (the press release) or a chunk id from the RAG
    unsupported   no evidence (possible hallucination)
    contradicted  a source says something else (red alert)
    unverified    we could not check (the RAG was down) - set by our code, not by the model

Our code does not blindly trust the model:
    - an evidence id that does not exist is removed (the model cannot invent a source),
    - "supported" without any real evidence becomes "unsupported".
Invalid JSON twice -> claims = [], warning "fact-check degraded" (never skipped silently).
"""

from typing import Literal

from langgraph.runtime import Runtime
from pydantic import BaseModel

from agent.llm import DegradedOutput
from agent.nodes import call_counter, format_chunks, new_calls
from agent.state import AgentContext, ArticleState, Claim


class ClaimCheck(BaseModel):
    claim: str
    verdict: Literal["supported", "unsupported", "contradicted"]
    evidence_ids: list[str] = []


class FactCheckResult(BaseModel):
    claims: list[ClaimCheck]


def clean_claims(result: FactCheckResult, known_ids: set[str], rag_unavailable: bool) -> list[Claim]:
    claims: list[Claim] = []
    for c in result.claims:
        evidence = [e for e in c.evidence_ids if e in known_ids]
        verdict = c.verdict
        if verdict == "supported" and not evidence:
            verdict = "unsupported"
        if verdict == "unsupported" and rag_unavailable:
            verdict = "unverified"  # not proven wrong: we just could not check the news
        claims.append({"text": c.claim, "verdict": verdict, "evidence_ids": evidence})
    return claims


async def fact_check(state: ArticleState, runtime: Runtime[AgentContext]) -> dict:
    ctx = runtime.context
    start = call_counter(ctx)
    prompt = ctx.prompts.get("fact-checker", label=ctx.prompt_label)
    news = [c for c in state.get("retrieved_chunks", []) if c.get("kind") != "guideline"]
    rag_down = state.get("rag_unavailable", False)
    messages = prompt.compile(source=state["source_text"], context=format_chunks(news),
                              draft=state.get("draft", ""))
    update: dict = {"prompt_versions": {prompt.name: prompt.version}}
    try:
        result = await ctx.llm.structured("fast", messages, FactCheckResult,
                                          max_tokens=prompt.config.get("max_tokens"),
                                          tracker=ctx.tracker)
        known = {"source"} | {c["chunk_id"] for c in news}
        claims = clean_claims(result, known, rag_down)
        update["claims"] = claims
        bad = [c for c in claims if c["verdict"] in ("unsupported", "contradicted")]
        if bad:
            update["warnings"] = [f"{len(bad)} claim(s) not supported by the sources: please check."]
    except DegradedOutput as e:
        update |= {"claims": [],
                   "warnings": ["Fact-check degraded: the claims were NOT verified."],
                   "errors": [f"fact_check: {e}"]}
    return update | {"llm_calls": new_calls(ctx, start, "fact_check", state)}
