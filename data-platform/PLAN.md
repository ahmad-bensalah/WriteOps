# PLAN.md — Data Platform Data Engineering

**Scope:** ingestion -> event streaming -> lakehouse (bronze/silver/gold) -> batch gold tables feeding the self-improvement loop.
**Status:** derived from the council verdict on the original handbook design (2026-12-05).
**Constraint:** iximiuz Labs VM — 4 vCPU / 9.8 GiB RAM / 79 GB disk. Academic capstone that must demo end-to-end.

---

## 1. Assumptions & non-goals

**Assumptions**

- ~8-week Data Platform build window inside a larger capstone; compress/extend proportionally.
- Small sub-team (2-4 people). Tasks below are sized for parallel lanes.
- AI Application (AI app) emits feedback.received / article.reviewed; LLMOps defines eval sets. Data Platform owns the tables, not the labelling UI itself (but must specify the correction-capture contract).
- Development runs in the user's iximiuz Labs VM (see section 2.1), not on local hardware; no cloud services.

**Non-goals (explicitly out of scope for v1)**

- Exactly-once Flink-to-Iceberg via 2PC. We use at-least-once + idempotent writes.
- Multi-broker Redpanda, per-topic DLQ fan-out, 6 partitions.
- Airflow, OpenLineage, Alertmanager, schema-evolution demos, full medallion-on-Flink.
- Production HA / multi-tenant isolation.

> **Guiding principle (council):** one engine resident + loop-first. Flink stays resident only for the bronze streaming writer; everything analytical is Spark SQL batch. The deliverable that matters is trustworthy gold.* tables with leak-proof splits and reproducible snapshots.

---

## 2. Target architecture (v1)

    GDELT RSS / DOC  ->  ingest services  ->  Redpanda (Avro, 1 broker, 3 partitions)
    Press releases                             |
    Full-text fetch                            v
                                  Flink 1.20 (ONE job: bronze writer)
                                               |  at-least-once, idempotent commit
                                               v
                             MinIO + Iceberg REST catalog (Postgres)
                             bronze --> silver --> gold   (Spark 3.5 batch)
                                               |
                                               v
                        gold.correction_training_set / gold.llm_eval_set
                        (time-ordered splits, pinned snapshot, contracts)

### In vs. deferred

| Area | v1 (build) | Deferred (backlog) |
|---|---|---|
| Streaming engine | Flink 1.20, one job (bronze writer) | news-trends / article-quality as Flink jobs -> Spark SQL |
| Delivery semantics | at-least-once + idempotent MERGE; Iceberg snapshots | 2PC exactly-once |
| Redpanda | 1 broker, 3 partitions, one dlq topic | per-topic DLQ, 6 partitions |
| Schemas | Avro, BACKWARD compat | schema-evolution demo |
| Orchestration | host cron / systemd timer | Airflow |
| Quality | Great Expectations, 2 suites | broad suite coverage |
| Lineage | none | OpenLineage |
| Alerting | lightweight Grafana/Prometheus, demo-only | Alertmanager routing |
| Compute | Flink resident + Spark on-demand | both resident |
| Kubernetes | none (Docker Compose on the VM) | k3d/Helm for MLOps Platform |

### 2.1 Execution environment: iximiuz Labs VM

Development runs in the existing play 6b09a72f43df848c49fa601f (playground ubuntu-26-04, machine ubuntu-01).

**Measured VM:** Ubuntu 26.04.1 LTS, kernel 6.1, 4 vCPU, 9.8 GiB RAM (no swap), 79 GB disk (63 GB free).

**Platform caps (paid "tinkerer" plan):** 4 vCPU / 10 GiB per VM, 10 vCPU / 16 GiB per playground. The handbook's 16 vCPU / 32 GB is not achievable; the plan is re-sized to one 4 vCPU / 10 GiB VM.

**Consequences**

- No k3d for Data Platform. Run services with Docker Compose on the VM; reserve k3d/Helm for MLOps Platform in a separate play (or after stopping Data Platform services).
- One engine resident. Flink (one job) resident; Spark runs on-demand — stop Flink or run Spark after the streaming job is idle.
- No always-on monitoring stack. Use docker stats / a single Grafana container; start Prometheus only for demos.
- Disk is not a constraint (63 GB free); RAM and the 4 vCPU are.
- Playgrounds are ephemeral. persist_play the VM and keep the repo in git; the VM must not be the only copy.

**Option if we need more headroom:** create a custom multi-machine playground (2 VMs, up to 10 vCPU / 16 GiB total) and split data services from compute. ~1.6x the RAM of a single VM, but more networking setup.

**Dev loop**

1. restart_play / persist_play the VM; open the IDE/terminal tab.
2. Install Docker Engine + compose plugin (detached), then docker compose up -d.
3. Edit code in the host repo, git push, git pull in the VM (or write_file for small files).
4. run_shell_command for quick checks; run heavy steps detached and poll their output.
5. expose_port for Grafana / MinIO console when a browser view is needed.

---

## 3. Repo & tooling baseline

Repo team1-data/ (created in Phase 0):

    team1-data/
    ├── README.md
    ├── PLAN.md
    ├── PROGRESS.md
    ├── AGENTS.md
    ├── Makefile
    ├── .env.example
    ├── deploy/
    │   ├── compose/             # docker-compose: redpanda, minio, postgres, flink
    │   ├── redpanda/
    │   ├── minio/
    │   ├── postgres/
    │   └── flink/               # JM + TM, memory limits
    ├── ingest/
    │   ├── gdelt_rss.py         # 15-min poller, ETag/304
    │   ├── gdelt_doc.py         # DOC 2.0 API, quota-aware
    │   ├── fulltext.py          # trafilatura + ToS guard
    │   └── producer.py          # idempotent Avro producer
    ├── schemas/avro/            # 12 event types + envelope
    ├── flink/jobs/bronze_writer/
    ├── spark/jobs/
    │   ├── silver_articles.py
    │   ├── silver_feedback.py
    │   ├── gold_correction_training_set.py
    │   ├── gold_llm_eval_set.py
    │   └── gold_quality_daily.py
    ├── quality/gx/              # 2 suites
    ├── cron/                    # host cron / systemd timer definitions
    ├── docs/                    # council verdict, architecture notes
    ├── notes/                   # evidence log
    └── tests/

**Version matrix (pin exact patches in Phase 0):**

| Component | Version | Notes |
|---|---|---|
| Ubuntu | 26.04 LTS | VM base (kernel 6.1) |
| Docker Engine + compose | 29.1.3 / v2.40.3 | installed |
| Redpanda | v24.3.1 | single broker, Kafka-API compatible, built-in Schema Registry |
| Apache Flink | 1.20.x | + iceberg-flink-runtime matching Iceberg |
| Apache Iceberg | 1.6.x | REST catalog (Postgres-backed) |
| Apache Spark | 3.5.x | + iceberg-spark-runtime |
| MinIO | pgsty/minio:latest | S3 API; official minio/minio Docker Hub repo is 404 |
| PostgreSQL | 16 | Iceberg catalog + app DBs |
| Python | 3.11 | ingest + Spark jobs (PySpark) |
| k3d / k3s | — | deferred (MLOps Platform only) |

**Memory budget for the 4 vCPU / 9.8 GiB VM (resident, no Spark job):** Redpanda ~0.8 GB + Flink (JM+TM, small heap) ~2.5 GB + MinIO ~0.4 GB + Postgres ~0.4 GB + OS+Docker ~1.0 GB = ~5.1 GB. Spark local ~2 GB on-demand -> peak ~7-8 GB, leaving ~2 GB headroom. Never run Flink and Spark heavy at once; no k3d, no monitoring stack by default.

---

## 4. Phased plan

Each phase has tasks, exit criteria, and the owner lane (can run in parallel).

### Phase 0 — Foundation & version-matrix proof (Week 1)

The council's #1 risk is silent version incompatibility. Prove it before writing jobs.

**Tasks**

1. Create repo + Makefile + .env.example; document local run.
2. Provision the iximiuz VM: persist_play, install Docker Engine + compose, verify docker run hello-world. DONE.
3. Bring up MinIO + Postgres via compose; create buckets + catalog DB. IN PROGRESS.
4. Stand up Redpanda (1 broker) + Schema Registry; create topics (news.article.ingested=3, others=3, dlq=1).
5. Smoke test A: Flink 1.20 + iceberg-flink-runtime + Iceberg REST catalog + MinIO + Postgres — write one row to bronze.events_raw from a toy Flink job.
6. Smoke test B: Spark 3.5 + iceberg-spark-runtime — read that row and write one to silver.
7. Quota test: hit GDELT DOC 2.0 API and RSS; record rate limits, ETag behaviour, response shapes.
8. Record the exact working version combo in README.md (source of truth).

**Exit criteria**

- make smoke proves: toy Flink job commits to Iceberg bronze, Spark reads it, all on the VM.
- GDELT quota/limits documented.
- One command brings the stack up/down; VM state persisted.

**Lane:** infra (tasks 1-4) || version-matrix (5-6) || GDELT recon (7).

### Phase 1 — Walking skeleton (Week 1-2)

One article end-to-end, no ceremony. This is the demo spine.

**Tasks**

1. ingest/gdelt_rss.py: poll RSS, normalize URL, compute doc_id = sha256(normalized_url), emit one news.article.ingested event.
2. producer.py: idempotent producer (enable.idempotence=True, acks=all), Avro serialize with envelope.
3. Flink bronze_writer: consume topic, write to writeops.bronze.news_articles_raw (at-least-once).
4. Spark silver_articles.py: dedup by doc_id/event_id, MERGE into silver.news_articles.
5. Grafana: one panel = count of bronze rows.

**Exit criteria (maps to T1-AC1)**

- A single real RSS item flows RSS -> Redpanda -> Flink -> bronze -> Spark -> silver.
- Re-running the poller does not duplicate the row (dedup verified).
- make demo-skeleton runs it from scratch.

### Phase 2 — Bronze streaming path hardened (Week 2-4)

**Tasks**

1. ingest/gdelt_doc.py: DOC 2.0 poller with quota-aware backoff; emit same event shape.
2. ingest/fulltext.py: fetch article text with trafilatura; ToS guard (robots.txt check, allowlist, store fetch_status + fetch_error); never block the pipeline on a failed fetch.
3. Avro schemas for the 12 events + envelope; BACKWARD compatibility enforced in CI.
4. Consumer idempotency: dedup on event_id (state or upsert key).
5. dlq topic + a single DLQ consumer that logs/records failures (not per-topic fan-out).
6. Flink checkpointing to MinIO (incremental); document recovery test.
7. Kill-TaskManager test: no duplicates after restore (T1-AC2).

**Exit criteria**

- news.article.ingested and press-release.received both land in bronze.
- Full-text fetch degrades gracefully (metadata-only rows when blocked/paywalled).
- TaskManager kill/restore produces no duplicates.
- Incompatible schema fails CI (T1-AC5).

**Lane:** ingestion (1-3) || Flink hardening (4-7).

### Phase 3 — Silver/Gold batch & the loop tables (Week 4-6)

This is the thesis. Prioritize correctness over coverage.

**Tasks**

1. silver_feedback.py: consume feedback.received / article.reviewed, normalize corrections into the taxonomy (factual_error, missing_info, style, grammar, structure, tone, other).
2. gold_correction_training_set.py: build rows keyed by article_id + created_at; split = time-ordered (train <= T, eval > T) and article-level grouping; write split column + snapshot_id.
3. gold_llm_eval_set.py: build eval set with pinned judge_model, judge_temperature, prompt_version, and recorded cost_estimate; split by time.
4. gold_quality_daily.py: aggregate quality.metric.calculated into gold.article_quality_daily; gold.topic_trends_hourly via Spark SQL (replaces Flink trends job).
5. Idempotent MERGE for every gold writer; partition by event_date.
6. Iceberg maintenance: compaction + snapshot expiry as a cron/systemd job.

**Exit criteria (maps to T1-AC4, T1-AC6)**

- gold.correction_training_set and gold.llm_eval_set exist, non-empty, and are reproducible from a pinned snapshot.
- A query proves train/eval time disjointness (max(train.created_at) < min(eval.created_at)).
- Re-running a job is idempotent (row counts stable).
- Time-travel to a snapshot reproduces the exact dataset a model was trained on.

### Phase 4 — Quality, contracts, observability (Week 6-7)

**Tasks**

1. Great Expectations — exactly two suites: (a) envelope/schema validity on bronze, (b) gold split/leakage invariants (no future rows in train, no null snapshot_id).
2. YAML data contracts on gold.correction_training_set and gold.llm_eval_set (column types, nullability, allowed split values).
3. Lightweight metrics: ingest freshness, consumer lag, DLQ count, checkpoint duration (Prometheus + one Grafana container, demo-only).
4. Grafana dashboard: the 4 panels above + gold row counts.
5. Host cron / systemd timers for all batch jobs (Airflow and k8s CronJobs deferred).

**Exit criteria**

- GX fails the build on a deliberately injected leakage row.
- Freshness panel alerts visually if no ingest for > 35 min (T1-AC6).
- Contracts are versioned and validated in CI.

### Phase 5 — Hardening, demo, fallback (Week 7-8)

**Tasks**

1. End-to-end scripted demo (make demo) with a deterministic seed path.
2. Pre-materialize a gold snapshot + record a fallback demo video/path so a live ingest failure doesn't kill the demo.
3. Late-event test: inject an out-of-order event; verify side-output / allowed lateness behaviour (T1-AC3).
4. Backup/restore drill: Postgres catalog + MinIO + Iceberg metadata.
5. Write the demo narrative + architecture diagram for the report.

**Exit criteria**

- make demo runs unattended end-to-end.
- Fallback path documented and rehearsed.
- All T1-AC1..AC6 demonstrated or explicitly waived with rationale.

---

## 5. Acceptance criteria mapping

| ID | Criterion | Phase | How proven |
|---|---|---|---|
| T1-AC1 | Dedup across polling cycles | 1 | Re-run poller, row count stable |
| T1-AC2 | Kill TaskManager, no duplicates | 2 | Chaos test + count check |
| T1-AC3 | Late events handled | 5 | Injected out-of-order event |
| T1-AC4 | Time-travel reproduces MLflow dataset | 3 | Snapshot pin + diff |
| T1-AC5 | Incompatible schema fails CI | 2 | CI negative test |
| T1-AC6 | Freshness alert <= 35 min | 4 | Grafana/Prometheus |

---

## 6. Cross-team contracts (dependencies)

- **Inbound:** feedback.received, article.reviewed (AI Application), quality.metric.calculated (LLMOps). Data Platform must publish the exact Avro schema + envelope early (Phase 2) so others can emit.
- **Outbound:** gold.correction_training_set (MLOps Platform classifier), gold.llm_eval_set (LLMOps eval), gold.article_quality_daily.
- **Correction capture:** Data Platform defines the table contract; AI Application/LLMOps own the human UI. If no UI exists by Phase 3, use a minimal review form writing feedback.received — this is a hard dependency for a non-empty gold set.

---

## 7. Risks & mitigations

| Risk | Likelihood | Mitigation |
|---|---|---|
| iximiuz cap (4 vCPU / 10 GiB) — stack won't fit | High | Docker Compose, one engine resident, Spark on-demand, no k3d/monitoring |
| VM is ephemeral / lost | Medium | persist_play + git remote; never the only copy |
| Version-matrix incompatibility (Flink/Iceberg/REST) | High | Phase 0 smoke tests; pin versions in README |
| OOM on 9.8 GiB | High | Hard memory caps; stop Flink before Spark; no swap means OOM-kill |
| GDELT full text blocked/paywalled | High | Metadata-only fallback; ToS guard; press-release path |
| Gold tables empty (no corrections) | Medium | Minimal review form + labeling budget agreed with AI Application/LLMOps |
| LLM eval non-reproducible | Medium | Pin judge model/temp/prompt version; record cost |
| Live demo ingest failure | Medium | Pre-materialized snapshot + recorded fallback |
| Disk/IOPS pressure | Low | 63 GB free; compaction + snapshot expiry |

---

## 8. Demo script (outline)

1. Show Grafana: fresh ingest, consumer lag, gold row counts.
2. Submit/ingest one new article -> show bronze -> silver.
3. Show a human correction -> feedback.received -> silver.feedback.
4. Run gold_correction_training_set -> show time-ordered split (train <= T, eval > T).
5. Time-travel to the pinned snapshot -> show it matches the training run.
6. Show the eval set with pinned judge model/temperature.
7. Fallback: if live ingest fails, play the recorded path.

---

## 9. Immediate next actions (this week)

1. persist_play the VM so state survives expiry. DONE.
2. Install Docker Engine + compose on the VM. DONE.
3. Create team1-data/ repo skeleton + Makefile + .env.example. DONE.
4. Run Phase 0 smoke tests (Flink -> Iceberg REST -> MinIO -> Postgres, then Spark read) — do not write other jobs until green. NEXT.
5. Test GDELT DOC/RSS quota and record limits.
6. Publish the Avro envelope + event schemas so AI Application/LLMOps can integrate.
7. Agree the correction-capture contract (who writes feedback.received, what fields) with AI Application/LLMOps.

> If Phase 0 isn't green in week 1, stop and fix it. Everything downstream depends on that version matrix.
