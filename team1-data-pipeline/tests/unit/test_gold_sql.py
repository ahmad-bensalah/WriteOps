from __future__ import annotations

from datetime import UTC, datetime

from spark.jobs.gold_sql import (
    EVAL_COLUMNS,
    EVAL_TABLE,
    MANIFEST_TABLE,
    TRAIN_COLUMNS,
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

CUTOFF = datetime(2026, 11, 15, tzinfo=UTC)


def test_split_policy_is_article_level_and_time_disjoint() -> None:
    sql = split_view_sql(CUTOFF)
    assert "TIMESTAMP '2026-11-15 00:00:00'" in sql
    assert "max_created <= TIMESTAMP" in sql
    assert "min_created > TIMESTAMP" in sql
    assert "'excluded'" in sql
    assert "GROUP BY doc_id" in sql


def test_train_and_eval_tables_share_the_split_column() -> None:
    train_names = [name for name, _ in TRAIN_COLUMNS]
    eval_names = [name for name, _ in EVAL_COLUMNS]
    assert "split" in train_names
    assert eval_names[: len(train_names)] == train_names
    assert {"judge_model", "judge_temperature", "prompt_version", "cost_estimate"} <= set(
        eval_names
    )
    create = create_sql()
    assert TRAIN_TABLE in create
    assert EVAL_TABLE in create
    assert MANIFEST_TABLE in create
    assert create.count("USING iceberg") == 3


def test_selects_filter_on_the_assigned_split() -> None:
    assert "WHERE s.split = 'train'" in train_select_sql(CUTOFF)
    eval_sql = eval_select_sql(
        CUTOFF,
        judge_model="openai/gpt-5.1",
        judge_temperature=0.0,
        prompt_version="correction-review-v1",
        price=0.002,
    )
    assert "WHERE base.split = 'eval'" in eval_sql
    assert "'openai/gpt-5.1' AS judge_model" in eval_sql
    assert "AS judge_temperature" in eval_sql
    assert "AS cost_estimate" in eval_sql


def test_merges_are_idempotent_on_their_keys() -> None:
    assert "ON t.feedback_id = s.feedback_id" in train_merge_sql()
    assert "ON t.feedback_id = s.feedback_id" in eval_merge_sql()
    manifest = manifest_merge_sql("train", 123, CUTOFF, 14)
    assert "ON t.dataset = s.dataset AND t.snapshot_id = s.snapshot_id" in manifest
    assert "WHEN NOT MATCHED THEN INSERT" in manifest
    assert "CAST(123 AS BIGINT)" in manifest
    assert "DELETE FROM" in delete_stale_sql("iceberg.gold.llm_eval_set", "eval_updates")
    assert "NOT IN (SELECT feedback_id FROM eval_updates)" in delete_stale_sql(
        "iceberg.gold.llm_eval_set", "eval_updates"
    )
