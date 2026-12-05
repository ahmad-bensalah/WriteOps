# 2026-12-05 — Phase 2: bronze path hardening

Phase 2 exit (T1-AC2/AC5): both article topics land in bronze; full-text failures degrade to
metadata-only rows; TaskManager kill/restore produces no duplicates; an incompatible schema
fails CI.

## Task log

- [x] 1. `ingest/gdelt_doc.py`: DOC 2.0 poller with quota-aware backoff, same event shape.
- [ ] 2. `ingest/fulltext.py`: trafilatura extraction, robots/allowlist guard, metadata-only degradation.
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

## Evidence and follow-ups

- `make verify` will include the new tests; no network is used in unit tests.
- The DOC adapter is not part of `make ingest` (which stays on the licence-clean feeds); a
  scheduler should call `make ingest-gdelt` at most once per five seconds and accept 429s.
