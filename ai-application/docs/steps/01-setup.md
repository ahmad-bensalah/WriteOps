# Step 1 — Setup

> **In simple words**
> Before building anything, the project must *run*. This step installs the Python libraries,
> puts all settings (addresses, passwords, keys) in one file called `.env`, starts the services
> we need (database, Kafka, …) with Docker, and starts a tiny server that answers "I am OK".
> If `/healthz` says `{"status":"ok"}`, the ground is ready.

**The story:** you open a terminal and type `make dev-up`. Docker starts 6 small "boxes":
the database, Kafka, Qdrant, Redis, pgAdmin and Redpanda Console. Then `make api` starts our server. You open
`http://localhost:8000/healthz` in the browser and see `{"status":"ok"}`. Nothing smart yet, but
everything is connected.

**Remember this (for the presentation):**
1. All settings are in `.env`; secrets are never in the code or in git.
2. We copied only the parts of Data Platform's stack we talk to (PostgreSQL + Redpanda), with the same settings;
   switching to their real stack = 3 lines in `.env`.
3. One command per job: `make dev-up`, `make api`, `make test`.

---

## Goal

The project starts and answers. Nothing smart yet: we only prove the base works.

**Done when:** `GET http://localhost:8000/healthz` returns `{"status":"ok"}`.

## Key ideas

| Word | Meaning |
|---|---|
| **uv** | A fast tool that installs Python packages and makes the `.venv` folder. `uv run X` runs X inside it. |
| **FastAPI** | The Python web framework for the API. It also writes the Swagger page (`/docs`) from the code. |
| **Settings / `.env`** | All values that change between machines (passwords, URLs, keys) live in `.env`, not in the code. |
| **Docker Compose** | Starts several services (PostgreSQL, Redpanda, …) with one command. |
| **Health check** | A tiny endpoint that says "I am alive". Docker, Kubernetes and Datadog call it. |

## Files

| File | What it does | Why |
|---|---|---|
| `pyproject.toml` | The list of Python packages + settings for pytest and ruff | One place for dependencies; `uv sync` installs them all |
| `uv.lock` | Exact versions of every package | Same versions on every machine |
| `.env.example` | Template of all settings, with safe values | Teammates copy it to `.env` |
| `.env` | Your real settings (JWT secret, Groq key) | **Never committed** (in `.gitignore`) |
| `api/app/config.py` | Reads `.env` into one `Settings` object | The code asks `get_settings().database_url`, never reads files itself |
| `api/app/logging_setup.py` | Logs as JSON lines | Datadog can read and search JSON logs (Step 13) |
| `api/app/main.py` | Creates the FastAPI app, CORS, error format, routers | The entry point: `uvicorn app.main:app` |
| `api/app/routers/health.py` | `GET /healthz` and `GET /readyz` | Liveness / readiness checks |
| `Makefile` | Short commands: `make api`, `make test`, … | Easy to remember, same for everybody |
| `deploy/docker-compose.dev.yml` | Dev services (see below) | One command to start all of them |
| `deploy/pgadmin/servers.json` | pgAdmin already knows our database | Open pgAdmin and the server is there |

### Dev services (`make dev-up`)

| Service | Port | Whose | Why |
|---|---|---|---|
| PostgreSQL 16 | 5432 | copy of Data Platform's | Our tables (database `writeops_app`) |
| Redpanda (Kafka) + Schema Registry | 19092, 8081 | copy of Data Platform's | Events between teams |
| Qdrant | 6333 | AI Application | Vector search for RAG (Step 9) |
| Redis | 6379 | AI Application | Live words of the draft (Step 10) |
| pgAdmin | 5050 | dev tool | See the tables in a browser |
| Redpanda Console | 8090 | dev tool | See topics and messages (8080 is kept for MLOps Platform's classifier) |

**Why a copy of Data Platform's services?** Data Platform's full stack (Flink, Spark, MinIO, …) does not run on this
machine. We copied only what AI Application talks to, **with the same images, ports and users**.
To use the real Data Platform stack later, change 3 lines in `.env`:
`DATABASE_URL`, `KAFKA_BOOTSTRAP`, `SCHEMA_REGISTRY_URL`. No code change.

## How it works

```
make api
  └─► uvicorn starts api/app/main.py
        ├─ config.py reads .env          (e.g. DATABASE_URL, JWT_SECRET)
        ├─ logging_setup.py: JSON logs
        └─ routers are added: /healthz, /api/v1/...

browser → GET /healthz → health.py → {"status": "ok"}
```

## How to check it

```bash
make install
make dev-up && make dev-ps          # all services "running"
make api                            # in another terminal:
curl localhost:8000/healthz         # {"status":"ok"}
```

Open http://localhost:8000/docs: you see the Swagger page.

## Questions you may get

- **Why FastAPI and not Flask/Django?** It is async (one server handles many waiting requests),
  validates data with Pydantic, and writes the API docs for free. The handbook asks for it.
- **Where is the Groq key?** In `.env` (`GROQ_API_KEY`). Never in the code, never in git.
- **Why not one `docker-compose.yml` in the root?** This file is only for development services.
  The full app compose file (api, worker, web) comes in Step 15.
