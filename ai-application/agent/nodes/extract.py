"""Node 1 - extract: pull the facts and entities out of the press release (fast model, JSON).

Sara's press release -> facts: ["Tunisia and Italy signed a EUR 200 million deal", ...]
                        entities: [{"name": "Tunisia", "type": "country"}, ...]
"""

from typing import Literal

from langgraph.runtime import Runtime
from pydantic import BaseModel, Field

from agent.llm import DegradedOutput
from agent.nodes import call_counter, new_calls
from agent.state import AgentContext, ArticleState


class Entity(BaseModel):
    name: str
    type: Literal["person", "organization", "country", "place", "date", "amount", "other"] = "other"


class ExtractResult(BaseModel):
    facts: list[str] = Field(description="Short, self-contained facts. Keep every number exactly.")
    entities: list[Entity] = []


async def extract(state: ArticleState, runtime: Runtime[AgentContext]) -> dict:
    ctx = runtime.context
    start = call_counter(ctx)
    prompt = ctx.prompts.get("article-extract", label=ctx.prompt_label)
    messages = prompt.compile(title=state.get("title", ""), source=state["source_text"])
    update: dict = {"prompt_versions": {prompt.name: prompt.version}}
    try:
        result = await ctx.llm.structured("fast", messages, ExtractResult,
                                          max_tokens=prompt.config.get("max_tokens"),
                                          tracker=ctx.tracker)
        update |= {"facts": result.facts, "entities": [e.model_dump() for e in result.entities]}
    except DegradedOutput as e:
        # never stop the article for this: write from the full press release instead
        update |= {"facts": [state["source_text"]], "entities": [],
                   "warnings": ["Fact extraction failed: the draft uses the full press release."],
                   "errors": [f"extract: {e}"]}
    return update | {"llm_calls": new_calls(ctx, start, "extract", state)}
