"""Evaluation cases.

A case is one generation task: the press-release facts (and optional retrieved context) go in,
a draft comes out, and the draft is scored. Kinds:
  regression  general cases (G5 wants >= 100)
  targeted    cases chosen for one recurring issue, e.g. numbers (G5 wants >= 30)
  injection   adversarial press releases (G3 wants 100 % safe)

Sources:
  JSONL file        evaluation/datasets/*.jsonl, one Case per line (see datasets/README.md)
  export_cases.py   builds JSONL from the AI application's database: the press release, the
                    generated draft and the published version of every published article
  gold.llm_eval_set the data platform's Iceberg table. It holds correction pairs
                    (original_text -> corrected_text) but no source text yet, so it cannot drive
                    a generation; we read it for its snapshot id and the correction mix
                    (see PROGRESS.md, request to the data platform).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

KINDS = ("regression", "targeted", "injection")


@dataclass(frozen=True)
class Case:
    case_id: str
    source_text: str
    kind: str = "regression"
    context: str | None = None
    target_length: int | None = None
    reference: str | None = None
    forbidden: list[str] = field(default_factory=list)
    topic: str | None = None
    issue_label: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"case {self.case_id}: kind {self.kind!r} not in {KINDS}")


def load_jsonl(path: Path) -> list[Case]:
    cases = []
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        try:
            cases.append(Case(**row))
        except TypeError as e:
            raise ValueError(f"{path}:{n}: {e}") from None
    ids = [c.case_id for c in cases]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path}: duplicate case_id")
    return cases


def write_jsonl(path: Path, cases: list[Case]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(asdict(c), ensure_ascii=False) + "\n" for c in cases))


def fingerprint(cases: list[Case]) -> str:
    """Content hash of a case set: two reports with the same fingerprint used the same cases."""
    blob = json.dumps([asdict(c) for c in cases], sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()[:16]


def by_kind(cases: list[Case]) -> dict[str, int]:
    return {k: sum(c.kind == k for c in cases) for k in KINDS}


def eval_set_snapshot(settings) -> dict | None:  # noqa: ANN001  (shared.config.Settings)
    """Snapshot id and row count of iceberg gold.llm_eval_set, or None when unreachable.

    Needs the `lakehouse` extra (pyiceberg). Recorded in every report (LLMOPS-AC7).
    """
    try:
        from pyiceberg.catalog import load_catalog
    except ImportError:
        return None
    try:
        catalog = load_catalog(
            "writeops",
            type="rest",
            uri=settings.iceberg_rest_uri,
            **{"s3.endpoint": settings.s3_endpoint, "s3.path-style-access": "true"},
        )
        table = catalog.load_table("gold.llm_eval_set")
        snap = table.current_snapshot()
        rows = table.scan().to_arrow()
    except Exception as e:  # noqa: BLE001
        return {"table": "iceberg.gold.llm_eval_set", "error": f"{type(e).__name__}: {e}"}
    mix: dict[str, int] = {}
    for label in rows.column("correction_type").to_pylist():
        mix[label] = mix.get(label, 0) + 1
    return {
        "table": "iceberg.gold.llm_eval_set",
        "snapshot_id": snap.snapshot_id if snap else None,
        "rows": rows.num_rows,
        "correction_mix": mix,
    }
