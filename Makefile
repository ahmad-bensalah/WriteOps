SHELL := /bin/bash
COMPOSE := docker compose -f deploy/compose/docker-compose.yml --env-file .env

.PHONY: up down logs ps buckets smoke reset hooks lint test verify

up:
	$(COMPOSE) up -d

down:
	$(COMPOSE) down

reset:
	$(COMPOSE) down -v

logs:
	$(COMPOSE) logs -f --tail=100

ps:
	$(COMPOSE) ps

buckets:
	docker exec team1-data-minio-1 mc alias set local http://localhost:9000 "$$MINIO_ROOT_USER" "$$MINIO_ROOT_PASSWORD"
	docker exec team1-data-minio-1 mc mb -p local/warehouse local/landing || true

smoke:
	@echo "Phase 0 smoke: see notes/2026-12-05-phase-0-bootstrap.md (version matrix not yet proven)"

hooks:
	git config core.hooksPath .githooks
	@echo "Git hooks enabled: .githooks/pre-commit"

lint:
	uv run --frozen ruff check .
	uv run --frozen ruff format --check .

test:
	uv run --frozen pytest tests/unit -q

verify: lint test
	docker compose -f deploy/compose/docker-compose.yml config -q
