"""Step 4 unit checks: the article status machine and helpers (no database)."""

import pytest

from app.problems import Problem
from app.services.articles import edit_ratio, next_status


@pytest.mark.parametrize("current, action, expected", [
    ("QUEUED", "start_generation", "GENERATING"),
    ("GENERATING", "draft_ready", "DRAFT_READY"),
    ("GENERATING", "fail", "FAILED"),
    ("FAILED", "retry", "QUEUED"),
    ("DRAFT_READY", "open", "IN_REVIEW"),
    ("IN_REVIEW", "edit", "IN_REVIEW"),
    ("CHANGES_REQUESTED", "edit", "IN_REVIEW"),
    ("IN_REVIEW", "approve", "APPROVED"),
    ("IN_REVIEW", "request_changes", "CHANGES_REQUESTED"),
    ("APPROVED", "publish", "PUBLISHED"),
])
def test_allowed_moves(current, action, expected):
    assert next_status(current, action) == expected


@pytest.mark.parametrize("current, action", [
    ("DRAFT_READY", "publish"),    # must be approved first
    ("IN_REVIEW", "publish"),
    ("PUBLISHED", "edit"),         # published text is final
    ("APPROVED", "edit"),
    ("QUEUED", "approve"),         # nothing to approve yet
    ("PUBLISHED", "retry"),        # only FAILED can be retried
])
def test_forbidden_moves_are_409(current, action):
    with pytest.raises(Problem) as e:
        next_status(current, action)
    assert e.value.status == 409


def test_edit_ratio():
    assert edit_ratio("same text", "same text") == 0.0
    assert edit_ratio("five solar plants", "four solar plants") > 0
    assert edit_ratio(None, "anything") == 0.0
