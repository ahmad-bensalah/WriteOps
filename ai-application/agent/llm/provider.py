"""The LLM interface used by the agent (handbook §13). The agent code never calls a provider directly.

    llm = get_llm()
    r = await llm.generate("writer", messages)                     -> LLMResponse (text, tool_calls, call)
    async for word in llm.stream("writer", messages): ...         -> words one by one (Step 10)
    facts = await llm.structured("fast", messages, Facts)          -> a validated Pydantic object

Two roles:
    writer : big model, writes the article
    fast   : small model, extract / fact-check / editorial

Rules built in here (same for every provider):
    - cost cap per execution (CostTracker): over $0.50 -> BudgetExceeded, the run stops
    - structured(): invalid JSON -> 1 repair retry -> still invalid -> DegradedOutput
"""

import json
import re
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Literal, TypeVar

from pydantic import BaseModel, ValidationError

Role = Literal["writer", "fast"]
Message = dict  # OpenAI format: {"role": "system"|"user"|"assistant"|"tool", "content": "..."}
T = TypeVar("T", bound=BaseModel)


class BudgetExceeded(Exception):
    """The execution spent more than MAX_COST_PER_EXECUTION_USD."""


class DegradedOutput(Exception):
    """The model did not return valid JSON, even after one repair retry."""

    def __init__(self, message: str, raw: str):
        super().__init__(message)
        self.raw = raw


@dataclass
class LLMCall:
    """What one call cost and who answered. Saved in `executions`, sent to Langfuse (Step 12)."""

    role: str
    model: str            # the model that really answered, e.g. "groq/openai/gpt-oss-120b"
    provider: str         # groq | openrouter | nvidia_nim | fake
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    fallback_used: bool = False  # True when the first model of the chain did not answer
    finish_reason: str = ""      # "stop" = finished, "length" = hit max_tokens, "tool_calls"


@dataclass
class LLMResponse:
    text: str
    call: LLMCall
    tool_calls: list[dict] = field(default_factory=list)  # [{"id", "name", "arguments": {...}}]


@dataclass
class CostTracker:
    """One per execution (one agent run). Adds up every call; stops the run over the limit."""

    limit_usd: float
    calls: list[LLMCall] = field(default_factory=list)

    @property
    def cost_usd(self) -> float:
        return round(sum(c.cost_usd for c in self.calls), 6)

    @property
    def tokens(self) -> tuple[int, int]:
        return sum(c.input_tokens for c in self.calls), sum(c.output_tokens for c in self.calls)

    def check(self) -> None:
        if self.cost_usd > self.limit_usd:
            raise BudgetExceeded(f"cost ${self.cost_usd:.4f} > limit ${self.limit_usd:.2f}")

    def add(self, call: LLMCall) -> None:
        self.calls.append(call)
        self.check()


def extract_json(text: str) -> str:
    """Models often wrap JSON in ```json fences or add a sentence around it: keep only the JSON."""
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    start = min((i for i in (text.find("{"), text.find("[")) if i != -1), default=-1)
    return text[start:].strip() if start != -1 else text.strip()


class LLMProvider(ABC):
    @abstractmethod
    async def generate(self, role: Role, messages: list[Message], *, tools: list[dict] | None = None,
                       max_tokens: int | None = None, temperature: float | None = None,
                       tracker: CostTracker | None = None) -> LLMResponse: ...

    @abstractmethod
    def stream(self, role: Role, messages: list[Message], *, max_tokens: int | None = None,
               tracker: CostTracker | None = None) -> AsyncIterator[str]: ...

    async def structured(self, role: Role, messages: list[Message], schema: type[T], *,
                         max_tokens: int | None = None, tracker: CostTracker | None = None) -> T:
        """Ask for JSON matching `schema`, validate it with Pydantic, repair once if needed.

        We ask in the prompt instead of using a provider "JSON mode", because not every free
        model supports JSON mode. Pydantic is the real check.
        """
        instruction = (
            "Answer ONLY with one JSON object, no text before or after, matching this JSON schema:\n"
            + json.dumps(schema.model_json_schema())
        )
        msgs = [*messages, {"role": "user", "content": instruction}]
        raw = (await self.generate(role, msgs, max_tokens=max_tokens, tracker=tracker)).text
        try:
            return schema.model_validate_json(extract_json(raw))
        except ValidationError as first_error:
            repair = [*msgs, {"role": "assistant", "content": raw},
                      {"role": "user", "content": "That was not valid. Errors: "
                       f"{first_error.errors(include_url=False)}. Reply with the corrected JSON only."}]
            raw = (await self.generate(role, repair, max_tokens=max_tokens, tracker=tracker)).text
            try:
                return schema.model_validate_json(extract_json(raw))
            except ValidationError as e:
                raise DegradedOutput(f"invalid JSON after 1 repair: {e.error_count()} errors",
                                     raw) from e
