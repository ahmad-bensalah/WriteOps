from __future__ import annotations

from pathlib import Path

import pytest

from quality.contracts import CONTRACT_DIR, CONTRACTS, ContractError, load_contract, validate


@pytest.mark.parametrize(("file_name", "columns"), CONTRACTS.items())
def test_contracts_match_the_gold_writers(file_name: str, columns: tuple[tuple[str, str], ...]):
    contract = load_contract(CONTRACT_DIR / file_name)
    assert validate(contract, columns, file_name) == []


def test_a_wrong_type_is_reported():
    columns = (("feedback_id", "STRING"), ("split", "STRING"))
    contract = {
        "version": 1,
        "columns": {
            "feedback_id": {"type": "string", "nullable": False},
            "split": {"type": "string", "nullable": False},
        },
        "split": {"column": "split", "allowed": ["train"]},
    }
    contract["columns"]["feedback_id"]["type"] = "double"
    problems = validate(contract, columns, "test")
    assert any("feedback_id is double" in item for item in problems)


def test_a_missing_column_is_reported():
    columns = (("feedback_id", "STRING"), ("split", "STRING"))
    contract = {
        "version": 1,
        "columns": {
            "feedback_id": {"type": "string", "nullable": False},
            "split": {"type": "string", "nullable": False},
        },
        "split": {"column": "split", "allowed": ["train"]},
    }
    del contract["columns"]["split"]
    problems = validate(contract, columns, "test")
    assert any("missing columns ['split']" in item for item in problems)


def test_split_values_are_restricted_to_one_side():
    columns = (("split", "STRING"),)
    contract = {
        "version": 1,
        "columns": {"split": {"type": "string", "nullable": False}},
        "split": {"column": "split", "allowed": ["train", "eval"]},
    }
    problems = validate(contract, columns, "test")
    assert any("split.allowed" in item for item in problems)


def test_a_non_mapping_is_rejected(tmp_path: Path):
    path = tmp_path / "bad.yml"
    path.write_text("- just\n- a list\n")
    with pytest.raises(ContractError):
        load_contract(path)
