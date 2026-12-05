# team1-data

Team 1 — Data Engineering for WriteOps.

Ingestion -> Redpanda (Avro) -> Flink (one bronze writer) -> MinIO + Iceberg -> Spark (silver/gold).

## Quickstart (iximiuz VM, 4 vCPU / 9.8 GiB)

    cp .env.example .env
    uv sync          # create .venv with Python 3.11 (uv-managed)
    make hooks       # enable the tracked git hooks
    make up          # stack + buckets + topics + iceberg_catalog
    make demo-skeleton   # ingest -> bronze -> silver, waits for the first checkpoint
    make smoke       # version-matrix check: Flink -> Iceberg bronze, Spark bronze -> silver
    make ps

`make run` is the same pipeline without starting the stack. `make ingest`, `make bronze` and
`make silver` run one stage each; `INGEST_ARGS="--limit 2"` limits a poll. `make ingest-gdelt`
polls the GDELT DOC 2.0 API with backoff (`GDELT_QUERY`, `GDELT_WINDOW_MINUTES`, `GDELT_ARGS`).
Article bodies are fetched only for allowlisted institutional hosts, after robots.txt; pass
`--no-fulltext` to publish metadata only. A failed fetch keeps the row and records
`fetch_status`/`fetch_error`. A record that cannot be serialized is quarantined on the single
`dlq` topic; `make dlq` reports the quarantined counts and records without consuming them.

## Constraints

- One engine resident: Flink (bronze). Spark runs on-demand.
- No k3d for Team 1 (deferred to Team 4).
- Resident budget ~5 GB; peak with Spark ~7-8 GB.

## Pinned versions

| Component | Pin |
|---|---|
| Redpanda | v24.3.1 |
| PostgreSQL | 16 |
| MinIO | pgsty/minio:latest (ships mc 2026-08-04) |
| Iceberg | 1.7.2 (REST catalog server 1.6.0) |
| Flink | 1.20.5, Scala 2.12, Java 17 |
| Hadoop client (Flink image) | 3.3.6 |
| Spark | 3.5.10, Java 17 |
| Python | 3.11 (uv-managed) |

## Environment gotcha

- Official minio/minio Docker Hub repo is 404. Compose uses pgsty/minio:latest, which ships /usr/bin/mc. make buckets uses docker exec, not the minio/mc image.

## Layout

- deploy/compose/ — docker-compose stack
- ingest/ — feed adapters, URL normalization, Avro producer, poller
- schemas/avro/ — event schemas + envelope (contracts documented in docs/event-contracts.md)
- flink/jobs/bronze_writer/ — the one streaming job
- spark/jobs/ — silver/gold batch (silver_articles.py, silver_sql.py)
- quality/gx/ — 2 Great Expectations suites
- cron/ — host cron / systemd timers
