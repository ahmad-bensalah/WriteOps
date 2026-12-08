"""Step 8 - the worker's decision table (pure function, no database, no Kafka)."""

from types import SimpleNamespace

import pytest

from agent.worker import decide

EXE = "exe_new"


def snap(values=None, next_=(), paused=False):
    return SimpleNamespace(values=values or {}, next=next_,
                           interrupts=("waiting",) if paused else ())


EMPTY = snap()
MID_RUN = snap({"execution_id": EXE}, ("fact_check",))
PAUSED_THIS = snap({"execution_id": EXE}, ("human_review",), paused=True)
PAUSED_OLD = snap({"execution_id": "exe_old"}, ("human_review",), paused=True)
FINISHED = snap({"execution_id": EXE, "finalized": True})

PR = "press-release.received"
REGEN = "article.regeneration-requested"
REVIEW = "article.reviewed"


@pytest.mark.parametrize(("event", "payload", "status", "snapshot", "action"), [
    # a new press release
    (PR, {"execution_id": EXE}, "QUEUED", EMPTY, "start"),
    # a worker died mid-run: Kafka gives the message again -> continue (T2-AC2)
    (PR, {"execution_id": EXE}, "GENERATING", MID_RUN, "continue"),
    # retry after FAILED: the API set QUEUED again -> continue from the failed node
    (PR, {"execution_id": EXE}, "QUEUED", MID_RUN, "continue"),
    # paused, but the worker died before saving the draft -> save it, no LLM call
    (PR, {"execution_id": EXE}, "GENERATING", PAUSED_THIS, "save_pause"),
    # the same message delivered again later -> nothing to do
    (PR, {"execution_id": EXE}, "DRAFT_READY", PAUSED_THIS, "skip"),
    (PR, {"execution_id": EXE}, "QUEUED", FINISHED, "skip"),
    # an old message from before a regeneration
    (PR, {"execution_id": "exe_old"}, "QUEUED", PAUSED_OLD, "skip"),
    # regenerate: paused with the old execution -> resume with "regenerate"
    (REGEN, {"execution_id": EXE}, "QUEUED", PAUSED_OLD, "regenerate"),
    (REGEN, {"execution_id": EXE}, "GENERATING", MID_RUN, "continue"),
    (REGEN, {"execution_id": EXE}, "GENERATING", PAUSED_THIS, "save_pause"),
    (REGEN, {"execution_id": EXE}, "DRAFT_READY", PAUSED_THIS, "skip"),
    # the editor approved -> resume -> finalize
    (REVIEW, {"execution_id": EXE, "decision": "approved"}, "APPROVED", PAUSED_THIS, "approve"),
    (REVIEW, {"execution_id": EXE, "decision": "approved"}, "APPROVED", FINISHED, "skip"),
    (REVIEW, {"execution_id": EXE, "decision": "rejected"}, "CHANGES_REQUESTED", PAUSED_THIS,
     "skip"),
    # unknown article
    (PR, {"execution_id": EXE}, None, None, "skip"),
])
def test_decide(event, payload, status, snapshot, action):
    current = EXE if status else None
    assert decide(event, payload, status, current, snapshot).action == action
