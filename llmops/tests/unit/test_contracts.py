"""Events must match their Avro schemas before they ever reach Kafka (checked offline)."""

import copy
import json

import pytest
from sqlalchemy import select

from feedback import seed
from feedback.cli import FEEDBACK_SCHEMA
from improvement import cli as improvement_cli
from registry import service
from registry.db import Outbox, PromptCandidate
from shared.events import SCHEMAS
from shared.llm import FakeLLM

PY = {"string": str, "int": int, "long": int, "boolean": bool, "double": float}


def check(value, avro_type, path):
    if isinstance(avro_type, list):  # union
        if value is None:
            assert "null" in avro_type, f"{path} is None but not nullable"
            return
        avro_type = next(t for t in avro_type if t != "null")
    assert value is not None, f"{path} is None but not nullable"
    if isinstance(avro_type, dict):
        if avro_type["type"] == "array":
            assert isinstance(value, list), path
            for i, item in enumerate(value):
                check(item, avro_type["items"], f"{path}[{i}]")
        elif avro_type["type"] == "record":
            check_record(value, avro_type, path)
        elif avro_type["type"] == "map":
            assert isinstance(value, dict), path
        return
    assert isinstance(value, PY[avro_type]), f"{path}: {value!r} is not {avro_type}"


def check_record(value, schema, path="event"):
    names = {f["name"] for f in schema["fields"]}
    assert set(value) == names, f"{path}: extra {set(value) - names}, missing {names - set(value)}"
    for f in schema["fields"]:
        check(value[f["name"]], f["type"], f"{path}.{f['name']}")


def test_every_schema_path_exists():
    for event_type, path in SCHEMAS.items():
        assert path.exists(), f"{event_type}: {path}"


def test_registry_events_match_their_schemas(db, store):
    content = copy.deepcopy(store.read("article-writer", 1))
    content["messages"][0]["content"] += "Copy every number exactly.\n"
    cand = service.create_candidate(
        db, store, name="article-writer", content=content, created_by="engine"
    )
    report = {
        "gates_passed": True,
        "gates": {"G1": True, "G5": None},
        "dataset": {"cases": 9, "snapshot_id": 123},
        "judge": {"model": "fake/judge"},
    }
    service.record_evaluation(db, cand.candidate_id, report)
    service.decide(
        db, store, cand.candidate_id, reviewer="bob", role="admin", decision="approve", comment=None
    )
    service.promote(db, store, cand.candidate_id, label="staging", actor="bob", role="admin")

    events = [o.event for o in db.scalars(select(Outbox)).all()]
    assert [e["event_type"] for e in events] == [
        "prompt.candidate.created",
        "prompt.candidate.evaluated",
        "prompt.version.promoted",
    ]
    for event in events:
        check_record(event, json.loads(SCHEMAS[event["event_type"]].read_text()))


def test_two_evaluations_are_two_events(db, store):
    content = copy.deepcopy(store.read("article-writer", 1))
    cand = service.create_candidate(
        db, store, name="article-writer", content=content, created_by="engine"
    )
    service.record_evaluation(db, cand.candidate_id, {"gates_passed": True, "dataset": {}})
    service.record_evaluation(db, cand.candidate_id, {"gates_passed": True, "dataset": {}})
    ids = [
        o.event["event_id"]
        for o in db.scalars(select(Outbox)).all()
        if o.event["event_type"] == "prompt.candidate.evaluated"
    ]
    assert len(ids) == 2 and len(set(ids)) == 2


def test_seed_feedback_matches_the_app_schema():
    schema = json.loads(FEEDBACK_SCHEMA.read_text())
    for event in seed.events():
        check_record(event, schema)


def test_generate_cli_end_to_end(monkeypatch, tmp_path, prompts, sessions, capsys):
    """make seed-feedback -> make detect -> make generate, with a fake model."""
    from feedback import cli as feedback_cli
    from shared.config import get_settings

    monkeypatch.setenv("LLMOPS_DATABASE_URL", f"sqlite:///{tmp_path / 'llmops.db'}")
    monkeypatch.setenv("PROMPTS_DIR", str(prompts))
    monkeypatch.chdir(tmp_path)
    get_settings.cache_clear()
    answer = json.dumps(
        {
            "instruction": "Copy every number exactly as written in the FACTS.",
            "rationale": "drafts change figures",
            "risk": "low",
        }
    )
    monkeypatch.setattr(improvement_cli, "get_llm", lambda s: FakeLLM(lambda r, m: answer))
    monkeypatch.setattr(improvement_cli, "ROOT", tmp_path)
    try:
        assert feedback_cli.main(["seed"]) == 0
        assert feedback_cli.main(["detect"]) == 0
        issue_id = capsys.readouterr().out.split("\n")[-2].split()[0]
        assert issue_id.startswith("C-factual_error-")
        assert improvement_cli.main(["generate", "--issue", issue_id]) == 0
    finally:
        get_settings.cache_clear()
    out = capsys.readouterr().out
    assert "status=VALIDATED" in out
    with sessions() as db:
        cand = db.scalars(select(PromptCandidate)).one()
    assert cand.issue_id == issue_id and cand.created_by == "llmops-improvement-engine"
    exclude = (tmp_path / "candidates" / f"{cand.candidate_id}.exclude").read_text().split()
    assert exclude == ["seed-art-1", "seed-art-2", "seed-art-3", "seed-art-4"]


@pytest.fixture
def sessions(tmp_path):
    from registry.db import make_sessionmaker

    return make_sessionmaker(f"sqlite:///{tmp_path / 'llmops.db'}")
