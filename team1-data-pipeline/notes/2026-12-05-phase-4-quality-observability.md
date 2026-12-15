# 2026-12-05 — Phase 4: quality gates, contracts and observability

Checklist (all tasks closed):

- [x] 1. Great Expectations suite A: bronze envelope and schema validity.
- [x] 2. Great Expectations suite B: gold split and leakage invariants, proven to fail on an
      injected future row.
- [x] 3. Versioned YAML contracts for both gold tables, validated in `make verify`.
- [x] 4. Prometheus exporter for freshness, consumer lag, DLQ depth, checkpoint duration and
      gold row counts.
- [x] 5. One Grafana dashboard with the five panels behind an optional Compose profile.
- [x] 6. Host cron schedule for ingest, the batch layer and Iceberg maintenance.
- [x] 7. `make test-integration` wraps the gates and probes the live stack.

## 1. Bronze GX suite

**What it is** — a Great Expectations suite over a Parquet extract of
`iceberg.bronze.news_articles_raw`: exact column set, `event_type` restricted to the article
family, `event_id` non-null and 64 hex characters, `source`/`schema_version`/`ingested_at`/
`event_time` non-null, and a non-null payload.

**Why we did it** — GX guards the envelope contract at the point where malformed data is
cheapest to catch. Uniqueness is deliberately not asserted: bronze is append-only by design,
so duplicate `event_id`s are expected and belong to the silver MERGE, not to a failing gate.

**What we implemented** — `spark/jobs/gx_extract.py` writes the extract (Spark image, Iceberg
REST); `quality/gx/checks.py` defines the suite; `quality/gx/run.py` runs both suites and
writes `quality/gx/results/latest.json`. `make gx` builds the extract and runs the checks.

**Proof** — `make gx` reports `gx bronze_envelope: 9/9 passed` and `gx: all checks passed`.

## 2. Gold split and leakage suite

**What it is** — the suite that protects the thesis: train and eval column sets, non-empty
splits, no `doc_id` overlap, `eval_min_created_at > train_max_created_at`, only `train` in the
training table, only `eval` in the eval table, non-null judge fields and snapshot ids, and the
pinned judge temperature.

**Why we did it** — a silent leak invalidates every model comparison built on these tables. The
suite is written to fail on the smallest leak, not to describe the happy path.

**What we implemented** — the extract unions one row with `created_at + INTERVAL 365 DAYS`
when `GX_INJECT_LEAKAGE=1`, so the failure path is testable without touching real data.

**Proof** — normal run: `gold_split_leakage: 19/19 passed`. Injected run:

    make gx GX_INJECT_LEAKAGE=1
    gx gold_split_leakage: FAIL train before eval
    gx gold_split_leakage: 17/19 passed
    exit 2

## 3. Contract files

**What it is** — `contracts/gold_correction_training_set.yml` and
`contracts/gold_llm_eval_set.yml` describe the table, every column type, nullability, the split
column and its single allowed value.

**Why we did it** — the Python column tuples are an implementation detail; the YAML is the
published contract. Checking both against each other in CI catches the case where a job adds a
column and forgets the contract.

**What we implemented** — `quality/contracts.py` loads each file, compares the exact column
set and types against `spark.jobs.gold_sql`, and enforces the split restriction. `make verify`
includes `contracts`.

**Proof** — `contracts: 2 gold contracts valid`; unit tests cover wrong type, missing column,
forbidden split and malformed YAML.

## 4. Metrics exporter

**What it is** — `observability/exporter.py`, a host-side Prometheus exporter on port 9108
serving `/metrics` and `/healthz`. Every scrape computes:

| Metric | Source |
|---|---|
| `writeops_ingest_freshness_seconds` | newest Kafka message timestamp across the four ingested topics |
| `writeops_consumer_lag_messages{group}` | committed Flink offsets vs high watermarks |
| `writeops_dlq_messages_total` | sum of `dlq` end offsets |
| `writeops_checkpoint_duration_seconds`, `..._completed_total` | Flink REST checkpoint API |
| `writeops_gold_rows{table}` | Iceberg REST current-snapshot `total-records` |

**Why we did it** — freshness, lag and DLQ depth are the three ways this pipeline fails
quietly. A backend failure omits only its own metric, so one broken dependency does not blind
the dashboard.

**What we implemented** — stdlib HTTP server, 10 s cache, env-configurable
`KAFKA_BOOTSTRAP_SERVERS`, `FLINK_REST_URL`, `ICEBERG_REST_URI`, `METRICS_PORT`. Two bugs were
found against the live stack: the Iceberg response nests metadata under `metadata` (gold rows
were silently empty), and `AdminClient.list_consumer_group_offsets` needs
`ConsumerGroupTopicPartitions` + `request_timeout` and returns an object with
`topic_partitions` (lag was silently empty). Both fixed and the live scrape now shows all
families.

**Proof** — live scrape after a poll:

    writeops_ingest_freshness_seconds 14.1        (was 661.5 before the poll)
    writeops_consumer_lag_messages{group="flink-bronze-news-articles"} 0.0
    writeops_dlq_messages_total 20.0
    writeops_checkpoint_completed_total 68.0
    writeops_gold_rows{table="correction_training_set"} 14.0
    writeops_gold_rows{table="llm_eval_set"} 6.0

The DLQ count of 20 is the historical feedback quarantine from the `created_at` type bug; the
inspector does not consume it, so the evidence stays visible.

## 5. Grafana dashboard

**What it is** — provisioning for one Prometheus datasource and one dashboard
(`writeops-phase4`), with panels for freshness (yellow at 1800 s, red at 2100 s), DLQ depth,
gold row counts, lag by group and checkpoint duration.

**Why we did it** — T1-AC6 is a visual criterion. The dashboard is the demo surface; alerting
infrastructure beyond one Grafana is an explicit non-goal.

**What we implemented** — `deploy/monitoring/prometheus.yml` scrapes
`host.docker.internal:9108` every 15 s; Grafana is anonymous-viewer with provisioning mounted;
both services sit behind the `monitoring` profile so the default stack is unchanged.

**Proof** — `make monitoring`, then: Prometheus target `writeops` is `up`; the freshness query
returns the exporter value; Grafana `/api/health` returns 200 and `/api/search?type=dash-db`
lists `WriteOps ingestion` (`uid=writeops-phase4`). The red state above 35 minutes is
implemented as the panel threshold; it was not observed live because that requires 35 minutes
of silence, which the 5-minute cron is designed to prevent.

## 6. Host schedule

**What it is** — three cron entries: ingest every 5 minutes, the batch layer every 10 minutes,
Iceberg compaction and snapshot expiry nightly at 03:17.

**Why we did it** — PLAN puts scheduled work on the host, not in Flink. Non-blocking `flock`
means a slow run skips a tick instead of stacking.

**What we implemented** — `cron/ingest.sh`, `cron/batch.sh`, the existing
`cron/iceberg-maintenance.sh`, and `cron/batch.cron` with the install lines.

**Proof** — `bash -n` passes on all three scripts; `cron/README.md` documents installation and
logs. The scripts were not installed in the demo crontab; they are the deployment artifact.

## 7. `make test-integration`

**What it is** — the command from the command contract that runs the gates against a live
stack: GX, contracts, plus Iceberg REST and Flink REST probes.

**Why we did it** — §13 lists it and Phase 4 needs one command that fails when the live
environment is not trustworthy.

**What we implemented** — `test-integration: gx contracts`, then `curl -fsS` against
`/v1/config` and `/overview`.

**Proof** — `test-integration: stack, GX and contracts passed`.

## Final verification

`make verify`: 103 unit tests passed, 6 schemas valid and BACKWARD compatible, 2 contracts
valid, Compose config valid.
