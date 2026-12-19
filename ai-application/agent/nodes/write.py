"""Node 3 - write: the big model writes the article from the facts + related news (handbook §12.3).

The text is streamed word by word: each word goes to ctx.on_token (Step 10: Redis -> browser,
first word on screen in < 5 s). The full text is saved in the state as `draft`.

When editorial (or the journalist) found issues, they are in `editorial_issues` and the prompt
asks the model to fix them: that is the correction loop.
"""

from langgraph.runtime import Runtime

from agent.nodes import bullet, call_counter, format_chunks, new_calls
from agent.state import AgentContext, ArticleState


async def write(state: ArticleState, runtime: Runtime[AgentContext]) -> dict:
    ctx = runtime.context
    start = call_counter(ctx)
    prompt = ctx.prompts.get("article-writer", label=ctx.prompt_label)
    news = [c for c in state.get("retrieved_chunks", []) if c.get("kind") != "guideline"]
    guides = [c for c in state.get("retrieved_chunks", []) if c.get("kind") == "guideline"]
    messages = prompt.compile(
        facts=bullet(state.get("facts", [])),
        context=format_chunks(news),
        guidelines=format_chunks(guides) if guides else "(none)",
        target_length=state.get("target_length_words", 600),
        editorial_issues=bullet(state.get("editorial_issues", [])),
    )
    words: list[str] = []
    async for token in ctx.llm.stream("writer", messages, tracker=ctx.tracker,
                                      max_tokens=prompt.config.get("max_tokens")):
        words.append(token)
        if ctx.on_token:
            await ctx.on_token(token)
    return {
        "draft": "".join(words).strip(),
        "revision_count": state.get("revision_count", 0) + 1,
        "human_decision": None,
        "prompt_versions": {prompt.name: prompt.version},
        "llm_calls": new_calls(ctx, start, "write", state),
    }
