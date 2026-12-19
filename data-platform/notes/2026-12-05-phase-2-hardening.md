# 2026-12-05 — Phase 2: bronze path hardening

Phase 2 exit (T1-AC2/AC5): both article topics land in bronze; full-text failures degrade to
metadata-only rows; TaskManager kill/restore produces no duplicates; an incompatible schema
fails CI.

## Task log

- [x] 1. `ingest/gdelt_doc.py`: DOC 2.0 poller with quota-aware backoff, same event shape.
- [x] 2. `ingest/fulltext.py`: trafilatura extraction, robots/allowlist guard, metadata-only degradation.
- [x] 3. Avro schemas for the remaining events + BACKWARD compatibility check in CI.
- [x] 3b. Press-release topic landed in bronze with a typed payload.
- [x] 4. Consumer idempotency: document/verify event_id dedup on the bronze→silver boundary.
- [x] 5. Single `dlq` consumer that logs rejected records.
- [x] 6. Flink checkpoints moved to MinIO (incremental), recovery procedure documented.
- [x] 7. TaskManager kill/restore drill: no duplicates after restore.
- [x] 8. Clean-state gate: `make reset` + `make demo-skeleton`, replay, DLQ check.

## 1. GDELT DOC 2.0 poller

**What it is** — an adapter that asks the DOC API for one rolling time window
(`mode=artlist`, JSON, max 250 records), converts each article into the same `FeedEntry`
shape as the RSS/Atom feeds, and publishes through the existing envelope and producer.

**Why we did it** — PLAN Phase 2 task 1. GDELT is the only global source with an explicit
unlimited commercial licence, but the API is rate limited per source IP and this VM's shared
NAT already returns 429 (notes/2026-12-05-gdelt-quota-recon.md). The adapter therefore treats
429 as normal: it waits at least five seconds, doubles the wait up to four attempts, and
exits non-zero if the window still cannot be read, so a scheduler sees the failure instead
of a silent empty batch.

**What we implemented** — `ingest/gdelt_doc.py` and `tests/unit/test_gdelt_doc.py` (6 tests).
Fields: URL, cleaned title, `seendate` → UTC, domain as `feed_id`, language mapped to a short
code (English → en, unknown → lowercase name). Rows without a URL are skipped. Reuses
`ingest.poll.collect_events` so `doc_id`/`event_id` and the payload shape are identical to
the feed path. CLI: `python -m ingest.gdelt_doc --query ... --window-minutes ... --limit ...
--dry-run`; `make ingest-gdelt` with `GDELT_QUERY`/`GDELT_WINDOW_MINUTES`/`GDELT_ARGS`.
No cursor state: the caller supplies the window, and a failed run simply fetches the same
window next time, which is replay-safe because identity is URL-derived.

Proof:

    $ uv run --frozen pytest tests/unit/test_gdelt_doc.py -q
    6 passed

    $ make ingest-gdelt GDELT_ARGS="--dry-run --limit 2"
    gdelt_doc: DOC still throttled after 4 attempts (HTTP 429: Please limit requests to one every 5 seconds...)
    make: *** [Makefile:74: ingest-gdelt] Error 1

The live 429 is the expected shared-NAT behaviour and proves both the retry loop and the
non-zero exit. Parsing is covered offline by mock transports.

## 2. Full-text enrichment with a licence guard

**What it is** — after a feed entry is parsed, `ingest/fulltext.py` fetches the article page,
extracts the main prose with trafilatura, and copies `content`, `fetch_status` and `fetch_error`
onto the event payload. Fetching is limited to an allowlist of institutional hosts, and each
origin's `robots.txt` is consulted once per run. Any failure leaves the entry in place as a
metadata-only row.

**Why we did it** — GDELT and RSS give titles and links, not training text. Phase 3's correction
and evaluation sets need prose. Most news publishers forbid storage or training, so the corpus
can only use bodies whose host we explicitly trust; the allowlist starts with the two
licence-clean feeds (EC Press Corner, gov.uk). Skipping the allowlist, robots check, or error
handling would either expose the project legally or let one broken page stop a poll.

**What we implemented**

- `ingest/fulltext.py`: `DEFAULT_ALLOWLIST = ("ec.europa.eu", "commission.europa.eu", "gov.uk",
  "www.gov.uk")`; `host_allowed` requires an exact host or dot-suffix match, so
  `evil.gov.uk.example` is rejected. `FulltextFetcher` caches one robots decision per origin
  (5xx or network error denies, 4xx allows, otherwise `RobotFileParser.can_fetch`), returns
  `ok`, `skipped`, `robots_denied`, `http_error`, `empty` or `error`, and truncates content at
  100,000 characters with a recorded note.
- EC detail pages are an Angular shell: the HTML contains no article body and trafilatura
  returns nothing. The pipeline therefore maps
  `/commission/presscorner/detail/<lang>/<type>_<yy>_<n>` to the Press Corner document API
  (`api/documents?reference=TYPE/YY/N&language=lang`), strips `htmlContent`, and only falls
  back to page extraction if the API fails.
- `FeedEntry` gained `content`, `fetch_status` (default `not_attempted`) and `fetch_error`;
  `build_event` puts all three in the payload.
- `ingest/poll.py` enriches entries after the per-source limit, counts
  `fulltext_ok/failed/skipped`, logs them, and gained `--no-fulltext`. `main` passes a real
  fetcher by default.
- `spark/jobs/silver_sql.py` added `content`, `fetch_status`, `fetch_error` after `summary`;
  `silver_articles.py` parses them and runs `ensure_columns`, which `DESCRIBE`s the target and
  issues `ALTER TABLE ... ADD COLUMNS` for anything missing, so the existing table migrates in
  place.
- Dependency: `trafilatura>=1.8,<2` (resolved 1.12.2) via uv.

**Proof**

    $ make verify
    52 passed
    docker compose ... config -q        # exit 0

    $ make ingest INGEST_ARGS="--limit 2"
    ec_press_corner: read=2 unique=2 duplicates=0 emitted=2 fulltext_ok=2 fulltext_failed=0 fulltext_skipped=0
    gov_uk: read=2 unique=2 duplicates=0 emitted=2 fulltext_ok=2 fulltext_failed=0 fulltext_skipped=0

    $ make silver
    silver: rows=30 unique_event_ids=30

Spark query over silver (new rows):

    ec_press_corner  ok  2  1399  4032
    gov_uk           ok  2  3758  18702

Rows written before the migration show `NULL` for the three new columns; replay updates only
rewrite a row when its `ingested_at` is newer, so older rows stay metadata-only until refetched.

**Rejected alternatives** — fetching every URL and relying on robots alone (robots is not a
licence); using the RSS `description` as body text (it is a lede, and calling it full text would
poison later splits); dropping rows when extraction fails (AGENTS §7 requires a metadata-only
row and a visible count); a per-host parser library (one API adapter plus trafilatura is smaller).

## 3. Avro contracts and a compatibility gate

**What it is** — `schemas/avro/` now holds the canonical envelope plus one schema per event.
Four inbound/outbound events get typed payload records; the already-shipped
`news.article.ingested` keeps its JSON payload string. `scripts/check_schemas.py` parses every
schema, proves its first six fields match the envelope, and checks BACKWARD compatibility
against the same file at a git revision. The pre-commit hook and `make verify` both run it.

**Why we did it** — AI Application and LLMOps cannot emit `feedback.received`, `article.reviewed` or
`quality.metric.calculated` without an exact contract. A compatibility check is also T1-AC5's
proof: a type change must fail before it reaches a topic. Avro has no inheritance, and
registering one schema that imports another requires Schema Registry references, so every
event repeats the envelope and the checker enforces the repetition rather than a shared
`$ref`. The four new events had no data on the wire, so they could start typed; migrating
`news.article.ingested` would force a bronze table migration with no Phase 2 exit benefit.

**What we implemented**

- `schemas/avro/envelope.avsc`: `Envelope` with `event_id`, `event_type`, `event_time`,
  `ingested_at`, `source`, `schema_version` (plain longs, default 1).
- `press_release_received.avsc`, `feedback_received.avsc`, `article_reviewed.avsc`,
  `quality_metric_calculated.avsc`: envelope fields plus a typed payload record
  (`PressReleasePayload`, `FeedbackPayload`, `ArticleReviewedPayload`,
  `QualityMetricPayload`). Nullable fields are `["null", T]` with `default: null`.
- `scripts/check_schemas.py`: parses all schemas, compares the envelope prefix, and runs
  `avro.compatibility.ReaderWriterCompatibilityChecker` with the new schema as reader and the
  `--base` (default `HEAD`) schema as writer. `SCHEMA_COMPAT_ALLOW_BREAK=1` is the only escape
  hatch, for a reviewed break.
- `Makefile`: `schema-check` target; `verify: lint test schema-check` plus compose config.
- `.githooks/pre-commit`: runs the checker before the unit suite.
- `tests/unit/test_avro_contract.py`: every schema parses and repeats the envelope; the four
  new payloads are records; an added nullable field passes; a type change and a new required
  field fail; all five named events exist.
- `docs/event-contracts.md`: envelope, topic/schema/producer/dedup table, payload fields,
  compatibility policy. README links it.
- Dev dependency `avro>=1.12,<2` added explicitly (it was only transitive through
  `confluent-kafka[avro]`).

**Why five events, not twelve** — PLAN says "12 events" but names only five. Defining seven
more would invent a cross-team contract that AI Application/LLMOps have not asked for. The five named
events are shipped; the rest stay reserved until their producers exist. Recorded in PROGRESS.

**Proof**

    $ make verify
    58 passed
    schema-check: 6 schemas valid, BACKWARD compatible with HEAD
    docker compose ... config -q        # exit 0

Negative test: changed `event_time` from `long` to `string` in `news_article_ingested.avsc`,
then ran the checker:

    schema-check: news_article_ingested.avsc: the first six fields must match envelope.avsc
    schema-check: news_article_ingested.avsc: not BACKWARD compatible with HEAD:
      reader type: string not compatible with writer type: long
    exit=1

The file was restored; `git status` clean for it.

**Rejected alternatives** — one envelope schema with Schema Registry references (serializer
must pre-register references and every client must resolve them); JSON Schema validation
(a second contract system at the same boundary); migrating the shipped article event to a
record now (bronze/silver migration and replay for no exit criterion); defining all twelve
event names up front (invented contracts).

## 3b. Press-release topic landed in bronze

**What it is** — the EC Press Corner adapter now emits `press-release.received` with the
typed `PressReleasePayload` schema, while gov.uk keeps emitting `news.article.ingested`.
The single Flink job consumes both topics in one statement set and writes two bronze tables.

**Why we did it** — Phase 2's exit criterion names both article topics, and a typed schema
that is never used end to end is not evidence. Keeping gov.uk on the news event preserves
the Phase 1 replay contract; the event type is part of `event_id` so the two families can
never collapse into one row.

**What we implemented**

- `ingest/events.py`: `build_press_release_event` returns a typed payload dict
  (`body` from full text, `organization` null for now); `build_event` and the new builder
  share `_envelope`. `event_id_for(doc_id, event_type=...)` now hashes the event type too.
- `ingest/producer.py`: `SCHEMAS` maps event type to schema file; one lazy `AvroSerializer`
  per event type; the Kafka topic is the event type; key is the payload `doc_id` for both
  string and dict payloads; unknown event types fail fast.
- `ingest/poll.py`: `BUILDERS` selects the press-release builder for `ec_press_corner`;
  `collect_events` takes a `builder` argument so tests can keep using the news builder.
- `flink/jobs/bronze_writer/bronze_writer.sql`: pipeline renamed `bronze-writer`; second
  table `bronze.press_releases_raw` with a ROW payload; second Kafka source on
  `press-release.received` (group `flink-bronze-press-releases`); both inserts inside
  `BEGIN STATEMENT SET; ... END;` so they share one job and one checkpoint cycle.
- Tests: typed event shape and replay stability, producer schema map/key/unknown type,
  poll keeps gov.uk on the news event, and a static guard that the bronze job declares both
  topics and the statement set.

**Proof**

    make ingest INGEST_ARGS="--limit 2"
    ec_press_corner: read=2 unique=2 duplicates=0 emitted=2 fulltext_ok=2 ...
    gov_uk: read=2 unique=2 duplicates=0 emitted=2 fulltext_ok=2 ...

    make bronze
    bronze: checkpoint completed (job 8297eb34f8e04438487736dcfe73a648)

Spark, on the new table:

    press_rows  press_unique
    2           2
    doc_id=557c787a...  body_chars=1399  fetch_status=ok
    doc_id=6c73db2d...  body_chars=4032  fetch_status=ok

`payload` is a real struct in Iceberg (Spark reads `payload.doc_id`, `payload.body`), so the
typed Avro contract survives the whole landing path. Re-running the same ingest appended two
more rows with the same identities (`4 rows / 2 unique`), which is the expected at-least-once
bronze behaviour; the deterministic event_id is what makes the replay harmless downstream.

**One failure and its fix** — the first submission failed to parse at
`payload ROW<... language STRING ...>`: `LANGUAGE` is reserved in Flink SQL. Quoting the
column as `` `language` `` (both the Iceberg table and the Kafka source) fixed it, and the
stack test now guards the quoting.

## 4. Consumer idempotency on the bronze→silver boundary

**What it is** — bronze is append-only and deliberately at-least-once: a replay, a restart, or
a re-poll appends the event again. Silver is the deduplicating boundary. It keeps the newest
row per `event_id` and MERGEs on that key, so the same event can arrive any number of times
and the table still holds one row.

**Why we did it** — Flink-to-Iceberg 2PC is an explicit non-goal (PLAN §2), so exactly-once
must be recovered at the curated layer. Choosing a deterministic `event_id` at ingest is what
makes the MERGE possible: without it, the same URL in two windows would look like two
different articles.

**What we implemented** — `spark/jobs/silver_sql.py` builds `MERGE INTO ... ON event_id` with
`WHEN MATCHED AND source.ingested_at > target.ingested_at` and `WHEN NOT MATCHED INSERT`;
`silver_articles.py` parses the bronze payload and ranks rows per event before the MERGE. The
static tests assert the merge key and the replay condition, and the live drill below asserts
the counts.

**Proof** — after 122 bronze news rows (30 unique event_ids, from repeated identical polls),
two consecutive `make silver` runs both reported `silver: rows=30 unique_event_ids=30`, and a
direct Spark query returned `30 30`. Later, after the restart drill appended more bronze rows,
silver stayed at 30/30.

## 5. The single DLQ and its inspector

**What it is** — one `dlq` topic for every rejected record, plus an inspector that reads it from
the beginning and prints counts by source and by error. Rejections are published with the
original event, its identity, the source, a timestamp, and the error text.

**Why we did it** — a schema failure must not drop an event silently, and per-topic DLQ fan-out
is out of scope. An inspector with a throwaway consumer group makes the count visible on
demand without committing offsets, so nothing is consumed away before a human sees it.

**What we implemented** — `ingest/dlq.py`: `build_dlq_message`, `publish_failure`, `summarize`,
and `consume` (unique throwaway group per run, `auto.offset.reset=earliest`, no auto-commit,
idle timeout). `ingest/producer.py` now catches a schema/serialization failure, quarantines the
event on `dlq`, increments `rejected`, and `flush()` raises so the run still exits non-zero.
`make dlq` runs the inspector.

**Proof** — a synthetic `feedback.received` event (no schema is registered for it yet) was
published through the real producer:

    flush: 1 event(s) quarantined in dlq
    dlq: messages=1 sources={"dlq-drill": 1}
         errors={"no Avro schema registered for event type 'feedback.received'": 1}
    - feedback.received dlq-drill dlq-drill-doc: no Avro schema registered ...

## 6. Durable checkpoints in MinIO

**What it is** — Flink's checkpoints now live in `s3://warehouse/flink-checkpoints` instead of
JobManager memory, with the RocksDB state backend in incremental mode. A custom image
(`deploy/flink/Dockerfile`) installs the S3 filesystem plugin that the stock image keeps in
`/opt/flink/opt` but does not load.

**Why we did it** — JobManager-memory checkpoints die with the JobManager, so T1-AC2 could
never be tested. MinIO is already the canonical store, so checkpoints reuse its credentials and
endpoint rather than adding a volume or a second storage system. RocksDB is required because
incremental checkpoints are a RocksDB feature; the hashmap backend can only write full
snapshots.

**What we implemented** — Compose builds `team1-data/flink:1.20.5` from
`deploy/flink/Dockerfile`, mounts `flink-statebackend-rocksdb-1.20.5.jar` and
`frocksdbjni-6.20.3-ververica-2.0.jar`, and sets `state.backend.type=rocksdb`,
`state.backend.incremental=true`, `state.checkpoints.dir=s3://warehouse/flink-checkpoints`,
`s3.endpoint=http://minio:9000`, `s3.path.style.access=true` on both Flink services. The job's
SQL sets `execution.checkpointing.storage=filesystem` and the same directory. Jar checksums are
in `deploy/jars/SHA256SUMS` and `make jars` verifies them.

**Proof** — after resubmission (`make bronze` → job `26dcc796e26e217bbdb6c0dfb6e7ddeb`), the
checkpoint API reported `restored: 2, completed: 8`, and MinIO held
`26dcc796.../chk-1/_metadata` (9.2 KiB). The directory listing is the recovery artifact; no
local disk is involved.

## 7. TaskManager kill/restore drill (T1-AC2)

**What it is** — kill the only TaskManager mid-stream, publish events while the pipeline is
down, restart the TaskManager, and prove the job resumes from the last checkpoint and consumes
those events exactly once each.

**Why we did it** — a checkpoint that is never restored is only a directory. T1-AC2 is
explicitly a chaos test, and the failure mode it guards against is a silent gap: the job looks
RUNNING but never reads what arrived during the outage.

**What we implemented** — no new code; the drill uses `docker kill` / `docker start`, the Flink
REST job timeline, and Spark counts filtered by `ingested_at`.

**Proof**

    baseline: news 122 rows / 30 unique; press 8 rows / 2 unique
    docker kill team1-data-flink-taskmanager-1
    make ingest INGEST_ARGS="--limit 2"   # 2 press + 2 news published while down
    docker start team1-data-flink-taskmanager-1

Flink's job timeline shows `RESTARTING 1796500257687` → `RUNNING 1796500258794`, and the
checkpoint summary `restored: 2`. After recovery:

    news 124 rows / 30 unique
    press 10 rows / 2 unique
    ingested_at >= drill start: news 2, press 2
    make silver: rows=30 unique_event_ids=30

The two events published during the outage appear once each, and silver is unchanged because
the re-polled URLs have the same deterministic event_id. Bronze rows grow on replay by design;
the unique counts and the silver table are the duplicate-free contract.

## 8. Clean-state Phase 2 gate

**What it is** — the same gate AGENTS §9/§14 requires of a phase: destroy local state, rebuild
from `make up`, and run the documented path once with no warm-machine shortcuts.

**Why we did it** — every Phase 2 proof above ran on a stack that already held Phase 1 data and
jars. A clean run is the only way to show the Compose build, the durable checkpoint directory,
the topic creation and the two-event statement set all work from zero.

**What we implemented** — no code change. `make reset` (volumes removed), then
`make demo-skeleton`; a second `make ingest` + `make silver` for the replay check;
`make dlq` for the quarantine state; `mc ls` for the checkpoint objects.

**Proof**

    make reset                      # redpanda/minio/postgres volumes removed, network removed
    make demo-skeleton              # up + ingest + bronze + silver
    silver: rows=20 unique_event_ids=20
    bronze.press_releases_raw: 10 rows / 10 unique

The clean run produces 20 news events (gov.uk) and 10 press releases (EC), which is the
post-split equivalent of Phase 1's 30 news rows. Replaying the poller added another 10 press
rows without adding identities:

    make ingest   -> ec 10/10 ok, gov.uk 20/20 ok, duplicates=0
    make silver   -> rows=20 unique_event_ids=20
    make dlq      -> messages=0
    bronze.press_releases_raw: 20 rows / 10 unique
    MinIO: 716a62f9.../chk-8/_metadata

## Evidence and follow-ups

- `make verify` will include the new tests; no network is used in unit tests.
- The DOC adapter is not part of `make ingest` (which stays on the licence-clean feeds); a
  scheduler should call `make ingest-gdelt` at most once per five seconds and accept 429s.
