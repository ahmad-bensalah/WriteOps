"""Iceberg maintenance: compact small files and expire old snapshots.

Run from cron or systemd (`cron/iceberg-maintenance.sh` wraps `make maintain`). Retention is
seven days by default; set ICEBERG_RETENTION_DAYS to change it. Compaction is safe to rerun:
it rewrites data files without changing table contents.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

from pyspark.sql import SparkSession

TABLES = (
    "bronze.news_articles_raw",
    "bronze.press_releases_raw",
    "bronze.feedback_raw",
    "bronze.quality_metrics_raw",
    "silver.news_articles",
    "silver.feedback",
    "gold.correction_training_set",
    "gold.llm_eval_set",
    "gold.dataset_manifests",
    "gold.article_quality_daily",
    "gold.topic_trends_hourly",
)


def build_session() -> SparkSession:
    return (
        SparkSession.builder.appName("iceberg-maintenance")
        .config("spark.sql.catalog.iceberg", "org.apache.iceberg.spark.SparkCatalog")
        .config("spark.sql.catalog.iceberg.type", "rest")
        .config(
            "spark.sql.catalog.iceberg.uri",
            os.environ.get("ICEBERG_REST_URI", "http://iceberg-rest:8181"),
        )
        .config("spark.sql.catalog.iceberg.warehouse", "s3://warehouse/")
        .config("spark.sql.catalog.iceberg.io-impl", "org.apache.iceberg.aws.s3.S3FileIO")
        .config(
            "spark.sql.catalog.iceberg.s3.endpoint",
            os.environ.get("S3_ENDPOINT", "http://minio:9000"),
        )
        .config("spark.sql.catalog.iceberg.s3.path-style-access", "true")
        .config(
            "spark.sql.extensions",
            "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions",
        )
        .getOrCreate()
    )


def main() -> int:
    days = int(os.environ.get("ICEBERG_RETENTION_DAYS", "7"))
    older_than = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    spark = build_session()
    for table in TABLES:
        spark.sql(f"CALL iceberg.system.rewrite_data_files(table => 'iceberg.{table}')").collect()
        spark.sql(
            "CALL iceberg.system.expire_snapshots("
            f"table => 'iceberg.{table}', older_than => TIMESTAMP '{older_than}')"
        ).collect()
        print(f"maintain: {table} compacted and expired before {older_than} UTC")
    spark.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
