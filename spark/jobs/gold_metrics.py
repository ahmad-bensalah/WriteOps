"""Build the daily quality and hourly topic-trend gold marts.

Usage: spark-submit gold_metrics.py (catalog and S3 settings come from the environment).
"""

from __future__ import annotations

import os
import sys

from pyspark.sql import SparkSession

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gold_metrics_sql import (  # noqa: E402
    QUALITY_TABLE,
    TREND_TABLE,
    create_sql,
    delete_stale_sql,
    quality_latest_view,
    quality_merge_sql,
    quality_source_view,
    trend_merge_sql,
    trend_source_view,
)


def build_session() -> SparkSession:
    return (
        SparkSession.builder.appName("gold-metrics")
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
    spark = build_session()
    statements = create_sql().split(";\n")
    for statement in statements:
        if statement.strip():
            spark.sql(statement)

    spark.sql(quality_latest_view().strip())
    spark.sql(quality_source_view().strip())
    spark.sql(delete_stale_sql().split(";\n")[0].strip())
    spark.sql(quality_merge_sql().strip())
    spark.sql(trend_source_view().strip())
    spark.sql(delete_stale_sql().split(";\n")[1].strip())
    spark.sql(trend_merge_sql().strip())

    quality_rows = spark.sql(f"SELECT count(*) AS rows FROM {QUALITY_TABLE}").first()["rows"]
    trend_rows = spark.sql(f"SELECT count(*) AS rows FROM {TREND_TABLE}").first()["rows"]
    print(f"gold_metrics: quality_rows={quality_rows} trend_rows={trend_rows}")
    spark.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
