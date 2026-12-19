# WriteOps AI Application

The newsroom app of WriteOps. A journalist sends a press release. An AI agent writes a news
article from it, checks the facts against real news, and stops for a human review. The journalist
edits the draft, an editor approves it, and it is published. Every step becomes an event in Kafka,
so the data platform and LLMOps can use it.

| Part | Technology |
|---|---|
| API | FastAPI, SQLAlchemy (async), PostgreSQL, Alembic |
| Events | Outbox table + relay → Redpanda (Kafka), Avro schemas |
| AI agent | LangGraph (with a Postgres checkpointer), LiteLLM with **free** models (Groq → OpenRouter → NVIDIA NIM) |
| RAG | Qdrant, local models (multilingual-e5-large, BGE reranker, BM25) |
| Live stream | Server-Sent Events through Redis pub/sub |
| Web app | Next.js 16 |
| Traces | Langfuse (traces + prompt registry) |
| Deploy | 2 Docker images, ready for Kubernetes |

## How it works

```mermaid
flowchart LR
    W[Web app<br/>Next.js] -->|REST + SSE| A[API<br/>FastAPI]
    A --> P[(PostgreSQL<br/>articles + outbox)]
    P --> R[Outbox relay]
    R --> K[(Redpanda<br/>Kafka)]
    K --> G[Agent worker<br/>LangGraph]
    G -->|tokens| X[(Redis)] -->|live stream| A
    G --> Q[(Qdrant<br/>news)]
    G --> P
    G -.-> L[Langfuse]
    K --> I[RAG indexer] --> Q
```

1. The journalist sends a press release. The API saves the article **and** an event in the
   outbox table, in one transaction. The API answers `202` at once.
2. The **relay** sends the outbox events to Kafka. No event is lost, even if Kafka is down.
3. The **agent worker** reads the event and runs the graph:
   `extract → research → write → fact_check → editorial → human_review`.
   The text appears word by word in the browser (SSE).
4. The graph **pauses** at `human_review`. Its state is saved in Postgres, so a crash or a restart
   does not lose the work.
5. The journalist edits, the editor approves or asks for changes, then publishes. The journalist
   gives feedback (stars + tags) for LLMOps.

## Quick start (local)

You need: Docker, Python 3.11 + [uv](https://docs.astral.sh/uv/), Node.js, and free API keys from
[Groq](https://console.groq.com), [OpenRouter](https://openrouter.ai) and
[NVIDIA NIM](https://build.nvidia.com).

```bash
cp .env.example .env        # then replace every <secret> (never commit .env)
make install                # Python packages
make dev-up                 # postgres, redpanda, qdrant, redis
make migrate                # create the tables
make topics                 # Kafka topics + Avro schemas
make seed-users             # demo users
make models                 # download the RAG models (2.7 GB, once)
make web-install            # web packages (once)
```

Then run each part in its own terminal:

```bash
make api        # API on http://localhost:8000 (Swagger: /docs)
make relay      # outbox → Kafka
make worker     # the AI agent
make indexer    # news → Qdrant (then `make replay-news` once, to load sample news)
make web        # web app on http://localhost:3001
```

Log in at http://localhost:3001 with a demo user and the password you set in
`DEMO_USER_PASSWORD`:

| User | Role | Can do |
|---|---|---|
| `sara@writeops.dev` | journalist | send, edit, rewrite with AI, give feedback |
| `karim@writeops.dev` | editor | everything above + approve, request changes, publish |
| `admin@writeops.dev` | admin | everything |
| `lina@writeops.dev` | prompt_reviewer | read only (LLMOps) |

**No API keys?** Set `LLM_PROVIDER=fake` in `.env`: the agent then runs with a fake model, offline.

## Run everything in Docker

```bash
make build      # images writeops/ai-app:dev and writeops/ai-web:dev
make up         # dev services + the whole app
make down       # stop the app (data stays)
```

Web app: http://localhost:3100. API: http://localhost:8100/docs.

One image for the Python side: the same image runs the API, the relay, the worker, the indexer and
the migrations, with a different command. Kubernetes details (commands, probes, memory, replicas):
[docs/steps/15-docker.md](docs/steps/15-docker.md).

## Langfuse (traces)

```bash
make langfuse-up    # local Langfuse on http://localhost:3000 (login dev@writeops.dev / langfuse-dev)
make prompts-push   # optional: copy prompts/ into the Langfuse prompt registry
```

Then put the local Langfuse project keys in `.env` (`LANGFUSE_PUBLIC_KEY` and
`LANGFUSE_SECRET_KEY`, as set in `deploy/docker-compose.langfuse.yml`) and restart the worker. Each article run is one trace: trace
id = `execution_id`, session = article id, one span per graph node, one generation per LLM call
with the prompt name and version. Empty keys = tracing off; the app still works.

## Tests

```bash
make down       # first: stop the app containers and `make worker`
make test       # 154 tests
make lint
```

The integration tests use the same database and Kafka as the app. A worker running at the same
time takes their messages and makes tests fail at random. Stop it first.

## Folder map

```
api/app/          FastAPI: routers, services, repositories, schemas
api/alembic/      database migrations
agent/            LangGraph graph, nodes, worker, LLM wrapper, tracing
rag/              chunking, indexer, retriever, reranker
web/              Next.js web app
prompts/          prompt files (YAML), with versions and labels
schemas/avro/     Kafka event schemas
scripts/          seed users, create topics, replay news, evaluation
data/             sample news, guidelines, golden press releases
deploy/           docker-compose files and the Python Dockerfile
tests/            unit and integration tests
docs/steps/       how each step was built, explained step by step
```

## Documentation

- [STEPS.md](STEPS.md): progress, decisions, acceptance criteria.
- [docs/steps/](docs/steps/README.md): one page per step (what, why, how to check it).
  Start with [the big picture](docs/steps/00-big-picture.md).

## Status

| Criterion | Status |
|---|---|
| T2-AC1: `202` + first token in < 5 s | ⚠️ stream works; first token ~20 s with free models |
| T2-AC2: resume after the worker is killed | ✅ |
| T2-AC3: `article.published` once per article | ⏳ to verify end to end |
| T2-AC4: Langfuse trace with prompt name + version | ✅ |
| T2-AC5: Qdrant down → "unverified" warning | ✅ |
| T2-AC6: journalist 403 / editor 200 on review | ✅ |

Left to do: Step 14 (end-to-end tests) and the demo script.
