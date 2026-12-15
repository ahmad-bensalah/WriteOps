"""Langfuse traces for the agent (Step 12, handbook §12.3, §24, T2-AC4).

What Team 3 sees in Langfuse for one agent run:

    trace  "article-generation"      id = execution_id, session = article_id, tags = [env, action]
     ├── span  "extract"              one span per LangGraph node (name = node name)
     │    └── generation "fast"       one per LLM call: model that answered, tokens, cost, latency,
     │                                prompt name + version (T2-AC4), fallback used
     ├── span  "research" ...
     └── span  "write"
          └── generation "writer"

- trace id = execution_id: Team 3 joins feedback / events (agent.execution.completed has
  langfuse_trace_id = execution_id) with the trace.
- session = article_id: a rewrite is a new execution (new trace) in the SAME session.
- Keys empty (LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY) = tracing off: every function below does
  nothing, the agent works the same. Langfuse down = the SDK drops the traces, the agent goes on.

Only this file imports langfuse.
"""

import contextvars
import functools
import logging
import re
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cache
from typing import Any

from app.config import get_settings

log = logging.getLogger("agent.tracing")

# the prompt the current node loaded (set by prompts_client.get, read by each generation)
_current_prompt: contextvars.ContextVar[Any] = contextvars.ContextVar("prompt", default=None)
HEX32 = re.compile(r"^[0-9a-f]{32}$")


@cache
def client():
    """The Langfuse client, or None when tracing is off (no keys)."""
    s = get_settings()
    if not (s.langfuse_public_key and s.langfuse_secret_key):
        log.info("Langfuse tracing off (no keys)")
        return None
    from langfuse import Langfuse

    log.info("Langfuse tracing on", extra={"host": s.langfuse_host})
    return Langfuse(public_key=s.langfuse_public_key, secret_key=s.langfuse_secret_key,
                    host=s.langfuse_host, environment=s.env)


def trace_id_for(execution_id: str) -> str:
    """Langfuse needs 32 lowercase hex characters. Our execution ids already are (uuid4().hex)."""
    if HEX32.match(execution_id or ""):
        return execution_id
    from langfuse import Langfuse
    return Langfuse.create_trace_id(seed=execution_id)


# --- 1. one trace per agent run -------------------------------------------------------------
@contextmanager
def run(execution_id: str, article_id: str, action: str):
    """Wrap one agent run (worker._run). Everything inside becomes part of this trace."""
    lf = client()
    if lf is None or not execution_id:
        yield
        return
    from langfuse import propagate_attributes

    with lf.start_as_current_observation(
        trace_context={"trace_id": trace_id_for(execution_id)}, name="article-generation",
        as_type="span", input={"action": action}, metadata={"article_id": article_id},
    ), propagate_attributes(session_id=article_id, trace_name="article-generation",
                            tags=[get_settings().env, action],
                            metadata={"article_id": article_id, "execution_id": execution_id}):
        yield


def flush() -> None:
    """Send what is still in memory (called when the worker stops)."""
    lf = client()
    if lf is not None:
        lf.flush()


# --- 2. one span per LangGraph node ----------------------------------------------------------
def traced_node(name: str, fn):
    """Wrap a node function in a span named after the node. functools.wraps keeps the signature,
    so LangGraph still passes `runtime` to the node."""

    @functools.wraps(fn)
    async def wrapper(*args, **kwargs):
        lf = client()
        if lf is None:
            return await fn(*args, **kwargs)
        from langgraph.errors import GraphInterrupt

        _current_prompt.set(None)
        cm = lf.start_as_current_observation(name=name, as_type="span")
        span = cm.__enter__()
        try:
            result = await fn(*args, **kwargs)
        except GraphInterrupt:
            # not an error: the graph pauses here for the editor (human_review)
            span.update(output={"paused": "waiting for human review"})
            cm.__exit__(None, None, None)
            raise
        except BaseException as e:
            cm.__exit__(type(e), e, e.__traceback__)
            raise
        prompt = _current_prompt.get()
        span.update(output={"keys": sorted(result or {})},
                    metadata=_prompt_meta(prompt) if prompt else None)
        cm.__exit__(None, None, None)
        return result

    return wrapper


def use_prompt(prompt) -> None:
    """Called by prompts_client.get(): the next LLM calls of this node used this prompt."""
    _current_prompt.set(prompt)


def _prompt_meta(prompt) -> dict:
    return {"prompt_name": prompt.name, "prompt_version": prompt.version, "prompt_label": prompt.label}


# --- 3. one generation per LLM call ----------------------------------------------------------
@dataclass
class Generation:
    """Returned by start_generation(). done() / failed() close it. No-op when tracing is off."""
    obs: Any = None

    def done(self, output: str, call) -> None:
        if self.obs is None:
            return
        prompt = _current_prompt.get()
        meta = {"provider": call.provider, "fallback_used": call.fallback_used,
                "finish_reason": call.finish_reason, "latency_ms": call.latency_ms}
        if prompt:
            meta |= _prompt_meta(prompt)
        self.obs.update(
            output=output, model=call.model, metadata=meta,
            usage_details={"input": call.input_tokens, "output": call.output_tokens},
            cost_details={"total": call.cost_usd},
            # registry prompt (PROMPT_BACKEND=langfuse): Langfuse links the generation to that
            # exact prompt version, so Team 3 can compare versions in its UI
            **({"prompt": prompt.source} if prompt and prompt.source is not None else {}),
        )
        self.obs.end()

    def failed(self, error: BaseException) -> None:
        if self.obs is None:
            return
        self.obs.update(level="ERROR", status_message=f"{type(error).__name__}: {error}"[:500])
        self.obs.end()


def start_generation(role: str, messages: list[dict]) -> Generation:
    """Open a generation as a child of the current node span (called by the LLM provider)."""
    lf = client()
    if lf is None:
        return Generation()
    return Generation(lf.start_observation(name=role, as_type="generation", input=messages))
