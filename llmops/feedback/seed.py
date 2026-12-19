"""Seed feedback for LLMOPS-AC3: 10 "wrong count" corrections over 4 articles by 2 reviewers.

Each event is a real feedback.received payload (the AI application's schema). The numbers in
the AI draft differ from the published text, so the issue detector flags them as numbers
corrections. reviewer_id values are `seed-reviewer-a/b`: clearly not real journalists, and not
`seed` (which the detector excludes as data-platform demo labels).

    make seed-feedback              # straight into the corrections table (no Kafka needed)
    make seed-feedback TO=kafka     # publish to feedback.received, then `make feedback`
"""

from __future__ import annotations

import uuid

from shared.events import event_id, now_ms

PROMPT_REF = "article-writer:1"

# (article, AI draft sentence, human-corrected sentence)
PAIRS = [
    (
        "seed-art-1",
        "The line adds 6 stops and cost EUR 184 million.",
        "The line adds 5 stops and cost EUR 148 million.",
    ),
    ("seed-art-1", "Trams will run every 10 minutes.", "Trams will run every 8 minutes."),
    (
        "seed-art-1",
        "It should carry 12,000 passengers a day.",
        "It should carry 21,000 passengers a day.",
    ),
    ("seed-art-2", "The wing has 24 beds.", "The wing has 42 beds."),
    ("seed-art-2", "It employs 180 staff.", "It employs 118 staff."),
    (
        "seed-art-3",
        "The town planted 15,200 trees in 2026.",
        "The town planted 12,500 trees in 2026.",
    ),
    ("seed-art-3", "Volunteers came from 41 schools.", "Volunteers came from 14 schools."),
    (
        "seed-art-4",
        "Revenue rose 5.7% to EUR 2.4 billion.",
        "Revenue rose 7.5% to EUR 2.4 billion.",
    ),
    ("seed-art-4", "The company will create 6,000 jobs.", "The company will create 600 jobs."),
    ("seed-art-4", "It will open 4 new warehouses.", "It will open 3 new warehouses."),
]
REVIEWERS = ("seed-reviewer-a", "seed-reviewer-b")


def events(now: int | None = None) -> list[dict]:
    now = now or now_ms()
    out = []
    for i, (article, before, after) in enumerate(PAIRS):
        feedback_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"llmops-seed-{i}"))
        stamp = now - (len(PAIRS) - i) * 3_600_000  # one per hour, all inside the window
        payload = {
            "feedback_id": feedback_id,
            "article_id": article,
            "doc_id": article,
            "created_at": stamp,
            "correction_type": "factual_error",
            "original_text": before,
            "corrected_text": after,
            "comment": "seeded for LLMOPS-AC3 (not a real review)",
            "reviewer_id": REVIEWERS[i % 2],
            "execution_id": None,
            "rating": 2,
            "correction_tags": ["factual_error"],
            "auto_tags": [],
            "edited_text": after,
            "prompt_version": PROMPT_REF,
        }
        out.append(
            {
                "event_id": event_id("feedback.received", feedback_id),
                "event_type": "feedback.received",
                "event_time": stamp,
                "ingested_at": now,
                "source": "llmops-seed",
                "schema_version": 1,
                "payload": payload,
            }
        )
    return out
