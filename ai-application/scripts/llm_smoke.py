"""Step 6 smoke test with the REAL providers (free models). About 9 short requests in total.

Run:  uv run python scripts/llm_smoke.py            (or: make llm-smoke)

  1. every model of both chains, alone (no fallback): one JSON answer, checked with Pydantic
  2. fallback: the 1st model of the chain is broken on purpose -> the 2nd one answers
  3. streaming: time to the first word (the handbook wants the first word on screen < 5 s)
"""

import asyncio
import time

from pydantic import BaseModel, Field

from agent.llm import CostTracker, DegradedOutput
from agent.llm.litellm_provider import LiteLLMProvider, parse_chain
from app.config import get_settings

PRESS_RELEASE = ("The Ministry of Energy announces that Tunisia and Italy signed today in Rome an "
                 "agreement for a 200 million euro solar energy project producing 500 megawatts.")
ASK = [{"role": "system", "content": "You extract facts from press releases."},
       {"role": "user", "content": PRESS_RELEASE}]


class Facts(BaseModel):
    who: list[str] = Field(description="countries or organisations involved")
    amount_eur: int = Field(description="full number in euros, e.g. 200 million = 200000000")
    megawatts: int = Field(description="power in megawatts, e.g. 500")


def single(model: str) -> LiteLLMProvider:
    """A provider whose chains contain only this model: no fallback, so we test the model itself."""
    s = get_settings().model_copy(update={"llm_writer_models": model, "llm_fast_models": model,
                                          "llm_max_retries": 1})
    return LiteLLMProvider(s)


async def check_models(tracker: CostTracker) -> None:
    s = get_settings()
    print("1. Each model alone -> JSON checked by Pydantic")
    for role, chain in (("writer", s.llm_writer_models), ("fast", s.llm_fast_models)):
        for model in parse_chain(chain):
            t = time.monotonic()
            try:
                facts = await single(model).structured(role, ASK, Facts,
                                                       tracker=tracker)
                ok = facts.amount_eur == 200_000_000 and facts.megawatts == 500
                print(f"   {role:6} {model:58} OK  {time.monotonic() - t:5.1f}s "
                      f"facts {'correct' if ok else 'WRONG: ' + facts.model_dump_json()}")
            except DegradedOutput as e:
                print(f"   {role:6} {model:58} DEGRADED (bad JSON): {e.raw[:60]!r}")
            except Exception as e:  # noqa: BLE001  (smoke test: report any error, keep going)
                print(f"   {role:6} {model:58} FAIL {type(e).__name__}: {str(e)[:70]}")


async def check_fallback(tracker: CostTracker) -> None:
    s = get_settings()
    second = parse_chain(s.llm_fast_models)[1]
    broken = "groq/model-that-does-not-exist"
    print(f"2. Fallback: chain = [{broken}, {second}]")
    llm = LiteLLMProvider(s.model_copy(update={"llm_fast_models": f"{broken},{second}",
                                               "llm_max_retries": 0}))
    r = await llm.generate("fast", [{"role": "user", "content": "Reply with the word OK."}],
                           tracker=tracker)
    print(f"   answered by {r.call.model}  fallback_used={r.call.fallback_used}  "
          f"text={r.text.strip()[:30]!r}")


async def check_stream(tracker: CostTracker) -> None:
    print("3. Streaming (writer chain)")
    llm = LiteLLMProvider()
    t, first, words = time.monotonic(), None, []
    async for w in llm.stream("writer", [{"role": "user", "content":
                              "Write one sentence about solar energy in Tunisia."}],
                              tracker=tracker):
        first = first or time.monotonic() - t
        words.append(w)
    print(f"   first word after {first:.2f}s, {len(words)} pieces, total "
          f"{time.monotonic() - t:.2f}s: {''.join(words).strip()[:70]!r}")


async def main() -> None:
    tracker = CostTracker(limit_usd=get_settings().max_cost_per_execution_usd)
    await check_models(tracker)
    await check_fallback(tracker)
    await check_stream(tracker)
    tin, tout = tracker.tokens
    print(f"Total: {len(tracker.calls)} calls, {tin} input + {tout} output tokens, "
          f"cost ${tracker.cost_usd} (free models)")


if __name__ == "__main__":
    asyncio.run(main())
