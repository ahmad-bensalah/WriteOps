from __future__ import annotations

from spark.jobs.gold_metrics_sql import (
    QUALITY_TABLE,
    TREND_TABLE,
    create_sql,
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


def test_quality_aggregates_per_article_and_day() -> None:
    sql = quality_source_view()
    assert "to_date(from_unixtime(payload.calculated_at / 1000)) AS event_date" in sql
    assert (
        "GROUP BY to_date(from_unixtime(payload.calculated_at / 1000)), payload.article_id" in sql
    )
    assert "count(*) AS metrics" in sql
    assert "avg(payload.quality_score)" in sql
    assert "payload.article_id IS NOT NULL" in sql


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
