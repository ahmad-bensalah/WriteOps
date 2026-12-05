# PROGRESS.md — team1-data

**Updated:** 2026-12-05
**Phase:** 0 — Foundation & version-matrix proof
**Status:** In progress. VM provisioned; Docker installed; core Compose stack running. Iceberg REST + Flink/Spark smoke tests not started.

## Current state

- Repo: /home/laborant/team1-data on iximiuz VM (ubuntu-01, 4 vCPU / 9.8 GiB).
- Git: repository on `main`, root commit b4785e1; hooks tracked in .githooks/, enabled with `make hooks`.
- Python: uv-managed CPython 3.11.18 in .venv; ruff 0.17.6 + pytest 9.2.0 as dev deps; uv.lock committed.
- Docker Engine 29.1.3 + compose v2.40.3 installed; laborant in docker group; Docker works without sudo.
- Compose stack team1-data is up:
  - team1-data-redpanda-1 — healthy (Kafka 9092, Schema Registry 8081, admin 9644)
  - team1-data-postgres-1 — healthy (5432)
  - team1-data-minio-1 — up (9000 API, 9001 console); health 200
- MinIO image gotcha: official minio/minio Docker Hub repo is 404 / pull denied; quay.io/minio/minio tags unavailable. Compose uses pgsty/minio:latest (community fork) as a drop-in. The image ships /usr/bin/mc, so make buckets uses docker exec instead of the minio/mc image.
- opencode v2.4.2 installed at /home/laborant/.opencode/bin/opencode; on PATH via ~/.bashrc.

## Decisions

| Date | Decision | Alternatives considered | Reason | Phase |
|---|---|---|---|---|
| 2026-12-05 | Docker Compose on the VM, not k3d/Helm | k3d/k3s; cloud services | 4 vCPU / 9.8 GiB cap; k3d deferred to Team 4 | 0 |
| 2026-12-05 | One resident engine: Flink for bronze, Spark on demand | Both resident; Spark-only | RAM cap; the streaming rubric needs one Flink job | 0-3 |
| 2026-12-05 | At-least-once + idempotent MERGE; no 2PC | Flink 2PC exactly-once | Iceberg snapshots give reproducibility at lower complexity | 1-3 |
| 2026-12-05 | 3 partitions, one DLQ topic; no Airflow/OpenLineage/Alertmanager | 6 partitions, per-topic DLQ, full orchestration stack | Scope and VM limits | 2, 4 |
| 2026-12-05 | MinIO via pgsty/minio:latest | minio/minio (404), quay.io/minio (no manifest), coollabsio/minio | Only pullable drop-in image at bootstrap | 0 |
| 2026-12-05 | Git repository on `main` with tracked hooks in .githooks/ | persist_play only, no repository | PLAN requires git so the VM is not the only copy; explicit user instruction supersedes the AGENTS.md §2 no-init rule | 0 |
| 2026-12-05 | uv as package manager; Python 3.11.18 pinned via .python-version and uv.lock | pip + venv; poetry; system Python 3.14 | AGENTS.md §8.1 mandates uv and Python 3.11; the lockfile and managed interpreter make the environment reproducible | 0-1 |

## Open risks / blockers

- Iceberg REST catalog not yet added to compose.
- Flink 1.20 + iceberg-flink-runtime + REST catalog version matrix not proven.
- GDELT DOC/RSS quota not tested.
- Gold tables require a correction-capture contract with Team 2/3; no annotation UI yet.

## Next action

Add Iceberg REST catalog service + Postgres iceberg_catalog DB, create MinIO buckets (warehouse, landing), then run Phase 0 smoke test A (Flink -> bronze) and B (Spark reads/writes silver). See notes/2026-12-05-phase-0-bootstrap.md.
