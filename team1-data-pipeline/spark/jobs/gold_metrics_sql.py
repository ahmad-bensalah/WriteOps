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


def quality_latest_view() -> str:
    """Keep the newest bronze row per metric_id; bronze is append-only and at-least-once."""
    return """
CREATE OR REPLACE TEMPORARY VIEW quality_metrics_latest AS
SELECT payload.*
FROM (
  SELECT
    payload,
    row_number() OVER (
      PARTITION BY payload.metric_id
      ORDER BY ingested_at DESC, event_id DESC
    ) AS row_number
  FROM iceberg.bronze.quality_metrics_raw
) latest
WHERE row_number = 1
"""


def quality_source_view() -> str:
    return """
CREATE OR REPLACE TEMPORARY VIEW quality_daily_source AS
SELECT
  to_date(from_unixtime(calculated_at / 1000)) AS event_date,
  article_id AS article_id,
  max(doc_id) AS doc_id,
  count(*) AS metrics,
  round(avg(quality_score), 6) AS avg_quality_score,
  min(quality_score) AS min_quality_score,
  max(quality_score) AS max_quality_score,
  concat_ws(',', sort_array(collect_set(model_version))) AS model_versions
FROM quality_metrics_latest
WHERE article_id IS NOT NULL
GROUP BY to_date(from_unixtime(calculated_at / 1000)), article_id
"""


def delete_stale_sql() -> str:
    """Remove mart rows that the current source no longer produces (rebuilt, not appended)."""
    return "\n;\n".join(
        [
            f"""DELETE FROM {QUALITY_TABLE}
WHERE (event_date, article_id) NOT IN (
  SELECT event_date, article_id FROM quality_daily_source
)""",
            f"""DELETE FROM {TREND_TABLE}
WHERE (hour_bucket, topic) NOT IN (
  SELECT hour_bucket, topic FROM topic_trends_source
)""",
        ]
    )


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
