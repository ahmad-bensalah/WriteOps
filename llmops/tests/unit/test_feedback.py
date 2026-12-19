from feedback import consumer, issues, seed
from feedback.diff import changes_numbers, corrections
from feedback.weighting import weighted_labels
from registry.db import Correction
from shared.events import now_ms
from shared.langfuse_client import FakeScores


def test_weighting_prefers_humans_and_drops_unsure_classifier_tags():
    labels = weighted_labels(
        {
            "correction_tags": ["style"],
            "auto_tags": [
                {"label": "factual_error", "confidence": 0.8, "model_version": "1"},
                {"label": "tone", "confidence": 0.5, "model_version": "1"},
            ],
        }
    )
    assert labels == {"style": 1.0, "factual_error": 0.6}


def test_weighting_falls_back_to_correction_type_and_maps_unknown():
    assert weighted_labels({"correction_type": "factual_error"}) == {"factual_error": 1.0}
    assert weighted_labels({"correction_tags": ["made-up"]}) == {"other": 1.0}


def test_sentence_diff_and_number_change():
    found = corrections("It has 6 stops. It is new.", "It has 5 stops. It is new.")
    assert found == [{"op": "replace", "before": "It has 6 stops.", "after": "It has 5 stops."}]
    assert changes_numbers("6 stops", "5 stops")
    assert not changes_numbers("6 stops", "six stops 6")


def rows_from_seed():
    out = []
    for ev in seed.events():
        p = ev["payload"]
        out.append(
            {
                "feedback_id": p["feedback_id"],
                "article_id": p["article_id"],
                "reviewer_id": p["reviewer_id"],
                "prompt_ref": p["prompt_version"],
                "labels": weighted_labels(p),
                "before": p["original_text"],
                "after": p["corrected_text"],
                "created_at_ms": p["created_at"],
            }
        )
    return out


def test_seed_produces_one_recurring_issue():
    """LLMOPS-AC3: 10 wrong-count corrections, 4 articles, 2 reviewers -> one issue."""
    found = issues.detect(rows_from_seed(), window_end_ms=now_ms())
    assert len(found) == 1
    issue = found[0]
    assert (issue.label, issue.size, issue.distinct_articles, issue.distinct_reviewers) == (
        "factual_error",
        10,
        4,
        2,
    )
    assert issue.prompt_ref == "article-writer:1"
    assert issue.numbers_share == 1.0


def test_one_reviewer_cannot_create_an_issue():
    rows = [{**r, "reviewer_id": "only-one"} for r in rows_from_seed()]
    assert issues.detect(rows, window_end_ms=now_ms()) == []


def test_data_platform_seed_labels_are_ignored():
    rows = [{**r, "reviewer_id": "seed"} for r in rows_from_seed()]
    assert issues.detect(rows, window_end_ms=now_ms()) == []


def test_old_corrections_fall_out_of_the_window():
    rows = rows_from_seed()
    assert issues.detect(rows, window_end_ms=now_ms() + 30 * 86_400_000) == []


def test_issue_id_is_stable_within_a_day():
    a = issues.issue_id("factual_error", "article-writer:1", 1_700_000_000_000)
    assert a == issues.issue_id("factual_error", "article-writer:1", 1_700_000_000_001)


def test_consumer_is_idempotent_and_scores_the_trace(db):
    scores = FakeScores()
    event = seed.events()[0]
    event["payload"]["execution_id"] = "exec-1"
    assert consumer.handle(event, db, scores) is True
    assert consumer.handle(event, db, scores) is False
    assert db.get(Correction, event["payload"]["feedback_id"]).labels == {"factual_error": 1.0}
    assert scores.sent == [("exec-1", "journalist_rating", 2.0, "factual_error")]


def test_consumer_sends_no_score_without_execution_id(db):
    scores = FakeScores()
    consumer.handle(seed.events()[1], db, scores)
    assert scores.sent == []
