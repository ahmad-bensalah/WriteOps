"""The two Great Expectations suites: bronze envelope and gold split/leakage.

Each suite is a function over a pandas DataFrame (or the single-row invariants frame). It uses
the PandasDataset expectation API, which keeps the suite readable and needs no project scaffold.
The runner in run.py turns the results into an exit code.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd
from great_expectations.dataset import PandasDataset

BRONZE_COLUMNS = {
    "event_id",
    "event_type",
    "event_time",
    "ingested_at",
    "source",
    "schema_version",
    "payload",
}
TRAIN_COLUMNS = {
    "feedback_id",
    "doc_id",
    "article_id",
    "created_at",
    "correction_type",
    "original_text",
    "corrected_text",
    "comment",
    "reviewer_id",
    "title",
    "url",
    "article_language",
    "article_source",
    "split",
}
EVAL_COLUMNS = TRAIN_COLUMNS | {
    "judge_model",
    "judge_temperature",
    "prompt_version",
    "cost_estimate",
}


@dataclass
class Suite:
    name: str
    results: list[dict[str, Any]] = field(default_factory=list)

    def check(self, label: str, result: dict[str, Any]) -> None:
        self.results.append(
            {
                "check": label,
                "expectation": result["expectation_config"]["expectation_type"],
                "success": bool(result["success"]),
                "unexpected_count": result.get("result", {}).get("unexpected_count"),
            }
        )

    @property
    def passed(self) -> bool:
        return all(item["success"] for item in self.results)

    @property
    def failed(self) -> list[dict[str, Any]]:
        return [item for item in self.results if not item["success"]]


def validate_bronze(frame: pd.DataFrame) -> Suite:
    suite = Suite("bronze_envelope")
    ds = PandasDataset(frame)

    suite.check("columns", ds.expect_table_columns_to_match_set(BRONZE_COLUMNS, exact_match=True))
    suite.check(
        "event_type",
        ds.expect_column_values_to_be_in_set("event_type", ["news.article.ingested"]),
    )
    suite.check("event_id present", ds.expect_column_values_to_not_be_null("event_id"))
    suite.check("event_id shape", ds.expect_column_value_lengths_to_equal("event_id", 64))
    suite.check("source present", ds.expect_column_values_to_not_be_null("source"))
    suite.check("schema_version", ds.expect_column_values_to_be_in_set("schema_version", [1]))
    suite.check("ingested_at present", ds.expect_column_values_to_not_be_null("ingested_at"))
    suite.check("event_time present", ds.expect_column_values_to_not_be_null("event_time"))
    suite.check("payload present", ds.expect_column_values_to_not_be_null("payload"))
    return suite


def validate_gold(train: pd.DataFrame, evaluation: pd.DataFrame, invariants: pd.DataFrame) -> Suite:
    suite = Suite("gold_split_leakage")
    train_ds = PandasDataset(train)
    eval_ds = PandasDataset(evaluation)

    suite.check(
        "train columns",
        train_ds.expect_table_columns_to_match_set(TRAIN_COLUMNS, exact_match=True),
    )
    suite.check(
        "eval columns",
        eval_ds.expect_table_columns_to_match_set(EVAL_COLUMNS, exact_match=True),
    )
    suite.check(
        "train identity",
        train_ds.expect_column_values_to_not_be_null("feedback_id"),
    )
    suite.check("train unique feedback", train_ds.expect_column_values_to_be_unique("feedback_id"))
    suite.check("train created_at", train_ds.expect_column_values_to_not_be_null("created_at"))
    suite.check(
        "train texts",
        train_ds.expect_column_values_to_not_be_null("original_text"),
    )
    suite.check(
        "train corrected",
        train_ds.expect_column_values_to_not_be_null("corrected_text"),
    )
    suite.check("train split", train_ds.expect_column_values_to_be_in_set("split", ["train"]))
    suite.check("eval split", eval_ds.expect_column_values_to_be_in_set("split", ["eval"]))
    suite.check(
        "eval judge pinned",
        eval_ds.expect_column_values_to_not_be_null("judge_model"),
    )
    suite.check(
        "eval judge temperature",
        eval_ds.expect_column_values_to_be_in_set("judge_temperature", [0.0]),
    )
    suite.check(
        "eval cost recorded",
        eval_ds.expect_column_values_to_not_be_null("cost_estimate"),
    )

    inv = PandasDataset(invariants)
    suite.check("non-empty split", inv.expect_column_values_to_be_between("train_rows", 1, None))
    suite.check("non-empty eval", inv.expect_column_values_to_be_between("eval_rows", 1, None))
    suite.check("no article overlap", inv.expect_column_values_to_be_between("doc_overlap", 0, 0))
    suite.check(
        "train before eval",
        inv.expect_column_pair_values_A_to_be_greater_than_B(
            "eval_min_created_at", "train_max_created_at", or_equal=False
        ),
    )
    suite.check(
        "feedback ids present",
        inv.expect_column_values_to_be_between("null_feedback_ids", 0, 0),
    )
    suite.check(
        "judge models pinned",
        inv.expect_column_values_to_be_between("null_judge_models", 0, 0),
    )
    suite.check(
        "snapshots recorded",
        inv.expect_column_values_to_be_between("null_snapshot_ids", 0, 0),
    )
    return suite
