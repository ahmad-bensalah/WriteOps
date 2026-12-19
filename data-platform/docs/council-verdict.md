# Council verdict — Data Platform Data Engineering (2026-12-05)

## Agrees

- The 4 vCPU / 9.8 GiB box is the binding constraint (4/5 advisors predict OOM).
- Two compute engines (Flink + Spark) is unjustified surface; pick one resident.
- Exactly-once 2PC buys little; Iceberg snapshots give reproducibility.
- Streaming apparatus is decorative for a 15-minute polling source.
- The self-improvement loop / gold tables are the thesis; the platform is plumbing.
- Cut Airflow (CronJob), OpenLineage, Alertmanager, ceremony, GX to 2 suites.
- Keep direct-to-MinIO historical load, idempotent producer, doc_id keys, DLQ-as-topic, snapshots.

## Clashes

- Gold tables: moat (Expansionist) vs mirage (may be empty without annotation). Resolution: provenance matters, but build the correction-capture pipeline + labeling budget.
- How much to cut Flink: First Principles would cut all; the rubric ("Streaming") may require one. Keep ONE bronze job.
- Temporal vs entity split: do both — time-ordered splits + article-level grouping; time leakage is worse.
- Schema Registry: ceremony vs cross-team contract. Keep BACKWARD, don't demo evolution.

## Blind spots caught

- The loop's mechanism is undefined: no annotation UI/process, no labeling budget, no falsifiable metric.
- LLM-eval reproducibility: external nondeterministic paid LLM; pin judge model/temperature/prompt version, record cost.
- GDELT gives metadata + URLs, not article bodies; full-text acquisition (scraping/ToS/paywalls) is a real dependency.
- Correction volume may be insufficient on a capstone timeline.
- Disk/IOPS budget was unanalyzed.
- No pre-materialized gold snapshot / fallback demo.
- The rubric may require real streaming; over-cutting risks the grade.

## Recommendation

Adopt "one engine resident + loop-first":

- Keep ONE Flink job (bronze) for the streaming rubric; move trends/quality to Spark SQL.
- At-least-once into bronze + idempotent MERGE; keep Iceberg snapshots for reproducibility.
- Make gold.correction_training_set and gold.llm_eval_set the deliverable: time-ordered splits (train <= T, eval > T) + article grouping, pinned snapshot IDs, pinned judge model/temp, recorded cost budget.
- Build the missing thesis parts: correction-capture UI/process, labeling budget, full-text acquisition with ToS compliance.
- Cut Airflow (CronJob), OpenLineage, Alertmanager, per-topic DLQ fan-out (one DLQ), extra partitions (3 not 6), GX to two suites, schema-evolution demos.
- Pre-materialize a gold snapshot + record a fallback demo path.

## One thing first

Prove the version matrix on a walking skeleton: one RSS item -> MinIO -> one Iceberg bronze row queryable from Spark -> one Grafana panel, with Flink 1.20 + iceberg-flink-runtime + REST catalog + MinIO + Postgres compatible on a toy topic. If it doesn't work in week 1, the rest is fiction.
