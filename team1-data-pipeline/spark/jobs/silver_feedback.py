"""Normalise bronze feedback events into iceberg.silver.feedback.

Bronze feedback is already typed (ROW payload), so this job does not parse JSON. It applies
the versioned correction taxonomy, keeps the newest copy per feedback_id, and MERGEs.
"""

from __future__ import annotations

import os
import sys

from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import (
    LongType,
    StringType,
    StructField,
    StructType,
)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from feedback_sql import (  # noqa: E402
    COLUMNS,
    TARGET_TABLE,
    TAXONOMY,
    create_table_sql,
    merge_sql,
    normalize_correction_type,
)

BRONZE_TABLE = "iceberg.bronze.feedback_raw"

PAYLOAD_SCHEMA = StructType(
    [
        StructField("feedback_id", StringType()),
        StructField("article_id", StringType()),
        StructField("doc_id", StringType()),
        StructField("created_at", LongType()),
        StructField("correction_type", StringType()),
        StructField("original_text", StringType()),
        StructField("corrected_text", StringType()),
        StructField("comment", StringType()),
        StructField("reviewer_id", StringType()),
    ]
)


def build_session() -> SparkSession:
    rest_uri = os.environ.get("ICEBERG_REST_URI", "http://iceberg-rest:8181")
    s3_endpoint = os.environ.get("S3_ENDPOINT", "http://minio:9000")
    return (
        SparkSession.builder.appName("silver-feedback")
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


def parse_bronze(spark: SparkSession):
    payload = F.col("payload")
    return spark.table(BRONZE_TABLE).select(
        F.col("event_id"),
        payload["feedback_id"].alias("feedback_id"),
        payload["doc_id"].alias("doc_id"),
        payload["article_id"].alias("article_id"),
        F.timestamp_millis(payload["created_at"]).alias("created_at"),
        payload["correction_type"].alias("raw_correction_type"),
        payload["original_text"].alias("original_text"),
        payload["corrected_text"].alias("corrected_text"),
        payload["comment"].alias("comment"),
        payload["reviewer_id"].alias("reviewer_id"),
        F.col("source"),
        F.timestamp_millis(F.col("event_time")).alias("event_time"),
        F.timestamp_millis(F.col("ingested_at")).alias("ingested_at"),
    )


def normalise(events):
    taxonomy = F.create_map(*[item for name in TAXONOMY for item in (F.lit(name), F.lit(name))])
    aliases = {
        "factual": "factual_error",
        "fact": "factual_error",
        "incorrect": "factual_error",
        "missing": "missing_info",
        "incomplete": "missing_info",
        "grammar error": "grammar",
        "grammatical": "grammar",
        "organization": "structure",
        "tonal": "tone",
    }
    alias_map = F.create_map(*[item for k, v in aliases.items() for item in (F.lit(k), F.lit(v))])
    cleaned = F.lower(F.trim(F.regexp_replace(F.col("raw_correction_type"), "-", " ")))
    normalised = F.coalesce(
        taxonomy[cleaned], alias_map[cleaned], F.lit(normalize_correction_type(None))
    )
    return events.withColumn("correction_type", normalised).drop("raw_correction_type")


def deduplicate(events):
    newest_first = Window.partitionBy("feedback_id").orderBy(F.col("ingested_at").desc())
    return (
        events.filter(F.col("feedback_id").isNotNull() & F.col("doc_id").isNotNull())
        .withColumn("_rank", F.row_number().over(newest_first))
        .filter(F.col("_rank") == 1)
        .drop("_rank")
    )


def ensure_columns(spark: SparkSession) -> None:
    existing = {
        row["col_name"].lower() for row in spark.sql(f"DESCRIBE TABLE {TARGET_TABLE}").collect()
    }
    missing = [f"{name} {type_}" for name, type_ in COLUMNS if name not in existing]
    if missing:
        spark.sql(f"ALTER TABLE {TARGET_TABLE} ADD COLUMNS ({', '.join(missing)})")


def main() -> None:
    spark = build_session()
    try:
        spark.sql("CREATE DATABASE IF NOT EXISTS iceberg.silver")
        spark.sql(create_table_sql())
        ensure_columns(spark)
        updates = deduplicate(normalise(parse_bronze(spark)))
        updates.createOrReplaceTempView("silver_feedback_updates")
        spark.sql(merge_sql())

        rows = spark.table(TARGET_TABLE).count()
        unique = spark.table(TARGET_TABLE).select("feedback_id").distinct().count()
        print(f"silver_feedback: rows={rows} unique_feedback_ids={unique}")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
