SHELL := /bin/bash
COMPOSE := docker compose -f deploy/compose/docker-compose.yml --env-file .env
AIRFLOW_COMPOSE := docker compose -f deploy/compose/docker-compose.yml -f deploy/compose/docker-compose.airflow.yml --env-file .env

-include .env
MINIO_ROOT_USER ?= admin
MINIO_ROOT_PASSWORD ?= password123
POSTGRES_USER ?= writeops
POSTGRES_PASSWORD ?= writeops
POSTGRES_DB ?= writeops_app
export MINIO_ROOT_USER MINIO_ROOT_PASSWORD POSTGRES_USER POSTGRES_PASSWORD POSTGRES_DB

JARS_DIR := deploy/jars
ICEBERG_VERSION := 1.7.2
HADOOP_VERSION := 3.3.6
FLINK_IMAGE := flink:1.20.5-scala_2.12-java17
SPARK_IMAGE := apache/spark:3.5.10-java17
COMPOSE_NETWORK := team1-data_default
GDELT_QUERY ?= sourcelang:english
GDELT_WINDOW_MINUTES ?= 60
GOLD_CUTOFF ?= 2026-11-15T00:00:00+00:00
JUDGE_MODEL ?= openai/gpt-5.1
JUDGE_TEMPERATURE ?= 0.0
PROMPT_VERSION ?= correction-review-v1
JUDGE_PRICE_PER_1K_TOKENS ?= 0.002
ICEBERG_RETENTION_DAYS ?= 7
GX_INJECT_LEAKAGE ?= 0
FLINK_RUNTIME_JAR := $(JARS_DIR)/iceberg-flink-runtime-1.20-$(ICEBERG_VERSION).jar
AWS_JAR := $(JARS_DIR)/iceberg-aws-bundle-$(ICEBERG_VERSION).jar
SPARK_RUNTIME_JAR := $(JARS_DIR)/iceberg-spark-runtime-3.5_2.12-$(ICEBERG_VERSION).jar
HADOOP_API_JAR := $(JARS_DIR)/hadoop-client-api-$(HADOOP_VERSION).jar
HADOOP_RUNTIME_JAR := $(JARS_DIR)/hadoop-client-runtime-$(HADOOP_VERSION).jar
KAFKA_CONNECTOR_JAR := $(JARS_DIR)/flink-sql-connector-kafka-3.3.0-1.20.jar
AVRO_CONFLUENT_JAR := $(JARS_DIR)/flink-sql-avro-confluent-registry-1.20.5.jar

.PHONY: up down logs ps init buckets catalog-db topics jars smoke smoke-flink smoke-spark reset hooks lint test verify ingest dlq seed ingest-gdelt bronze bronze-cancel silver silver-feedback gold gold-metrics maintain gold-loop gx gx-extract contracts demo demo-fallback demo-report late-event backup restore spark-sql demo-skeleton metrics monitoring monitoring-down test-integration airflow-db airflow airflow-down airflow-logs airflow-check

up: jars
	$(COMPOSE) up -d --wait --wait-timeout 90
	$(MAKE) init

init: catalog-db buckets topics

down:
	$(COMPOSE) down

reset:
	$(COMPOSE) down -v

logs:
	$(COMPOSE) logs -f --tail=100

ps:
	$(COMPOSE) ps

buckets:
	docker exec team1-data-minio-1 mc alias set local http://localhost:9000 "$(MINIO_ROOT_USER)" "$(MINIO_ROOT_PASSWORD)"
	docker exec team1-data-minio-1 mc mb --ignore-existing local/warehouse local/landing
	docker exec team1-data-minio-1 mc ls local

catalog-db:
	@docker exec team1-data-postgres-1 psql -U "$(POSTGRES_USER)" -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = 'iceberg_catalog'" | grep -q 1 \
		|| docker exec team1-data-postgres-1 psql -U "$(POSTGRES_USER)" -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE iceberg_catalog"

topics:
	@existing="$$(docker exec team1-data-redpanda-1 rpk topic list --format text | awk 'NR>1 {print $$1}')"; \
	for spec in news.article.ingested:3 press-release.received:3 feedback.received:3 article.reviewed:3 quality.metric.calculated:3 dlq:1; do \
		name="$${spec%%:*}"; parts="$${spec##*:}"; \
		if grep -qx "$$name" <<<"$$existing"; then \
			echo "topic $$name exists"; \
		else \
			docker exec team1-data-redpanda-1 rpk topic create "$$name" -p "$$parts" -r 1 >/dev/null; \
			echo "topic $$name created"; \
		fi; \
	done
	@docker exec team1-data-redpanda-1 rpk topic list

ingest:
	uv run --frozen python -m ingest.poll $(INGEST_ARGS)

dlq:
	uv run --frozen python -m ingest.dlq $(DLQ_ARGS)

seed:
	uv run --frozen python -m ingest.seed $(SEED_ARGS)

ingest-gdelt:
	uv run --frozen python -m ingest.gdelt_doc \
		--query "$(GDELT_QUERY)" --window-minutes $(GDELT_WINDOW_MINUTES) $(GDELT_ARGS)

bronze-cancel:
	@running=$$(curl -fsS http://localhost:8082/jobs/overview | python3 -c 'import json,sys; print(" ".join(j["jid"] for j in json.load(sys.stdin)["jobs"] if j["name"] == "bronze-writer" and j["state"] in ("RUNNING", "RESTARTING", "INITIALIZING")))'); \
	for jid in $$running; do echo "bronze: cancelling $$jid"; curl -fsS -X PATCH "http://localhost:8082/jobs/$$jid?mode=cancel" >/dev/null; done; \
	if [ -n "$$running" ]; then sleep 2; fi

bronze: jars bronze-cancel
	@docker exec team1-data-flink-jobmanager-1 /opt/flink/bin/sql-client.sh \
		-Dexecution.target=remote \
		-Drest.address=localhost \
		-f /job/bronze_writer/bronze_writer.sql 2>&1 | tee $(JARS_DIR)/.flink-bronze-submit.log
	@if grep -q '\[ERROR\]' $(JARS_DIR)/.flink-bronze-submit.log; then \
		echo "bronze: job submission failed, see $(JARS_DIR)/.flink-bronze-submit.log" >&2; exit 1; \
	fi
	@grep -q 'Job ID:' $(JARS_DIR)/.flink-bronze-submit.log \
		|| { echo "bronze: no Job ID in submission output" >&2; exit 1; }
	@job="$$(grep -o 'Job ID: [a-f0-9]*' $(JARS_DIR)/.flink-bronze-submit.log | awk '{print $$3}' | tail -1)"; \
	for _ in $$(seq 1 30); do \
		done_n="$$(curl -s "http://localhost:8082/jobs/$$job/checkpoints" | grep -o '"completed":[0-9]*' | head -1 | cut -d: -f2)"; \
		if [ "$${done_n:-0}" -gt 0 ]; then \
			echo "bronze: checkpoint completed (job $$job)"; exit 0; \
		fi; \
		sleep 2; \
	done; \
	echo "bronze: job $$job produced no checkpoint within 60 s" >&2; exit 1

run: ingest bronze silver

silver: jars
	@set -o pipefail; docker run --rm --network $(COMPOSE_NETWORK) \
		-e AWS_REGION=us-east-1 \
		-e AWS_ACCESS_KEY_ID="$(MINIO_ROOT_USER)" \
		-e AWS_SECRET_ACCESS_KEY="$(MINIO_ROOT_PASSWORD)" \
		-e ICEBERG_REST_URI=http://iceberg-rest:8181 \
		-e S3_ENDPOINT=http://minio:9000 \
		-v "$(CURDIR)/$(SPARK_RUNTIME_JAR):/opt/spark/jars/iceberg-spark-runtime.jar:ro" \
		-v "$(CURDIR)/$(AWS_JAR):/opt/spark/jars/iceberg-aws-bundle.jar:ro" \
		-v "$(CURDIR)/spark/jobs:/jobs:ro" \
		$(SPARK_IMAGE) /opt/spark/bin/spark-submit \
			--master local[1] \
			--conf spark.ui.enabled=false \
			/jobs/silver_articles.py 2>&1 | tee $(JARS_DIR)/.silver.log
	@if grep -qE 'Traceback|^[0-9-]+ [0-9:,]+ ERROR ' $(JARS_DIR)/.silver.log; then \
		echo "silver: job failed, see $(JARS_DIR)/.silver.log" >&2; exit 1; \
	fi
	@grep -q 'silver: rows=' $(JARS_DIR)/.silver.log \
		|| { echo "silver: no row counts in output" >&2; exit 1; }

silver-feedback: jars
	@set -o pipefail; docker run --rm --network $(COMPOSE_NETWORK) \
		-e AWS_REGION=us-east-1 \
		-e AWS_ACCESS_KEY_ID="$(MINIO_ROOT_USER)" \
		-e AWS_SECRET_ACCESS_KEY="$(MINIO_ROOT_PASSWORD)" \
		-e ICEBERG_REST_URI=http://iceberg-rest:8181 \
		-e S3_ENDPOINT=http://minio:9000 \
		-v "$(CURDIR)/$(SPARK_RUNTIME_JAR):/opt/spark/jars/iceberg-spark-runtime.jar:ro" \
		-v "$(CURDIR)/$(AWS_JAR):/opt/spark/jars/iceberg-aws-bundle.jar:ro" \
		-v "$(CURDIR)/spark/jobs:/jobs:ro" \
		$(SPARK_IMAGE) /opt/spark/bin/spark-submit \
			--master local[1] \
			--conf spark.ui.enabled=false \
			/jobs/silver_feedback.py 2>&1 | tee $(JARS_DIR)/.silver-feedback.log
	@if grep -qE 'Traceback|^[0-9-]+ [0-9:,]+ ERROR ' $(JARS_DIR)/.silver-feedback.log; then \
		echo "silver-feedback: job failed, see $(JARS_DIR)/.silver-feedback.log" >&2; exit 1; \
	fi
	@grep -q 'silver_feedback: rows=' $(JARS_DIR)/.silver-feedback.log \
		|| { echo "silver-feedback: no row counts in output" >&2; exit 1; }

gold: jars
	@set -o pipefail; docker run --rm --network $(COMPOSE_NETWORK) \
		-e AWS_REGION=us-east-1 \
		-e AWS_ACCESS_KEY_ID="$(MINIO_ROOT_USER)" \
		-e AWS_SECRET_ACCESS_KEY="$(MINIO_ROOT_PASSWORD)" \
		-e ICEBERG_REST_URI=http://iceberg-rest:8181 \
		-e S3_ENDPOINT=http://minio:9000 \
		-e GOLD_CUTOFF="$(GOLD_CUTOFF)" \
		-e JUDGE_MODEL="$(JUDGE_MODEL)" \
		-e JUDGE_TEMPERATURE="$(JUDGE_TEMPERATURE)" \
		-e PROMPT_VERSION="$(PROMPT_VERSION)" \
		-e JUDGE_PRICE_PER_1K_TOKENS="$(JUDGE_PRICE_PER_1K_TOKENS)" \
		-v "$(CURDIR)/$(SPARK_RUNTIME_JAR):/opt/spark/jars/iceberg-spark-runtime.jar:ro" \
		-v "$(CURDIR)/$(AWS_JAR):/opt/spark/jars/iceberg-aws-bundle.jar:ro" \
		-v "$(CURDIR)/spark/jobs:/jobs:ro" \
		$(SPARK_IMAGE) /opt/spark/bin/spark-submit \
			--master local[1] \
			--conf spark.ui.enabled=false \
			/jobs/gold_datasets.py 2>&1 | tee $(JARS_DIR)/.gold.log
	@if grep -qE 'Traceback|^[0-9-]+ [0-9:,]+ ERROR ' $(JARS_DIR)/.gold.log; then \
		echo "gold: job failed, see $(JARS_DIR)/.gold.log" >&2; exit 1; \
	fi
	@grep -q 'gold: train=' $(JARS_DIR)/.gold.log \
		|| { echo "gold: no dataset counts in output" >&2; exit 1; }

gold-metrics: jars
	@set -o pipefail; docker run --rm --network $(COMPOSE_NETWORK) \
		-e AWS_REGION=us-east-1 \
		-e AWS_ACCESS_KEY_ID="$(MINIO_ROOT_USER)" \
		-e AWS_SECRET_ACCESS_KEY="$(MINIO_ROOT_PASSWORD)" \
		-e ICEBERG_REST_URI=http://iceberg-rest:8181 \
		-e S3_ENDPOINT=http://minio:9000 \
		-v "$(CURDIR)/$(SPARK_RUNTIME_JAR):/opt/spark/jars/iceberg-spark-runtime.jar:ro" \
		-v "$(CURDIR)/$(AWS_JAR):/opt/spark/jars/iceberg-aws-bundle.jar:ro" \
		-v "$(CURDIR)/spark/jobs:/jobs:ro" \
		$(SPARK_IMAGE) /opt/spark/bin/spark-submit \
			--master local[1] \
			--conf spark.ui.enabled=false \
			/jobs/gold_metrics.py 2>&1 | tee $(JARS_DIR)/.gold-metrics.log
	@if grep -qE 'Traceback|^[0-9-]+ [0-9:,]+ ERROR ' $(JARS_DIR)/.gold-metrics.log; then \
		echo "gold-metrics: job failed, see $(JARS_DIR)/.gold-metrics.log" >&2; exit 1; \
	fi
	@grep -q 'gold_metrics: quality_rows=' $(JARS_DIR)/.gold-metrics.log \
		|| { echo "gold-metrics: no row counts in output" >&2; exit 1; }

maintain: jars
	@set -o pipefail; docker run --rm --network $(COMPOSE_NETWORK) \
		-e AWS_REGION=us-east-1 \
		-e AWS_ACCESS_KEY_ID="$(MINIO_ROOT_USER)" \
		-e AWS_SECRET_ACCESS_KEY="$(MINIO_ROOT_PASSWORD)" \
		-e ICEBERG_REST_URI=http://iceberg-rest:8181 \
		-e S3_ENDPOINT=http://minio:9000 \
		-e ICEBERG_RETENTION_DAYS="$(ICEBERG_RETENTION_DAYS)" \
		-v "$(CURDIR)/$(SPARK_RUNTIME_JAR):/opt/spark/jars/iceberg-spark-runtime.jar:ro" \
		-v "$(CURDIR)/$(AWS_JAR):/opt/spark/jars/iceberg-aws-bundle.jar:ro" \
		-v "$(CURDIR)/spark/jobs:/jobs:ro" \
		$(SPARK_IMAGE) /opt/spark/bin/spark-submit \
			--master local[1] \
			--conf spark.ui.enabled=false \
			/jobs/maintain.py 2>&1 | tee $(JARS_DIR)/.maintain.log
	@if grep -qE 'Traceback|^[0-9-]+ [0-9:,]+ ERROR ' $(JARS_DIR)/.maintain.log; then \
		echo "maintain: job failed, see $(JARS_DIR)/.maintain.log" >&2; exit 1; \
	fi
	@grep -q 'maintain: ' $(JARS_DIR)/.maintain.log \
		|| { echo "maintain: no maintenance output" >&2; exit 1; }

gold-loop: seed silver-feedback gold gold-metrics

GX_DATA_DIR := quality/data

gx-extract: jars
	@mkdir -p $(GX_DATA_DIR) && chmod 0777 $(GX_DATA_DIR) 2>/dev/null || true
	@set -o pipefail; docker run --rm --network $(COMPOSE_NETWORK) \
		-e AWS_REGION=us-east-1 \
		-e AWS_ACCESS_KEY_ID="$(MINIO_ROOT_USER)" \
		-e AWS_SECRET_ACCESS_KEY="$(MINIO_ROOT_PASSWORD)" \
		-e ICEBERG_REST_URI=http://iceberg-rest:8181 \
		-e S3_ENDPOINT=http://minio:9000 \
		-e GX_DATA_DIR=/quality/data \
		-e GX_INJECT_LEAKAGE="$(GX_INJECT_LEAKAGE)" \
		-v "$(CURDIR)/$(SPARK_RUNTIME_JAR):/opt/spark/jars/iceberg-spark-runtime.jar:ro" \
		-v "$(CURDIR)/$(AWS_JAR):/opt/spark/jars/iceberg-aws-bundle.jar:ro" \
		-v "$(CURDIR)/spark/jobs:/jobs:ro" \
		-v "$(CURDIR)/quality:/quality" \
		$(SPARK_IMAGE) /opt/spark/bin/spark-submit \
			--master local[1] \
			--conf spark.ui.enabled=false \
			/jobs/gx_extract.py 2>&1 | tee $(JARS_DIR)/.gx-extract.log
	@grep -qE 'Traceback|^[0-9-]+ [0-9:,]+ ERROR ' $(JARS_DIR)/.gx-extract.log \
		&& { echo "gx-extract: job failed, see $(JARS_DIR)/.gx-extract.log" >&2; exit 1; } || true
	@grep -q 'gx-extract: bronze=' $(JARS_DIR)/.gx-extract.log \
		|| { echo "gx-extract: no extract counts in output" >&2; exit 1; }

gx: gx-extract
	uv run --frozen python -m quality.gx.run

contracts:
	uv run --frozen python -m quality.contracts

test-integration: gx contracts
	@curl -fsS "$${ICEBERG_REST_URI:-http://localhost:8181}/v1/config" > /dev/null
	@curl -fsS "$${FLINK_REST_URL:-http://localhost:8082}/overview" > /dev/null
	@echo "test-integration: stack, GX and contracts passed"

# Airflow runs the cron jobs as DAGs (airflow/dags/). The checkout is mounted at the same
# path as on the host, so `docker run -v $(CURDIR)/...` from a task resolves on the host.
DATA_PLATFORM_REPO := $(CURDIR)
AIRFLOW_UID ?= $(shell id -u)
DOCKER_GID ?= $(shell stat -c %g /var/run/docker.sock 2>/dev/null || echo 0)
AIRFLOW_PORT ?= 8085
export DATA_PLATFORM_REPO AIRFLOW_UID DOCKER_GID AIRFLOW_PORT

airflow-db:
	@docker exec team1-data-postgres-1 psql -U "$(POSTGRES_USER)" -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = 'airflow'" | grep -q 1 \
		|| docker exec team1-data-postgres-1 psql -U "$(POSTGRES_USER)" -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE airflow"

airflow: jars airflow-db
	$(AIRFLOW_COMPOSE) --profile airflow up -d --build airflow
	@for _ in $$(seq 1 60); do \
		if curl -fsS "http://localhost:$(AIRFLOW_PORT)/api/v2/monitor/health" >/dev/null 2>&1; then \
			echo "airflow: http://localhost:$(AIRFLOW_PORT)  (do not also run cron/batch.cron)"; exit 0; \
		fi; \
		sleep 3; \
	done; \
	echo "airflow: not healthy after 180 s, see make airflow-logs" >&2; exit 1

airflow-down:
	$(AIRFLOW_COMPOSE) --profile airflow stop airflow

airflow-logs:
	$(AIRFLOW_COMPOSE) --profile airflow logs -f --tail=100 airflow

# Fails if any DAG file does not import inside the running Airflow container.
airflow-check:
	@out="$$(docker exec team1-data-airflow-1 airflow dags list-import-errors -o plain 2>&1)"; \
	echo "$$out"; \
	if grep -qiE 'error|traceback' <<<"$$out" && ! grep -q 'No data found' <<<"$$out"; then exit 1; fi
	@docker exec team1-data-airflow-1 airflow dags list -o plain | grep -E 'news_ingest|lakehouse_batch|iceberg_maintenance|data_quality'

metrics:
	uv run --frozen python -m observability.exporter

monitoring:
	$(COMPOSE) --profile monitoring up -d prometheus grafana
	@mkdir -p deploy/jars
	@if [ -f /tmp/team1-data-metrics.pid ] && kill -0 "$$(cat /tmp/team1-data-metrics.pid)" 2>/dev/null; then \
		echo "metrics exporter already running (pid $$(cat /tmp/team1-data-metrics.pid))"; \
	else \
		nohup uv run --frozen python -m observability.exporter > deploy/jars/.metrics.log 2>&1 & \
		echo $$! > /tmp/team1-data-metrics.pid; \
		echo "metrics exporter started (pid $$(cat /tmp/team1-data-metrics.pid))"; \
	fi
	@echo "prometheus http://localhost:9090  grafana http://localhost:3000"

monitoring-down:
	@if [ -f /tmp/team1-data-metrics.pid ]; then kill "$$(cat /tmp/team1-data-metrics.pid)" 2>/dev/null || true; rm -f /tmp/team1-data-metrics.pid; fi
	$(COMPOSE) --profile monitoring stop prometheus grafana

demo-skeleton: up
	$(MAKE) run

demo: up
	$(MAKE) ingest INGEST_ARGS="--limit 5"
	$(MAKE) bronze
	$(MAKE) silver
	$(MAKE) seed
	$(MAKE) silver-feedback
	$(MAKE) gold
	$(MAKE) gold-metrics
	$(MAKE) gx
	$(MAKE) demo-report

demo-fallback: demo-report
	@echo "demo-fallback: rendered from pinned snapshots; no ingest required"

demo-report: jars
	@set -o pipefail; docker run --rm --network $(COMPOSE_NETWORK) \
		-e AWS_REGION=us-east-1 \
		-e AWS_ACCESS_KEY_ID="$(MINIO_ROOT_USER)" \
		-e AWS_SECRET_ACCESS_KEY="$(MINIO_ROOT_PASSWORD)" \
		-e ICEBERG_REST_URI=http://iceberg-rest:8181 \
		-e S3_ENDPOINT=http://minio:9000 \
		-v "$(CURDIR)/$(SPARK_RUNTIME_JAR):/opt/spark/jars/iceberg-spark-runtime.jar:ro" \
		-v "$(CURDIR)/$(AWS_JAR):/opt/spark/jars/iceberg-aws-bundle.jar:ro" \
		-v "$(CURDIR)/spark/jobs:/jobs:ro" \
		$(SPARK_IMAGE) /opt/spark/bin/spark-submit \
			--master local[1] \
			--conf spark.ui.enabled=false \
			/jobs/demo_report.py 2>&1 | tee $(JARS_DIR)/.demo-report.log
	@grep -qE 'Traceback|^[0-9-]+ [0-9:,]+ ERROR ' $(JARS_DIR)/.demo-report.log \
		&& { echo "demo-report: job failed, see $(JARS_DIR)/.demo-report.log" >&2; exit 1; } || true
	@grep -q 'demo: train=' $(JARS_DIR)/.demo-report.log \
		|| { echo "demo-report: no demo counts in output" >&2; exit 1; }

late-event:
	uv run --frozen python -m ingest.late_event $(LATE_ARGS)

BACKUP_DIR ?= backups/latest
FILE ?= restore_probe.sql

backup:
	scripts/backup.sh "$(BACKUP_DIR)"

restore:
	scripts/restore.sh "$(BACKUP_DIR)"

spark-sql: jars
	@set -o pipefail; docker run --rm --network $(COMPOSE_NETWORK) \
		-e AWS_REGION=us-east-1 \
		-e AWS_ACCESS_KEY_ID="$(MINIO_ROOT_USER)" \
		-e AWS_SECRET_ACCESS_KEY="$(MINIO_ROOT_PASSWORD)" \
		-v "$(CURDIR)/$(SPARK_RUNTIME_JAR):/opt/spark/jars/iceberg-spark-runtime.jar:ro" \
		-v "$(CURDIR)/$(AWS_JAR):/opt/spark/jars/iceberg-aws-bundle.jar:ro" \
		-v "$(CURDIR)/spark:/spark:ro" \
		$(SPARK_IMAGE) /opt/spark/bin/spark-sql \
			--master local[1] \
			--conf spark.ui.enabled=false \
			--conf spark.sql.extensions=org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions \
			--conf spark.sql.catalog.iceberg=org.apache.iceberg.spark.SparkCatalog \
			--conf spark.sql.catalog.iceberg.type=rest \
			--conf spark.sql.catalog.iceberg.uri=http://iceberg-rest:8181 \
			--conf spark.sql.catalog.iceberg.io-impl=org.apache.iceberg.aws.s3.S3FileIO \
			--conf spark.sql.catalog.iceberg.s3.endpoint=http://minio:9000 \
			--conf spark.sql.catalog.iceberg.s3.path-style-access=true \
			-f /spark/jobs/$(FILE)

smoke: jars smoke-flink smoke-spark

smoke-flink: jars
	@sed 's|__S3_ENDPOINT__|http://minio:9000|g' smoke/flink_smoke.sql > $(JARS_DIR)/.smoke-flink.sql
	@chmod 644 $(JARS_DIR)/.smoke-flink.sql
	@set -o pipefail; docker run --rm --network $(COMPOSE_NETWORK) \
		-e AWS_REGION=us-east-1 \
		-e AWS_ACCESS_KEY_ID="$(MINIO_ROOT_USER)" \
		-e AWS_SECRET_ACCESS_KEY="$(MINIO_ROOT_PASSWORD)" \
		-v "$(CURDIR)/$(FLINK_RUNTIME_JAR):/opt/flink/lib/iceberg-flink-runtime.jar:ro" \
		-v "$(CURDIR)/$(AWS_JAR):/opt/flink/lib/iceberg-aws-bundle.jar:ro" \
		-v "$(CURDIR)/$(HADOOP_API_JAR):/opt/flink/lib/hadoop-client-api.jar:ro" \
		-v "$(CURDIR)/$(HADOOP_RUNTIME_JAR):/opt/flink/lib/hadoop-client-runtime.jar:ro" \
		-v "$(CURDIR)/$(JARS_DIR)/.smoke-flink.sql:/smoke.sql:ro" \
		$(FLINK_IMAGE) /opt/flink/bin/sql-client.sh -Dblob.server.port=0 -f /smoke.sql 2>&1 \
		| tee $(JARS_DIR)/.smoke-flink.log
	@if grep -q '\[ERROR\]' $(JARS_DIR)/.smoke-flink.log; then \
		echo "smoke-flink: SQL statements failed, see $(JARS_DIR)/.smoke-flink.log" >&2; exit 1; \
	fi
	@grep -q 'SMOKE_OK:1' $(JARS_DIR)/.smoke-flink.log \
		|| { echo "smoke-flink: written row not found in query result" >&2; exit 1; }
	@echo "smoke-flink: ok"

smoke-spark: jars
	@set -o pipefail; docker run --rm --network $(COMPOSE_NETWORK) \
		-e AWS_REGION=us-east-1 \
		-e AWS_ACCESS_KEY_ID="$(MINIO_ROOT_USER)" \
		-e AWS_SECRET_ACCESS_KEY="$(MINIO_ROOT_PASSWORD)" \
		-v "$(CURDIR)/$(SPARK_RUNTIME_JAR):/opt/spark/jars/iceberg-spark-runtime.jar:ro" \
		-v "$(CURDIR)/$(AWS_JAR):/opt/spark/jars/iceberg-aws-bundle.jar:ro" \
		-v "$(CURDIR)/smoke/spark_smoke.sql:/smoke.sql:ro" \
		$(SPARK_IMAGE) /opt/spark/bin/spark-sql \
			--master local[1] \
			--conf spark.ui.enabled=false \
			--conf spark.sql.extensions=org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions \
			--conf spark.sql.catalog.iceberg=org.apache.iceberg.spark.SparkCatalog \
			--conf spark.sql.catalog.iceberg.type=rest \
			--conf spark.sql.catalog.iceberg.uri=http://iceberg-rest:8181 \
			--conf spark.sql.catalog.iceberg.io-impl=org.apache.iceberg.aws.s3.S3FileIO \
			--conf spark.sql.catalog.iceberg.s3.endpoint=http://minio:9000 \
			--conf spark.sql.catalog.iceberg.s3.path-style-access=true \
			-f /smoke.sql 2>&1 | tee $(JARS_DIR)/.smoke-spark.log
	@grep -qE '^1[[:space:]]+smoke-event-1' $(JARS_DIR)/.smoke-spark.log \
		|| { echo "smoke-spark: silver row missing or wrong" >&2; exit 1; }
	@echo "smoke-spark: ok"

jars:
	@mkdir -p $(JARS_DIR)
	@for jar in iceberg-flink-runtime-1.20-$(ICEBERG_VERSION).jar iceberg-aws-bundle-$(ICEBERG_VERSION).jar iceberg-spark-runtime-3.5_2.12-$(ICEBERG_VERSION).jar; do \
		if [ ! -s "$(JARS_DIR)/$$jar" ]; then \
			dir="$${jar%-$(ICEBERG_VERSION).jar}"; \
			echo "downloading $$jar"; \
			curl -fsSL --retry 3 -o "$(JARS_DIR)/$$jar" \
				"https://repo1.maven.org/maven2/org/apache/iceberg/$$dir/$(ICEBERG_VERSION)/$$jar"; \
		fi; \
	done
	@for jar in hadoop-client-api-$(HADOOP_VERSION).jar hadoop-client-runtime-$(HADOOP_VERSION).jar; do \
		if [ ! -s "$(JARS_DIR)/$$jar" ]; then \
			dir="$${jar%-$(HADOOP_VERSION).jar}"; \
			echo "downloading $$jar"; \
			curl -fsSL --retry 3 -o "$(JARS_DIR)/$$jar" \
				"https://repo1.maven.org/maven2/org/apache/hadoop/$$dir/$(HADOOP_VERSION)/$$jar"; \
		fi; \
	done
	@for spec in \
		"flink-sql-connector-kafka-3.3.0-1.20.jar|org/apache/flink/flink-sql-connector-kafka/3.3.0-1.20" \
		"flink-sql-avro-confluent-registry-1.20.5.jar|org/apache/flink/flink-sql-avro-confluent-registry/1.20.5" \
		"flink-statebackend-rocksdb-1.20.5.jar|org/apache/flink/flink-statebackend-rocksdb/1.20.5" \
		"frocksdbjni-6.20.3-ververica-2.0.jar|com/ververica/frocksdbjni/6.20.3-ververica-2.0"; do \
		jar="$${spec%%|*}"; dir="$${spec##*|}"; \
		if [ ! -s "$(JARS_DIR)/$$jar" ]; then \
			echo "downloading $$jar"; \
			curl -fsSL --retry 3 -o "$(JARS_DIR)/$$jar" \
				"https://repo1.maven.org/maven2/$$dir/$$jar"; \
		fi; \
	done
	@cd $(JARS_DIR) && sha256sum -c SHA256SUMS

hooks:
	git config core.hooksPath data-platform/.githooks
	@echo "Git hooks enabled: .githooks/pre-commit"

lint:
	uv run --frozen ruff check .
	uv run --frozen ruff format --check .

test:
	uv run --frozen pytest tests/unit -q

schema-check:
	uv run --frozen python scripts/check_schemas.py

verify: lint test schema-check contracts
	docker compose -f deploy/compose/docker-compose.yml config -q
	$(AIRFLOW_COMPOSE) --profile airflow config -q
