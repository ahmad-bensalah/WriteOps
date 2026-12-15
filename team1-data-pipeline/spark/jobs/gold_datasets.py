"""Build gold.correction_training_set and gold.llm_eval_set with a time-ordered split.

The cutoff is an explicit input (GOLD_CUTOFF). Every run is reproducible from the silver
tables at that cutoff plus the pinned judge configuration; the resulting Iceberg snapshot ids
are recorded in gold.dataset_manifests so a training run can be replayed with time travel.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timezone

from pyspark.sql import SparkSession

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gold_sql import (  # noqa: E402
    EVAL_TABLE,
    MANIFEST_TABLE,
    TRAIN_TABLE,
    create_sql,
    delete_stale_sql,
    eval_merge_sql,
    eval_select_sql,
    manifest_merge_sql,
    split_view_sql,
    train_merge_sql,
    train_select_sql,
)


def build_session() -> SparkSession:
    rest_uri = os.environ.get("ICEBERG_REST_URI", "http://iceberg-rest:8181")
    s3_endpoint = os.environ.get("S3_ENDPOINT", "http://minio:9000")
    return (
        SparkSession.builder.appName("gold-datasets")
        .config(
            "spark.sql.extensions",
            "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions",
        )
        .config("spark.sql.catalog.iceberg", "org.apache.iceberg.spark.SparkCatalog")
        .config("spark.sql.catalog.iceberg.type", "rest")
        .config("spark.sql.catalog.iceberg.uri", rest_uri)
        .config("spark.sql.catalog.iceberg.warehouse", "s3://warehouse/")
        .config("spark.sql.catalog.iceberg.io-impl", "org.apache.iceberg.aws.s3.S3FileIO")
        .config("spark.sql.catalog.iceberg.s3.endpoint", s3_endpoint)
        .config("spark.sql.catalog.iceberg.s3.path-style-access", "true")
        .config("spark.sql.session.timeZone", "UTC")
        .getOrCreate()
    )


def cutoff_from_env() -> datetime:
    raw = os.environ.get("GOLD_CUTOFF", "2026-11-15T00:00:00+00:00").replace("Z", "+00:00")
    value = datetime.fromisoformat(raw)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def latest_snapshot(spark: SparkSession, table: str) -> int:
    row = spark.sql(
        f"SELECT snapshot_id FROM {table}.snapshots ORDER BY committed_at DESC LIMIT 1"
    ).first()
    if row is None:
        raise RuntimeError(f"{table} has no snapshot after the write")
    return int(row["snapshot_id"])


def check_time_disjointness(spark: SparkSession) -> None:
    row = spark.sql(f"SELECT max(created_at) AS train_max FROM {TRAIN_TABLE}").first()
    train_max = row["train_max"] if row else None
    row = spark.sql(f"SELECT min(created_at) AS eval_min FROM {EVAL_TABLE}").first()
    eval_min = row["eval_min"] if row else None
    if train_max is not None and eval_min is not None and not train_max < eval_min:
        raise RuntimeError(f"split leak: train max {train_max} >= eval min {eval_min}")

    overlap = spark.sql(
        f"SELECT count(*) AS n FROM {TRAIN_TABLE} t JOIN {EVAL_TABLE} e USING (doc_id)"
    ).first()["n"]
    if overlap:
        raise RuntimeError(f"split leak: {overlap} doc_ids appear in both train and eval")


def main() -> None:
    cutoff = cutoff_from_env()
    judge_model = os.environ.get("JUDGE_MODEL", "openai/gpt-5.1")
    judge_temperature = float(os.environ.get("JUDGE_TEMPERATURE", "0.0"))
    prompt_version = os.environ.get("PROMPT_VERSION", "correction-review-v1")
    price = float(os.environ.get("JUDGE_PRICE_PER_1K_TOKENS", "0.002"))

    spark = build_session()
    try:
        spark.sql("CREATE DATABASE IF NOT EXISTS iceberg.gold")
        for statement in create_sql().split(";\n"):
            if statement.strip():
                spark.sql(statement)
        spark.sql(split_view_sql(cutoff)).createOrReplaceTempView("split_assignment")

        spark.sql(train_select_sql(cutoff)).createOrReplaceTempView("train_updates")
        spark.sql(delete_stale_sql(TRAIN_TABLE, "train_updates"))
        spark.sql(train_merge_sql())
        spark.sql(
            eval_select_sql(
                cutoff,
                judge_model=judge_model,
                judge_temperature=judge_temperature,
                prompt_version=prompt_version,
                price=price,
            )
        ).createOrReplaceTempView("eval_updates")
        spark.sql(delete_stale_sql(EVAL_TABLE, "eval_updates"))
        spark.sql(eval_merge_sql())

        train_rows = spark.table(TRAIN_TABLE).count()
        eval_rows = spark.table(EVAL_TABLE).count()
        excluded = spark.table("split_assignment").filter("split = 'excluded'").count()
        train_snapshot = latest_snapshot(spark, TRAIN_TABLE)
        eval_snapshot = latest_snapshot(spark, EVAL_TABLE)
        spark.sql(manifest_merge_sql("correction_training_set", train_snapshot, cutoff, train_rows))
        spark.sql(manifest_merge_sql("llm_eval_set", eval_snapshot, cutoff, eval_rows))

        check_time_disjointness(spark)
        print(
            f"gold: train={train_rows} eval={eval_rows} excluded_articles={excluded} "
            f"cutoff={cutoff.isoformat()} train_snapshot={train_snapshot} "
            f"eval_snapshot={eval_snapshot} manifests={MANIFEST_TABLE}"
        )
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
