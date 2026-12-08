from __future__ import annotations

from ingest import late_event


def test_late_feedback_id_is_deterministic_and_doc_scoped() -> None:
    first = late_event.late_feedback_id_for("doc-a")
    assert first == late_event.late_feedback_id_for("doc-a")
    assert first != late_event.late_feedback_id_for("doc-b")
    assert len(first) == 32


def test_dry_run_publishes_nothing(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        late_event,
        "article_payloads",
        lambda *args, **kwargs: [{"doc_id": "doc-a", "content": "original body"}],
    )
    monkeypatch.setattr(
        late_event, "build_publisher", lambda settings: (_ for _ in ()).throw(AssertionError)
    )
    assert late_event.main(["--dry-run"]) == 0
    output = capsys.readouterr().out
    assert "late-event: dry-run" in output
    assert "doc-a" in output


def test_no_article_returns_non_zero(monkeypatch, capsys) -> None:
    monkeypatch.setattr(late_event, "article_payloads", lambda *args, **kwargs: [])
    assert late_event.main(["--dry-run"]) == 1
    assert "no ingested article" in capsys.readouterr().out
