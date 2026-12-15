"""Node 6 - human_review and node 7 - finalize (handbook §12, §12.2).

human_review calls interrupt(): the graph STOPS here. LangGraph saves the whole state in Postgres
(thread_id = article_id) and the worker is free. Minutes or days later the journalist decides,
and the worker resumes the graph with:

    graph.ainvoke(Command(resume={"action": "approve"}), config, context=ctx)
    graph.ainvoke(Command(resume={"action": "regenerate", "instructions": "shorter"}), ...)

Note: on resume LangGraph runs human_review again from its first line, and this time
interrupt() returns the decision. So nothing before interrupt() may have side effects.
"""

from langgraph.runtime import Runtime
from langgraph.types import interrupt

from agent.state import AgentContext, ArticleState

ACTIONS = ("approve", "regenerate")


async def human_review(state: ArticleState) -> dict:
    decision = interrupt({
        "article_id": state["article_id"],
        "draft": state.get("draft", ""),
        "claims": state.get("claims", []),
        "warnings": state.get("warnings", []),
        "editorial_issues": state.get("editorial_issues", []),
    })
    action = (decision or {}).get("action")
    if action not in ACTIONS:
        raise ValueError(f"unknown review action {action!r} (expected one of {ACTIONS})")
    if action == "regenerate":
        # the journalist's instructions become the issues the writer must fix;
        # a new review round starts, so the correction loop counter starts again
        instructions = (decision.get("instructions") or "").strip()
        return {"human_decision": "regenerate", "revision_count": 0,
                "editorial_issues": [f"Journalist: {instructions}"] if instructions else []}
    return {"human_decision": "approve"}


async def finalize(state: ArticleState, runtime: Runtime[AgentContext]) -> dict:
    """Save the approved article + emit events. The work is done by the worker's callback
    (Step 8: database + outbox in one transaction), so the graph stays easy to test."""
    if runtime.context.on_finalize:
        await runtime.context.on_finalize(state)
    return {"finalized": True}
