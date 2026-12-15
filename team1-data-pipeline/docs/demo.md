# Demo runbook

The demo proves the full path: live institutional feeds → Avro → Redpanda → Flink bronze →
Spark silver/gold → quality gates → a pinned, reproducible dataset report.

## Prerequisites

    cp .env.example .env
    uv sync
    make hooks
    docker compose -f deploy/compose/docker-compose.yml config -q

A machine with Docker and ~8 GiB RAM is enough. `make demo` starts the stack itself.

## Run

    make demo

Stages, in order:

1. `make up` — Redpanda, Postgres, MinIO, Iceberg REST, Flink JobManager/TaskManager.
2. `make ingest INGEST_ARGS="--limit 5"` — EC Press Corner and gov.uk, with robots-aware body
   extraction. Expect `read=5 ... fulltext_ok=5` per source.
3. `make bronze` — cancels any running bronze job, submits `bronze-writer`, waits for a
   completed checkpoint (Iceberg commits only at checkpoint boundaries).
4. `make silver` — MERGE by `event_id` into `silver.news_articles`.
5. `make seed` — deterministic demo feedback and quality metrics derived from the ingested
   articles. These are pipeline fixtures, not human labels.
6. `make silver-feedback` — taxonomy normalization and MERGE into `silver.feedback`.
7. `make gold` — article-level time split, judge configuration, MERGE into
   `gold.correction_training_set` and `gold.llm_eval_set`, snapshot ids into
   `gold.dataset_manifests`.
8. `make gold-metrics` — daily quality and hourly topic marts.
9. `make gx` — both Great Expectations suites.
10. `make demo-report` — reads the latest manifest and re-reads each table at that snapshot.

The last lines look like:

    demo: correction_training_set snapshot=2757747177338543371 rows_at_snapshot=14
    demo: llm_eval_set snapshot=2180022860880197783 rows_at_snapshot=5
    demo: train=14 eval=5 time_disjoint=yes sample_type=factual_error judge=openai/gpt-5.1 cost=0.0035
    demo: sample_original='Ministerial Conference on Combatting the Shadow Fleet and th'

Snapshot ids change on every run. Record the printed pair if the run is used as evidence.

## What the numbers mean

- `train=14 eval=5` — one feedback row per article; the late-event article is excluded from
  both splits because it has feedback on both sides of the cutoff.
- `time_disjoint=yes` — `max(train.created_at) < min(eval.created_at)` was asserted in Spark.
- `rows_at_snapshot` — the row count when reading the table at the recorded snapshot id. A
  later MERGE cannot change what that snapshot returns.
- `judge` / `cost` — the pinned model, temperature, prompt version, and token-cost estimate
  stored on every eval row.

## Fallback path

If feeds are unreachable or time is short, render the report from the already-materialized
snapshots. This needs no ingest and no network beyond the local stack:

    make demo-fallback

It prints the same report using the latest manifest. The pinned snapshots from the reference
run are:

| Dataset | Snapshot id | Rows |
|---|---|---|
| `gold.correction_training_set` | 2757747177338543371 | 14 |
| `gold.llm_eval_set` | 2180022860880197783 | 5 |

Read them directly with `make spark-sql FILE=<file.sql>`, for example:

    SELECT count(*) FROM iceberg.gold.correction_training_set
    VERSION AS OF 2757747177338543371;

`make maintain` expires snapshots older than `ICEBERG_RETENTION_DAYS` (7 by default), so run
the fallback before maintenance if these ids must remain readable.

## If a stage fails

- `ingest` prints per-source status and exits 1 when a feed fails. Retry; a re-poll is safe
  because `event_id` is deterministic.
- `bronze` fails if the SQL client logs `[ERROR]` or no checkpoint completes within the wait
  window. Check `deploy/jars/.flink-bronze-submit.log` and `docker compose logs flink-taskmanager`.
- `silver` / `gold` / `gx` tee a log under `deploy/jars/` and fail on `Traceback` or `ERROR`.
- `gold` asserts time disjointness and doc-level disjointness; a failure means the split would
  leak, not that the query is wrong.
- `gx` writes `quality/gx/results/latest.json` and names every failing expectation.
