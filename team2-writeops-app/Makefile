# WriteOps Team 2 - one command per task.  `make help` lists them.
.PHONY: help install api test lint dev-up dev-down dev-ps migrate seed-users topics relay llm-smoke agent-demo worker models indexer replay-news export-team1-sample eval-retrieval stream-check web web-install langfuse-up langfuse-down prompts-push build up down

help:            ## list commands
	@grep -E '^[a-z-]+:.*##' Makefile | sed 's/:.*##/ -/'

install:         ## install Python dependencies
	uv sync

api:             ## run the API with auto-reload on :8000 (Swagger at /docs)
	cd api && uv run uvicorn app.main:app --reload --port 8000

test:            ## run all tests
	uv run pytest -q

lint:            ## check code style
	uv run ruff check .

DEV := docker compose -f deploy/docker-compose.dev.yml

dev-up:          ## start dev services: postgres, redpanda, qdrant, redis, pgadmin
	$(DEV) up -d

dev-down:        ## stop dev services (data is kept)
	$(DEV) down

APP := docker compose -f deploy/docker-compose.app.yml

build:           ## Step 15: build the 2 images (Python services + web) used by compose and Kubernetes
	$(APP) build

up:              ## Step 15: dev services + the whole app in containers (web :3100, API :8100)
	$(DEV) up -d
	$(APP) up -d

down:            ## Step 15: stop the app containers (dev services and data stay)
	$(APP) down

LANGFUSE := docker compose -f deploy/docker-compose.langfuse.yml

langfuse-up:     ## Step 12: local Langfuse (stand-in for Team 3) on http://localhost:3000
	$(LANGFUSE) up -d

langfuse-down:   ## stop the local Langfuse (traces are kept)
	$(LANGFUSE) down

prompts-push:    ## Step 12: copy prompts/*.yaml into the Langfuse prompt registry
	uv run python scripts/push_prompts_to_langfuse.py

dev-ps:          ## show dev services status
	$(DEV) ps

migrate:         ## create / update the database tables (Alembic)
	cd api && uv run alembic upgrade head

seed-users:      ## create demo users: sara (journalist), karim (editor), admin, lina (prompt_reviewer)
	uv run python scripts/seed_users.py

topics:          ## create Kafka topics + register Avro schemas (dev: Team 1 baseline first)
	uv run python scripts/create_topics.py --team1-baseline

relay:           ## send outbox events to Redpanda every 500 ms (Ctrl+C to stop)
	cd api && uv run python -m app.services.outbox_relay

llm-smoke:       ## Step 6: one short real call per free model + fallback + streaming check
	uv run python scripts/llm_smoke.py

worker:          ## Step 8: agent worker - reads Kafka, runs the agent, saves drafts (Ctrl+C to stop)
	uv run python -m agent.worker

agent-demo:      ## Step 7: run the agent on data/sample_press_release.json (real free models)
	uv run python scripts/run_agent.py $(ARGS)

models:          ## Step 9: download the 3 local RAG models into models/ (2.7 GB, once)
	HF_HUB_DISABLE_XET=1 uv run python scripts/download_models.py

indexer:         ## Step 9: RAG indexer - Kafka news.article.ingested -> Qdrant (Ctrl+C to stop)
	uv run python -m rag.indexer

replay-news:     ## Step 9: send Team 1's real sample news (data/team1_sample/) to Kafka
	uv run python scripts/replay_team1.py

export-team1-sample: ## Step 9: refresh data/team1_sample/ with Team 1's own poller (internet)
	uv run python scripts/export_team1_sample.py

eval-retrieval:  ## Step 9: hit rate@6 + MRR table: dense -> hybrid -> hybrid+rerank
	uv run python scripts/eval_retrieval.py

stream-check:    ## Step 10: T2-AC1 - submit 1 press release, time the live stream (api+relay+worker on)
	uv run python scripts/stream_check.py

web-install:     ## Step 11: install the web app's packages (Node.js, once)
	cd web && npm install

web:             ## Step 11: web app on http://localhost:3001 (needs `make api`)
	cd web && npm run dev
