"""Recurring issue detection (handbook §12.5).

v1 groups corrections by (label, prompt version) in a time window. A group becomes a recurring
issue only when it is big and broad enough that one picky reviewer cannot cause it:

    corrections >= 8   AND   distinct articles >= 3   AND   distinct reviewers >= 2

Only labels with weight >= 0.6 count (a human tag or a confident classifier tag).
Embedding + HDBSCAN clustering inside a label is the planned upgrade (PROGRESS.md).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from feedback.diff import changes_numbers, corrections

MIN_SIZE = 8
MIN_ARTICLES = 3
MIN_REVIEWERS = 2
MIN_WEIGHT = 0.6
EXCLUDED_REVIEWERS = {"seed"}  # data-platform demo labels: not human judgements


@dataclass
class Issue:
    issue_id: str
    label: str
    prompt_ref: str | None
    size: int
    distinct_articles: int
    distinct_reviewers: int
    weight: float
    feedback_ids: list[str] = field(default_factory=list)
    examples: list[dict] = field(default_factory=list)
    numbers_share: float = 0.0


def issue_id(label: str, prompt_ref: str | None, window_end_ms: int) -> str:
    day = window_end_ms // 86_400_000
    raw = f"{label}:{prompt_ref}:{day}"
    return f"C-{label}-{hashlib.sha256(raw.encode()).hexdigest()[:6]}"


def detect(
    rows: list[dict],
    *,
    window_end_ms: int,
    window_days: int = 14,
    min_size: int = MIN_SIZE,
    min_articles: int = MIN_ARTICLES,
    min_reviewers: int = MIN_REVIEWERS,
    excluded_reviewers: set[str] = EXCLUDED_REVIEWERS,
) -> list[Issue]:
    """rows: dicts with feedback_id, article_id, reviewer_id, prompt_ref, labels, before,
    after, created_at_ms (the corrections table)."""
    start = window_end_ms - window_days * 86_400_000
    groups: dict[tuple[str, str | None], list[dict]] = {}
    for r in rows:
        if not (start <= r["created_at_ms"] <= window_end_ms):
            continue
        if (r.get("reviewer_id") or "") in excluded_reviewers:
            continue
        for label, weight in (r.get("labels") or {}).items():
            if weight >= MIN_WEIGHT and label != "other":
                groups.setdefault((label, r.get("prompt_ref")), []).append({**r, "_w": weight})

    issues = []
    for (label, prompt_ref), members in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        articles = {m.get("article_id") for m in members if m.get("article_id")}
        reviewers = {m.get("reviewer_id") for m in members if m.get("reviewer_id")}
        if len(members) < min_size or len(articles) < min_articles:
            continue
        if len(reviewers) < min_reviewers:
            continue
        examples, with_numbers = [], 0
        for m in members:
            changed = changes_numbers(m.get("before") or "", m.get("after") or "")
            with_numbers += changed
            if len(examples) < 5:
                diffs = corrections(m.get("before") or "", m.get("after") or "")
                examples.append(
                    {"feedback_id": m["feedback_id"], "numbers_changed": changed, "diff": diffs[:3]}
                )
        issues.append(
            Issue(
                issue_id=issue_id(label, prompt_ref, window_end_ms),
                label=label,
                prompt_ref=prompt_ref,
                size=len(members),
                distinct_articles=len(articles),
                distinct_reviewers=len(reviewers),
                weight=round(sum(m["_w"] for m in members), 3),
                feedback_ids=[m["feedback_id"] for m in members],
                examples=examples,
                numbers_share=round(with_numbers / len(members), 3),
            )
        )
    return issues
