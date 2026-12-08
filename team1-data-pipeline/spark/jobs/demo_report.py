"""Print the demo's evidence in one unattended step.

The report is read-only: it proves the gold datasets exist, are time-disjoint, and are
reproducible from the snapshot ids recorded in the manifest table. It runs both at the end of
`make demo` and as `make demo-fallback`, so a failed live ingest never leaves the presenter
without numbers.
"""

from __future__ import annotations

from gold_datasets import build_session, check_time_disjointness
from gold_sql import EVAL_TABLE, MANIFEST_TABLE, TRAIN_TABLE

MANIFESTS = {
    "correction_training_set": TRAIN_TABLE,
    "llm_eval_set": EVAL_TABLE,
}


def main() -> None:
    spark = build_session()
    train_rows = spark.table(TRAIN_TABLE).count()
    eval_rows = spark.table(EVAL_TABLE).count()
    if train_rows == 0 or eval_rows == 0:
        raise SystemExit("demo: gold dataset is empty; run make gold first")

    check_time_disjointness(spark)

    manifests = spark.sql(
        f"""
        SELECT dataset, snapshot_id, rows
        FROM {MANIFEST_TABLE}
        WHERE dataset IN ({", ".join(repr(name) for name in MANIFESTS)})
        ORDER BY created_at DESC
        """
    ).collect()
    snapshot_ids: dict[str, int] = {}
    for row in manifests:
        snapshot_ids.setdefault(row["dataset"], int(row["snapshot_id"]))

    sample = spark.sql(
        f"""
        SELECT correction_type, substring(original_text, 1, 60) AS original_excerpt,
               judge_model, cost_estimate
        FROM {EVAL_TABLE}
        ORDER BY created_at
        LIMIT 1
        """
    ).collect()[0]

    for dataset, table in MANIFESTS.items():
        snapshot_id = snapshot_ids.get(dataset)
        if snapshot_id is None:
            raise SystemExit(f"demo: no manifest for {dataset}")
        pinned = spark.read.format("iceberg").option("snapshot-id", snapshot_id).load(table).count()
        print(f"demo: {dataset} snapshot={snapshot_id} rows_at_snapshot={pinned}")

    print(
        f"demo: train={train_rows} eval={eval_rows} time_disjoint=yes "
        f"sample_type={sample['correction_type']} "
        f"judge={sample['judge_model']} cost={sample['cost_estimate']:.4f}"
    )
    print(f"demo: sample_original={sample['original_excerpt']!r}")


if __name__ == "__main__":
    main()
