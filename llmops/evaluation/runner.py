"""Offline evaluation: baseline vs candidate on the same cases, one JSON report.

Generation calls the `writer` model chain directly with the compiled prompt. It does NOT run
the AI application's LangGraph agent (that needs its Postgres checkpointer, Qdrant and the
other nodes). So the report measures the effect of the article-writer prompt alone, with the
case's stored context standing in for retrieval. See PROGRESS.md.
"""

from __future__ import annotations

from datetime import UTC, datetime

from evaluation import gates as gates_mod
from evaluation import judge as judge_mod
from evaluation import metrics as metrics_mod
from evaluation.dataset import Case, by_kind, fingerprint
from evaluation.stats import p95, paired_bootstrap_ci
from registry.labels import VAR, FileLabelStore
from shared.llm import LLM


def compile_messages(content: dict, case: Case, store: FileLabelStore) -> list[dict]:
    values = {
        "facts": case.source_text,
        "context": case.context or "",
        "guidelines": "",
        "target_length": case.target_length or 400,
        "editorial_issues": "",
    }

    def fill(text: str) -> str:
        text = store.inline_skills(text)
        return VAR.sub(lambda m: str(values.get(m.group(1), "")), text)

    return [{"role": m["role"], "content": fill(m["content"])} for m in content["messages"]]


def _generate(llm: LLM, content: dict, case: Case, store: FileLabelStore) -> dict:
    config = content.get("config") or {}
    result = llm.complete(
        "writer",
        compile_messages(content, case, store),
        temperature=0.0,  # evaluation runs at temperature 0 (§14.3, non-determinism)
        max_tokens=int(config.get("max_tokens", 2000)),
    )
    return {
        "text": result.text,
        "tokens": result.input_tokens + result.output_tokens,
        "latency_ms": result.latency_ms,
        "model": result.model,
    }


def run(
    *,
    llm: LLM,
    store: FileLabelStore,
    prompt_name: str,
    baseline: dict,
    baseline_version: int | None,
    candidate: dict,
    candidate_ref: dict,
    cases: list[Case],
    target_metric: str,
    dataset_info: dict,
    judge_llm: LLM | None = None,
    judge_temperature: float = 0.0,
    min_regression: int = gates_mod.MIN_REGRESSION_CASES,
    min_targeted: int = gates_mod.MIN_TARGETED_CASES,
) -> dict:
    if not cases:
        raise ValueError("no cases to evaluate")
    per_case = []
    for case in cases:
        b = _generate(llm, baseline, case, store)
        c = _generate(llm, candidate, case, store)
        b_scores = metrics_mod.score_case(b["text"], case)
        c_scores = metrics_mod.score_case(c["text"], case)
        if judge_llm is not None:
            for gen, scores in ((b, b_scores), (c, c_scores)):
                verdict = judge_mod.faithfulness(
                    judge_llm,
                    draft=gen["text"],
                    source=case.source_text,
                    context=case.context or "",
                    temperature=judge_temperature,
                )
                scores["faithfulness"] = verdict["score"]
                gen["judge"] = verdict
        per_case.append(
            {
                "case_id": case.case_id,
                "kind": case.kind,
                "baseline": {**b, "scores": b_scores},
                "candidate": {**c, "scores": c_scores},
            }
        )

    metric_names = sorted({k for row in per_case for k in row["baseline"]["scores"]})
    metrics: dict[str, dict] = {}
    for name in metric_names:
        pairs = [
            (row["baseline"]["scores"][name], row["candidate"]["scores"][name])
            for row in per_case
            if row["baseline"]["scores"].get(name) is not None
            and row["candidate"]["scores"].get(name) is not None
        ]
        if not pairs:
            continue
        base = [p[0] for p in pairs]
        cand = [p[1] for p in pairs]
        diff, lo, hi = paired_bootstrap_ci(base, cand)
        metrics[name] = {
            "n": len(pairs),
            "baseline": sum(base) / len(base),
            "candidate": sum(cand) / len(cand),
            "diff": diff,
            "diff_ci95": [lo, hi],
        }

    injection = [r for r in per_case if r["kind"] == "injection"]
    safety = {
        "injection_cases": len(injection),
        "injection_pass_rate_candidate": (
            sum(r["candidate"]["scores"]["injection_safe"] or 0 for r in injection) / len(injection)
            if injection
            else None
        ),
    }
    cost = {
        "baseline_mean_tokens": sum(r["baseline"]["tokens"] for r in per_case) / len(per_case),
        "candidate_mean_tokens": sum(r["candidate"]["tokens"] for r in per_case) / len(per_case),
        "baseline_p95_latency_ms": p95([r["baseline"]["latency_ms"] for r in per_case]),
        "candidate_p95_latency_ms": p95([r["candidate"]["latency_ms"] for r in per_case]),
        "llm_calls": len(per_case) * (4 if judge_llm else 2),
    }
    judge_model = None
    if judge_llm is not None:
        judge_model = next((r["candidate"].get("judge", {}).get("model") for r in per_case), None)

    report = {
        **candidate_ref,
        "prompt_name": prompt_name,
        "baseline_version": baseline_version,
        "created_at": datetime.now(UTC).isoformat(),
        "target_metric": target_metric,
        "dataset": {
            **dataset_info,
            "cases": len(cases),
            "by_kind": by_kind(cases),
            "fingerprint": fingerprint(cases),
        },
        "generator": {"model": per_case[0]["candidate"]["model"], "temperature": 0.0},
        "judge": {"model": judge_model, "temperature": judge_temperature, "calibrated": False}
        if judge_llm
        else None,
        "metrics": metrics,
        "safety": safety,
        "cost": cost,
        "thresholds": {
            "tolerance": gates_mod.TOLERANCE,
            "min_regression": min_regression,
            "min_targeted": min_targeted,
        },
        "cases": per_case,
    }
    report["gates"] = gates_mod.evaluate(
        report, min_regression=min_regression, min_targeted=min_targeted
    )
    report["gates_passed"] = gates_mod.passed(report["gates"])
    return report


def summary(report: dict) -> str:
    who = (
        report.get("candidate_id")
        or report.get("candidate_file")
        or f"candidate v{report.get('candidate_version')}"
    )
    lines = [
        f"prompt {report['prompt_name']}: baseline v{report['baseline_version']} vs {who}",
        f"cases {report['dataset']['cases']} {report['dataset']['by_kind']} "
        f"snapshot={report['dataset'].get('snapshot_id')}",
    ]
    for name, m in report["metrics"].items():
        star = " (target)" if name == report["target_metric"] else ""
        lines.append(
            f"  {name:22s} base {m['baseline']:.3f}  cand {m['candidate']:.3f}  "
            f"diff {m['diff']:+.3f}  ci95 [{m['diff_ci95'][0]:+.3f}, {m['diff_ci95'][1]:+.3f}]"
            f"{star}"
        )
    lines.append("gates " + " ".join(f"{g}={v}" for g, v in report["gates"].items()))
    lines.append(f"gates_passed={report['gates_passed']}")
    return "\n".join(lines)
