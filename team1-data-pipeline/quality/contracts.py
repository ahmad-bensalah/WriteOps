"""Validate the versioned YAML contracts against the gold writer column definitions.

The contract is the published promise to Teams 3/4: column names, types, nullability, and the
allowed split value. Types and names are checked against `spark/jobs/gold_sql.py`, so a column
rename or type change cannot ship without updating the contract. Nullability and value-level
promises are enforced by the Great Expectations suites against real data.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import yaml

from spark.jobs.gold_sql import EVAL_COLUMNS, TRAIN_COLUMNS

CONTRACT_DIR = Path(__file__).resolve().parents[1] / "contracts"
TYPE_NAMES = {
    "STRING": "string",
    "TIMESTAMP": "timestamp",
    "DOUBLE": "double",
    "BIGINT": "bigint",
    "DATE": "date",
    "INT": "int",
}
CONTRACTS = {
    "gold_correction_training_set.yml": TRAIN_COLUMNS,
    "gold_llm_eval_set.yml": EVAL_COLUMNS,
}


class ContractError(ValueError):
    """Raised when a contract drifts from the writer or is malformed."""


def load_contract(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise ContractError(f"{path}: contract must be a mapping")
    return data


def validate(
    contract: dict[str, Any], columns: tuple[tuple[str, str], ...], name: str
) -> list[str]:
    problems: list[str] = []
    if contract.get("version") != 1:
        problems.append(f"{name}: version must be 1")
    expected = {column: TYPE_NAMES[kind] for column, kind in columns}
    actual = {
        column: spec.get("type")
        for column, spec in (contract.get("columns") or {}).items()
        if isinstance(spec, dict)
    }
    if set(actual) != set(expected):
        missing = sorted(set(expected) - set(actual))
        extra = sorted(set(actual) - set(expected))
        if missing:
            problems.append(f"{name}: missing columns {missing}")
        if extra:
            problems.append(f"{name}: unknown columns {extra}")
    for column, kind in expected.items():
        if column in actual and actual[column] != kind:
            problems.append(f"{name}: {column} is {actual[column]}, writer says {kind}")
    split = contract.get("split") or {}
    allowed = split.get("allowed") or []
    if split.get("column") != "split":
        problems.append(f"{name}: split.column must be 'split'")
    if len(allowed) != 1 or not set(allowed) <= {"train", "eval"}:
        problems.append(f"{name}: split.allowed must contain exactly one of train/eval")
    for column, spec in (contract.get("columns") or {}).items():
        if not isinstance(spec, dict) or "nullable" not in spec:
            problems.append(f"{name}: {column} must declare nullable")
    return problems


def main() -> int:
    failures: list[str] = []
    for file_name, columns in CONTRACTS.items():
        path = CONTRACT_DIR / file_name
        contract = load_contract(path)
        failures.extend(validate(contract, columns, file_name))
    if failures:
        for failure in failures:
            print(f"contracts: {failure}", file=sys.stderr)
        return 1
    print(f"contracts: {len(CONTRACTS)} gold contracts valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
