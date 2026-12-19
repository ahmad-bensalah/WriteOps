"""Evaluation CLI (the command CI and the Makefile call).

  python -m evaluation.cli run --prompt article-writer --candidate-file cand.yaml \\
      --cases evaluation/datasets/seed_cases.jsonl --target numbers_accuracy --out reports/x.json
  python -m evaluation.cli run --prompt article-writer --candidate-id cand-article-writer-...  \\
      --cases ... --submit            # reads the candidate from the registry DB, posts the report
  python -m evaluation.cli gates reports/x.json     # exit 1 when a gate fails (CI stage)
  python -m evaluation.cli summary reports/x.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

from evaluation import gates as gates_mod
from evaluation import runner
from evaluation.dataset import eval_set_snapshot, load_jsonl
from registry import service
from registry.db import PromptCandidate, make_sessionmaker
from registry.labels import FileLabelStore
from shared.config import get_settings
from shared.llm import get_llm


def _run(args: argparse.Namespace) -> int:
    settings = get_settings()
    store = FileLabelStore(settings.prompts_dir)
    baseline_version = args.baseline_version or store.current(args.prompt, "production")
    if baseline_version is None:
        print(f"no production version for {args.prompt}", file=sys.stderr)
        return 2
    baseline = store.read(args.prompt, baseline_version)

    sessions = make_sessionmaker(settings.database_url)
    if args.candidate_id:
        with sessions() as db:
            cand = db.get(PromptCandidate, args.candidate_id)
            if cand is None:
                print(f"candidate {args.candidate_id} not found", file=sys.stderr)
                return 2
            candidate, ref = (
                cand.content,
                {"candidate_id": cand.candidate_id, "candidate_version": cand.version},
            )
    else:
        candidate = yaml.safe_load(Path(args.candidate_file).read_text())
        ref = {
            "candidate_id": None,
            "candidate_version": None,
            "candidate_file": str(args.candidate_file),
        }

    cases = [c for path in args.cases for c in load_jsonl(Path(path))]
    snapshot = eval_set_snapshot(settings) if args.eval_set else None
    dataset_info = {
        "sources": [str(p) for p in args.cases],
        "snapshot_id": (snapshot or {}).get("snapshot_id"),
        "eval_set": snapshot,
    }
    llm = get_llm(settings)
    judge = llm if args.judge else None
    report = runner.run(
        llm=llm,
        store=store,
        prompt_name=args.prompt,
        baseline=baseline,
        baseline_version=baseline_version,
        candidate=candidate,
        candidate_ref=ref,
        cases=cases,
        target_metric=args.target,
        dataset_info=dataset_info,
        judge_llm=judge,
        judge_temperature=settings.judge_temperature,
        min_regression=args.min_regression,
        min_targeted=args.min_targeted,
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    report["report_uri"] = str(out.resolve())
    out.write_text(json.dumps(report, indent=2, default=str))
    print(runner.summary(report))
    print(f"report -> {out}")
    if args.submit and args.candidate_id:
        with sessions() as db:
            service.record_evaluation(db, args.candidate_id, report)
        print(f"evaluation recorded on {args.candidate_id}")
    return 0


def _gates(args: argparse.Namespace) -> int:
    report = json.loads(Path(args.report).read_text())
    gates = gates_mod.evaluate(
        report,
        min_regression=report["thresholds"]["min_regression"],
        min_targeted=report["thresholds"]["min_targeted"],
    )
    for gate, ok in gates.items():
        print(f"{gate}: {'pass' if ok else 'FAIL' if ok is False else 'n/a (counts as FAIL)'}")
    ok = gates_mod.passed(gates)
    print("gates_passed" if ok else "gates FAILED")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evaluation.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="evaluate a candidate against the production baseline")
    r.add_argument("--prompt", default="article-writer")
    group = r.add_mutually_exclusive_group(required=True)
    group.add_argument("--candidate-file", help="a prompt YAML in the app's format")
    group.add_argument("--candidate-id", help="a candidate stored in the registry")
    r.add_argument("--baseline-version", type=int)
    r.add_argument("--cases", nargs="+", required=True, help="JSONL case files")
    r.add_argument("--target", default="numbers_accuracy", help="metric for gate G1")
    r.add_argument("--judge", action="store_true", help="also run the faithfulness judge")
    r.add_argument(
        "--eval-set",
        action="store_true",
        help="record the gold.llm_eval_set snapshot (needs the lakehouse extra)",
    )
    r.add_argument("--min-regression", type=int, default=gates_mod.MIN_REGRESSION_CASES)
    r.add_argument("--min-targeted", type=int, default=gates_mod.MIN_TARGETED_CASES)
    r.add_argument("--out", default="reports/eval.json")
    r.add_argument("--submit", action="store_true", help="record the report in the registry")
    r.set_defaults(func=_run)

    g = sub.add_parser("gates", help="exit 1 if a gate fails")
    g.add_argument("report")
    g.set_defaults(func=_gates)

    s = sub.add_parser("summary", help="print a report")
    s.add_argument("report")
    s.set_defaults(
        func=lambda a: print(runner.summary(json.loads(Path(a.report).read_text()))) or 0
    )

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
