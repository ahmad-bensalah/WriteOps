"""Fake LLM for tests and offline demos (LLM_PROVIDER=fake). No key, no network, no free quota used.

    FakeLLM()                                   -> always answers "This is a fake draft."
    FakeLLM(["not json", '{"a": 1}'])           -> answers in this order (to test the JSON repair)
    FakeLLM(tool_calls=[{"name": "search_news", "arguments": {"query": "solar"}}])
    FakeLLM(cost_per_call=0.2)                  -> to test the cost cap
    FakeLLM(responder=fn)                       -> fn(role, messages, tools) -> text or
                                                   (text, tool_calls): answers by situation
                                                   (used by the agent tests: one answer per node)
"""

import asyncio
from collections.abc import AsyncIterator, Callable

from agent.llm.provider import CostTracker, LLMCall, LLMProvider, LLMResponse, Message, Role


class FakeLLM(LLMProvider):
    def __init__(self, responses: list[str] | None = None, *, tool_calls: list[dict] | None = None,
                 cost_per_call: float = 0.0, word_delay_s: float = 0.0,
                 responder: Callable | None = None):
        self.responder = responder
        self.responses = list(responses or [])
        self.tool_calls = tool_calls or []
        self.cost_per_call = cost_per_call
        self.word_delay_s = word_delay_s
        self.received: list[list[Message]] = []  # every prompt, so tests can look at them

    def _answer(self, role: str, messages: list[Message], tools) -> tuple[str, list[dict] | None]:
        if self.responder:
            out = self.responder(role, messages, tools)
            return out if isinstance(out, tuple) else (out, [])
        return self._next(), None

    def _next(self) -> str:
        return self.responses.pop(0) if self.responses else "This is a fake draft."

    def _call(self, role: str, text: str, messages: list[Message]) -> LLMCall:
        words_in = sum(len(str(m.get("content", "")).split()) for m in messages)
        return LLMCall(role=role, model=f"fake/{role}", provider="fake", input_tokens=words_in,
                       output_tokens=len(text.split()), cost_usd=self.cost_per_call)

    async def generate(self, role: Role, messages: list[Message], *, tools=None, max_tokens=None,
                       temperature=None, tracker: CostTracker | None = None) -> LLMResponse:
        if tracker:
            tracker.check()
        self.received.append(messages)
        text, scripted_calls = self._answer(role, messages, tools)
        call = self._call(role, text, messages)
        if tracker:
            tracker.add(call)
        if scripted_calls is not None:
            calls = scripted_calls
        else:
            calls = [{"id": f"call_{i}", **c} for i, c in enumerate(self.tool_calls)] if tools else []
        return LLMResponse(text=text, call=call, tool_calls=calls)

    async def stream(self, role: Role, messages: list[Message], *, max_tokens=None,
                     tracker: CostTracker | None = None) -> AsyncIterator[str]:
        if tracker:
            tracker.check()
        self.received.append(messages)
        text, _ = self._answer(role, messages, None)
        for i, word in enumerate(text.split(" ")):
            if self.word_delay_s:
                await asyncio.sleep(self.word_delay_s)
            yield word if i == 0 else " " + word
        if tracker:
            tracker.add(self._call(role, text, messages))
