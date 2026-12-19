# AI Application — WriteOps App: explained step by step

> **New here? Start with [The whole project in simple words](00-big-picture.md).**
> Don't know a word? Look it up in the [Glossary](glossary.md).

These pages explain what was built in each step, why, and how to check it yourself.
Read them in order. Each page starts with 3 simple parts:

- **In simple words**: the step in 5 lines, no jargon
- **The story**: what happens to Sara's press release in this step
- **Remember this**: 3 points to say in the presentation

Then the details:

1. **Goal**: what the step gives the project
2. **Key ideas**: the few words you need to understand it
3. **Files**: what each file does and why it exists
4. **How it works**: the flow, with a real example
5. **How to check it**: commands and the result you should see
6. **Questions you may get**: short answers for the presentation

| Step | Page | One sentence |
|---|---|---|
| 1 | [Setup](01-setup.md) | The project runs: Python environment, settings, dev services, `GET /healthz`. |
| 2 | [Database](02-database.md) | 7 PostgreSQL tables, created and versioned with Alembic. |
| 3 | [Login and roles](03-login-and-roles.md) | Users log in with JWT; each role may do only certain actions. |
| 4 | [API endpoints](04-api-endpoints.md) | The journalist's full story through the API: submit → edit → review → publish → feedback. |
| 5 | [Outbox + Kafka events](05-outbox-and-events.md) | Every business change becomes an event in Redpanda, in Data Platform's format, never lost. |
| 6 | [LLM wrapper (LiteLLM)](06-llm-wrapper.md) | One interface to free models on Groq, OpenRouter and NVIDIA NIM, with fallback, JSON checks and a cost cap. |
| 7 | [Agent + RAG deep dive (FR)](07-agent-and-rag-deep-dive.md) | The LangGraph agent (built) and the advanced RAG (Step 9), in depth, with interview questions. |
| 8 | [Kafka worker (FR)](08-worker.md) | Reads Kafka, runs the agent, saves the draft, waits for the human, resumes after a crash. |
| 9 | [RAG with Qdrant (FR)](09-rag.md) | Data Platform's news in Qdrant; hybrid search + judge; citations; measured with hit@6 / MRR. |
| 10 | [Live stream SSE + Redis (FR)](10-stream.md) | The worker sends progress and the draft's words to Redis; the API passes them to the browser. |
| 11 | [Frontend Next.js (FR)](11-frontend.md) | The web app: design system, login, profile; then dashboard, editor, review (in parts). |
| 12 | [Langfuse, prompt registry, classifier (FR)](12-langfuse.md) | Every agent run is a Langfuse trace (id = execution_id); prompts from YAML or Langfuse; MLOps Platform suggests feedback tags. |
| 15 | [Docker, ready for Kubernetes (FR)](15-docker.md) | 2 images (Python services + web), compose for the whole app, and the run sheet for MLOps Platform. |

## The big picture (where AI Application sits)

```
Data Platform (data)          AI Application (this project)                         LLMOps / MLOps Platform
-------------          ------------------------------------          ---------------
news feeds  ──► Kafka ──► RAG index (Step 9)
                 ▲
                 │ events (Step 5)
journalist ──► Web (Step 11) ──► API (Steps 1-5) ──► PostgreSQL
                                   │
                                   └─► Kafka ──► AI worker (Steps 6-8) ──► LiteLLM ──► Groq / OpenRouter / NVIDIA NIM
                                                       │                    Langfuse (LLMOps)
                                                       └─► draft back        classifier (MLOps Platform)
```

- **Data Platform** brings news into Kafka and stores every event in the data lake.
- **AI Application** (you) is the app: the API, the AI agent that writes drafts, and the web screens.
- **LLMOps** watches the AI quality (Langfuse, prompts). **MLOps Platform** runs the platform and the classifier.

## Start everything from zero

```bash
make install       # Python packages (uv)
make dev-up        # postgres, redpanda, qdrant, redis, pgadmin, redpanda-console
make migrate       # create the 7 tables
make seed-users    # sara, karim, admin, lina, ali  (password in .env: DEMO_USER_PASSWORD)
make topics        # Kafka topics + Avro schemas
make api           # API on http://localhost:8000  (Swagger: /docs)
make relay         # in a second terminal: sends events to Redpanda
make worker        # in a third terminal: the AI agent worker (Step 8)
make models        # once: the 3 local RAG models (2.7 GB, Step 9)
make indexer       # in a fourth terminal: news -> Qdrant (Step 9)
make replay-news   # send Data Platform's sample news to Kafka (Step 9)
make test          # all tests
make llm-smoke     # real LLM check (free models, 8 short requests)
make web           # Step 11: web app on http://localhost:3001 (needs make api)
make stream-check  # Step 10: 1 real article, time of each step (api + relay + worker on)
```

## Web pages you can open (dev)

| URL | What you see |
|---|---|
| http://localhost:8000/docs | Swagger: try every API endpoint |
| http://localhost:5050 | pgAdmin: the database tables (password `writeops`) |
| http://localhost:8090 | Redpanda Console: topics, messages, schemas |
| http://localhost:6333/dashboard | Qdrant: vector collections (used from Step 9) |
