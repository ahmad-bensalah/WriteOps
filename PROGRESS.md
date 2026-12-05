# PROGRESS.md — team1-data

**Updated:** 2026-12-05
**Phase:** 1 — Walking skeleton (Phase 0 exit gate green)
**Status:** Phase 0 complete: `make up` and `make smoke` pass from the running stack. Flink 1.20.5 writes and reads `bronze.smoke_probe`; Spark 3.5.10 reads it and writes `silver.smoke_probe` through the same REST catalog. Phase 1 not started.

## Current state

- Repo: /home/laborant/team1-data on iximiuz VM (ubuntu-01, 4 vCPU / 9.8 GiB).
- Git: repository on `main`, root commit b4785e1; hooks tracked in .githooks/, enabled with `make hooks`.
- Python: uv-managed CPython 3.11.18 in .venv; ruff 0.17.6 + pytest 9.2.0 as dev deps; uv.lock committed.
- Docker Engine 29.1.3 + compose v2.40.3 installed; laborant in docker group; Docker works without sudo.
- Compose stack team1-data is up:
  - team1-data-redpanda-1 — healthy (Kafka 9092, Schema Registry 8081, admin 9644)
  - team1-data-postgres-1 — healthy (5432)
  - team1-data-minio-1 — healthy (9000 API, 9001 console); buckets `warehouse`, `landing`
  - team1-data-iceberg-rest-1 — up (8181 REST; JdbcCatalog on `iceberg_catalog`, S3FileIO → minio:9000)
- Postgres databases: `writeops_app` (application), `iceberg_catalog` (Iceberg JDBC metadata).
- Redpanda topics: `news.article.ingested`, `press-release.received`, `feedback.received`,
  `article.reviewed` (3 partitions each), `dlq` (1 partition).
- Smoke pins: Iceberg 1.7.2, Flink 1.20.5, Spark 3.5.10, Hadoop client 3.3.6; runtime jars
  verified by SHA256 in `deploy/jars/SHA256SUMS` (jars themselves gitignored).
- `make smoke` green: `SMOKE_OK:1` from Flink, `1  smoke-event-1` from Spark; both targets
  fail on SQL errors instead of trusting the client exit code.
- GDELT DOC 2.0 returns 429 per source IP from this VM's shared NAT on the first request;
  raw 15-minute file pulls (`lastupdate.txt`) return 200 in 0.16 s. See notes/2026-12-05-gdelt-quota-recon.md.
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
| 2026-12-05 | Iceberg 1.7.2 instead of the planned 1.6.x | Iceberg 1.6.1 + Flink 1.18; Iceberg 1.8.1; Iceberg 1.9.x | `iceberg-flink-runtime-1.20` first ships in 1.7.0; 1.7.2 keeps Flink 1.20 and has the Spark 3.5 runtime | 0 |
| 2026-12-05 | REST catalog via tabulario/iceberg-rest:1.6.0 (JDBC Postgres) | apache/iceberg-rest-fixture (in-memory SQLite); Lakekeeper; Polaris | Smallest Postgres-backed server that survives restarts; no auth/migration service needed in Phase 0 | 0 |
| 2026-12-05 | Hadoop client 3.3.6 (api + runtime) added to the Flink smoke classpath | Bundle Hadoop in a custom Flink image; switch the catalog to a non-Hadoop REST client | The Iceberg REST client loads `HadoopConfigurable`; the official Flink image ships no Hadoop classes. Mounting the shaded client jars keeps the stock image | 0 |
| 2026-12-05 | Smoke jobs run in throwaway containers with `execution.target=local` and `-Dblob.server.port=0` | Add a resident Flink JobManager/TaskManager pair now | Phase 0 only needs to prove the version matrix; the image pins blob port 6124, which its own embedded gateway already occupies. Phase 1 introduces the long-running cluster | 0-1 |

## Open risks / blockers

- GDELT DOC 2.0 is throttled per source IP and this VM's shared NAT already returns 429;
  Phase 1 must not depend on DOC API warmth. Raw 15-minute file pulls are healthy.
- `make smoke` runs Flink with `execution.target=local` in a throwaway container, not the
  long-running cluster; Phase 1 must re-point it and prove the resident path.
- `make seed`, `make run`, `make demo-skeleton`, `make test-integration` are absent from the
  §13 command contract until their code exists.
- Gold tables require a correction-capture contract with Team 2/3; no annotation UI yet.

## Next action

Start Phase 1 (walking skeleton): an RSS poller that normalizes the URL, computes
`doc_id = sha256(normalized_url)`, and emits one `news.article.ingested` event through an
idempotent Avro producer; then the Flink bronze writer and Spark silver MERGE, with
`make demo-skeleton` replaying it. See PLAN.md §Phase 1 and
notes/2026-12-05-datasource-candidates.md for source choices.
