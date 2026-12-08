"""Extract small validation extracts from Iceberg for the Great Expectations suites.

Running GX inside the Spark image would add a large Python stack to an image that only needs
Spark. Instead this job reads the tables with the Iceberg catalog already configured, writes
small Parquet extracts to a mounted directory, and the host-side GX runner validates them.

GX_INJECT_LEAKAGE=1 appends one synthetic future row to the training extract. That is the
negative test for the leakage suite: `make gx` must then fail.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

REST_URI = os.environ.get("ICEBERG_REST_URI", "http://iceberg-rest:8181")
S3_ENDPOINT = os.environ.get("S3_ENDPOINT", "http://minio:9000")
DATA_DIR = Path(os.environ.get("GX_DATA_DIR", "/quality/data"))
BRONZE_LIMIT = int(os.environ.get("GX_BRONZE_LIMIT", "5000"))


def build_session() -> SparkSession:
    return (
        SparkSession.builder.appName("gx-extract")
        .config("spark.sql.catalog.iceberg", "org.apache.iceberg.spark.SparkCatalog")
        .config("spark.sql.catalog.iceberg.type", "rest")
        .config("spark.sql.catalog.iceberg.uri", REST_URI)
        .config("spark.sql.catalog.iceberg.warehouse", "s3://warehouse/")
        .config("spark.sql.catalog.iceberg.io-impl", "org.apache.iceberg.aws.s3.S3FileIO")
        .config("spark.sql.catalog.iceberg.s3.endpoint", S3_ENDPOINT)
        .config("spark.sql.catalog.iceberg.s3.path-style-access", "true")
        .getOrCreate()
    )


def write_parquet(frame, name: str) -> None:
    target = DATA_DIR / f"{name}.parquet"
    if target.exists():
        shutil.rmtree(target)
    frame.coalesce(1).write.mode("overwrite").parquet(str(target))


def main() -> None:
    spark = build_session()
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    bronze = spark.sql(
        f"""
        SELECT event_id, event_type, event_time, ingested_at, source, schema_version, payload
        FROM iceberg.bronze.news_articles_raw
        LIMIT {BRONZE_LIMIT}
        """
    )
    train = spark.table("iceberg.gold.correction_training_set")
    evaluation = spark.table("iceberg.gold.llm_eval_set")

    if os.environ.get("GX_INJECT_LEAKAGE") == "1":
        leaked = train.limit(1).withColumn(
            "created_at", F.col("created_at") + F.expr("INTERVAL 365 DAYS")
        )
        train = train.unionByName(leaked)

    train.createOrReplaceTempView("train_extract")
    evaluation.createOrReplaceTempView("eval_extract")

    invariants = spark.sql(
        """
        SELECT
            (SELECT count(*) FROM train_extract) AS train_rows,
            (SELECT count(*) FROM eval_extract) AS eval_rows,
            (SELECT count(*) FROM train_extract t
                JOIN eval_extract e USING (doc_id)) AS doc_overlap,
            (SELECT count(*) FROM train_extract WHERE feedback_id IS NULL) AS null_feedback_ids,
            (SELECT count(*) FROM eval_extract WHERE judge_model IS NULL) AS null_judge_models,
            (SELECT max(created_at) FROM train_extract) AS train_max_created_at,
            (SELECT min(created_at) FROM eval_extract) AS eval_min_created_at,
            (SELECT count(*) FROM iceberg.gold.dataset_manifests WHERE snapshot_id IS NULL)
                AS null_snapshot_ids
        """
    )

    write_parquet(bronze, "bronze_news")
    write_parquet(train, "gold_train")
    write_parquet(evaluation, "gold_eval")
    write_parquet(invariants, "gold_invariants")
    print(f"gx-extract: bronze={bronze.count()} train={train.count()} eval={evaluation.count()}")
    spark.stop()


if __name__ == "__main__":
    main()
