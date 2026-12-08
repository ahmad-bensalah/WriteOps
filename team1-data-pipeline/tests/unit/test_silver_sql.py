from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "spark" / "jobs"))

from silver_sql import COLUMNS, TARGET_TABLE, create_table_sql, merge_sql  # noqa: E402


def test_target_columns_are_stable() -> None:
    names = [name for name, _ in COLUMNS]
    assert names[0] == "event_id"
    assert names == [
        "event_id",
        "doc_id",
        "event_type",
        "event_time",
        "ingested_at",
        "source",
        "title",
        "summary",
        "content",
        "fetch_status",
        "fetch_error",
        "published_at",
        "language",
        "section",
        "url",
        "feed_id",
    ]
    assert len(names) == len(set(names))


def test_create_table_is_iceberg_partitioned_by_day() -> None:
    sql = create_table_sql()
    assert f"CREATE TABLE IF NOT EXISTS {TARGET_TABLE}" in sql
    assert "USING iceberg" in sql
    assert "PARTITIONED BY (days(event_time))" in sql


def test_merge_is_keyed_on_event_id_and_replay_safe() -> None:
    sql = merge_sql()
    assert f"MERGE INTO {TARGET_TABLE} t" in sql
    assert "ON t.event_id = s.event_id" in sql
    assert "WHEN MATCHED AND s.ingested_at > t.ingested_at" in sql
    assert "WHEN NOT MATCHED THEN INSERT" in sql
    # event_id is the match key and must never be rewritten by the update branch.
    update_part = sql.split("WHEN MATCHED")[1].split("WHEN NOT MATCHED")[0]
    assert "t.event_id" not in update_part


def test_make_targets_wire_the_skeleton() -> None:
    makefile = (ROOT / "Makefile").read_text()
    assert "run: ingest bronze silver" in makefile
    assert "demo-skeleton: up" in makefile
    assert "$(MAKE) run" in makefile
    assert "/jobs/silver_articles.py" in makefile
    assert "silver: rows=" in makefile
    assert "checkpoint completed" in makefile
