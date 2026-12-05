# PROGRESS.md — team1-data

**Updated:** 2026-12-05
**Phase:** 4 — complete; Phase 5 next
**Status:** The quality and observability layer is live. Two Great Expectations suites guard the
bronze envelope and the gold split; the gold suite fails the build when a future-dated row is
injected (`make gx GX_INJECT_LEAKAGE=1` exits 2 with `FAIL train before eval`). Both gold tables
have versioned YAML contracts validated in `make verify`. A host exporter reports ingest
freshness, consumer lag, DLQ depth, checkpoint duration and gold row counts; Prometheus scrapes
it and Grafana provisions one dashboard with the 35-minute freshness threshold. The host cron
schedule covers ingest, the batch layer and Iceberg maintenance, and `make test-integration`
wraps the gates plus live REST probes. Phase 3 datasets remain at 14 train / 6 eval with
disjoint time windows and snapshot reproducibility; Phase 2's clean-state and restart drills
still hold.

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
  - team1-data-flink-jobmanager-1 — up (REST 8082); team1-data-flink-taskmanager-1 — up
- Ingest: `ingest/` implements one generic RSS/Atom adapter (EC Press Corner, gov.uk),
  conservative URL normalization, `doc_id = sha256(normalized_url)`,
  `event_id = sha256(event_type + ":" + doc_id)`, and an idempotent Avro producer that
  selects the schema from the event type. `make ingest` exits 1 if any source fails;
  `--limit`/`--dry-run`/`--source`/`--no-fulltext` are supported. Full text is fetched only
  for allowlisted hosts after a robots check; EC detail pages are read through the Press
  Corner document API because the page is a JS shell. Every fetch failure is recorded as
  `fetch_status`/`fetch_error` and leaves a metadata-only row.
- Streaming: `flink/jobs/bronze_writer/bronze_writer.sql` runs on the resident cluster and, in
  one statement set, consumes `news.article.ingested`, `press-release.received`,
  `feedback.received`, and `quality.metric.calculated` from earliest. It checkpoints every
  10 s to `s3://warehouse/flink-checkpoints` with the RocksDB incremental backend and appends
  to four bronze tables: news (payload string), press releases, feedback, and quality metrics
  (typed ROW payloads, format v2). Iceberg commits on checkpoint boundaries; `make bronze`
  waits for the first completed checkpoint.
- Batch: `silver_articles.py` and `silver_feedback.py` deduplicate by their event key and MERGE
  into `silver.news_articles` and `silver.feedback`. `gold_datasets.py` applies an
  article-level time split, writes the two datasets plus `gold.dataset_manifests`, and asserts
  disjointness; `gold_metrics.py` writes `gold.article_quality_daily` and
  `gold.topic_trends_hourly`.
- End-to-end: `make run` = ingest → bronze → silver; `make demo-skeleton` = `make up` + run;
  `make seed` → `silver-feedback` → `gold` → `gold-metrics` builds the loop tables from a
  deterministic demo seed. Latest evidence: silver news 20/20, silver feedback 20/20, gold
  train 14 / eval 6, quality daily 20, trends 9; replay stable; `make dlq` reported zero
  quarantined records (T1-AC1 dedup, T1-AC2 restart).
- Quality gates: `make gx` runs two GX suites over a Spark-written Parquet extract
  (bronze envelope, gold split/leakage). `GX_INJECT_LEAKAGE=1` injects a future row and fails
  the run. `make contracts` validates `contracts/*.yml` against the gold column tuples.
  `make test-integration` = GX + contracts + Iceberg/Flink REST probes.
- Observability: `observability/exporter.py` serves `/metrics` on 9108 with freshness, four
  consumer-group lags, DLQ depth, checkpoint duration/completed, and gold row counts.
  `make monitoring` starts Prometheus 2.55.1 and Grafana 11.3.0 behind the `monitoring`
  profile and the exporter; the provisioned dashboard (uid `writeops-phase4`) sets the
  freshness panel to warn at 30 min and red at 35 min.
- Scheduling: `cron/batch.cron` installs ingest every 5 min, batch every 10 min, and Iceberg
  maintenance nightly; each wrapper holds a non-blocking flock.
- Failure path: a schema/serialization failure is published to `dlq` with the original event
  and the error, the run still exits non-zero, and `make dlq` prints counts by source/error
  through a throwaway consumer group.
- Data sources: Phase 1 uses licence-clean institutional feeds (notes/2026-12-05-datasource-candidates.md);
  GDELT raw 15-minute files are the Phase 2 backbone, DOC 2.0 only with backoff
  (`make ingest-gdelt`, 5 s exponential backoff, non-zero exit after four 429s).
- Postgres databases: `writeops_app` (application), `iceberg_catalog` (Iceberg JDBC metadata).
- Redpanda topics: `news.article.ingested`, `press-release.received`, `feedback.received`,
  `article.reviewed`, `quality.metric.calculated` (3 partitions each), `dlq` (1 partition).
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
| 2026-12-05 | Phase 1 ingests licence-clean institutional feeds (EC Press Corner, gov.uk Atom) before GDELT | GDELT DOC first as PLAN words it; DLT-and-retry DOC; commercial news API | GDELT DOC returned 429 from this VM's shared NAT on the first request, and GDELT carries no article bodies. The institutional feeds give reusable text, stable IDs, and a second register; the generic adapter means GDELT raw files arrive as another parser | 1-2 |
| 2026-12-05 | Resident Flink JobManager/TaskManager pair from Phase 1 | Keep throwaway `execution.target=local` containers | The skeleton must prove the streaming path the demo will use: earliest offsets, checkpoint clock, and Iceberg commits without a client attached. `make smoke` keeps the local throwaway path as a version-matrix check | 1 |
| 2026-12-05 | Avro `event_time`/`ingested_at` as plain `long` epoch millis | `timestamp-millis` logical type | Flink 1.20 avro-confluent fails with "Unsupported to derive Schema for type: TIMESTAMP_LTZ(3)" when the table declares a timestamp; BIGINT is the portable boundary, converted in silver | 1 |
| 2026-12-05 | Checkpoints stored in JobManager memory (10 s interval) | MinIO/S3 durable checkpoints now | Phase 1 only needs commits to happen; durable state and restore drills are Phase 2 work (T1-AC2). Bronze is at-least-once and silver deduplicates, so a lost checkpoint cannot corrupt silver | 1-2 |
| 2026-12-05 | Checkpoints moved to MinIO with RocksDB incremental state; custom Flink image loads the S3 plugin | Keep JobManager-memory checkpoints; mount a host volume; switch to a non-S3 checkpoint store | T1-AC2 needs state that outlives the JobManager, and MinIO is already the canonical store. Incremental checkpoints require RocksDB. The stock Flink image keeps the S3 filesystem under `/opt/flink/opt` and loads only `/opt/flink/plugins`, so a two-line image is required | 2 |
| 2026-12-05 | One `dlq` fed automatically on schema/serialization failure, read by a throwaway consumer | Per-topic DLQs; only log rejections; a resident DLQ consumer | PLAN fixes one DLQ topic, and a silent drop violates §10. The producer already knows the event identity, so quarantine is a small wrapper. A throwaway group on `make dlq` never consumes the evidence away and needs no extra service | 2 |
| 2026-12-05 | Grafana bronze-count panel deferred to Phase 4 | Add Prometheus + Grafana in Phase 1; expose a bespoke metrics table | No Iceberg query datasource exists in the stack, and PLAN line 71 rejects an always-on monitoring stack. Phase 4 already owns Prometheus/Grafana with freshness, lag and DLQ metrics. Counts are printed by the pipeline and queryable with Spark | 1, 4 |
| 2026-12-05 | GDELT DOC adapter backs off 5 s × 2 and fails the run after 4 attempts | Retry forever; treat 429 as an empty window; use a persistent cursor | The limit is per source IP and shared-NAT 429s are routine; failing loudly lets the scheduler retry the same window, and URL-derived identity makes re-fetching replay-safe. A cursor could skip data when a fetch fails | 2 |
| 2026-12-05 | Full text fetched only for an institutional allowlist, after robots, with an EC document-API adapter | Fetch any article URL; store the RSS description as body; rely on trafilatura alone for EC pages | Publisher bodies are not licensed for storage or training, so only trusted hosts may be fetched; robots is respected but is not treated as a licence. EC detail pages are an Angular shell with no article HTML, so the Press Corner `api/documents` endpoint is the only reliable source of that text | 2 |
| 2026-12-05 | Publish contracts for the five named events; keep `news.article.ingested`'s JSON payload; reserve the other seven | Invent twelve event names now; migrate the shipped event to a typed payload; envelope via Schema Registry references | Only five events are named anywhere in PLAN or the cross-team section; inventing seven would be an unrequested contract. The new events had no wire data, so typed payloads are free; migrating the shipped one forces a bronze/silver migration with no Phase 2 exit benefit. Repeating the envelope and checking it is simpler than registry references | 2 |
| 2026-12-05 | EC press releases emit `press-release.received` with a typed payload; gov.uk stays on the news event; one Flink statement set lands both | Map every feed to the news event; give every feed its own topic and job; convert bronze payloads to JSON strings | The EC feed *is* a press-release service and the typed schema already exists; splitting by event family exercises two contracts end to end without changing the Phase 1 article contract. One statement set keeps the one-job rule and one checkpoint cycle. A struct payload proves the schema survives landing; stringifying it would discard that proof | 2 |
| 2026-12-05 | Demo feedback and quality metrics come from a deterministic seed tool marked non-human | Build a minimal review UI in Team 1; ship gold empty until Team 2/3 lands | PLAN makes a review path a hard dependency for non-empty gold, while the UI has no owner in this phase. The seed uses the real event contracts, so replacing it changes the producer, not the tables. `reviewer_id="seed"` and the comment keep the labels from being mistaken for human judgements | 3 |
| 2026-12-05 | Article-level split: train when the article's newest feedback is <= cutoff, eval when its oldest is > cutoff, excluded when it spans | Row-level split; assign spanning articles to train; drop the split column | A row-level split leaks one article across both sides. Assigning a spanning article to either side is arbitrary; excluding it keeps the time disjointness cheap to assert and impossible to misread. The job asserts both conditions and records the excluded count | 3 |
| 2026-12-05 | Dataset snapshot ids live in `gold.dataset_manifests`, not in a dataset column | Add `snapshot_id` to every row; compute the id before the write | The snapshot id exists only after the MERGE commits, so a row column cannot carry its own write's id. A manifest row per dataset/run is the reproducible handle: `VERSION AS OF <id>` selects exactly that dataset | 3 |
| 2026-12-05 | Judge configuration is pinned on every eval row; cost is a recorded token estimate | Leave the judge implicit; record cost in an external ledger | A different model or temperature is a different experiment, so the eval set must carry them. The token estimate (characters/4 × price) is auditable in the same row and clearly not a billed amount | 3 |
| 2026-12-05 | Quality/trend marts are MERGEs partitioned by day; stale source rows are deleted first | Append-only aggregates; full partition overwrite | MERGE keeps reruns idempotent without rewriting whole partitions. The delete is required because MERGE ignores rows no longer present in the source, and a timestamp bug otherwise leaves stale aggregates forever | 3 |
| 2026-12-05 | Iceberg maintenance runs as `make maintain` from a locked cron wrapper | Airflow DAG; manual runs only | PLAN names host cron/systemd for Team 1. A non-blocking flock keeps a slow compaction from overlapping the next tick, and retention is an env var | 3 |
| 2026-12-05 | Exactly two GX suites over a Parquet extract written by Spark | A GX Spark/Iceberg datasource; a suite per table; assert bronze uniqueness | PLAN asks for exactly two suites and GX 0.18 has no first-class Iceberg source, so Spark materialises the sample and GX stays dependency-light. Bronze uniqueness is intentionally not asserted because bronze is append-only and dedup belongs to silver | 4 |
| 2026-12-05 | Gold contracts are YAML files validated against the job's column tuples | Document contracts in a README; generate contracts from the tuples | A published file is the cross-team interface, and checking it against the implementation catches drift in either direction. Generated contracts would only restate the code | 4 |
| 2026-12-05 | Metrics come from a host exporter scraped through `host.docker.internal`, with Grafana behind an optional profile | An in-cluster exporter; always-on Grafana; a bespoke metrics table in Iceberg | The exporter needs host-reachable Kafka/Flink/Iceberg endpoints and no extra image. A Compose profile keeps the default stack light, and the dashboard remains a demo surface rather than production monitoring | 4 |
| 2026-12-05 | Host cron runs ingest, batch and maintenance as separate locked scripts | A single orchestrator process; systemd timers only | Three independent cadences map to the actual jobs, and a slow batch cannot block ingest. `flock -n` turns overlap into a skipped tick instead of a queue | 4 |

## Open risks / blockers

- Clean-state Phase 1 and Phase 2 gates passed: `make reset` + `make demo-skeleton` produced
  20/20 silver rows plus 10/10 press releases from an empty stack, and a replayed poll added
  bronze rows without adding identities.
- Bronze is at-least-once by design: replays and restarts append rows, and only the unique
  `event_id` count and silver are stable. Consumers must deduplicate on `event_id`.
- Flink detects a dead TaskManager slowly (the job still read RUNNING ~25 s after `docker
  kill`); the restore drill succeeds, but the demo should allow a checkpoint interval plus
  heartbeat timeout before declaring recovery.
- The demo labels are non-human (`reviewer_id="seed"`); they exercise the pipeline and must
  not be used to benchmark a model. Real labels need the Team 2/3 review path.
- The gold split is 14/6 from 20 seeded articles; it proves the mechanism, not statistical
  power. `article.reviewed` has a contract but no producer yet.
- `make test-integration` now exists and wraps GX, contracts and live REST probes.
- The freshness panel's red state (age > 35 min) is configured but was not observed live:
  proving it requires 35 minutes of silence, while the 5-minute cron is designed to prevent
  that. The live value moved from 661.5 s to 14.1 s after a poll, which proves the metric path.
- The dashboard's DLQ panel shows 20, the historical feedback quarantine from the
  `created_at` type bug. The inspector does not consume evidence, so the count stays until the
  topic is explicitly drained; the panel is honest rather than green.
- The metrics exporter runs on the host and is not supervised by Compose; if the host process
  dies, Prometheus marks the target down while the pipeline keeps running.
- GDELT DOC 2.0 is throttled per source IP and this VM's shared NAT already returns 429;
  raw 15-minute file pulls are healthy and are the Phase 2 backbone.
- Full-text extraction is host-specific: EC needs the document API, gov.uk works with
  trafilatura, and any new source must be checked before it joins the allowlist.
- Bronze is at-least-once; the quality daily mart deduplicates on `(event_date, article_id)`
  rather than on `metric_id`, so two metrics for one article on one day are intentionally
  averaged together.

## Next action

Phase 4 is complete: the two GX suites, the versioned contracts, the metrics exporter, the
Grafana dashboard, the host schedule and `make test-integration` are in place. Start Phase 5 —
the demo and fallback path: a single reproducible demo script, a recorded fallback dataset/snapshot
if live ingest fails, and deliverable documentation that stands without the internal notes.
See notes/2026-12-05-phase-4-quality-observability.md.
