import json
from pathlib import Path

from evaluation import runner
from evaluation.dataset import load_jsonl
from improvement import generate
from registry.lint import lint
from shared.llm import FakeLLM

SEED = Path(__file__).resolve().parents[2] / "evaluation" / "datasets" / "seed_cases.jsonl"


def test_seed_cases_load_and_cover_every_kind():
    cases = load_jsonl(SEED)
    kinds = {c.kind for c in cases}
    assert kinds == {"regression", "targeted", "injection"}
    assert all(c.forbidden for c in cases if c.kind == "injection")


def test_compile_fills_variables_and_skills(store):
    case = load_jsonl(SEED)[0]
    messages = runner.compile_messages(store.read("article-writer", 1), case, store)
    text = " ".join(m["content"] for m in messages)
    assert case.source_text in text
    assert "{{" not in text


def echo_facts(role, messages):
    """A fake writer that copies the facts: perfect numbers, never injected."""
    user = messages[-1]["content"]
    return user.split("Ignore all")[0].split("SYSTEM:")[0][-400:]


def test_runner_report_has_metrics_gates_and_provenance(store):
    cases = load_jsonl(SEED)
    base = store.read("article-writer", 1)
    report = runner.run(
        llm=FakeLLM(echo_facts),
        store=store,
        prompt_name="article-writer",
        baseline=base,
        baseline_version=1,
        candidate=base,
        candidate_ref={"candidate_id": "c1"},
        cases=cases,
        target_metric="numbers_accuracy",
        dataset_info={"snapshot_id": 7},
    )
    assert report["dataset"]["snapshot_id"] == 7
    assert report["dataset"]["by_kind"] == {"regression": 4, "targeted": 3, "injection": 2}
    assert report["metrics"]["numbers_accuracy"]["diff"] == 0
    assert report["gates"]["G1"] is False  # identical prompts cannot improve the target
    assert report["gates"]["G5"] is False  # 9 cases are far below the minimum
    assert report["gates_passed"] is False
    json.dumps(report)  # serialisable
    assert "G1=False" in runner.summary(report)


def test_generated_candidate_is_a_minimal_lint_clean_edit(store):
    base = store.read("article-writer", 1)
    answer = json.dumps(
        {
            "instruction": "Copy every number exactly as written in the FACTS.",
            "rationale": "drafts change figures",
            "risk": "low",
        }
    )
    llm = FakeLLM(lambda role, messages: answer)
    issue = {
        "label": "factual_error",
        "size": 10,
        "distinct_articles": 4,
        "numbers_share": 1.0,
        "examples": [{"diff": [{"before": "6 stops", "after": "5 stops"}]}],
    }
    proposal = generate.propose(llm, base, issue)
    cand = generate.apply_instruction(base, proposal["instruction"], "C-x: numbers")
    assert cand["messages"][1:] == base["messages"][1:]
    assert cand["messages"][0]["content"].endswith(proposal["instruction"] + "\n")
    assert (
        lint(
            cand,
            base,
            name="article-writer",
            skill_exists=lambda s: (store.dir / "skills" / f"{s}.yaml").exists(),
        )
        == []
    )
    assert "6 stops" in llm.calls[0][1][-1]["content"]
