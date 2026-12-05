"""Merge bronze news events into iceberg.silver.news_articles.

Run inside the Spark image (see `make silver`). Bronze is append-only and at-least-once, so
this job parses the payload, keeps the newest copy of each event, and upserts by event_id.
"""

from __future__ import annotations

import os
import sys

from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql.types import StringType, StructField, StructType

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from silver_sql import COLUMNS, TARGET_TABLE, create_table_sql, merge_sql  # noqa: E402

BRONZE_TABLE = "iceberg.bronze.news_articles_raw"

PAYLOAD_SCHEMA = StructType(
    [
        StructField("doc_id", StringType()),
        StructField("url", StringType()),
        StructField("title", StringType()),
        StructField("summary", StringType()),
        StructField("content", StringType()),
        StructField("fetch_status", StringType()),
        StructField("fetch_error", StringType()),
        StructField("published_at", StringType()),
        StructField("language", StringType()),
        StructField("section", StringType()),
        StructField("feed_id", StringType()),
    ]
)


def build_session() -> SparkSession:
    rest_uri = os.environ.get("ICEBERG_REST_URI", "http://iceberg-rest:8181")
    s3_endpoint = os.environ.get("S3_ENDPOINT", "http://minio:9000")
    return (
        SparkSession.builder.appName("silver-news-articles")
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
    bronze = spark.table(BRONZE_TABLE)
    payload = F.from_json(F.col("payload"), PAYLOAD_SCHEMA)
    return bronze.select(
        F.col("event_id"),
        F.col("event_type"),
        F.col("source"),
        F.col("payload"),
        F.timestamp_millis(F.col("event_time")).alias("event_time"),
        F.timestamp_millis(F.col("ingested_at")).alias("ingested_at"),
        payload["doc_id"].alias("doc_id"),
        payload["url"].alias("url"),
        payload["title"].alias("title"),
        payload["summary"].alias("summary"),
        payload["content"].alias("content"),
        payload["fetch_status"].alias("fetch_status"),
        payload["fetch_error"].alias("fetch_error"),
        F.to_timestamp(payload["published_at"]).alias("published_at"),
        payload["language"].alias("language"),
        payload["section"].alias("section"),
        payload["feed_id"].alias("feed_id"),
    )


def deduplicate(events):
    newest_first = Window.partitionBy("event_id").orderBy(F.col("ingested_at").desc())
    return (
        events.withColumn("_rank", F.row_number().over(newest_first))
        .filter(F.col("_rank") == 1)
        .drop("_rank", "payload")
    )


def ensure_columns(spark: SparkSession) -> None:
    """Add columns introduced after the table was first created (Iceberg supports ADD COLUMNS)."""
    existing = {
        row["col_name"].lower() for row in spark.sql(f"DESCRIBE TABLE {TARGET_TABLE}").collect()
    }
    missing = [f"{name} {type_}" for name, type_ in COLUMNS if name not in existing]
    if missing:
        spark.sql(f"ALTER TABLE {TARGET_TABLE} ADD COLUMNS ({', '.join(missing)})")


def main() -> None:
    spark = build_session()
    try:
        spark.sql(create_table_sql())
        ensure_columns(spark)
        updates = deduplicate(parse_bronze(spark))
        updates.createOrReplaceTempView("silver_updates")
        spark.sql(merge_sql())

        rows = spark.table(TARGET_TABLE).count()
        unique = spark.table(TARGET_TABLE).select("event_id").distinct().count()
        print(f"silver: rows={rows} unique_event_ids={unique}")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
