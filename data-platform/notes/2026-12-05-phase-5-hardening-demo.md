# 2026-12-05 — Phase 5: demo, fallback, late events, backup/restore

## Checklist

- [x] 1. `make demo` end-to-end with a deterministic seed path.
- [x] 2. Pre-materialized gold snapshots and a `make demo-fallback` path.
- [x] 3. Late-event drill: out-of-order correction excluded from both splits.
- [x] 4. Backup/restore drill for the Iceberg catalog and the MinIO warehouse.
- [x] 5. Demo narrative, runbook, and architecture diagram.
- [x] 6. `make bronze` cancels a running job before submitting, so reruns do not stack consumers.
- [x] 7. Final acceptance review and `make verify`.

## 1. Scripted demo

**What it is** — `make demo` starts the stack and runs ingest → bronze → silver → seed →
silver-feedback → gold → gold-metrics → GX → demo report without manual steps. The seed path
is deterministic: the same articles always produce the same feedback and metric ids, dates, and
taxonomy values.

**Why we did it** — a demo that depends on operator commands fails under time pressure, and a
seed that depends on Kafka consumption order changes the train/eval split between runs. Sorting
articles by `doc_id` before assigning seed dates makes the split reproducible even when message
order changes.

**What we implemented** — `demo` target in the Makefile; `ordered_articles()` in
`ingest/seed.py` used by both feedback and quality seeding; `spark/jobs/demo_report.py` reads
the latest manifest, re-reads each table at its snapshot, asserts time disjointness, and prints
a sample row.

**Proof** — `make demo` completed and the final lines were:

    demo: correction_training_set snapshot=2757747177338543371 rows_at_snapshot=14
    demo: llm_eval_set snapshot=2180022860880197783 rows_at_snapshot=5
    demo: train=14 eval=5 time_disjoint=yes sample_type=factual_error judge=openai/gpt-5.1 cost=0.0035
    demo: sample_original='Ministerial Conference on Combatting the Shadow Fleet and th'

A follow-up `make spark-sql` query confirmed train max `2026-11-14 09:00:00`, eval min
`2026-11-15 09:00:00`, 20 quality rows, and 9 trend rows.

## 2. Fallback path

**What it is** — `make demo-fallback` renders the same report from the latest materialized
snapshot. It needs no ingest and no external feed.

**Why we did it** — live RSS is the least controllable part of the demo. Pinning the output
snapshot makes the report reproducible even if the network, a publisher, or the poller is
unavailable.

**What we implemented** — snapshots are recorded in `gold.dataset_manifests`; `demo_report.py`
reads each table with `.option("snapshot-id", id)`; the fallback target only runs the report.

**Proof** — `make demo-fallback` printed the same snapshot ids and row counts as the live run
and ended with `demo-fallback: rendered from pinned snapshots; no ingest required`. The pinned
pair is `2757747177338543371` (train, 14 rows) and `2180022860880197783` (eval, 5 rows); both
are documented in `docs/demo.md`.

## 3. Late-event drill

**What it is** — `make late-event` publishes one correction whose `created_at` is before the
split cutoff for an article that already has a correction after it. Article-level grouping must
then exclude the article from both splits.

**Why we did it** — a row-level split would put the early correction in train and the late one
in eval, leaking the same article across the boundary. The drill proves the grouping rule on
real data rather than only in a unit test.

**What we implemented** — `ingest/late_event.py` reads an ingested article from Kafka and emits
a deterministic `feedback_id = sha256("late-feedback:" + doc_id)`, `created_at`
`2026-11-10T09:00:00Z`, reviewer `late-drill`; `spark/jobs/late_event_check.sql` prints the late
row and both split boundaries.

**Proof** — after ingest and silver: `silver_feedback: rows=21 unique_feedback_ids=21`. Gold
reported `train=14 eval=5 excluded_articles=1`; the late feedback id appears in neither split;
train max `2026-11-14 09:00:00` < eval min `2026-11-15 09:00:00`.

## 4. Backup and restore

**What it is** — `make backup` writes a custom-format Postgres dump of `iceberg_catalog`, a
mirror of `s3://warehouse` (data, Iceberg metadata, Flink checkpoints), and a SHA256 manifest.
`make restore` rebuilds both in place.

**Why we did it** — the catalog stores locations, not table data, so a catalog-only backup is
not restorable; a warehouse-only backup loses table pointers. The drill proves the pair is
sufficient and that deletion with `purgeRequested=true` really removes data.

**What we implemented** — `scripts/backup.sh` and `scripts/restore.sh`; `make backup`,
`make restore`, `make spark-sql FILE=...`; probe SQL under `spark/jobs/`. Restore stops Flink
and the catalog, recreates the database, restores the dump, mirrors the warehouse, restarts the
services, and polls `/v1/config`.

**Proof** — probe table with 3 rows (`3 alpha`); backup `catalog=8.0K warehouse=8.3M`;
`DELETE ...?purgeRequested=true` returned 200, table GET returned 404, and the S3 prefix was
empty; `make restore` brought the catalog back and the probe read `3 alpha` again. Flink had no
jobs after the restore; `make bronze` resubmitted and reached a completed checkpoint.

## 5. Demo and architecture documentation

**What it is** — deliverable documents describing the topology, the demo path, the fallback,
and the operational drills.

**Why we did it** — the project must stand alone: a reader should be able to run the demo and
recover the stack without reading the internal phase notes.

**What we implemented** — `docs/architecture.md` (Mermaid topology, data flow, storage layout,
identity/replay rules), `docs/demo.md` (stages, expected output, fallback, failure handling),
`docs/operations.md` (schedule, monitoring, maintenance, backup/restore, late events); README
quickstart and layout updated. None reference phase state or internal planning documents.

**Proof** — `make verify` passes with 110 unit tests; the stack-config test asserts the demo,
backup, and restore targets, script executability, and the presence of the three documents.

## 6. Duplicate bronze jobs

**What it is** — `make bronze` now cancels any RUNNING/RESTARTING/INITIALIZING `bronze-writer`
job before submitting a new one.

**Why we did it** — during the restore drill two jobs were submitted by accident and both
joined the same consumer group, splitting partitions. The pipeline tolerated it, but it is
confusing and wastes task slots.

**What we implemented** — a `bronze-cancel` prerequisite that reads `/jobs/overview`, patches
each matching job to `mode=cancel`, waits briefly, then submits.

**Proof** — `make bronze` printed `bronze: cancelling a61eaeb...`, submitted job
`f3c4fc2301169e962c60fb8f367415e7`, completed a checkpoint, and `/jobs/overview` then showed
exactly one RUNNING bronze job and the previous ones CANCELED.

## 7. Acceptance review

| Criterion | Evidence |
|---|---|
| T1-AC1 dedup across polls | Phase 1 replay: silver stayed 30/30 while bronze rows grew |
| T1-AC2 TaskManager kill, no duplicates | Phase 2 drill: events published during outage consumed once; silver stable |
| T1-AC3 late events | This phase: article spanning the cutoff excluded; train/eval disjoint |
| T1-AC4 time travel reproduces dataset | Phase 3 and this phase: `VERSION AS OF` returned the recorded row counts |
| T1-AC5 incompatible schema fails CI | Phase 2 negative test: `event_time long → string` failed the checker |
| T1-AC6 freshness alert | Phase 4: metric dropped from 661.5 s to 14.1 s after ingest; Grafana threshold is 2100 s. The red state itself was not held for 35 minutes; the threshold configuration and the metric are the evidence. |

## Follow-ups

- No git remote is configured; the repository is local only.
- The untracked `docss/` directory created by an external writer is still outside the repository.
- `article.reviewed` has a published schema but no producer or consumer yet.
- GDELT DOC remains best-effort because the shared NAT IP is often rate-limited; raw GDELT
  files are the reliable fallback.
