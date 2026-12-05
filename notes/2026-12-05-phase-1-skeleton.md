# 2026-12-05 — Phase 1: walking skeleton (licence-clean feeds → bronze → silver)

Phase 1 exit (T1-AC1): one real feed item flows feed → Redpanda → Flink → Iceberg bronze →
Spark → Iceberg silver; replaying the poller does not change the silver row count;
`make demo-skeleton` runs the chain.

Deviations from PLAN wording are recorded as decisions in PROGRESS.md:
licence-clean feeds first (EC Press Corner + gov.uk) instead of GDELT RSS first; Grafana
panel deferred to Phase 4.

## Task log

- [x] 1. Generic feed poller: fetch, parse RSS/Atom, normalize URL, compute doc_id/event_id.
- [x] 2. Avro envelope schema + idempotent producer keyed on doc_id.
- [x] 3. Resident Flink cluster + streaming bronze writer with checkpointing.
- [x] 4. Spark silver job: parse payload, dedup by event_id, MERGE into iceberg.silver.news_articles.
- [x] 5. `make run` / `make demo-skeleton` end-to-end targets with checkpoint wait.
- [x] 6. Tests and guards (34 unit tests, ruff, SQL-error detection in make targets).
- [ ] 7. Grafana panel of bronze row count — deferred to Phase 4 observability (see below).

## 1. Generic feed poller

**What it is** — one adapter that fetches a feed, parses RSS 2.0 or Atom, normalizes each
article URL, and turns entries into events. Sources are data, not code: `SOURCES` currently
holds the European Commission Press Corner RSS and the gov.uk news Atom feed.

**Why we did it** — Phase 1 needs a real item end-to-end, and the GDELT DOC API returns 429
from this VM's shared NAT (notes/2026-12-05-gdelt-quota-recon.md). Institutional feeds give
licence-clean body text and stable IDs, so they demonstrate the spine without a quota
dependency. One adapter means adding GDELT later is a parser and a source row, not a second
pipeline.

**What we implemented** — `ingest/normalize.py`, `ingest/feeds.py`, `ingest/events.py`,
`ingest/config.py`, `ingest/poll.py`; fixtures `tests/fixtures/ec_press_corner.xml` and
`tests/fixtures/gov_uk_news.atom`; tests `test_normalize.py`, `test_feeds.py`,
`test_events.py`, `test_poll.py`. Identity: `doc_id = sha256(normalized_url)`,
`event_id = sha256("news.article.ingested:" + doc_id)`. Payload stores the normalized URL,
title, summary, published_at, language, section, feed_id. `python -m ingest.poll` prints
`source: read=N unique=N duplicates=N emitted=N` and exits non-zero if any source fails.

Proof:

    $ make ingest
    ec_press_corner: read=10 unique=10 duplicates=0 emitted=10
    gov_uk: read=20 unique=20 duplicates=0 emitted=20

## 2. Avro envelope and idempotent producer

**What it is** — the ingress contract: a single Avro record `writeops.events.NewsArticleIngested`
with a fixed envelope, serialized through Redpanda's Schema Registry and published with an
idempotent Kafka producer.

**Why we did it** — every later boundary (Flink, bronze, replayers) reads this envelope. If
the producer is not idempotent or the key is not stable, retries create phantom articles
that no downstream dedup can distinguish.

**What we implemented** — `schemas/avro/news_article_ingested.avsc` (event_id, event_type,
event_time, ingested_at, source, schema_version, payload), `ingest/producer.py`.
Producer: `enable.idempotence=true`, `acks=all`, retries 10, max.in.flight 5, linger 20 ms;
key = doc_id; delivery errors raise `PublisherError`. Timestamps are plain `long` epoch
milliseconds, because Flink 1.20's avro-confluent format cannot derive `TIMESTAMP_LTZ(3)`
from a long schema. `test_avro_schema.py` pins the field set and types.

Proof: Schema Registry subject `news.article.ingested-value` registered; two publishes of
the same four events produced eight Kafka messages and four distinct event_ids.

## 3. Resident Flink cluster and bronze writer

**What it is** — a long-running JobManager/TaskManager pair, and one streaming SQL job that
maps the Kafka topic into an append-only Iceberg table `iceberg.bronze.news_articles_raw`.

**Why we did it** — Phase 0 only proved the version matrix with a throwaway `execution.target=local`
container. The skeleton needs the resident path: earliest-offset consumption, a checkpoint
clock, and Iceberg commits that happen without a client in the loop.

**What we implemented** — compose services `flink-jobmanager` (REST 8082) and
`flink-taskmanager`; shared `x-flink-libs` anchors for the Iceberg, Hadoop, Kafka and
Avro-confluent jars; `flink/jobs/bronze_writer/bronze_writer.sql` with
`checkpointing.interval=10s` and `checkpointing.storage=jobmanager`; `make bronze` submits
it, greps `[ERROR]` and `Job ID:`, then waits up to 60 s for the first completed checkpoint.
Redpanda advertises dual listeners so host tools use `localhost:19092` while containers use
`redpanda:9092`.

**Why checkpoints matter** — the Iceberg Flink sink commits only on checkpoint boundaries.
The first job (73828580…) was submitted before checkpointing was enabled and left the table
empty while reporting RUNNING. After enabling checkpoints the new job wrote rows; the count
became visible on the next Spark read.

Proof:

    $ make demo-skeleton
    ...
    Job ID: 232f87559df278a13f218a60888e1b9d
    bronze: checkpoint completed (job 232f87559df278a13f218a60888e1b9d)
    ...
    silver: rows=30 unique_event_ids=30

## 4. Silver dedup and MERGE

**What it is** — a Spark job that reads bronze, parses the JSON payload, keeps the newest
copy of each `event_id`, and upserts into `iceberg.silver.news_articles` partitioned by day.

**Why we did it** — bronze is deliberately at-least-once: restarts and poller replays
re-read the topic, so duplicates are expected. Silver is where the dedup contract lives.
`MERGE ... WHEN MATCHED AND s.ingested_at > t.ingested_at` makes the job idempotent without
requiring exactly-once transport.

**What we implemented** — `spark/jobs/silver_sql.py` (schema, create, merge SQL; no PySpark
import so it is unit-testable) and `spark/jobs/silver_articles.py` (session config, payload
schema, `row_number()` dedup, merge, row/unique counts). Spark reads the same REST catalog
with `IcebergSparkSessionExtensions`; timestamps are `timestamp_millis` (UTC session).
`make silver` runs it in a throwaway Spark container, fails on `Traceback`/`ERROR`, and
requires the `silver: rows=` line. Sheets are in `tests/unit/test_silver_sql.py`.

Proof (replay drill):

    $ make ingest          # third identical run
    ...
    $ make silver
    silver: rows=30 unique_event_ids=30

    bronze_rows  bronze_unique  silver_rows
    166          30             30

Bronze accumulated 166 append-only rows from repeated polls; silver stayed at 30. This is
the T1-AC1 "re-running the poller does not duplicate the row" check.

## 5. `make run` and `make demo-skeleton`

**What it is** — `make run` = ingest → bronze → silver; `make demo-skeleton` = `make up`
followed by `make run`.

**Why we did it** — the exit gate has to be one command, not a sequence remembered by the
operator. The checkpoint wait moved into `make bronze` so the demo cannot race the first
Iceberg commit.

**What we implemented** — Makefile targets `run` and `demo-skeleton`; `demo-skeleton`
depends on `up` (which includes `jars` and `init`). `make verify` still exposes lint, unit
tests and compose validation.

Proof: after approval, `make reset` (volumes deleted) followed by `make demo-skeleton`
rebuilt the stack from empty state: ingest emitted 30 events (10 EC + 20 gov.uk), the Flink
job `adb0814fda6d5d94e7203af761346576` completed its first checkpoint, and silver held
**30 rows / 30 unique event_ids**. The mid-run server restart interrupted the demo after the
bronze checkpoint; re-running `make silver` completed the merge, and a Spark query confirmed
30/30. The clean-state gate therefore passed.

## 6. Grafana panel — deferred

**What it is** — PLAN Phase 1 task 5 asks for one Grafana panel showing the bronze row
count.

**Why we deferred it** — there is no query datasource for Iceberg row counts in the stack
(no Trino/Spark Thrift), and PLAN line 71 says no always-on monitoring stack; Phase 4
already owns Prometheus + Grafana. Adding a container now would either show a meaningless
metric or introduce the Phase 4 stack early. Bronze counts are printed by the pipeline and
queryable with the Spark command in §4.

**What we implemented** — nothing; recorded as a PROGRESS decision and risk. The panel is
folded into the Phase 4 observability work.

## Evidence index

- `make verify`: ruff clean, 29 files formatted, **34 passed**, compose config exit 0.
- Ingestion logs and Avro verification: see §1/§2.
- Flink: job 232f87559df278a13f218a60888e1b9d RUNNING; three completed checkpoints at the
  time of writing; earlier jobs CANCELED after the checkpoint fix.
- Spark: silver rows 30, unique 30 across repeated poller runs.
- Files changed: ingest/ (7 modules), schemas/avro/, flink/jobs/bronze_writer/,
  spark/jobs/, tests/unit/ (6 new files), tests/fixtures/ (2 live captures), Makefile,
  deploy/compose/docker-compose.yml, .env.example, pyproject.toml, uv.lock, .gitignore.

## Follow-ups

- Clean-state demo completed (see §5); no further approval needed for future resets of this
  development stack.
- GDELT raw-stream source and DOC backoff remain Phase 2.
- Checkpoints are in JobManager memory: restart loses them. Phase 2 moves them to MinIO and
  runs the TaskManager kill drill (T1-AC2).
