import copy

import pytest
from sqlalchemy import select

from registry import service
from registry.db import Outbox, PromotionAudit
from registry.relay import relay_once
from shared.events import LogPublisher

GOOD_REPORT = {
    "gates_passed": True,
    "gates": {"G1": True, "G2": True},
    "dataset": {"cases": 9, "snapshot_id": 42},
}


def make_candidate(db, store, created_by="engine"):
    content = copy.deepcopy(store.read("article-writer", 1))
    content["messages"][0]["content"] += "Copy every number exactly as it appears in the FACTS.\n"
    return service.create_candidate(
        db,
        store,
        name="article-writer",
        content=content,
        created_by=created_by,
        issue_id="C-factual_error-x",
    )


def evaluated(db, store):
    cand = make_candidate(db, store)
    service.record_evaluation(db, cand.candidate_id, GOOD_REPORT)
    return cand


def test_create_reserves_next_version_and_emits_event(db, store):
    cand = make_candidate(db, store)
    assert (cand.version, cand.baseline_version, cand.status) == (2, 1, "VALIDATED")
    second = make_candidate(db, store)
    assert second.version == 3
    events = [o.event for o in db.scalars(select(Outbox)).all()]
    assert events[0]["event_type"] == "prompt.candidate.created"
    assert events[0]["payload"]["candidate_version"] == 2
    assert not (store.dir / "article-writer" / "v2.yaml").exists()  # not before approval


def test_lint_failure_rejects_candidate(db, store):
    content = copy.deepcopy(store.read("article-writer", 1))
    content["messages"][0]["content"] += "{{audience}}"
    cand = service.create_candidate(
        db, store, name="article-writer", content=content, created_by="engine"
    )
    assert cand.status == "REJECTED" and cand.lint_problems


def test_failed_gates_reject(db, store):
    cand = make_candidate(db, store)
    service.record_evaluation(
        db, cand.candidate_id, {"gates_passed": False, "gates": {"G2": False}, "dataset": {}}
    )
    assert cand.status == "REJECTED"
    evaluated_event = db.scalars(select(Outbox)).all()[-1].event
    assert evaluated_event["payload"]["failed_gates"] == ["G2"]


def test_creator_cannot_approve_own_candidate(db, store):
    """LLMOPS-AC5 / G6: four-eyes rule."""
    cand = make_candidate(db, store, created_by="alice")
    service.record_evaluation(db, cand.candidate_id, GOOD_REPORT)
    with pytest.raises(service.RegistryError) as err:
        service.decide(
            db,
            store,
            cand.candidate_id,
            reviewer="alice",
            role="prompt_reviewer",
            decision="approve",
            comment=None,
        )
    assert err.value.status == 403


def test_journalist_cannot_approve(db, store):
    cand = evaluated(db, store)
    with pytest.raises(service.RegistryError):
        service.decide(
            db,
            store,
            cand.candidate_id,
            reviewer="bob",
            role="journalist",
            decision="approve",
            comment=None,
        )


def test_promotion_needs_approval(db, store):
    cand = evaluated(db, store)
    with pytest.raises(service.RegistryError, match="G6"):
        service.promote(
            db, store, cand.candidate_id, label="staging", actor="bob", role="prompt_reviewer"
        )


def test_full_path_to_production_and_rollback(db, store):
    cand = evaluated(db, store)
    service.decide(
        db,
        store,
        cand.candidate_id,
        reviewer="bob",
        role="prompt_reviewer",
        decision="approve",
        comment="ok",
    )
    assert (store.dir / "article-writer" / "v2.yaml").exists()

    service.promote(
        db, store, cand.candidate_id, label="staging", actor="bob", role="prompt_reviewer"
    )
    service.promote(
        db, store, cand.candidate_id, label="production-canary", actor="bob", role="prompt_reviewer"
    )
    with pytest.raises(service.RegistryError, match="G7"):
        service.promote(
            db, store, cand.candidate_id, label="production", actor="bob", role="prompt_reviewer"
        )
    service.record_canary(db, cand.candidate_id, passed=True, role="prompt_reviewer")
    audit = service.promote(
        db, store, cand.candidate_id, label="production", actor="bob", role="prompt_reviewer"
    )
    assert (audit.version, audit.previous_version) == (2, 1)
    assert store.current("article-writer", "production") == 2

    back = service.rollback(
        db, store, "article-writer", label="production", actor="bob", role="prompt_reviewer"
    )
    assert (back.version, back.previous_version, back.reason) == (1, 2, "rollback")
    assert store.current("article-writer", "production") == 1
    assert cand.status == "ROLLED_BACK"
    reasons = [a.reason for a in db.scalars(select(PromotionAudit)).all()]
    assert reasons.count("promotion") == 3 and reasons.count("rollback") == 1


def test_relay_sends_each_event_once(db, store):
    make_candidate(db, store)
    pub = LogPublisher()
    assert relay_once(db, pub) == 1
    assert relay_once(db, pub) == 0
    assert pub.events[0]["event_type"] == "prompt.candidate.created"
