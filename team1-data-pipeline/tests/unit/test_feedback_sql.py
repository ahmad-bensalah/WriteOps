from __future__ import annotations

from spark.jobs.feedback_sql import (
    COLUMNS,
    TARGET_TABLE,
    create_table_sql,
    merge_sql,
    normalize_correction_type,
)


def test_known_labels_and_aliases_map_onto_the_taxonomy() -> None:
    assert normalize_correction_type("factual_error") == "factual_error"
    assert normalize_correction_type(" Factual Error ") == "factual_error"
    assert normalize_correction_type("grammar-error") == "grammar"
    assert normalize_correction_type("MISSING INFORMATION") == "missing_info"
    assert normalize_correction_type("structure issue") == "structure"


def test_unknown_or_empty_labels_become_other() -> None:
    assert normalize_correction_type("hallucination") == "other"
    assert normalize_correction_type("") == "other"
    assert normalize_correction_type(None) == "other"


def test_schema_and_merge_contract() -> None:
    names = [name for name, _ in COLUMNS]
    assert names[:3] == ["event_id", "feedback_id", "doc_id"]
    assert "created_at" in names
    assert "ingested_at" in names
    assert f"CREATE TABLE IF NOT EXISTS {TARGET_TABLE}" in create_table_sql()
    assert "PARTITIONED BY (days(created_at))" in create_table_sql()

    sql = merge_sql()
    assert f"MERGE INTO {TARGET_TABLE} t" in sql
    assert "ON t.feedback_id = s.feedback_id" in sql
    assert "WHEN MATCHED THEN UPDATE SET" in sql
    # The key must never be rewritten by a matched update.
    assert "t.feedback_id = s.feedback_id" not in sql.split("WHEN MATCHED")[1]
