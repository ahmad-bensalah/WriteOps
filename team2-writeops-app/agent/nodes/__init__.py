"""The agent's nodes (handbook §12). Each node:
    - reads the state,
    - uses the tools in runtime.context (AgentContext: llm, prompts, retriever, ...),
    - returns ONLY the keys it changes (a partial update).
"""

from dataclasses import asdict

from agent.state import AgentContext


def call_counter(ctx: AgentContext) -> int:
    """Remember how many LLM calls were made before the node starts."""
    return len(ctx.tracker.calls) if ctx.tracker else 0


def new_calls(ctx: AgentContext, since: int, node: str, state: dict) -> list[dict]:
    """The LLM calls made by this node (model, tokens, cost, fallback), for the executions table.

    Saved in the state (so in the checkpoint): after a crash, the worker still knows what the
    finished nodes cost. Tagged with execution_id: a regeneration is a new execution.
    """
    if not ctx.tracker:
        return []
    return [{"node": node, "execution_id": state.get("execution_id"), **asdict(c)}
            for c in ctx.tracker.calls[since:]]


def format_chunks(chunks: list[dict]) -> str:
    """Retrieved chunks as text for a prompt. The [chunk_id] lets the LLM cite its evidence."""
    if not chunks:
        return "(no related news found)"
    lines = []
    for c in chunks:
        meta = ", ".join(x for x in (c.get("url"), c.get("published_at")) if x)
        lines.append(f"[{c['chunk_id']}] ({meta}) {c.get('title', '')}\n{c.get('text', '')}")
    return "\n\n".join(lines)


def bullet(items: list[str]) -> str:
    return "\n".join(f"- {x}" for x in items) if items else "(none)"
