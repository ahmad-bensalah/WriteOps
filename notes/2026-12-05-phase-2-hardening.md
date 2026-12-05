# 2026-12-05 — Phase 2: bronze path hardening

Phase 2 exit (T1-AC2/AC5): both article topics land in bronze; full-text failures degrade to
metadata-only rows; TaskManager kill/restore produces no duplicates; an incompatible schema
fails CI.

## Task log

- [x] 1. `ingest/gdelt_doc.py`: DOC 2.0 poller with quota-aware backoff, same event shape.
- [x] 2. `ingest/fulltext.py`: trafilatura extraction, robots/allowlist guard, metadata-only degradation.
- [ ] 3. Avro schemas for the remaining events + BACKWARD compatibility check in CI.
- [ ] 4. Consumer idempotency: document/verify event_id dedup on the bronze→silver boundary.
- [ ] 5. Single `dlq` consumer that logs rejected records.
- [ ] 6. Flink checkpoints moved to MinIO (incremental), recovery procedure documented.
- [ ] 7. TaskManager kill/restore drill: no duplicates after restore.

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

## Evidence and follow-ups

- `make verify` will include the new tests; no network is used in unit tests.
- The DOC adapter is not part of `make ingest` (which stays on the licence-clean feeds); a
  scheduler should call `make ingest-gdelt` at most once per five seconds and accept 429s.
