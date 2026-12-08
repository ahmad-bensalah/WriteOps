# Step 6 — LLM wrapper with LiteLLM: Groq + OpenRouter + NVIDIA NIM (handbook §13)

> **In simple words**
> The AI agent (Step 7) needs to talk to AI models. We give it **one simple door** with 3 actions:
> *write text*, *write text word by word*, and *answer in a fixed JSON shape*. Behind the door,
> **LiteLLM** sends the request to **free** models on **Groq**, and if Groq is busy, to
> **OpenRouter**, then to **NVIDIA NIM**. The door also checks the AI's JSON, corrects it once
> if needed, counts tokens, and stops a run that costs too much.

**The story:** the agent asks the *fast* model: "extract the facts from Sara's press release".
LiteLLM sends it to Groq `gpt-oss-20b`. Groq answers in 0.3 s:
`{"who": ["Tunisia", "Italy"], "amount_eur": 200000000, "megawatts": 500}`. Pydantic checks it: valid.
Later, during the demo, Groq says **429** ("too many requests" on the free tier). LiteLLM retries,
then automatically asks OpenRouter instead. The answer comes from OpenRouter, and we record
`fallback_used=True`. Sara never sees an error.

**Remember this (for the presentation):**
1. One interface (`generate`, `stream`, `structured`) → the agent never depends on a provider.
2. **3 free providers in a fallback chain** (Groq → OpenRouter → NVIDIA NIM): free tiers have limits, the chain keeps the demo working.
3. Built-in safety: retries, 60 s timeout, JSON checked + 1 repair, cost cap $0.50, paid models refused.

---

## Goal

One small interface the agent uses to talk to any LLM, with the handbook's safety rules built in,
using **free models only** from 3 providers.

**Done when:** a script gets a validated JSON answer from every configured model, and the fallback
to the next provider works.

## Key ideas

| Word | Meaning |
|---|---|
| **LLM provider** | A company that runs models behind an API: Groq, OpenRouter, NVIDIA NIM. |
| **LiteLLM** | One Python library that speaks to 100+ providers with the same call. The provider is the prefix of the model name: `groq/...`, `openrouter/...`, `nvidia_nim/...`. |
| **Role** | What the model is used for: **writer** (big model, writes the article) or **fast** (small model: extract, fact-check, editorial). |
| **Fallback chain** | An ordered list of models for one role. If the 1st fails, the 2nd answers, then the 3rd. |
| **429** | "Too many requests": the free tier's limit. Very common with free models. |
| **Retry with backoff** | Try again after waiting a bit longer each time (e.g. 1 s, 2 s, 4 s…). |
| **Structured output** | The model must answer JSON that fits a Pydantic class; we check it. |
| **Degraded** | The model gave bad JSON twice: we stop asking and mark the result `degraded`. |
| **Cost cap** | One agent run may not spend more than $0.50 (`MAX_COST_PER_EXECUTION_USD`). |
| **Fake LLM** | A pretend model for tests: no key, no internet, no free quota used. |

## The models (free, chosen and tested on 2026-12-05)

| Role | 1st (Groq) | 2nd (OpenRouter) | 3rd (NVIDIA NIM) |
|---|---|---|---|
| **writer** | `openai/gpt-oss-120b` | `nvidia/nemotron-3-ultra-550b-a55b:free` | `nvidia/nemotron-3-ultra-550b-a55b` |
| **fast** | `openai/gpt-oss-20b` | `nvidia/nemotron-3.5-lightning:free` | `nvidia/nemotron-3.5-lightning-30b-a3b` |

How they were chosen: the live model list of each provider (their `/models` API) → one tool-calling
test request each → kept the fast, reliable ones. Groq first because it is the fastest (< 1 s).
Not chosen: OpenRouter Gemma 4 (always 429, overloaded), NIM Kimi (34 s per answer),
NIM Mistral Large (first choice, replaced after the smoke test: 8–144 s per answer and
"Invalid request" on JSON prompts). The NIM writer is now the same Nemotron Ultra as on OpenRouter,
so the article quality stays the same whichever backup answers.

## Files

| File | What it does | Why |
|---|---|---|
| `agent/llm/provider.py` | The interface `LLMProvider` with `generate()`, `stream()`, `structured()`; `LLMCall` (who answered, tokens, cost, time, why it stopped); `CostTracker`; `BudgetExceeded`, `DegradedOutput` | The agent depends on this, never on a provider. Rules written once, for every provider |
| `agent/llm/litellm_provider.py` | Builds a LiteLLM **Router**: one deployment per model (`writer-0`, `writer-1`, …), fallbacks, retries, timeout, price $0; refuses paid OpenRouter models | The real provider |
| `agent/llm/fake.py` | `FakeLLM`: scripted answers, tool calls, cost, word-by-word stream | Tests without keys or quota |
| `agent/llm/__init__.py` | `get_llm()` (litellm or fake, from `LLM_PROVIDER`), `new_tracker()` | One line for the agent to get the LLM |
| `api/app/config.py` | `llm_writer_models`, `llm_fast_models`, the 3 keys, timeout 60 s, retries 4, cost cap | All in `.env` |
| `scripts/llm_smoke.py` | Real check: each model, fallback, streaming (`make llm-smoke`) | Proves the real setup works |
| `tests/unit/test_llm.py` | 12 tests with the fake LLM | Proves the rules |

`pyproject.toml`: `litellm==1.111.1` pinned (not the newest: a release a week old, after the
March 2026 incident where 2 LiteLLM releases contained malicious code). The direct `groq` package
was removed: LiteLLM talks to Groq itself.

## How it works

### One call

```
agent:  await llm.generate("writer", messages, tracker=tracker)
          │
          ├─ tracker.check()                      already over $0.50? → BudgetExceeded, nothing sent
          ▼
LiteLLM Router, deployment "writer-0" = groq/openai/gpt-oss-120b
          ├─ OK → answer
          ├─ 429 / 5xx → retry with backoff (max 4) → still failing ↓
          ▼
fallback "writer-1" = openrouter/nvidia/nemotron-3-ultra...:free → OK → answer
          ▼
LLMCall(model="openrouter/...", provider="openrouter", tokens, cost=0.0, latency_ms,
        fallback_used=True)  → tracker.add(call)   → saved per run (Step 7-8), Langfuse (Step 12)
```

### Structured output (JSON)

```
structured("fast", messages, Facts)
  1. add to the prompt: "Answer ONLY with JSON matching this schema: {...}"
  2. answer → remove ```json fences / text around → Pydantic validates
       valid   → Facts(who=[...], amount_eur=200000000, megawatts=500)
       invalid → 3. send the errors back: "That was not valid. Errors: ... corrected JSON only."
                     valid   → Facts
                     invalid → DegradedOutput (the run continues, marked degraded)
```

We ask for JSON in the prompt instead of a provider "JSON mode", because some free models
(e.g. the OpenRouter Nemotron ones) do not support JSON mode. Pydantic is the real check.

### Free models only

| Guard | Where |
|---|---|
| OpenRouter model not ending in `:free` → the app refuses to start | `check_free_only()` |
| Every model priced $0 → cost always 0, tokens still counted | `input_cost_per_token: 0` in the Router |
| Tests never call real providers | `FakeLLM` |
| OpenRouter key checked: `is_free_tier: true`, `usage: 0` | done once by hand on 2026-12-05 |

The cost cap stays in the code: if one day paid models are used, nothing else changes.

## How to check it

```bash
uv run pytest tests/unit/test_llm.py -v     # 12 tests, fake LLM
make llm-smoke                              # real providers, 8 short requests
```

### Unit test results (fake LLM)

| Test | Proves |
|---|---|
| valid JSON / JSON inside text and fences | Pydantic object returned |
| repairs once | 1st answer bad, 2nd good → OK; the 2nd prompt contains the errors |
| degraded after failed repair | exactly 2 calls, then `DegradedOutput` (no endless loop) |
| cost cap | 0.20 + 0.20 + 0.20 > 0.50 → `BudgetExceeded`, and nothing more is sent |
| tokens counted when free | cost 0.0, tokens (3, 3) |
| stream | words arrive in order |
| tool calls | `search_news` + arguments returned |
| paid OpenRouter refused | `openrouter/openai/gpt-5` → error |
| one fallback chain per role | `writer-0 → [writer-1, writer-2]` |

### Smoke test results (real providers)

Command: `make llm-smoke` (8 short requests, 2026-12-05).

| Check | Model | Result |
|---|---|---|
| writer, alone | `groq/openai/gpt-oss-120b` | ✅ 2.8 s, facts correct |
| writer, alone | `openrouter/nvidia/nemotron-3-ultra-550b-a55b:free` | ✅ 7.0 s, facts correct |
| writer, alone | `nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b` | ✅ 5.9 s, facts correct |
| fast, alone | `groq/openai/gpt-oss-20b` | ✅ 0.3 s, facts correct |
| fast, alone | `openrouter/nvidia/nemotron-3.5-lightning:free` | ✅ 3.4 s, facts correct |
| fast, alone | `nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b` | ✅ 4.4 s, facts correct |
| fallback | chain `[groq/model-that-does-not-exist, openrouter/...lightning:free]` | ✅ answered by OpenRouter, `fallback_used=True` |
| streaming | writer chain | ✅ first word after **0.63 s** (handbook: < 5 s) |
| total | 8 calls | 1 580 input + 2 281 output tokens, **cost $0.0** |

"Facts correct" = the JSON had `amount_eur = 200000000` and `megawatts = 500`.

### 3 problems the first smoke test found (and how they were fixed)

| Problem | Why it happened | Fix |
|---|---|---|
| NIM `mistral-large`: "Invalid request", and up to 144 s per answer | NIM refused it when `max_tokens=800` was combined with the JSON schema (without the limit it worked, but took 8–144 s: the free endpoint is overloaded) | replaced by `nemotron-3-ultra-550b-a55b` on NIM (2–6 s) |
| OpenRouter `nemotron-3.5-lightning`: **empty** answer | it is a **reasoning model**: it first "thinks" in hidden tokens. With `max_tokens=800` and a long JSON schema, the thinking used all 800 tokens, so nothing was left for the answer | no small `max_tokens` limit; `finish_reason` is now recorded, and an empty answer that hit the limit is logged as a warning |
| Groq `gpt-oss-20b`: `amount_eur = 200` instead of 200 000 000 | "200 million" is ambiguous for a small model | each JSON field now has a description ("full number in euros, e.g. 200 million = 200000000"); the agent's schemas (Step 7) will do the same |

Lesson: **test every model in the chain, not only the first one**. A backup that doesn't work is worse than no backup, because you think you are protected.

## Questions you may get

- **Why LiteLLM and not each provider's SDK?** 3 providers = 3 SDKs to learn and test. LiteLLM gives
  one call, retries, fallbacks and cost per call. We keep it behind our own interface, so removing it
  later means changing one file.
- **Why 3 providers?** Free tiers have small limits (requests per minute / per day). If Groq says 429
  during the demo, OpenRouter answers, then NVIDIA NIM. The journalist sees no error.
- **Why not "JSON mode"?** Not every free model has it. Prompt + Pydantic + 1 repair works everywhere.
- **What does the cost cap do with free models?** Cost is 0, so it never triggers now; it protects the
  project if paid models are switched on later.
- **How do you know which provider answered?** `LLMCall.model` / `provider` / `fallback_used`, from
  LiteLLM's `litellm_model_name`. It goes to the `executions` table and Langfuse.
