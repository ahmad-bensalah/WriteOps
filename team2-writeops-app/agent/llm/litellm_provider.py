"""Real LLM provider: LiteLLM Router in front of Groq, OpenRouter and NVIDIA NIM (free models only).

Settings (.env):
    LLM_WRITER_MODELS=groq/openai/gpt-oss-120b,openrouter/...:free,nvidia_nim/...
    LLM_FAST_MODELS=groq/openai/gpt-oss-20b,openrouter/...:free,nvidia_nim/...

For each role the Router gets one "deployment" per model: writer-0, writer-1, writer-2.
A call goes to writer-0. If it fails it falls back to writer-1, then writer-2. Timeout 60 s.
    429 (rate limit)     -> NO retry (LLM_RATE_LIMIT_RETRIES=0): go to the next provider now.
                            Free tiers allow few tokens per minute (Groq gpt-oss-20b: 8,000);
                            waiting and retrying the same model cost minutes (Step 10 check),
                            the next provider answers in seconds.
    timeout / 5xx / other -> retry with backoff (max LLM_MAX_RETRIES), then the next provider.
A model that just failed is also skipped for a few seconds (LiteLLM "cooldown").

Free models only: an OpenRouter model must end in ":free" (else the app refuses to start),
and every model is priced $0, so cost stays 0 while tokens are still counted.
"""

import json
import logging
import time
from collections.abc import AsyncIterator

import litellm
from litellm import Router
from litellm.types.router import RetryPolicy

from agent import tracing
from agent.llm.provider import CostTracker, LLMCall, LLMProvider, LLMResponse, Message, Role
from app.config import Settings, get_settings

litellm.drop_params = True          # a model that does not accept e.g. temperature: drop it, no error
litellm.suppress_debug_info = True  # no "Give Feedback / Get Help" banners in the logs
litellm.telemetry = False           # LiteLLM sends nothing to its own servers
log = logging.getLogger("agent.llm")
logging.getLogger("LiteLLM").setLevel(logging.ERROR)  # hide "no cache price" warnings (free models)

ROLES: tuple[Role, ...] = ("writer", "fast")


def provider_of(model: str) -> str:
    return model.split("/", 1)[0]


def parse_chain(value: str) -> list[str]:
    return [m.strip() for m in value.split(",") if m.strip()]


def check_free_only(models: list[str]) -> None:
    """Refuse paid models. OpenRouter marks free models with ':free'."""
    paid = [m for m in models if provider_of(m) == "openrouter" and not m.endswith(":free")]
    if paid:
        raise ValueError(f"paid OpenRouter model(s) refused (free models only): {paid}")


def _api_key(settings: Settings, model: str) -> str:
    key = {"groq": settings.groq_api_key, "openrouter": settings.openrouter_api_key,
           "nvidia_nim": settings.nvidia_nim_api_key}.get(provider_of(model))
    if key is None:
        raise ValueError(f"unknown provider in {model!r} (use groq/, openrouter/ or nvidia_nim/)")
    return key


def build_router(settings: Settings) -> tuple[Router, dict[str, list[str]]]:
    chains = {"writer": parse_chain(settings.llm_writer_models),
              "fast": parse_chain(settings.llm_fast_models)}
    model_list, fallbacks = [], []
    for role, models in chains.items():
        if not models:
            raise ValueError(f"no model configured for role {role!r}")
        check_free_only(models)
        for i, model in enumerate(models):
            model_list.append({
                "model_name": f"{role}-{i}",
                "litellm_params": {
                    "model": model,
                    "api_key": _api_key(settings, model),
                    "timeout": settings.llm_timeout_seconds,
                    "input_cost_per_token": 0.0,   # free models
                    "output_cost_per_token": 0.0,
                },
            })
        if len(models) > 1:
            fallbacks.append({f"{role}-0": [f"{role}-{i}" for i in range(1, len(models))]})
    retries = settings.llm_max_retries
    policy = RetryPolicy(RateLimitErrorRetries=settings.llm_rate_limit_retries,  # 429: move on
                         TimeoutErrorRetries=retries, InternalServerErrorRetries=retries,
                         ServiceUnavailableErrorRetries=retries,
                         BadRequestErrorRetries=0, AuthenticationErrorRetries=0,  # retry = same
                         NotFoundErrorRetries=0, ContentPolicyViolationErrorRetries=0)  # error
    router = Router(model_list=model_list, fallbacks=fallbacks, num_retries=retries,
                    retry_policy=policy, timeout=settings.llm_timeout_seconds)
    return router, chains


class LiteLLMProvider(LLMProvider):
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.router, self.chains = build_router(self.settings)

    def _answered_by(self, role: str, response) -> str:
        """Which model of the chain really answered: LiteLLM puts it in litellm_model_name."""
        name = (getattr(response, "_hidden_params", None) or {}).get("litellm_model_name")
        return name if name in self.chains[role] else self.chains[role][0]

    def _call(self, role: str, response, started: float) -> LLMCall:
        model = self._answered_by(role, response)
        usage = getattr(response, "usage", None)
        hidden = getattr(response, "_hidden_params", None) or {}
        return LLMCall(
            role=role, model=model, provider=provider_of(model),
            input_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            output_tokens=getattr(usage, "completion_tokens", 0) or 0,
            cost_usd=float(hidden.get("response_cost") or 0.0),
            latency_ms=int((time.monotonic() - started) * 1000),
            fallback_used=model != self.chains[role][0],
            finish_reason=(response.choices[0].finish_reason or "") if response.choices else "",
        )

    async def generate(self, role: Role, messages: list[Message], *, tools=None, max_tokens=None,
                       temperature=None, tracker: CostTracker | None = None) -> LLMResponse:
        if tracker:
            tracker.check()
        kwargs = {"tools": tools} if tools else {}
        if max_tokens:
            kwargs["max_tokens"] = max_tokens
        if temperature is not None:
            kwargs["temperature"] = temperature
        started = time.monotonic()
        gen = tracing.start_generation(role, messages)   # Step 12: Langfuse (no-op when off)
        try:
            response = await self.router.acompletion(model=f"{role}-0", messages=messages, **kwargs)
        except Exception as e:
            gen.failed(e)
            raise
        call = self._call(role, response, started)
        if tracker:
            tracker.add(call)
        msg = response.choices[0].message
        gen.done(msg.content or (f"[{len(msg.tool_calls)} tool call(s)]" if msg.tool_calls else ""), call)
        if not msg.content and not msg.tool_calls and call.finish_reason == "length":
            # reasoning models think in hidden tokens first: a small max_tokens is used up
            # by the thinking and the visible answer stays empty
            log.warning("empty answer: max_tokens used up by reasoning",
                        extra={"model": call.model, "max_tokens": max_tokens})
        tool_calls = [{"id": tc.id, "name": tc.function.name,
                       "arguments": json.loads(tc.function.arguments or "{}")}
                      for tc in (msg.tool_calls or [])]
        return LLMResponse(text=msg.content or "", call=call, tool_calls=tool_calls)

    async def stream(self, role: Role, messages: list[Message], *, max_tokens=None,
                     tracker: CostTracker | None = None) -> AsyncIterator[str]:
        if tracker:
            tracker.check()
        started = time.monotonic()
        kwargs = {"max_tokens": max_tokens} if max_tokens else {}
        gen = tracing.start_generation(role, messages)   # Step 12: Langfuse (no-op when off)
        parts: list[str] = []
        try:
            response = await self.router.acompletion(model=f"{role}-0", messages=messages,
                                                     stream=True,
                                                     stream_options={"include_usage": True},
                                                     **kwargs)
            last = None
            async for chunk in response:
                last = chunk
                if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
                    parts.append(chunk.choices[0].delta.content)
                    yield chunk.choices[0].delta.content
        except BaseException as e:
            gen.failed(e)
            raise
        if last is not None:
            call = self._call(role, last, started)
            if tracker:
                tracker.add(call)
            gen.done("".join(parts), call)
