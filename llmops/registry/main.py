"""Prompt registry API (handbook §10.4). Run: `make registry` (uvicorn on :8010).

Swagger UI: http://localhost:8010/docs
"""

from __future__ import annotations

from collections.abc import Iterator
from functools import cache
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from registry import service
from registry.auth import Actor, current_actor
from registry.db import (
    Approval,
    EvalRun,
    PromotionAudit,
    PromptCandidate,
    RecurringIssue,
    make_sessionmaker,
)
from registry.labels import LABELS, FileLabelStore, LangfuseLabelStore
from shared.config import get_settings

app = FastAPI(title="WriteOps prompt registry", version="0.1.0")


@cache
def _sessions():
    return make_sessionmaker(get_settings().database_url)


def get_db() -> Iterator[Session]:
    with _sessions()() as db:
        yield db


@cache
def get_store() -> FileLabelStore:
    settings = get_settings()
    if settings.label_backend == "langfuse":
        from langfuse import Langfuse

        lf = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host,
        )
        return LangfuseLabelStore(settings.prompts_dir, lf)
    return FileLabelStore(settings.prompts_dir)


@app.exception_handler(service.RegistryError)
def _registry_error(request: Request, exc: service.RegistryError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"detail": exc.detail})


class CandidateIn(BaseModel):
    content: dict[str, Any]
    issue_id: str | None = None
    change_note: str | None = None


class DecisionIn(BaseModel):
    decision: str  # approve | reject
    comment: str | None = None


class LabelIn(BaseModel):
    label: str


class CanaryIn(BaseModel):
    passed: bool


def _candidate_out(c: PromptCandidate) -> dict:
    return {
        "candidate_id": c.candidate_id,
        "prompt_name": c.prompt_name,
        "version": c.version,
        "baseline_version": c.baseline_version,
        "status": c.status,
        "created_by": c.created_by,
        "created_at": c.created_at.isoformat(),
        "issue_id": c.issue_id,
        "change_note": c.change_note,
        "lint_problems": c.lint_problems,
        "materialized": c.materialized,
        "canary_passed": c.canary_passed,
        "content": c.content,
    }


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}


@app.get("/api/v1/prompts/{name}")
def prompt_labels(name: str, store: FileLabelStore = Depends(get_store)) -> dict:
    return {
        "prompt_name": name,
        "labels": {label: store.current(name, label) for label in LABELS},
        "versions": store.versions(name),
    }


@app.post("/api/v1/prompts/{name}/candidates", status_code=201)
def create_candidate(
    name: str,
    body: CandidateIn,
    actor: Actor = Depends(current_actor),
    db: Session = Depends(get_db),
    store: FileLabelStore = Depends(get_store),
) -> dict:
    cand = service.create_candidate(
        db,
        store,
        name=name,
        content=body.content,
        created_by=actor.id,
        issue_id=body.issue_id,
        change_note=body.change_note,
    )
    return _candidate_out(cand)


@app.get("/api/v1/prompts/{name}/candidates")
def list_candidates(name: str, db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(
        select(PromptCandidate)
        .where(PromptCandidate.prompt_name == name)
        .order_by(PromptCandidate.created_at.desc())
    ).all()
    return [_candidate_out(c) for c in rows]


@app.get("/api/v1/prompts/{name}/candidates/{candidate_id}")
def get_candidate(name: str, candidate_id: str, db: Session = Depends(get_db)) -> dict:
    cand = db.get(PromptCandidate, candidate_id)
    if cand is None or cand.prompt_name != name:
        raise HTTPException(404, "candidate not found")
    out = _candidate_out(cand)
    out["evaluations"] = [
        {
            "id": r.id,
            "gates_passed": r.gates_passed,
            "created_at": r.created_at.isoformat(),
            "report": r.report,
        }
        for r in db.scalars(select(EvalRun).where(EvalRun.candidate_id == candidate_id)).all()
    ]
    out["approvals"] = [
        {"reviewer": a.reviewer, "decision": a.decision, "comment": a.comment}
        for a in db.scalars(select(Approval).where(Approval.candidate_id == candidate_id)).all()
    ]
    return out


@app.post("/api/v1/prompts/{name}/candidates/{candidate_id}/evaluate")
def attach_evaluation(
    name: str,
    candidate_id: str,
    report: dict[str, Any],
    actor: Actor = Depends(current_actor),
    db: Session = Depends(get_db),
) -> dict:
    run = service.record_evaluation(db, candidate_id, report)
    return {"eval_run_id": run.id, "gates_passed": run.gates_passed}


@app.post("/api/v1/prompts/{name}/candidates/{candidate_id}/approve")
def approve(
    name: str,
    candidate_id: str,
    body: DecisionIn,
    actor: Actor = Depends(current_actor),
    db: Session = Depends(get_db),
    store: FileLabelStore = Depends(get_store),
) -> dict:
    cand = service.decide(
        db,
        store,
        candidate_id,
        reviewer=actor.id,
        role=actor.role,
        decision=body.decision,
        comment=body.comment,
    )
    return _candidate_out(cand)


@app.post("/api/v1/prompts/{name}/candidates/{candidate_id}/canary-result")
def canary_result(
    name: str,
    candidate_id: str,
    body: CanaryIn,
    actor: Actor = Depends(current_actor),
    db: Session = Depends(get_db),
) -> dict:
    return _candidate_out(
        service.record_canary(db, candidate_id, passed=body.passed, role=actor.role)
    )


@app.post("/api/v1/prompts/{name}/candidates/{candidate_id}/promote")
def promote(
    name: str,
    candidate_id: str,
    body: LabelIn,
    actor: Actor = Depends(current_actor),
    db: Session = Depends(get_db),
    store: FileLabelStore = Depends(get_store),
) -> dict:
    audit = service.promote(
        db, store, candidate_id, label=body.label, actor=actor.id, role=actor.role
    )
    return {
        "prompt_name": name,
        "label": audit.label,
        "version": audit.version,
        "previous_version": audit.previous_version,
    }


@app.post("/api/v1/prompts/{name}/rollback")
def rollback(
    name: str,
    body: LabelIn,
    actor: Actor = Depends(current_actor),
    db: Session = Depends(get_db),
    store: FileLabelStore = Depends(get_store),
) -> dict:
    audit = service.rollback(db, store, name, label=body.label, actor=actor.id, role=actor.role)
    return {
        "prompt_name": name,
        "label": audit.label,
        "version": audit.version,
        "previous_version": audit.previous_version,
    }


@app.get("/api/v1/prompts/{name}/compare")
def compare(name: str, a: int, b: int, store: FileLabelStore = Depends(get_store)) -> dict:
    import difflib

    import yaml

    left = yaml.safe_dump(store.read(name, a), sort_keys=False).splitlines()
    right = yaml.safe_dump(store.read(name, b), sort_keys=False).splitlines()
    return {"diff": list(difflib.unified_diff(left, right, f"v{a}", f"v{b}", lineterm=""))}


@app.get("/api/v1/prompts/{name}/audit")
def audit(name: str, db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(
        select(PromotionAudit)
        .where(PromotionAudit.prompt_name == name)
        .order_by(PromotionAudit.created_at.desc())
    ).all()
    return [
        {
            "label": r.label,
            "version": r.version,
            "previous_version": r.previous_version,
            "reason": r.reason,
            "actor": r.actor,
            "candidate_id": r.candidate_id,
            "at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@app.get("/api/v1/issues")
def issues(db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(RecurringIssue).order_by(RecurringIssue.detected_at.desc())).all()
    return [
        {
            "issue_id": r.issue_id,
            "label": r.label,
            "prompt_ref": r.prompt_ref,
            "size": r.size,
            "distinct_articles": r.distinct_articles,
            "distinct_reviewers": r.distinct_reviewers,
            "weight": r.weight,
            "status": r.status,
            "root_cause": r.root_cause,
            "examples": r.examples,
        }
        for r in rows
    ]
