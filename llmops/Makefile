SHELL := /bin/bash
UV := uv run --frozen
-include .env

PROMPT ?= article-writer
CASES ?= evaluation/datasets/seed_cases.jsonl
TARGET ?= numbers_accuracy
REPORT ?= reports/eval.json
TO ?= db
DAYS ?= 14
REGISTRY_PORT ?= 8010
APP_DATABASE_URL ?= postgresql+psycopg://writeops:writeops@localhost:5432/writeops_app
# Containers of the AI application's dev stack (ai-application: make dev-up). LLMOps shares its
# Postgres (database `llmops`) and Redpanda. With the data-platform stack instead, pass
# REDPANDA=team1-data-redpanda-1 POSTGRES=team1-data-postgres-1 (see RUNBOOK.md, ports).
REDPANDA ?= team2-dev-redpanda-1
POSTGRES ?= team2-dev-postgres-1

.PHONY: help install lock lint format test verify db topics registry relay feedback detect \
	seed-feedback issues generate eval eval-candidate gates export-cases clean

help:  ## list targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-16s %s\n", $$1, $$2}'

lock:  ## create uv.lock (first time, needs network)
	uv lock

install:  ## install core + service + lakehouse deps
	uv sync --frozen --extra services --extra lakehouse

lint:  ## ruff check + format check
	$(UV) ruff check .
	$(UV) ruff format --check .

format:  ## ruff format
	$(UV) ruff format .

test:  ## unit tests (no services, no keys)
	$(UV) pytest tests/unit -q

verify: lint test  ## lint + unit tests

db:  ## create the `llmops` database on the shared Postgres
	@docker exec $(POSTGRES) psql -U writeops -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = 'llmops'" | grep -q 1 \
		|| docker exec $(POSTGRES) psql -U writeops -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE llmops"

topics:  ## create the prompt.* topics on the shared Redpanda
	@for t in prompt.candidate.created prompt.candidate.evaluated prompt.version.promoted; do \
		docker exec $(REDPANDA) rpk topic create "$$t" -p 3 -r 1 2>&1 | grep -v 'TOPIC_ALREADY_EXISTS' || true; \
	done
	@docker exec $(REDPANDA) rpk topic list | grep -E 'prompt\.|feedback|quality'

registry:  ## prompt registry API on :8010 (Swagger /docs)
	$(UV) uvicorn registry.main:app --host 0.0.0.0 --port $(REGISTRY_PORT) --reload

relay:  ## outbox -> Kafka (ONCE=1 for one pass)
	$(UV) python -m registry.relay $(if $(ONCE),--once,)

feedback:  ## consume feedback.received into corrections (+ Langfuse scores); MAX=N to stop
	$(UV) python -m feedback.cli consume $(if $(MAX),--max $(MAX),)

seed-feedback:  ## LLMOPS-AC3 seed: 10 corrections, 4 articles, 2 reviewers (TO=db|kafka)
	$(UV) python -m feedback.cli seed --to $(TO)

detect:  ## find recurring issues in the last DAYS days
	$(UV) python -m feedback.cli detect --days $(DAYS)

issues:  ## print stored issues as JSON
	$(UV) python -m feedback.cli show

generate:  ## propose a candidate for ISSUE=<issue_id>
	@test -n "$(ISSUE)" || { echo "usage: make generate ISSUE=C-..." >&2; exit 2; }
	$(UV) python -m improvement.cli generate --issue $(ISSUE) --prompt $(PROMPT)

eval:  ## evaluate CANDIDATE_FILE=<yaml> vs production on CASES
	@test -n "$(CANDIDATE_FILE)" || { echo "usage: make eval CANDIDATE_FILE=path.yaml" >&2; exit 2; }
	$(UV) python -m evaluation.cli run --prompt $(PROMPT) --candidate-file $(CANDIDATE_FILE) \
		--cases $(CASES) --target $(TARGET) --out $(REPORT) $(EVAL_ARGS)

eval-candidate:  ## evaluate registry CANDIDATE=<id> and record the report (--submit)
	@test -n "$(CANDIDATE)" || { echo "usage: make eval-candidate CANDIDATE=cand-..." >&2; exit 2; }
	$(UV) python -m evaluation.cli run --prompt $(PROMPT) --candidate-id $(CANDIDATE) \
		--cases $(CASES) --target $(TARGET) --out reports/$(CANDIDATE).json --submit $(EVAL_ARGS)

gates:  ## exit 1 if REPORT fails a gate (the CI stage)
	$(UV) python -m evaluation.cli gates $(REPORT)

export-cases:  ## build evaluation/datasets/app_cases.jsonl from the app DB (EXCLUDE=file)
	$(UV) python -m evaluation.export_cases --database-url "$(APP_DATABASE_URL)" \
		$(if $(EXCLUDE),--exclude-articles $(EXCLUDE),)

clean:  ## remove local reports, candidates and the SQLite file
	rm -rf reports candidates llmops.db
