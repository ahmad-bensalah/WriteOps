"""Registry rules. The API (registry/main.py) and the CLIs only call these functions.

Candidate lifecycle (handbook §10.2, simplified to what is enforced today):

    DRAFT --lint ok--> VALIDATED --report--> EVALUATED --approve--> APPROVED
      |                    |                    |                      |
      +--lint fails--> REJECTED <--gates fail---+------reject----------+
    APPROVED --label staging--> STAGING --label production-canary--> CANARY
    CANARY --canary result passed + label production--> PRODUCTION
    any label move back --> rollback (audit row, event), candidate ROLLED_BACK

Rules that hold for every label move (LLMOPS-AC5):
  - the candidate has an `approve` decision from a reviewer who is not its creator (G6)
  - its latest evaluation passed gates G1-G5
  - `production` also needs the candidate to have been canary and the canary result passed (G7)
Every move writes a promotion_audit row and a prompt.version.promoted event (outbox).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from registry import lint as lint_mod
from registry.db import Approval, EvalRun, Outbox, PromotionAudit, PromptCandidate, new_id
from registry.labels import LABELS, FileLabelStore
from shared.events import envelope, now_ms

SOURCE_REGISTRY = "llmops-prompt-registry"
SOURCE_EVAL = "llmops-eval-runner"
NEXT_STATUS = {"staging": "STAGING", "production-canary": "CANARY", "production": "PRODUCTION"}
REVIEWER_ROLES = {"prompt_reviewer", "admin"}


class RegistryError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


def _emit(db: Session, event_type: str, entity: str, payload: dict, source: str) -> None:
    db.add(Outbox(event=envelope(event_type, entity, payload, source=source)))


def _candidate(db: Session, candidate_id: str) -> PromptCandidate:
    cand = db.get(PromptCandidate, candidate_id)
    if cand is None:
        raise RegistryError(404, f"candidate {candidate_id} not found")
    return cand


def _next_version(db: Session, store: FileLabelStore, name: str) -> int:
    reserved = db.scalars(
        select(PromptCandidate.version).where(PromptCandidate.prompt_name == name)
    ).all()
    return max([0, *store.versions(name), *reserved]) + 1


def new_candidate_id(name: str, db: Session) -> str:
    day = datetime.now(UTC).strftime("%Y%m%d")
    prefix = f"cand-{re.sub(r'[^a-z0-9-]', '', name)}-{day}-"
    taken = db.scalars(
        select(PromptCandidate.candidate_id).where(PromptCandidate.candidate_id.like(prefix + "%"))
    ).all()
    return f"{prefix}{len(taken) + 1:02d}"


def create_candidate(
    db: Session,
    store: FileLabelStore,
    *,
    name: str,
    content: dict,
    created_by: str,
    issue_id: str | None = None,
    change_note: str | None = None,
) -> PromptCandidate:
    baseline_version = store.current(name, "production")
    baseline = store.read(name, baseline_version) if baseline_version else None
    content = {**content, "name": name}
    if change_note:
        content["change_note"] = change_note
    problems = lint_mod.lint(
        content,
        baseline,
        name=name,
        skill_exists=lambda s: (store.dir / "skills" / f"{s}.yaml").exists(),
    )
    cand = PromptCandidate(
        candidate_id=new_candidate_id(name, db),
        prompt_name=name,
        version=_next_version(db, store, name),
        baseline_version=baseline_version,
        status="REJECTED" if problems else "VALIDATED",
        created_by=created_by,
        issue_id=issue_id,
        change_note=change_note or content.get("change_note"),
        content=content,
        lint_problems=problems,
    )
    db.add(cand)
    _emit(
        db,
        "prompt.candidate.created",
        cand.candidate_id,
        {
            "candidate_id": cand.candidate_id,
            "prompt_name": name,
            "candidate_version": cand.version,
            "baseline_version": baseline_version or 0,
            "created_by": created_by,
            "created_at": now_ms(),
            "issue_id": issue_id,
            "change_note": cand.change_note,
        },
        SOURCE_REGISTRY,
    )
    db.commit()
    return cand


def record_evaluation(db: Session, candidate_id: str, report: dict) -> EvalRun:
    cand = _candidate(db, candidate_id)
    if cand.status not in {"VALIDATED", "EVALUATED"}:
        raise RegistryError(409, f"candidate is {cand.status}, cannot take an evaluation")
    passed = bool(report.get("gates_passed"))
    run = EvalRun(
        id=new_id(),  # set now, not at flush: the event entity below needs it
        candidate_id=candidate_id,
        gates_passed=passed,
        dataset_snapshot_id=(report.get("dataset") or {}).get("snapshot_id"),
        report=report,
    )
    db.add(run)
    cand.status = "EVALUATED" if passed else "REJECTED"
    _emit(
        db,
        "prompt.candidate.evaluated",
        f"{candidate_id}:{run.id}",
        {
            "candidate_id": candidate_id,
            "prompt_name": cand.prompt_name,
            "candidate_version": cand.version,
            "baseline_version": cand.baseline_version or 0,
            "gates_passed": passed,
            "failed_gates": [g for g, ok in (report.get("gates") or {}).items() if ok is False],
            "cases": int((report.get("dataset") or {}).get("cases") or 0),
            "evaluated_at": now_ms(),
            "dataset_snapshot_id": (report.get("dataset") or {}).get("snapshot_id"),
            "judge_model": (report.get("judge") or {}).get("model"),
            "report_uri": report.get("report_uri"),
        },
        SOURCE_EVAL,
    )
    db.commit()
    return run


def decide(
    db: Session,
    store: FileLabelStore,
    candidate_id: str,
    *,
    reviewer: str,
    role: str,
    decision: str,
    comment: str | None,
) -> PromptCandidate:
    cand = _candidate(db, candidate_id)
    if role not in REVIEWER_ROLES:
        raise RegistryError(403, "only prompt_reviewer or admin can approve or reject")
    if decision not in {"approve", "reject"}:
        raise RegistryError(422, "decision is approve or reject")
    if decision == "approve" and reviewer == cand.created_by:
        raise RegistryError(403, "four-eyes rule: the creator cannot approve their own candidate")
    if decision == "approve" and cand.status != "EVALUATED":
        raise RegistryError(409, f"candidate is {cand.status}: only EVALUATED can be approved")
    db.add(
        Approval(candidate_id=candidate_id, reviewer=reviewer, decision=decision, comment=comment)
    )
    if decision == "reject":
        cand.status = "REJECTED"
    else:
        cand.status = "APPROVED"
        if not cand.materialized:  # the version becomes real (file, Langfuse) only now
            store.write(cand.prompt_name, cand.version, cand.content)
            cand.materialized = True
    db.commit()
    return cand


def record_canary(db: Session, candidate_id: str, *, passed: bool, role: str) -> PromptCandidate:
    """G7, judged by a reviewer until the canary monitor exists (PROGRESS.md)."""
    cand = _candidate(db, candidate_id)
    if role not in REVIEWER_ROLES:
        raise RegistryError(403, "only prompt_reviewer or admin can record a canary result")
    if cand.status != "CANARY":
        raise RegistryError(409, f"candidate is {cand.status}, not CANARY")
    cand.canary_passed = passed
    db.commit()
    return cand


def _approved_by_other(db: Session, cand: PromptCandidate) -> bool:
    approvals = db.scalars(
        select(Approval).where(
            Approval.candidate_id == cand.candidate_id, Approval.decision == "approve"
        )
    ).all()
    return any(a.reviewer != cand.created_by for a in approvals)


def _latest_eval(db: Session, cand: PromptCandidate) -> EvalRun | None:
    return db.scalars(
        select(EvalRun)
        .where(EvalRun.candidate_id == cand.candidate_id)
        .order_by(EvalRun.created_at.desc())
    ).first()


def promote(
    db: Session, store: FileLabelStore, candidate_id: str, *, label: str, actor: str, role: str
) -> PromotionAudit:
    if label not in LABELS:
        raise RegistryError(422, f"label must be one of {LABELS}")
    if role not in REVIEWER_ROLES:
        raise RegistryError(403, "only prompt_reviewer or admin can move a label")
    cand = _candidate(db, candidate_id)
    if not _approved_by_other(db, cand):
        raise RegistryError(409, "no approval by a reviewer other than the creator (G6)")
    latest = _latest_eval(db, cand)
    if latest is None or not latest.gates_passed:
        raise RegistryError(409, "latest evaluation missing or failed (G1-G5)")
    if label == "production" and not (cand.status == "CANARY" and cand.canary_passed):
        raise RegistryError(409, "production needs a passed canary first (G7)")
    if cand.status in {"REJECTED", "ROLLED_BACK"}:
        raise RegistryError(409, f"candidate is {cand.status}")

    previous = store.move(cand.prompt_name, label, cand.version)
    cand.status = NEXT_STATUS[label]
    audit = PromotionAudit(
        prompt_name=cand.prompt_name,
        label=label,
        version=cand.version,
        previous_version=previous,
        reason="promotion",
        actor=actor,
        candidate_id=candidate_id,
    )
    db.add(audit)
    _emit_promoted(db, audit)
    db.commit()
    return audit


def rollback(
    db: Session, store: FileLabelStore, name: str, *, label: str, actor: str, role: str
) -> PromotionAudit:
    """Move `label` back to the version it pointed to before the last promotion."""
    if role not in REVIEWER_ROLES:
        raise RegistryError(403, "only prompt_reviewer or admin can roll back")
    last = db.scalars(
        select(PromotionAudit)
        .where(PromotionAudit.prompt_name == name, PromotionAudit.label == label)
        .where(PromotionAudit.reason == "promotion")
        .order_by(PromotionAudit.created_at.desc())
    ).first()
    if last is None or last.previous_version is None:
        raise RegistryError(409, f"no earlier version recorded for {name}:{label}")
    current = store.move(name, label, last.previous_version)
    audit = PromotionAudit(
        prompt_name=name,
        label=label,
        version=last.previous_version,
        previous_version=current,
        reason="rollback",
        actor=actor,
        candidate_id=last.candidate_id,
    )
    db.add(audit)
    if last.candidate_id:
        _candidate(db, last.candidate_id).status = "ROLLED_BACK"
    _emit_promoted(db, audit)
    db.commit()
    return audit


def _emit_promoted(db: Session, audit: PromotionAudit) -> None:
    stamp = now_ms()
    _emit(
        db,
        "prompt.version.promoted",
        f"{audit.prompt_name}:{audit.label}:{audit.version}:{audit.reason}:{stamp}",
        {
            "prompt_name": audit.prompt_name,
            "label": audit.label,
            "version": audit.version,
            "previous_version": audit.previous_version,
            "reason": audit.reason,
            "actor": audit.actor,
            "candidate_id": audit.candidate_id,
            "promoted_at": stamp,
        },
        SOURCE_REGISTRY,
    )
