"""Toolchain invariants recorded in pyproject.toml (AGENTS.md §8.1)."""

import tomllib
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def load_pyproject() -> dict:
    with PYPROJECT.open("rb") as fh:
        return tomllib.load(fh)


def test_runtime_is_pinned_to_python_311() -> None:
    assert load_pyproject()["project"]["requires-python"] == ">=3.11,<3.12"


def test_ruff_line_length_is_100() -> None:
    assert load_pyproject()["tool"]["ruff"]["line-length"] == 100
