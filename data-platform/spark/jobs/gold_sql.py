"""SQL builders for the two gold datasets.

Split policy: an article is assigned as a unit. If every correction for the article was created
at or before the cutoff it is train; if every correction is after the cutoff it is eval; an
article with corrections on both sides is excluded, because putting it on either side would
either leak the future into train or break the time-disjointness proof.

Pure Python so the split policy and SQL invariants are unit-testable.
"""

from __future__ import annotations

from datetime import datetime, timezone

TRAIN_TABLE = "iceberg.gold.correction_training_set"
EVAL_TABLE = "iceberg.gold.llm_eval_set"
MANIFEST_TABLE = "iceberg.gold.dataset_manifests"

TRAIN_COLUMNS: tuple[tuple[str, str], ...] = (
    ("feedback_id", "STRING"),
    ("doc_id", "STRING"),
    ("article_id", "STRING"),
    ("created_at", "TIMESTAMP"),
    ("correction_type", "STRING"),
    ("original_text", "STRING"),
    ("corrected_text", "STRING"),
    ("comment", "STRING"),
    ("reviewer_id", "STRING"),
    ("title", "STRING"),
    ("url", "STRING"),
    ("article_language", "STRING"),
    ("article_source", "STRING"),
    ("split", "STRING"),
)

EVAL_COLUMNS: tuple[tuple[str, str], ...] = (
    *TRAIN_COLUMNS,
    ("judge_model", "STRING"),
    ("judge_temperature", "DOUBLE"),
    ("prompt_version", "STRING"),
    ("cost_estimate", "DOUBLE"),
)

MANIFEST_COLUMNS: tuple[tuple[str, str], ...] = (
    ("dataset", "STRING"),
    ("snapshot_id", "BIGINT"),
    ("cutoff", "TIMESTAMP"),
    ("rows", "BIGINT"),
    ("created_at", "TIMESTAMP"),
)


def cutoff_literal(cutoff: datetime) -> str:
    return cutoff.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _create(table: str, columns: tuple[tuple[str, str], ...], partition: str) -> str:
    body = ",\n  ".join(f"{name} {kind}" for name, kind in columns)
    return (
        f"CREATE TABLE IF NOT EXISTS {table} (\n  {body}\n) USING iceberg\n"
        f"PARTITIONED BY ({partition})"
    )


def create_sql() -> str:
    return ";\n".join(
        [
            _create(TRAIN_TABLE, TRAIN_COLUMNS, "days(created_at)"),
            _create(EVAL_TABLE, EVAL_COLUMNS, "days(created_at)"),
            _create(MANIFEST_TABLE, MANIFEST_COLUMNS, "days(created_at)"),
        ]
    )


def split_view_sql(cutoff: datetime) -> str:
    """Article-level assignment; 'excluded' rows span the cutoff and belong to neither side."""
    ts = cutoff_literal(cutoff)
    return f"""
SELECT doc_id,
  CASE
    WHEN max_created <= TIMESTAMP '{ts}' THEN 'train'
    WHEN min_created > TIMESTAMP '{ts}' THEN 'eval'
    ELSE 'excluded'
  END AS split
FROM (
  SELECT doc_id, min(created_at) AS min_created, max(created_at) AS max_created
  FROM iceberg.silver.feedback
  WHERE doc_id IS NOT NULL
  GROUP BY doc_id
)
"""


def _base_select() -> str:
    return """
SELECT
  f.feedback_id,
  f.doc_id,
  f.article_id,
  f.created_at,
  f.correction_type,
  f.original_text,
  f.corrected_text,
  f.comment,
  f.reviewer_id,
  a.title,
  a.url,
  a.language AS article_language,
  a.source AS article_source,
  s.split
FROM iceberg.silver.feedback f
JOIN split_assignment s ON f.doc_id = s.doc_id
LEFT JOIN iceberg.silver.news_articles a ON f.doc_id = a.doc_id
"""


def train_select_sql(cutoff: datetime) -> str:
    return f"{_base_select()}\nWHERE s.split = 'train'"


def eval_select_sql(
    cutoff: datetime,
    *,
    judge_model: str,
    judge_temperature: float,
    prompt_version: str,
    price: float,
) -> str:
    return f"""
SELECT
  base.feedback_id,
  base.doc_id,
  base.article_id,
  base.created_at,
  base.correction_type,
  base.original_text,
  base.corrected_text,
  base.comment,
  base.reviewer_id,
  base.title,
  base.url,
  base.article_language,
  base.article_source,
  base.split,
  '{judge_model}' AS judge_model,
  CAST({judge_temperature} AS DOUBLE) AS judge_temperature,
  '{prompt_version}' AS prompt_version,
  ROUND(
    (length(base.original_text) + length(base.corrected_text)) / 4.0 / 1000.0 * {price},
    6
  ) AS cost_estimate
FROM ({_base_select()}) base
WHERE base.split = 'eval'
"""


def _merge(table: str, columns: tuple[tuple[str, str], ...], source_view: str) -> str:
    names = [name for name, _ in columns]
    update = ",\n    ".join(f"t.{name} = s.{name}" for name in names if name != "feedback_id")
    return (
        f"MERGE INTO {table} t\n"
        f"USING {source_view} s\n"
        "ON t.feedback_id = s.feedback_id\n"
        "WHEN MATCHED THEN UPDATE SET\n"
        f"    {update}\n"
        f"WHEN NOT MATCHED THEN INSERT ({', '.join(names)})\n"
        f"  VALUES ({', '.join(f's.{name}' for name in names)})"
    )


def delete_stale_sql(table: str, source_view: str) -> str:
    """Remove rows that no longer belong to this dataset (for example after a split change)."""
    return f"DELETE FROM {table} WHERE feedback_id NOT IN (SELECT feedback_id FROM {source_view})"


def train_merge_sql() -> str:
    return _merge(TRAIN_TABLE, TRAIN_COLUMNS, "train_updates")


def eval_merge_sql() -> str:
    return _merge(EVAL_TABLE, EVAL_COLUMNS, "eval_updates")


def manifest_merge_sql(dataset: str, snapshot_id: int, cutoff: datetime, rows: int) -> str:
    ts = cutoff_literal(cutoff)
    return f"""
MERGE INTO {MANIFEST_TABLE} t
USING (
  SELECT '{dataset}' AS dataset, CAST({snapshot_id} AS BIGINT) AS snapshot_id,
         TIMESTAMP '{ts}' AS cutoff, CAST({rows} AS BIGINT) AS rows,
         current_timestamp() AS created_at
) s
ON t.dataset = s.dataset AND t.snapshot_id = s.snapshot_id
WHEN NOT MATCHED THEN INSERT (dataset, snapshot_id, cutoff, rows, created_at)
  VALUES (s.dataset, s.snapshot_id, s.cutoff, s.rows, s.created_at)
"""
