"""Run both Great Expectations suites over the extracts and fail the build on any failure."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quality.gx.checks import Suite, validate_bronze, validate_gold

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
RESULTS_DIR = Path(__file__).resolve().parent / "results"


def read(name: str) -> pd.DataFrame:
    path = DATA_DIR / f"{name}.parquet"
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing; run `make gx-extract` first")
    return pd.read_parquet(path)


def report(suite: Suite) -> dict:
    for item in suite.results:
        state = "ok" if item["success"] else "FAIL"
        print(f"gx {suite.name}: {state} {item['check']} ({item['expectation']})")
    status = "passed" if suite.passed else "failed"
    print(
        f"gx {suite.name}: {len(suite.results) - len(suite.failed)}/{len(suite.results)} {status}"
    )
    return {
        "suite": suite.name,
        "success": suite.passed,
        "checks": suite.results,
    }


def main() -> int:
    bronze = read("bronze_news")
    train = read("gold_train")
    evaluation = read("gold_eval")
    invariants = read("gold_invariants")

    suites = [validate_bronze(bronze), validate_gold(train, evaluation, invariants)]
    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "success": all(suite.passed for suite in suites),
        "suites": [report(suite) for suite in suites],
    }

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "latest.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"gx: {'all checks passed' if payload['success'] else 'checks failed'}")
    return 0 if payload["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
