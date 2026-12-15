"""SQL and schema definitions for the silver articles table.

Kept free of PySpark imports so the contract can be unit-tested without a Spark runtime.
"""

from __future__ import annotations

TARGET_TABLE = "iceberg.silver.news_articles"

COLUMNS: tuple[tuple[str, str], ...] = (
    ("event_id", "STRING"),
    ("doc_id", "STRING"),
    ("event_type", "STRING"),
    ("event_time", "TIMESTAMP"),
    ("ingested_at", "TIMESTAMP"),
    ("source", "STRING"),
    ("title", "STRING"),
    ("summary", "STRING"),
    ("content", "STRING"),
    ("fetch_status", "STRING"),
    ("fetch_error", "STRING"),
    ("published_at", "TIMESTAMP"),
    ("language", "STRING"),
    ("section", "STRING"),
    ("url", "STRING"),
    ("feed_id", "STRING"),
)

UPDATE_COLUMNS: tuple[str, ...] = tuple(name for name, _ in COLUMNS if name != "event_id")


def create_table_sql() -> str:
    """Silver is partitioned by event day; the table is append-safe across schema reruns."""
    body = ",\n  ".join(f"{name} {kind}" for name, kind in COLUMNS)
    return (
        f"CREATE TABLE IF NOT EXISTS {TARGET_TABLE} (\n"
        f"  {body}\n"
        ") USING iceberg\n"
        "PARTITIONED BY (days(event_time))"
    )


def merge_sql() -> str:
    """Idempotent upsert keyed on event_id.

    Bronze is at-least-once, so the same event can appear many times. The merge keeps one
    silver row per event_id and only rewrites it when a newer copy arrives. Replaying the
    same input therefore leaves the table unchanged.
    """
    insert_columns = ", ".join(name for name, _ in COLUMNS)
    update_set = ",\n    ".join(f"t.{name} = s.{name}" for name in UPDATE_COLUMNS)
    return (
        f"MERGE INTO {TARGET_TABLE} t\n"
        "USING silver_updates s\n"
        "ON t.event_id = s.event_id\n"
        "WHEN MATCHED AND s.ingested_at > t.ingested_at THEN UPDATE SET\n"
        f"    {update_set}\n"
        f"WHEN NOT MATCHED THEN INSERT ({insert_columns})\n"
        f"  VALUES ({', '.join(f's.{name}' for name, _ in COLUMNS)})"
    )
