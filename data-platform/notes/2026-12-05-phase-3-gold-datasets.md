# 2026-12-05 — Phase 3: silver feedback and the gold loop datasets

## Checklist

- [x] 1. Deterministic demo seed for `feedback.received` and `quality.metric.calculated`.
- [x] 2. `silver_feedback.py`: normalise corrections into the taxonomy.
- [x] 3. `gold_correction_training_set`: time-ordered, article-level split.
- [x] 4. `gold_llm_eval_set`: pinned judge model, temperature, prompt version and cost.
- [x] 5. `gold.article_quality_daily` and `gold.topic_trends_hourly` aggregates.
- [x] 6. Idempotent MERGE for every gold writer, partitioned by date.
- [x] 7. Iceberg compaction and snapshot expiry as a cron job.
- [x] 8. Exit gate: non-empty, disjoint, idempotent, time-travel reproducible.

## 1. Deterministic demo seed

**What it is** — `ingest/seed.py` reads already-ingested news events from the beginning of
`news.article.ingested` and emits two demo streams: one `feedback.received` per unique article
and one `quality.metric.calculated` per unique article. Timestamps are anchored at
2026-11-01 09:00 UTC plus one day per article, so the time split is reproducible.

**Why we did it** — PLAN makes a minimal review form a hard dependency when no AI Application/LLMOps UI
exists, because gold cannot be validated on zero rows. A seed tool exercises the whole
contract without pretending to have human labels: `reviewer_id="seed"`, the comment says "not
a human label", `corrected_text == original_text`, and the quality score is derived from the
article's index, never its text. The alternative — inventing a UI in this phase — would add a
second product surface with no owner.

**What we implemented** — `ingest/seed.py` publishes both event families with the same
throwaway consumer group pattern used by the DLQ inspector. `feedback_id` and `metric_id` are
deterministic hashes of the doc_id, so replays collapse in silver. `build_quality_metric_event`
rejects scores outside 0..1.

**Proof**

    $ make seed
    seed: feedback=20 topic=feedback.received quality=20 topic=quality.metric.calculated

## 2. Silver feedback normalisation

**What it is** — `spark/jobs/silver_feedback.py` reads the typed `bronze.feedback_raw` payload,
converts epoch millis to timestamps, maps every label into the seven-value taxonomy, keeps the
newest row per `feedback_id`, and MERGEs into `iceberg.silver.feedback` partitioned by day.

**Why we did it** — The taxonomy is a versioned contract (unknown labels map to `other`);
downstream gold must never see a free-text label. The typed bronze payload avoids re-parsing
JSON, and deduplication belongs here so gold is a pure join.

**What we implemented** — `spark/jobs/feedback_sql.py` holds the taxonomy, aliases, column
list, CREATE, and MERGE. `silver_feedback.py` builds the Spark maps, coalesces unknown values
to `other`, and prints both row and identity counts. The MERGE updates matched rows
unconditionally so a corrected timestamp overwrites an earlier malformed one.

**Proof**

    $ make silver-feedback
    silver_feedback: rows=20 unique_feedback_ids=20

Spark shows all seven labels, including `other` for the two seeded values that are not in the
taxonomy.

## 3. Gold correction training set

**What it is** — `iceberg.gold.correction_training_set`: one row per feedback, joined to its
article metadata, with a `split` column. An article is `train` when its newest feedback is at or
before the cutoff, `eval` when its oldest feedback is after it, and excluded when it spans the
cutoff.

**Why we did it** — A row-level split leaks: two corrections for the same article could land on
both sides. Grouping by article and assigning the whole article to one side is the only split
that makes the time boundary meaningful. Excluding a spanning article is stricter than
assigning it to one side and keeps the invariant simple to test.

**What we implemented** — `spark/jobs/gold_sql.py` builds the split view and both MERGEs;
`gold_datasets.py` creates the tables, asserts `max(train.created_at) < min(eval.created_at)`
and zero doc_id overlap, then records the resulting snapshot ids in
`gold.dataset_manifests`. The pin is in the manifest table rather than a column because the
snapshot id only exists after the write commits; reproducibility is
`SELECT ... VERSION AS OF <snapshot_id>`.

**Proof**

    $ make gold
    gold: train=14 eval=6 excluded_articles=0 cutoff=2026-11-15T00:00:00+00:00
          train_snapshot=7016919000091100238 eval_snapshot=8282684809049291513

Train spans 2026-11-01 09:00 to 2026-11-14 09:00; eval spans 2026-11-15 09:00 to
2026-11-20 09:00; overlap query returns 0.

## 4. Gold LLM eval set

**What it is** — `iceberg.gold.llm_eval_set`: the eval half of the correction rows plus the
judge configuration used to score them: `judge_model`, `judge_temperature`, `prompt_version`,
and `cost_estimate` in USD.

**Why we did it** — An eval set without a pinned judge is not reproducible: the same rows
scored by a different model or temperature are a different experiment. Recording the cost
estimate beside the rows makes a run auditable without a separate billing system.

**What we implemented** — Defaults `openai/gpt-5.1`, temperature `0.0`, prompt
`correction-review-v1`, price `0.002` per 1K tokens, all overridable through `make gold`
variables. Cost is `(len(original)+len(corrected))/4/1000*price`, rounded to six decimals; it is
an estimate, not a billed amount.

**Proof** — the eval sample shows `openai/gpt-5.1 0.0 correction-review-v1 cost_estimate=0.004`.

## 5. Quality and trend marts

**What it is** — `iceberg.gold.article_quality_daily` aggregates the quality stream per article
and day (metric count, average/min/max score, model versions); `iceberg.gold.topic_trends_hourly`
counts distinct articles per section and hour from silver, with `unspecified` for a missing
section.

**Why we did it** — These are the two observability-facing gold tables PLAN names. Aggregating
at write time keeps dashboards cheap, and the hourly trend replaces the Flink trends job that
PLAN explicitly drops.

**What we implemented** — `spark/jobs/gold_metrics_sql.py` holds both CREATE/aggregate/MERGE
pairs; `gold_metrics.py` creates the catalog tables, builds the temporary views, and MERGEs on
`(event_date, article_id)` and `(hour_bucket, topic)`.

**Proof**

    $ make gold-metrics
    gold_metrics: quality_rows=20 trend_rows=9

A second identical run printed the same 20/9, so both writers are idempotent.

## 6. Idempotent writers and partitioning

**What it is** — every gold writer is a MERGE on a natural key, and every table is partitioned:
train/eval by `days(created_at)`, quality daily by `event_date`, trends by `days(hour_bucket)`.
Stale rows that no longer appear in the source view are deleted before the MERGE.

**Why we did it** — Replaying a day must not double counts, and a deleted correction must not
survive forever. The delete is needed because MERGE only touches matching keys; a timestamp bug
during development left 14 stale rows that blocked the split proof until the delete was added.

**What we implemented** — `delete_stale_sql` in `gold_sql.py` runs before both dataset MERGEs.
Tests assert the MERGE keys and the `NOT IN` cleanup.

**Proof** — `make seed` + `make silver-feedback` + `make gold` twice returned 14/6 both times;
`make gold-metrics` twice returned 20/9.

## 7. Iceberg maintenance

**What it is** — `spark/jobs/maintain.py` compacts data files and expires snapshots older than
`ICEBERG_RETENTION_DAYS` (default 7) for all bronze, silver, and gold tables.
`cron/iceberg-maintenance.sh` wraps `make maintain` with a non-blocking lock, and
`cron/README.md` gives the crontab line.

**Why we did it** — Small files accumulate from 10-second checkpoints and repeated batch runs;
snapshots are only useful while they can be reproduced. A cron job is the scheduling mechanism
PLAN names for Data Platform (no Airflow), and the lock prevents two compactions from overlapping.

**What we implemented** — `CALL iceberg.system.rewrite_data_files(...)` and
`CALL iceberg.system.expire_snapshots(..., older_than => TIMESTAMP ...)` per table, with a
fail-fast check on the Make target.

**Proof** — `make maintain` printed 11 `compacted and expired` lines, zero `ERROR` lines, and
the tables remained queryable afterwards.

## 8. Exit gate

- Non-empty: train 14, eval 6, quality 20, trends 9.
- Time-disjoint: `max(train.created_at) < min(eval.created_at)` and zero doc_id overlap, both
  asserted by the job.
- Idempotent: two consecutive runs of each writer returned identical counts.
- Reproducible: `SELECT count(*) FROM iceberg.gold.correction_training_set VERSION AS OF
  7016919000091100238` returned 14, the row count of the snapshot the dataset was built from.
- `make verify` green: 90 unit tests, 6 schemas BACKWARD compatible, compose config valid.

## Follow-ups

- The demo labels are not human judgements and must not be used to benchmark a model.
- `article.reviewed` has a schema but no producer or gold consumer yet; AI Application owns it.
- Bronze quality metrics currently exist only through the seed tool. LLMOps's evaluator will
  publish the same contract.
