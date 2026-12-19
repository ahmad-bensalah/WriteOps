# AI Application — WriteOps App: steps to deliver

LLM: **LiteLLM** in front of **Groq, OpenRouter and NVIDIA NIM** (behind one `LLMProvider` interface).
Each role (writer / fast) has a fallback chain: Groq → OpenRouter → NVIDIA NIM.
**Free models only** (no paid usage): OpenRouter models must end in `:free`; every model priced $0;
free tiers have rate limits, so the fallback chain + retries matter, and automated tests use the fake LLM.
Reference: [AI Application handbook](../docs/ai-application.md)

## Progress

- **Done (2026-12-05):** Steps 1–6. Docs: `docs/steps/` (00 big picture, 01–06, glossary).
- **Done (2026-12-06):** Step 7 — LangGraph agent (`make agent-demo`).
  Deep dive agent + RAG (FR): `docs/steps/07-agent-and-rag-deep-dive.md`.
- **Done (2026-12-06):** Step 8 — Kafka worker + human-in-the-loop (`make worker`). 106 tests green.
  T2-AC2 checked with a real `kill -9`. Doc (FR): `docs/steps/08-worker.md`.
- **Done (2026-12-07):** Step 9 — RAG with Qdrant (hybrid dense e5 + BM25, RRF, reranker once per
  article, threshold -3), indexer `make indexer`, Data Platform replay `make replay-news`, eval
  `make eval-retrieval` (40 questions), endpoint `GET /api/v1/retrieval/search`. T2-AC5 checked.
  Qdrant dev image -> v1.20.3. 136 tests green. Doc (FR): `docs/steps/09-rag.md`.
- **Done (2026-12-08):** Step 10 — live stream SSE + Redis (simple pub/sub, no replay).
  429 now falls back to the next provider at once. Real run: 202 in 12 ms, first event 0.36 s,
  first word 20.5 s, full draft 63 s. T2-AC1 (< 5 s) not met: time is spent before `write`
  (free-tier limits + CPU RAG). 142 tests green. Doc (FR): `docs/steps/10-stream.md`.
- **Step 11 — frontend Next.js** (`web/`, `make web` on :3001), in 5 parts. Doc (FR): `docs/steps/11-frontend.md`.
  - **Done (2026-12-08):** 11.1 design system (IBM Plex Sans / Source Serif 4 / Plex Mono, warm grays +
    ink blue), API proxy, login, logout, profile, app shell. Checked in the browser (desktop + mobile).
    Public product home page at `/` + login page restyled (2026-12-08).
  - **Done (2026-12-08):** 11.2 dashboard: real article list (`GET /api/v1/articles`), 4 status counters,
    tabs + search, live refresh every 4 s while an article is QUEUED/GENERATING, empty desk, role views
    (journalist = own, editor/admin = all, prompt_reviewer = no access). Checked with 4 accounts + mobile.
  - **Done (2026-12-08):** 11.3 new article (`/articles/new`, 202 + Idempotency-Key) and article page
    (`/articles/{id}`): live view (5 agent steps + draft word by word via SSE, `lib/useArticleStream.ts`),
    then the article + fact-check panel + press release; FAILED -> "Try again" (POST /retry).
    Fix: Next.js gzip held the SSE stream back (0 events in 16 s) -> `compress: false` in next.config.
    Profile page redesigned (newsroom pass, desk numbers, permission table, session). Checked end to end
    in the browser with a real generation (free models).
  - **Done (2026-12-08):** 11.4 editor on `/articles/{id}`: Read / Edit / Changes + "Rewrite with AI" +
    "Related news" tab. Edit = PATCH /draft with If-Match (412 if stale, new `edited` version); Changes =
    word diff AI draft vs current (`lib/diff.ts`, LCS, no library); Rewrite = POST /regenerate (202, page
    goes live again; stream hook now resets between runs); Related news = GET /retrieval/search on the title.
    No API change. Checked: 428 / 412 / 403 / 200 / 412, real rewrite ready in 12 s.
  - **Done (2026-12-08):** RAM fix: `enable_cpu_mem_arena=False` for the RAG models (5.6 GB -> 2.7 GB per process).
  - **Done (2026-12-08):** 11.5 review card (approve / request changes + comment, publish), feedback card
    (1-5 + correction tags + comment), history page `/articles/{id}/history` (versions + diff). New column
    `articles.review_note` (migration e3c5a7b9d1f2). 148 tests green. T2-AC6 checked.
- **Done (2026-12-08):** Step 12 — Langfuse traces (`agent/tracing.py`: trace id =
  execution_id, session = article_id, span per node, generation per LLM call with prompt name + version),
  `PROMPT_BACKEND=langfuse` + `make prompts-push`, MLOps Platform classifier (500 ms, suggested tags), local
  Langfuse stand-in `make langfuse-up`. 154 tests green. Doc (FR): `docs/steps/12-langfuse.md`.
- **Done (2026-12-08):** Step 15 — `deploy/Dockerfile` (one Python image, models inside),
  `web/Dockerfile` (standalone), `deploy/docker-compose.app.yml`, `make build/up/down`, `/readyz` checks DB,
  run sheet for MLOps Platform (K8s). Checked: `make up`, end-to-end in containers (SSE + Langfuse trace). Doc (FR): `docs/steps/15-docker.md`.
- **Not done, user decision (2026-12-08):** Step 13 (monitoring + security) is dropped.
- **Still to do:** Step 14 (tests: E2E Playwright), README + demo; open criteria T2-AC1, T2-AC3.
- **Before `make test`:** stop every worker (`make down`, Ctrl+C on `make worker`): tests share the dev
  database and Kafka, a running worker takes their messages (random failures).
- **To restart:** `make dev-up` (data is kept), then `make api` / `make relay` / `make worker` as needed.

## Before you start

| Need | How |
|---|---|
| API keys | `.env`: `GROQ_API_KEY` (console.groq.com), `OPENROUTER_API_KEY` (openrouter.ai), `NVIDIA_NIM_API_KEY` (build.nvidia.com) |
| Model names | For each provider: one **big** model (writing) and one **small** model (extract, fact-check, editorial), both with tool calling → `LLM_WRITER_MODELS`, `LLM_FAST_MODELS` |
| Docker | already installed |
| Python 3.11 + uv | already installed (`uv sync`) |
| Node.js | already installed (for Next.js) |
| Data Platform stack | `../data-platform` → `make up` (Redpanda + Postgres) |

## Folder map

```
ai-application/
├── api/app/          FastAPI: routers, services, repositories, schemas
├── api/alembic/      database migrations
├── agent/            LangGraph: graph, state, nodes, worker, llm (Groq), prompts client
├── rag/              chunking, indexer, retriever, rerank
├── web/              Next.js
├── prompts/          prompt YAML files (stand-in for LLMOps's registry)
├── schemas/avro/     event schemas (based on Data Platform's format)
├── scripts/          seed users, seed news, create topics, eval
├── data/             sample news, guidelines, 10 golden press releases
├── deploy/           docker-compose + Dockerfiles
└── tests/            unit, integration, e2e
```

---

## Day 1 — backend + AI

### Step 1 — Setup
- **Goal:** project runs.
- **Files:** `pyproject.toml`, `.env.example`, `api/app/main.py`, `api/app/config.py`
- **Check:** `GET /healthz` → `{"status":"ok"}`

### Step 2 — Database (handbook §9)
- **Goal:** 7 tables: `users`, `articles`, `article_versions`, `executions`, `fact_checks`, `feedback`, `outbox`.
- **Files:** `api/app/models.py`, `api/alembic/versions/0001_initial.py`
- **Rule:** keep 3 versions of each article: `generated`, `edited`, `published`.
- **Check:** `alembic upgrade head` creates the tables in `writeops_app`.

### Step 3 — Login and roles (§10)
- **Goal:** JWT login (15 min) + refresh cookie; roles `journalist`, `editor`, `admin`, `prompt_reviewer`.
- **Files:** `api/app/security.py`, `api/app/routers/auth.py`, `scripts/seed_users.py`
- **Check:** journalist approves → **403**, editor approves → **200** (T2-AC6).

### Step 4 — API endpoints (§8, §18)
- **Goal:** all endpoints in §18 + status flow:
  `QUEUED → GENERATING → DRAFT_READY → IN_REVIEW → APPROVED → PUBLISHED`
- **Files:** `api/app/routers/*.py`, `api/app/services/articles.py`
- **Rules:** submit returns **202**; `Idempotency-Key` header; `If-Match` for edits; errors in RFC 9457 format.
- **Check:** unit tests for every endpoint.

### Step 5 — Outbox + Kafka events (§8.3, §17)
- **Goal:** each change writes its event in the same DB transaction; a relay sends it to Redpanda every 500 ms.
- **Events:** `press-release.received`, `article.generated`, `article.reviewed`, `article.published`, `feedback.received`, `agent.execution.completed`
- **Files:** `api/app/services/outbox_relay.py`, `schemas/avro/*.avsc`, `scripts/create_topics.py`
- **Dev UI:** add Redpanda Console to `deploy/docker-compose.dev.yml` on **http://localhost:8090** (8080 is MLOps Platform's classifier).
- **Check:** events visible in Redpanda Console (or `rpk topic consume feedback.received`).

### Step 6 — LLM wrapper with LiteLLM: Groq + OpenRouter + NVIDIA NIM (§13)
- **Goal:** one interface: `generate()`, `stream()`, `structured()` (JSON validated with Pydantic).
- **Files:** `agent/llm/provider.py` (interface), `agent/llm/litellm_provider.py` (LiteLLM Router),
  `agent/llm/fake.py` (for tests), `scripts/llm_smoke.py`
- **Roles:** `writer` (big model) and `fast` (small model). Each role = a chain of models; LiteLLM
  falls back to the next provider when one fails (429 after retries, timeout, 5xx).
- **Rules:** retry on 429 (backoff, max 4); 60 s timeout; cost cap $0.50 per run (LiteLLM cost per call,
  summed per execution); invalid JSON → 1 repair retry → else `degraded`.
- **Logged per call:** provider, model, tokens, cost, latency, fallback used (→ `executions` table, Langfuse in Step 12).
- **Check:** smoke script gets a JSON answer from each provider; forcing the first one to fail shows the fallback.

### Step 7 — LangGraph agent (§11, §12)
- **Goal:** `extract → research → write → fact_check → editorial → human_review → finalize`
- **Files:** `agent/state.py`, `agent/graph.py`, `agent/nodes/*.py`, `agent/prompts_client.py`, `prompts/*.yaml`
- **Rules:** max 2 editorial loops; prompts loaded by name + label (never hardcoded); checkpoint in Postgres with `thread_id = article_id`.
- **Check:** a sample press release → draft + fact-check claims.

### Step 8 — Worker + human-in-the-loop (§12.2, §23)
- **Goal:** worker reads `press-release.received` from Kafka, runs the graph, pauses for review, resumes after approve.
- **Files:** `agent/worker.py`
- **Rules:** commit the Kafka offset only after pause/end; skip if already done; only events with `source = writeops-api`.
- **Also here:** `POST /articles/{id}/regenerate` (resume the graph at `write`) and approve → resume graph → `finalize`.
- **Check:** kill the worker mid-run → it resumes without redoing finished steps (**T2-AC2**).

---

## Day 2 — RAG, stream, UI, tests, demo

### Step 9 — RAG with Qdrant (§14) — advanced RAG, not naive
- **Input from Data Platform:** `news.article.ingested` (replayed from Data Platform's real sample feeds, their exact format).
- **Indexing (rag-indexer):**
  clean + language filter (en/fr/ar) → **paragraph-aware chunking** (~400 tokens, 60 overlap)
  → **dense vectors** (fastembed multilingual) + **sparse BM25 vectors** (keywords)
  → Qdrant with payload `doc_id, url, title, language, published_at`; point id = `uuid5(doc_id + chunk_no)` (no duplicates).
- **Search (research node):**
  **query rewriting** (LLM makes 2-3 queries; `search_news` tool, max 4 calls)
  → **hybrid search** top 30 with **filters** (language, last 30 days)
  → **cross-encoder rerank** → top 6 → context with **citations** (URL + chunk id).
- **Skipped on purpose:** semantic chunking (slower, costly; news paragraphs are clean), HyDE, GraphRAG.
- **Evaluation:**
  - AI Application: `scripts/eval_retrieval.py` on `data/retrieval_eval.jsonl` (~20 queries → correct `doc_id`)
    → **hit rate@6** and **MRR**, compared: naive → +hybrid → +rerank (table for the presentation).
  - LLMOps: `GET /api/v1/retrieval/search` endpoint so they run Ragas (context precision/recall, faithfulness).
- **Files:** `rag/chunking.py`, `rag/embeddings.py`, `rag/indexer.py`, `rag/retriever.py`, `rag/rerank.py`,
  `scripts/export_news_sample.py`, `scripts/replay_news.py`, `scripts/eval_retrieval.py`
- LLMs (via LiteLLM) are used only for writing and query rewriting, never for vectors.
- **Check:** research node returns 6 chunks with source URLs; eval table printed; Qdrant stopped → "unverified" warning (**T2-AC5**).

### Step 10 — Live stream SSE + Redis (§15)
- **Goal:** worker publishes words to Redis → API sends them to the browser.
- **Files:** `api/app/routers/stream.py`, `agent/streaming.py`
- **Check:** first word on screen in < 5 s (**T2-AC1**).

### Step 11 — Frontend Next.js (§16)
- **Screens:** login, dashboard, new article, live editor (draft + fact-check panel + related news + diff), review, history.
- **Files:** `web/app/...`, `web/app/lib/api.ts`, `web/app/lib/useArticleStream.ts`
- **Check:** the full demo works in the browser.

### Step 12 — LLMOps / MLOps Platform hooks
- **Observability tool: Langfuse only** (not LangSmith): open source, self-hosted, shared with LLMOps
  for prompt versions and scores. Langfuse server is LLMOps's; without it the app runs with tracing off.
- **Langfuse traces:** trace id = `execution_id`, session = `article_id`, span names = node names (**T2-AC4**).
- **Classifier:** `POST /v1/classify` (500 ms timeout) → suggested tags; down → no tags.
- **Prompt registry:** YAML files now, Langfuse/registry later (one setting).

### Step 13 — Monitoring + security (§24, §25) — DROPPED (user decision, 2026-12-08)
- **Monitoring stack:** Datadog (student pack) instead of Prometheus + Grafana.
  - Code still exposes standard Prometheus `/metrics` (handbook) → the Datadog Agent reads it.
  - OpenTelemetry traces → Datadog Agent (OTLP). Switching to MLOps Platform's collector = one setting.
  - JSON logs with `article_id` / `execution_id` / `trace_id` → Datadog logs.
  - Langfuse stays for LLM traces (LLMOps).
- Security: rate limit, audit log, CORS.

### Step 14 — Tests (§22)
- Unit (routing, services), graph with fake LLM, integration (Docker: Postgres, Redpanda, Qdrant), E2E (Playwright).
- **Check:** `uv run pytest` green.

### Step 15 — Docker Compose + README + demo (§30)
- README with one architecture diagram, Makefile (`make up / seed / demo / test`),
  `.env.example`, decision log (`docs/decisions.md`), demo script (`docs/demo.md`), Swagger at `/docs`.
- `docker compose up` starts api, worker, indexer, web, qdrant, redis.
- Rehearse the 7 demo steps in §30.

---

## Decisions to tell the other teams

| # | Decision | Tell |
|---|---|---|
| 1 | Events use Data Platform's envelope; AI Application fields added as optional | Data Platform |
| 2 | Worker only processes `press-release.received` with `source = writeops-api` | Data Platform |
| 3 | Prompts in LLMOps's YAML format until their registry exists; model names are Groq models | LLMOps |
| 4 | LLMs via LiteLLM: Groq → OpenRouter → NVIDIA NIM fallback, not Claude (cost numbers differ; `model_name` in traces says which provider answered) | LLMOps |
| 6 | Monitoring in Datadog; `/metrics` stays Prometheus-compatible | MLOps Platform |
| 5 | Added endpoints `POST /articles/{id}/retry` and `/regenerate` (needed by §9 and §12 diagrams) | everyone |
| 7 | New AI Application internal topic `article.regeneration-requested` (worker command); `fact_checks.verdict` + `unverified` (RAG down) | Data Platform, LLMOps |
| 9 | RAG models local (fastembed, `models/`); collection names `news_chunks` + `editorial_guidelines`; retrieval endpoint for Ragas | LLMOps |
| 10 | Qdrant dev image v1.20.3 (matches qdrant-client 1.20) | MLOps Platform |
| 8 | `agent.execution.completed` sent at pause (`awaiting_review`) and at the end (`completed` / `failed` / `budget_exceeded`) | LLMOps, MLOps Platform |
| 11 | LLM 429 = go to the next provider at once (no retries); timeout / 5xx still 4 retries | LLMOps |
| 12 | SSE events: `node`, `token`, `done`, `error`; Redis channel `tokens:{article_id}` | MLOps Platform |
| 13 | Self sign-up `POST /api/v1/auth/register` (not in the handbook): always `journalist`, off with `ALLOW_SIGNUP=false` | Data Platform, MLOps Platform |
| 15 | RAG models run with `enable_cpu_mem_arena=False`: a process with the models stays ~2.7 GB (peak ~4.1 GB) instead of 5.6 GB → pod memory limit ~4.5 GB | MLOps Platform |
| 16 | New column `articles.review_note`: the editor's last review comment, shown to the journalist (before, only in `article.reviewed.notes`) | Data Platform, LLMOps |
| 17 | Images: `ai-app` (all Python services, RAG models inside) + `ai-web` (Next.js standalone, API URL fixed at build = `http://writeops-api:8000`); `/readyz` checks the DB; `ENV` != dev -> Secure cookies (HTTPS needed); pod memory: see `docs/steps/15-docker.md` (writeops-app needs ~9-10 GB, not 4 GB) | MLOps Platform |
| 14 | Web app does not gzip (`compress: false`): gzip blocks the SSE stream. Compress pages at the reverse proxy, but NOT `text/event-stream` | MLOps Platform |

## Acceptance criteria checklist (§29)

- [ ] T2-AC1 — 202 + first token in < 5 s (stream works; measured 20.5 s with free models, 2026-12-08)
- [x] T2-AC2 — resume after worker kill (real `kill -9`, 2026-12-06)
- [ ] T2-AC3 — `article.published` once per article (deterministic `event_id`)
- [x] T2-AC4 — Langfuse trace with prompt name + version (local Langfuse 3.227, real run, 2026-12-08)
- [x] T2-AC5 — Qdrant down → "unverified" warning (2026-12-07)
- [x] T2-AC6 — journalist 403 / editor 200 (API test + web proxy check, 2026-12-08)
