"""Step 6 unit checks: the LLM interface rules, with the fake LLM (no key, no network)."""

import pytest
from pydantic import BaseModel

from agent.llm.fake import FakeLLM
from agent.llm.litellm_provider import build_router, check_free_only, parse_chain, provider_of
from agent.llm.provider import BudgetExceeded, CostTracker, DegradedOutput, extract_json
from app.config import Settings

MSG = [{"role": "user", "content": "Extract the facts."}]


class Facts(BaseModel):
    who: str
    amount_eur: int


# --- structured(): JSON validated with Pydantic, 1 repair, else degraded ------------------------
async def test_structured_valid_json():
    llm = FakeLLM(['{"who": "Tunisia and Italy", "amount_eur": 200000000}'])
    facts = await llm.structured("fast", MSG, Facts)
    assert facts == Facts(who="Tunisia and Italy", amount_eur=200_000_000)


async def test_structured_json_inside_text_and_fences():
    llm = FakeLLM(['Sure! Here it is:\n```json\n{"who": "Tunisia", "amount_eur": 5}\n```'])
    assert (await llm.structured("fast", MSG, Facts)).amount_eur == 5


async def test_structured_repairs_once():
    llm = FakeLLM(['{"who": "Tunisia"}', '{"who": "Tunisia", "amount_eur": 5}'])
    assert (await llm.structured("fast", MSG, Facts)).amount_eur == 5
    assert "not valid" in llm.received[1][-1]["content"]  # 2nd prompt tells the model its errors


async def test_structured_degraded_after_failed_repair():
    llm = FakeLLM(["not json", "still not json"])
    with pytest.raises(DegradedOutput) as e:
        await llm.structured("fast", MSG, Facts)
    assert e.value.raw == "still not json"
    assert len(llm.received) == 2  # exactly 1 repair, no endless loop


def test_extract_json():
    assert extract_json('Here: {"a": 1}') == '{"a": 1}'
    assert extract_json('```json\n{"a": 1}\n```') == '{"a": 1}'


# --- cost cap -----------------------------------------------------------------------------------
async def test_cost_cap_stops_the_run():
    tracker = CostTracker(limit_usd=0.50)
    llm = FakeLLM(cost_per_call=0.20)
    await llm.generate("writer", MSG, tracker=tracker)  # 0.20
    await llm.generate("writer", MSG, tracker=tracker)  # 0.40
    with pytest.raises(BudgetExceeded):
        await llm.generate("writer", MSG, tracker=tracker)  # 0.60 > 0.50
    with pytest.raises(BudgetExceeded):                     # nothing more is sent after that
        await llm.generate("writer", MSG, tracker=tracker)
    assert len(tracker.calls) == 3


async def test_tracker_counts_tokens_even_when_free():
    tracker = CostTracker(limit_usd=0.50)
    await FakeLLM(["one two three"]).generate("writer", MSG, tracker=tracker)
    assert tracker.cost_usd == 0.0
    assert tracker.tokens == (3, 3)


# --- stream + tools -----------------------------------------------------------------------------
async def test_stream_gives_words_in_order():
    llm = FakeLLM(["Tunisia signs a solar deal."])
    words = [w async for w in llm.stream("writer", MSG)]
    assert len(words) == 5 and "".join(words) == "Tunisia signs a solar deal."


async def test_tool_calls_are_returned():
    llm = FakeLLM(tool_calls=[{"name": "search_news", "arguments": {"query": "solar"}}])
    r = await llm.generate("fast", MSG, tools=[{"type": "function"}])
    assert r.tool_calls[0]["name"] == "search_news"
    assert r.tool_calls[0]["arguments"] == {"query": "solar"}


# --- LiteLLM config: free models only, fallback chains ------------------------------------------
def test_paid_openrouter_model_is_refused():
    check_free_only(["groq/openai/gpt-oss-20b", "openrouter/google/gemma-4-31b-it:free"])
    with pytest.raises(ValueError, match="free models only"):
        check_free_only(["openrouter/openai/gpt-5"])


def test_router_has_one_fallback_chain_per_role():
    s = Settings(llm_writer_models="groq/a, openrouter/b:free, nvidia_nim/c",
                 llm_fast_models="groq/d", groq_api_key="x", openrouter_api_key="x",
                 nvidia_nim_api_key="x")
    router, chains = build_router(s)
    assert chains["writer"] == ["groq/a", "openrouter/b:free", "nvidia_nim/c"]
    assert sorted(router.registry().names(kind="group_set")) == ["fast-0", "writer-0", "writer-1", "writer-2"]
    assert router.settings().fallbacks == [{"writer-0": ["writer-1", "writer-2"]}]


def test_helpers():
    assert parse_chain(" groq/a , ,openrouter/b:free ") == ["groq/a", "openrouter/b:free"]
    assert provider_of("nvidia_nim/mistralai/x") == "nvidia_nim"


async def test_rate_limit_goes_to_the_next_provider_without_retrying(monkeypatch):
    """Step 10: Groq says 429 -> OpenRouter answers at once (no 4 retries with backoff)."""
    import time

    import litellm

    from agent.llm.litellm_provider import LiteLLMProvider

    s = Settings(llm_writer_models="groq/a, openrouter/b:free", llm_fast_models="groq/d",
                 groq_api_key="x", openrouter_api_key="x", nvidia_nim_api_key="x",
                 llm_max_retries=4, llm_rate_limit_retries=0)
    tried: list[str] = []

    async def fake_acompletion(*, model, **kwargs):   # what LiteLLM would send to each provider
        tried.append(model)
        if model == "groq/a":
            raise litellm.RateLimitError("Rate limit reached (TPM)", llm_provider="groq",
                                         model="a")
        r = litellm.ModelResponse(choices=[{"message": {"role": "assistant", "content": "ok"}}],
                                  model=model)
        r._hidden_params = {"litellm_model_name": model}   # real LiteLLM sets this label
        return r

    monkeypatch.setattr(litellm, "acompletion", fake_acompletion)
    llm = LiteLLMProvider(s)
    started = time.monotonic()
    r = await llm.generate("writer", MSG)
    assert r.text == "ok"
    assert tried == ["groq/a", "openrouter/b:free"]   # Groq tried ONCE, then the next provider
    assert r.call.provider == "openrouter" and r.call.fallback_used
    assert time.monotonic() - started < 2               # no backoff waiting
