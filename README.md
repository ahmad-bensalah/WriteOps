# team1-data

Team 1 — Data Engineering for WriteOps.

Ingestion -> Redpanda (Avro) -> Flink (one bronze writer) -> MinIO + Iceberg -> Spark (silver/gold).

## Quickstart (iximiuz VM, 4 vCPU / 9.8 GiB)

    cp .env.example .env
    uv sync          # create .venv with Python 3.11 (uv-managed)
    make hooks       # enable the tracked git hooks
    make up          # stack + buckets + topics + iceberg_catalog
    make smoke       # Flink -> Iceberg bronze, Spark bronze -> silver
    make ps

## Constraints

- One engine resident: Flink (bronze). Spark runs on-demand.
- No k3d for Team 1 (deferred to Team 4).
- Resident budget ~5 GB; peak with Spark ~7-8 GB.

## Environment gotcha

- Official minio/minio Docker Hub repo is 404. Compose uses pgsty/minio:latest, which ships /usr/bin/mc. make buckets uses docker exec, not the minio/mc image.

## Layout

- deploy/compose/ — docker-compose stack
- ingest/ — GDELT RSS/DOC pollers + full-text fetch
- schemas/avro/ — event schemas + envelope
- flink/jobs/bronze_writer/ — the one streaming job
- spark/jobs/ — silver/gold batch
- quality/gx/ — 2 Great Expectations suites
- cron/ — host cron / systemd timers
