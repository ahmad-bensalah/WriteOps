"""Node 5 - editorial: check style, length, tone, structure (handbook §12).

Two kinds of checks:
    1. our code (always works, free): empty draft, length far from the target (more than 25 % off)
    2. the fast model, with the newsroom style rules in the prompt
The issues go to `editorial_issues`. The graph then decides (graph.route_after_editorial):
    issues and fewer than 2 writes  -> back to write, which fixes them
    otherwise                       -> human_review
"""

from langgraph.runtime import Runtime
from pydantic import BaseModel

from agent.llm import DegradedOutput
from agent.nodes import call_counter, new_calls
from agent.state import AgentContext, ArticleState

LENGTH_TOLERANCE = 0.25


class EditorialResult(BaseModel):
    issues: list[str] = []


def length_issues(draft: str, target: int) -> list[str]:
    words = len(draft.split())
    if words == 0:
        return ["The draft is empty."]
    if abs(words - target) > target * LENGTH_TOLERANCE:
        return [f"Length is {words} words; the target is about {target} words."]
    return []


async def editorial(state: ArticleState, runtime: Runtime[AgentContext]) -> dict:
    ctx = runtime.context
    start = call_counter(ctx)
    draft = state.get("draft", "")
    target = state.get("target_length_words", 600)
    issues = length_issues(draft, target)
    prompt = ctx.prompts.get("editorial-review", label=ctx.prompt_label)
    update: dict = {"prompt_versions": {prompt.name: prompt.version}}
    if draft:
        messages = prompt.compile(draft=draft, target_length=target)
        try:
            result = await ctx.llm.structured("fast", messages, EditorialResult,
                                              max_tokens=prompt.config.get("max_tokens"),
                                              tracker=ctx.tracker)
            issues += [i for i in result.issues if i.strip()]
        except DegradedOutput as e:
            update |= {"warnings": ["Editorial check degraded: only the length was checked."],
                       "errors": [f"editorial: {e}"]}
    return update | {"editorial_issues": issues, "llm_calls": new_calls(ctx, start, "editorial", state)}
