"""LLM access for the agent.  llm = get_llm()  ->  LiteLLM (real) or FakeLLM (LLM_PROVIDER=fake)."""

from functools import cache

from agent.llm.provider import (
    BudgetExceeded,
    CostTracker,
    DegradedOutput,
    LLMCall,
    LLMProvider,
    LLMResponse,
)
from app.config import get_settings

__all__ = ["BudgetExceeded", "CostTracker", "DegradedOutput", "LLMCall", "LLMProvider",
           "LLMResponse", "get_llm", "new_tracker"]


@cache
def get_llm() -> LLMProvider:
    settings = get_settings()
    if settings.llm_provider == "fake":
        from agent.llm.fake import FakeLLM
        return FakeLLM()
    if settings.llm_provider == "litellm":
        from agent.llm.litellm_provider import LiteLLMProvider
        return LiteLLMProvider(settings)
    raise ValueError(f"unknown LLM_PROVIDER {settings.llm_provider!r} (litellm | fake)")


def new_tracker() -> CostTracker:
    """One per agent run: adds up cost, stops over MAX_COST_PER_EXECUTION_USD ($0.50)."""
    return CostTracker(limit_usd=get_settings().max_cost_per_execution_usd)
