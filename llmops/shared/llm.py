"""LLM access for the eval runner (generator + judge) and the candidate generator.

Same rule as the AI application: free models only, through LiteLLM, with a fallback chain.
FakeLLM answers from a function, so every test and the offline demo run without a key.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from shared.config import Settings

Message = dict[str, str]


@dataclass(frozen=True)
class LLMResult:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: float


class LLM(Protocol):
    def complete(
        self, role: str, messages: list[Message], *, temperature: float, max_tokens: int
    ) -> LLMResult: ...


def check_free_only(models: list[str]) -> None:
    """OpenRouter marks free models with ':free'. Anything else from OpenRouter is refused."""
    paid = [m for m in models if m.startswith("openrouter/") and not m.endswith(":free")]
    if paid:
        raise ValueError(f"paid OpenRouter model(s) refused (free models only): {paid}")


class LiteLLMClient:
    """role 'writer' = the generator under test, role 'judge' = the evaluator."""

    def __init__(self, settings: Settings) -> None:
        self.chains = {"writer": settings.writer_models, "judge": settings.judge_models}
        for chain in self.chains.values():
            check_free_only(chain)

    def complete(
        self, role: str, messages: list[Message], *, temperature: float, max_tokens: int
    ) -> LLMResult:
        import litellm

        chain = self.chains.get(role) or []
        if not chain:
            raise ValueError(f"no models configured for role {role!r}")
        last_error: Exception | None = None
        for model in chain:  # next model on any failure (429, timeout, 5xx)
            started = time.perf_counter()
            try:
                r = litellm.completion(
                    model=model,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    num_retries=2,
                    timeout=60,
                )
            except Exception as e:  # noqa: BLE001
                last_error = e
                continue
            usage = getattr(r, "usage", None)
            return LLMResult(
                text=r.choices[0].message.content or "",
                model=model,
                input_tokens=getattr(usage, "prompt_tokens", 0) or 0,
                output_tokens=getattr(usage, "completion_tokens", 0) or 0,
                latency_ms=(time.perf_counter() - started) * 1000,
            )
        raise RuntimeError(f"all models failed for role {role!r}: {last_error}")


class FakeLLM:
    """Deterministic stand-in. `responder(role, messages) -> text`."""

    def __init__(self, responder: Callable[[str, list[Message]], str] | None = None) -> None:
        self.responder = responder or (lambda role, messages: messages[-1]["content"])
        self.calls: list[tuple[str, list[Message]]] = []

    def complete(
        self, role: str, messages: list[Message], *, temperature: float, max_tokens: int
    ) -> LLMResult:
        self.calls.append((role, messages))
        text = self.responder(role, messages)
        words = sum(len(m["content"].split()) for m in messages)
        return LLMResult(text, f"fake/{role}", words, len(text.split()), 1.0)


def get_llm(settings: Settings) -> LLM:
    if settings.llm_provider == "litellm":
        return LiteLLMClient(settings)
    if settings.llm_provider == "fake":
        return FakeLLM()
    raise ValueError(f"LLM_PROVIDER={settings.llm_provider!r}: use 'litellm' or 'fake'")


_JSON_BLOCK = re.compile(r"\{.*\}", re.S)


def parse_json(text: str) -> dict:
    """First JSON object in a model answer (models like to wrap JSON in prose or fences)."""
    match = _JSON_BLOCK.search(text)
    if not match:
        raise ValueError("no JSON object in model answer")
    return json.loads(match.group(0))
