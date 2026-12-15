from __future__ import annotations

from spark.jobs.gold_metrics_sql import (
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


def test_creates_both_marts_with_date_partitions() -> None:
    sql = create_sql()
    assert QUALITY_TABLE in sql
    assert TREND_TABLE in sql
    assert "PARTITIONED BY (event_date)" in sql
    assert "PARTITIONED BY (days(hour_bucket))" in sql


def test_quality_uses_the_newest_row_per_metric_id() -> None:
    sql = quality_latest_view()
    assert "PARTITION BY payload.metric_id" in sql
    assert "ORDER BY ingested_at DESC, event_id DESC" in sql
    assert "WHERE row_number = 1" in sql


def test_quality_aggregates_per_article_and_day() -> None:
    sql = quality_source_view()
    assert "to_date(from_unixtime(calculated_at / 1000)) AS event_date" in sql
    assert "GROUP BY to_date(from_unixtime(calculated_at / 1000)), article_id" in sql
    assert "count(*) AS metrics" in sql
    assert "avg(quality_score)" in sql
    assert "FROM quality_metrics_latest" in sql
    assert "article_id IS NOT NULL" in sql


def test_quality_merge_is_keyed_on_day_and_article() -> None:
    sql = quality_merge_sql()
    assert f"MERGE INTO {QUALITY_TABLE}" in sql
    assert "ON t.event_date = s.event_date AND t.article_id = s.article_id" in sql
    assert "WHEN NOT MATCHED THEN INSERT" in sql


def test_trends_bucket_per_hour_and_fall_back_to_an_unspecified_topic() -> None:
    sql = trend_source_view()
    assert "date_trunc('hour', event_time) AS hour_bucket" in sql
    assert "coalesce(section, 'unspecified') AS topic" in sql
    assert "count(DISTINCT doc_id) AS articles" in sql


def test_trend_merge_is_keyed_on_bucket_and_topic() -> None:
    sql = trend_merge_sql()
    assert f"MERGE INTO {TREND_TABLE}" in sql
    assert "ON t.hour_bucket = s.hour_bucket AND t.topic = s.topic" in sql


def test_marts_delete_rows_the_source_no_longer_produces() -> None:
    sql = delete_stale_sql()
    assert "DELETE FROM iceberg.gold.article_quality_daily" in sql
    assert "DELETE FROM iceberg.gold.topic_trends_hourly" in sql
    assert "SELECT event_date, article_id FROM quality_daily_source" in sql
    assert "SELECT hour_bucket, topic FROM topic_trends_source" in sql
