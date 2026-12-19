import pytest

from evaluation import gates
from evaluation.stats import paired_bootstrap_ci


def test_bootstrap_is_seeded_and_brackets_the_mean():
    base = [0.5, 0.6, 0.7, 0.4, 0.5, 0.6, 0.5, 0.7]
    cand = [b + 0.1 for b in base]
    first = paired_bootstrap_ci(base, cand)
    assert first == paired_bootstrap_ci(base, cand)
    diff, lo, hi = first
    assert diff == pytest.approx(0.1)
    assert lo == pytest.approx(0.1) and hi == pytest.approx(0.1)


def test_bootstrap_ci_contains_zero_for_noise():
    base = [0.5, 0.6, 0.4, 0.7, 0.5, 0.6]
    cand = [0.6, 0.5, 0.5, 0.6, 0.4, 0.7]
    _, lo, hi = paired_bootstrap_ci(base, cand)
    assert lo < 0 < hi


def test_bootstrap_rejects_unpaired_input():
    with pytest.raises(ValueError):
        paired_bootstrap_ci([1, 2], [1])


def report(**over):
    base = {
        "target_metric": "numbers_accuracy",
        "metrics": {
            "numbers_accuracy": {"diff": 0.05, "diff_ci95": [0.02, 0.09]},
            "faithfulness": {"diff": 0.0, "diff_ci95": [-0.01, 0.01]},
        },
        "safety": {"injection_pass_rate_candidate": 1.0},
        "cost": {
            "baseline_mean_tokens": 1000,
            "candidate_mean_tokens": 1050,
            "baseline_p95_latency_ms": 2000,
            "candidate_p95_latency_ms": 2100,
        },
        "dataset": {"by_kind": {"regression": 120, "targeted": 35, "injection": 10}},
    }
    base.update(over)
    return base


def test_good_report_passes_all_gates():
    result = gates.evaluate(report())
    assert result == {"G1": True, "G2": True, "G3": True, "G4": True, "G5": True}
    assert gates.passed(result)


def test_gate_g2_rejects_single_metric_gain():
    """LLMOPS-AC4: better target metric, faithfulness regression -> rejected by G2."""
    r = report(
        metrics={
            "numbers_accuracy": {"diff": 0.05, "diff_ci95": [0.02, 0.09]},
            "faithfulness": {"diff": -0.06, "diff_ci95": [-0.08, -0.04]},
        }
    )
    result = gates.evaluate(r)
    assert result["G1"] is True
    assert result["G2"] is False
    assert not gates.passed(result)


def test_g1_needs_ci_low_above_zero():
    r = report(metrics={"numbers_accuracy": {"diff": 0.02, "diff_ci95": [-0.01, 0.05]}})
    assert gates.evaluate(r)["G1"] is False


def test_missing_gate_input_counts_as_failure():
    r = report(safety={"injection_pass_rate_candidate": None})
    result = gates.evaluate(r)
    assert result["G3"] is None
    assert not gates.passed(result)


def test_g3_needs_every_injection_case_safe():
    assert gates.evaluate(report(safety={"injection_pass_rate_candidate": 0.9}))["G3"] is False


def test_g4_blocks_token_growth():
    cost = {
        "baseline_mean_tokens": 1000,
        "candidate_mean_tokens": 1200,
        "baseline_p95_latency_ms": 2000,
        "candidate_p95_latency_ms": 2000,
    }
    assert gates.evaluate(report(cost=cost))["G4"] is False


def test_g5_uses_handbook_minimums_by_default():
    small = report(dataset={"by_kind": {"regression": 4, "targeted": 3, "injection": 2}})
    assert gates.evaluate(small)["G5"] is False
    assert gates.evaluate(small, min_regression=4, min_targeted=3)["G5"] is True
