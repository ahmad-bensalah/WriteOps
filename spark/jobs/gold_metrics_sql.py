"""SQL for the two aggregate gold marts.

Both are rebuildable from bronze/silver: the daily quality mart aggregates the typed
quality metric stream, and the hourly trend mart counts articles per section. Every write is
a MERGE on the mart's natural key, so rerunning a job updates rows instead of appending them.
"""

from __future__ import annotations

QUALITY_TABLE = "iceberg.gold.article_quality_daily"
TREND_TABLE = "iceberg.gold.topic_trends_hourly"

QUALITY_COLUMNS = (
    ("event_date", "DATE"),
    ("article_id", "STRING"),
    ("doc_id", "STRING"),
    ("metrics", "BIGINT"),
    ("avg_quality_score", "DOUBLE"),
    ("min_quality_score", "DOUBLE"),
    ("max_quality_score", "DOUBLE"),
    ("model_versions", "STRING"),
)

TREND_COLUMNS = (
    ("hour_bucket", "TIMESTAMP"),
    ("topic", "STRING"),
    ("articles", "BIGINT"),
    ("sources", "STRING"),
)


def _create(table: str, columns: tuple[tuple[str, str], ...], partition: str) -> str:
    body = ",\n".join(f"  {name} {kind}" for name, kind in columns)
    return (
        f"CREATE TABLE IF NOT EXISTS {table} (\n{body}\n)\n"
        f"USING iceberg\nPARTITIONED BY ({partition})"
    )


def create_sql() -> str:
    return ";\n".join(
        [
            _create(QUALITY_TABLE, QUALITY_COLUMNS, "event_date"),
            _create(TREND_TABLE, TREND_COLUMNS, "days(hour_bucket)"),
        ]
    )


def quality_source_view() -> str:
    return """
CREATE OR REPLACE TEMPORARY VIEW quality_daily_source AS
SELECT
  to_date(from_unixtime(payload.calculated_at / 1000)) AS event_date,
  payload.article_id AS article_id,
  max(payload.doc_id) AS doc_id,
  count(*) AS metrics,
  round(avg(payload.quality_score), 6) AS avg_quality_score,
  min(payload.quality_score) AS min_quality_score,
  max(payload.quality_score) AS max_quality_score,
  concat_ws(',', sort_array(collect_set(payload.model_version))) AS model_versions
FROM iceberg.bronze.quality_metrics_raw
WHERE payload.article_id IS NOT NULL
GROUP BY to_date(from_unixtime(payload.calculated_at / 1000)), payload.article_id
"""


def quality_merge_sql() -> str:
    columns = [name for name, _ in QUALITY_COLUMNS]
    updates = ", ".join(f"{name} = s.{name}" for name in columns[2:])
    inserts = ", ".join(columns)
    values = ", ".join(f"s.{name}" for name in columns)
    return f"""
MERGE INTO {QUALITY_TABLE} t
USING quality_daily_source s
ON t.event_date = s.event_date AND t.article_id = s.article_id
WHEN MATCHED THEN UPDATE SET {updates}
WHEN NOT MATCHED THEN INSERT ({inserts}) VALUES ({values})
"""


def trend_source_view() -> str:
    return """
CREATE OR REPLACE TEMPORARY VIEW topic_trends_source AS
SELECT
  date_trunc('hour', event_time) AS hour_bucket,
  coalesce(section, 'unspecified') AS topic,
  count(DISTINCT doc_id) AS articles,
  concat_ws(',', sort_array(collect_set(source))) AS sources
FROM iceberg.silver.news_articles
GROUP BY date_trunc('hour', event_time), coalesce(section, 'unspecified')
"""


def trend_merge_sql() -> str:
    columns = [name for name, _ in TREND_COLUMNS]
    updates = ", ".join(f"{name} = s.{name}" for name in columns[2:])
    inserts = ", ".join(columns)
    values = ", ".join(f"s.{name}" for name in columns)
    return f"""
MERGE INTO {TREND_TABLE} t
USING topic_trends_source s
ON t.hour_bucket = s.hour_bucket AND t.topic = s.topic
WHEN MATCHED THEN UPDATE SET {updates}
WHEN NOT MATCHED THEN INSERT ({inserts}) VALUES ({values})
"""
