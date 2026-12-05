# PROGRESS.md — team1-data

**Updated:** 2026-12-05
**Phase:** 0 — Foundation & version-matrix proof
**Status:** In progress. VM provisioned; Docker installed; core Compose stack running. Iceberg REST + Flink/Spark smoke tests not started.

## Current state

- Repo: /home/laborant/team1-data on iximiuz VM (ubuntu-01, 4 vCPU / 9.8 GiB).
- Docker Engine 29.1.3 + compose v2.40.3 installed; laborant in docker group; Docker works without sudo.
- Compose stack team1-data is up:
  - team1-data-redpanda-1 — healthy (Kafka 9092, Schema Registry 8081, admin 9644)
  - team1-data-postgres-1 — healthy (5432)
  - team1-data-minio-1 — up (9000 API, 9001 console); health 200
- MinIO image gotcha: official minio/minio Docker Hub repo is 404 / pull denied; quay.io/minio/minio tags unavailable. Compose uses pgsty/minio:latest (community fork) as a drop-in. The image ships /usr/bin/mc, so make buckets uses docker exec instead of the minio/mc image.
- opencode v2.4.2 installed at /home/laborant/.opencode/bin/opencode; on PATH via ~/.bashrc.

## Decisions

- One engine resident (Flink for bronze); Spark on-demand. No k3d for Team 1.
- At-least-once + idempotent MERGE; no 2PC.
- 3 partitions; one dlq topic; no Airflow/OpenLineage/Alertmanager.
- Docker Compose on the VM, not k3d.
- MinIO via pgsty/minio:latest until an official image is available.

## Open risks / blockers

- Iceberg REST catalog not yet added to compose.
- Flink 1.20 + iceberg-flink-runtime + REST catalog version matrix not proven.
- GDELT DOC/RSS quota not tested.
- Gold tables require a correction-capture contract with Team 2/3; no annotation UI yet.

## Next action

Add Iceberg REST catalog service + Postgres iceberg_catalog DB, create MinIO buckets (warehouse, landing), then run Phase 0 smoke test A (Flink -> bronze) and B (Spark reads/writes silver). See notes/2026-12-05-phase-0-bootstrap.md.
