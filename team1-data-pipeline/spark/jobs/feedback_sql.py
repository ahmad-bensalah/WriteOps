"""Schema, taxonomy normalisation and MERGE SQL for silver.feedback.

Pure Python so the contract is unit-testable without a Spark runtime.
"""

from __future__ import annotations

TAXONOMY = (
    "factual_error",
    "missing_info",
    "style",
    "grammar",
    "structure",
    "tone",
    "other",
)

_ALIASES = {
    "factual": "factual_error",
    "fact": "factual_error",
    "factual error": "factual_error",
    "incorrect": "factual_error",
    "missing": "missing_info",
    "missing information": "missing_info",
    "incomplete": "missing_info",
    "grammar error": "grammar",
    "grammatical": "grammar",
    "style issue": "style",
    "structure issue": "structure",
    "organization": "structure",
    "tonal": "tone",
}

TARGET_TABLE = "iceberg.silver.feedback"

COLUMNS: tuple[tuple[str, str], ...] = (
    ("event_id", "STRING"),
    ("feedback_id", "STRING"),
    ("doc_id", "STRING"),
    ("article_id", "STRING"),
    ("created_at", "TIMESTAMP"),
    ("correction_type", "STRING"),
    ("original_text", "STRING"),
    ("corrected_text", "STRING"),
    ("comment", "STRING"),
    ("reviewer_id", "STRING"),
    ("source", "STRING"),
    ("event_time", "TIMESTAMP"),
    ("ingested_at", "TIMESTAMP"),
)

UPDATE_COLUMNS: tuple[str, ...] = tuple(name for name, _ in COLUMNS if name not in ("feedback_id",))


def normalize_correction_type(value: str | None) -> str:
    """Map free-text labels onto the versioned taxonomy; unknown labels become 'other'."""
    if not value:
        return "other"
    cleaned = " ".join(value.strip().lower().replace("-", " ").split())
    if cleaned in TAXONOMY:
        return cleaned
    return _ALIASES.get(cleaned, "other")


def create_table_sql() -> str:
    body = ",\n  ".join(f"{name} {kind}" for name, kind in COLUMNS)
    return (
        f"CREATE TABLE IF NOT EXISTS {TARGET_TABLE} (\n"
        f"  {body}\n"
        ") USING iceberg\n"
        "PARTITIONED BY (days(created_at))"
    )


def merge_sql() -> str:
    insert_columns = ", ".join(name for name, _ in COLUMNS)
    update_set = ",\n    ".join(f"t.{name} = s.{name}" for name in UPDATE_COLUMNS)
    return (
        f"MERGE INTO {TARGET_TABLE} t\n"
        "USING silver_feedback_updates s\n"
        "ON t.feedback_id = s.feedback_id\n"
        "WHEN MATCHED THEN UPDATE SET\n"
        f"    {update_set}\n"
        f"WHEN NOT MATCHED THEN INSERT ({insert_columns})\n"
        f"  VALUES ({', '.join(f's.{name}' for name, _ in COLUMNS)})"
    )
