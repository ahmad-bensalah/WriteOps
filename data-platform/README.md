# WriteOps Data Platform

[![Python 3.11](https://img.shields.io/badge/python-3.11-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Flink 1.20.5](https://img.shields.io/badge/flink-1.20.5-E6526F?logo=apacheflink&logoColor=white)](https://flink.apache.org/)
[![Spark 3.5.10](https://img.shields.io/badge/spark-3.5.10-E25A1C?logo=apachespark&logoColor=white)](https://spark.apache.org/)
[![Iceberg 1.7.2](https://img.shields.io/badge/iceberg-1.7.2-2C6EBD)](https://iceberg.apache.org/)
[![Airflow 3.4.1](https://img.shields.io/badge/airflow-3.4.1-017CEE?logo=apacheairflow&logoColor=white)](https://airflow.apache.org/)

A reproducible ingestion and feature pipeline for news and press-release text. It streams
licensed source feeds through Redpanda, lands an immutable bronze layer in MinIO + Iceberg,
and builds the silver and gold tables used to train and evaluate an AI writing assistant.

The pipeline is designed around three questions:

- **What did we ingest?** Every event has a deterministic `event_id` derived from its canonical
  URL, so replays and repeated polls collapse instead of duplicating.
- **What may we keep?** Full text is fetched only from allowlisted institutional hosts, after
  `robots.txt`; every failure degrades to a metadata-only row instead of dropping the event.
- **Can we reproduce a dataset?** Gold tables use article-level, time-ordered splits and record
  the Iceberg snapshot that produced each dataset, so a training run can be replayed exactly.

## Architecture

```mermaid
flowchart LR
    A[EC Press Corner<br/>gov.uk Atom<br/>GDELT DOC] --> B[Ingest<br/>normalize + dedup]
    B --> C[(Redpanda<br/>Avro)]
    C --> D[Flink<br/>bronze writer]
    D --> E[(MinIO + Iceberg<br/>bronze)]
    E --> F[Spark<br/>silver]
    F --> G[(silver)]
    G --> H[Spark<br/>gold]
    H --> I[(gold<br/>train / eval / marts)]
    C -.-> J[(dlq)]
    K[Airflow DAGs] -.->|schedules| B
    K -.->|schedules| F
    K -.->|schedules| H
```

One resident engine (Flink) writes bronze. Spark runs on demand for silver and gold, scheduled
by Airflow. The catalog is an Iceberg REST service backed by PostgreSQL; data files live in
MinIO. Details and storage layout: [docs/architecture.md](docs/architecture.md).

## Quickstart

Requirements: Linux, Docker Engine with Compose v2, and `uv` (Python 3.11 is installed by
`uv`). A 4 vCPU / 8 GiB host is enough for the demo.

```bash
git clone git@github.com:ahmad-bensalah/WriteOps.git
cd WriteOps/data-platform
cp .env.example .env
uv sync
make hooks          # enable the tracked pre-commit hook
make up             # start the stack, create buckets, topics and the catalog DB
make demo           # ingest -> bronze -> silver -> seed -> gold -> marts -> GX -> report
```

`make demo` is unattended and ends with the pinned dataset report:

```text
demo: correction_training_set snapshot=... rows_at_snapshot=14
demo: llm_eval_set snapshot=... rows_at_snapshot=5
demo: train=14 eval=5 time_disjoint=yes judge=... cost=...
```

Stop without deleting state with `make down`; delete volumes and start clean with `make reset`.

## Commands

| Command | What it does |
|---|---|
| `make up` / `make down` / `make reset` | Start, stop, or wipe the local stack |
| `make ps` / `make logs` | Container status and logs |
| `make ingest` | Poll the configured feeds and publish events |
| `make ingest-gdelt` | Poll GDELT DOC 2.0 with quota-aware backoff |
| `make seed` | Publish deterministic demo feedback and quality metrics |
| `make bronze` | Cancel any running bronze job and submit the Flink job |
| `make silver` / `make silver-feedback` | Build the silver tables |
| `make gold` | Build the train/eval datasets and record manifests |
| `make gold-metrics` | Build the daily quality and hourly trend marts |
| `make gold-loop` | Seed → silver-feedback → gold → gold-metrics |
| `make demo` / `make demo-skeleton` | Full demo, or the ingest → bronze → silver skeleton |
| `make gx` / `make contracts` | Quality suites and gold contract validation |
| `make test` / `make test-integration` | Unit tests, or live-stack checks |
| `make verify` | Lint, format check, unit tests, schema and contract checks |
| `make airflow` / `make airflow-down` | Start or stop Airflow (UI on http://localhost:8085) |
| `make airflow-check` / `make airflow-logs` | Check the DAGs import cleanly, or follow the logs |
| `make monitoring` / `make monitoring-down` | Prometheus + Grafana profile and exporter |
| `make backup` / `make restore` | Snapshot and restore catalog + warehouse |
| `make late-event` | Inject a correction that straddles the split cutoff |
| `make maintain` | Compact Iceberg files and expire old snapshots |
| `make smoke` | Verify the pinned Flink/Iceberg/Spark version matrix |

Stage targets accept arguments, for example `INGEST_ARGS="--limit 2"`,
`SEED_ARGS="--dry-run"` or `GOLD_CUTOFF=2026-11-15T00:00:00+00:00`.

## Data model

**Topics** — `news.article.ingested`, `press-release.received`, `feedback.received`,
`quality.metric.calculated`, plus a single `dlq`. `article.reviewed` has a published contract
ready for the review UI.

**Bronze** — append-only raw landing: `news_articles_raw`, `press_releases_raw`,
`feedback_raw`, `quality_metrics_raw`.

**Silver** — deduplicated, normalized tables: `news_articles`, `feedback` (taxonomy enforced;
unknown labels become `other`).

**Gold** — `correction_training_set`, `llm_eval_set`, `dataset_manifests`,
`article_quality_daily`, `topic_trends_hourly`.

Splits are article-level and time-ordered: all corrections for an article must fall on one side
of the cutoff. An article with corrections on both sides is excluded from train and eval, which
is what prevents future information from leaking into training. The eval set pins the judge
model, temperature, prompt version and an estimated cost per row.

Event contracts are documented in [docs/event-contracts.md](docs/event-contracts.md); gold
columns and nullability are enforced by the YAML contracts in [`contracts/`](contracts/).

## Data sources and licensing

| Source | Event | Content |
|---|---|---|
| European Commission Press Corner RSS | `press-release.received` | Full statement text via the press-corner documents API |
| UK gov.uk news and communications Atom | `news.article.ingested` | Full text extracted with trafilatura |
| GDELT DOC 2.0 | `news.article.ingested` | Metadata only, best-effort because the API is rate limited |

Full-text fetching is restricted by an explicit host allowlist and a `robots.txt` check.
Publisher feeds that prohibit AI training or reuse are deliberately not ingested. The
licence evidence for each candidate source is recorded in
[notes/2026-12-05-datasource-candidates.md](notes/2026-12-05-datasource-candidates.md).

## Quality and operations

- **Contracts first.** Avro schemas are checked for BACKWARD compatibility on every commit;
  gold tables are validated against versioned YAML contracts.
- **Two Great Expectations suites.** One guards bronze envelope validity; the other proves gold
  split disjointness and rejects an injected leakage row.
- **Observability.** A host exporter publishes ingest freshness, consumer lag, DLQ depth, gold
  row counts and checkpoint duration to Prometheus. The Grafana dashboard alerts above 35
  minutes without ingest.
- **Scheduling.** Airflow runs four DAGs: `news_ingest` every 5 minutes, `lakehouse_batch`
  (silver → gold) every 10 minutes, `iceberg_maintenance` nightly and `data_quality` (GX +
  contracts) every morning. Spark tasks share one pool slot, so two Spark jobs never run at
  once. See [airflow/README.md](airflow/README.md). `cron/batch.cron` is kept as a lighter
  fallback for very small hosts; run one or the other, never both.
- **Recovery.** `make backup` captures the PostgreSQL catalog and the MinIO warehouse.
  `make restore` rebuilds them in place; the restore drill is documented in
  [docs/operations.md](docs/operations.md).

## Design constraints

- **At-least-once, not exactly-once.** Bronze may contain replay duplicates by design; silver
  and gold are idempotent MERGE targets keyed on deterministic IDs.
- **Single VM.** One Compose network, no Kubernetes and no multi-broker Redpanda. Monitoring is
  demo-grade, not an always-on production service.
- **One engine resident.** Flink stays up; Spark runs on demand to fit the memory budget.
- **No publisher scraping.** The pipeline stores metadata plus text from sources whose terms
  permit it.

## Repository layout

```text
deploy/          Compose stack, Flink image, monitoring configuration
ingest/          Feed adapters, normalization, full-text fetch, producer, seed and drills
schemas/avro/    Event envelope and typed payload contracts
flink/jobs/      The single bronze streaming job
spark/jobs/      Silver/gold batch jobs, GX extract and demo report
quality/         Great Expectations suites and contract validation
contracts/       Versioned YAML contracts for gold tables
observability/   Prometheus exporter
scripts/         Backup and restore
airflow/         Airflow image and DAGs (ingest, batch, maintenance, quality)
cron/            Fallback host schedule (same jobs, no Airflow)
docs/            Architecture, demo, operations and event contracts
tests/           Unit, contract and integration tests
```

## Development

```bash
make hooks          # pre-commit: secrets, large files, ruff, compose config, schemas, tests
make lint           # ruff check + format check
make test           # unit tests
make verify         # lint + tests + schema compatibility + gold contracts + compose config
```

The pre-commit hook rejects `.env` files, key material, blobs over 5 MiB and any schema change
that breaks BACKWARD compatibility.

## Documentation

- [Architecture](docs/architecture.md) — topology, storage layout, identity and replay rules
- [Event contracts](docs/event-contracts.md) — envelope and payload fields per topic
- [Demo runbook](docs/demo.md) — scripted path, expected output and pinned fallback
- [Operations](docs/operations.md) — monitoring, scheduling, maintenance, backup and restore

## Pinned versions

| Component | Pin |
|---|---|
| Redpanda | v24.3.1 |
| PostgreSQL | 16 |
| MinIO | `pgsty/minio:latest` (ships `mc` 2026-08-04) |
| Iceberg | 1.7.2 (REST catalog server 1.6.0) |
| Flink | 1.20.5, Scala 2.12, Java 17 |
| Hadoop client (Flink image) | 3.3.6 |
| Spark | 3.5.10, Java 17 |
| Python | 3.11 (`uv`-managed) |

The official `minio/minio` Docker Hub repository is unavailable (404). Compose uses
`pgsty/minio:latest`, which ships `/usr/bin/mc`; bucket creation runs `mc` inside that
container.
