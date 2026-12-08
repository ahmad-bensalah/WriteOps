from __future__ import annotations

from observability.exporter import age_seconds, lag_total, render, snapshot_total_records


def test_age_uses_the_newest_event_timestamp():
    assert age_seconds(1_000.0, 900_000) == 100.0
    assert age_seconds(1_000.0, None) == float("inf")


def test_lag_sums_only_positive_differences():
    committed = {"t:0": 10, "t:1": 20}
    high = {"t:0": 15, "t:1": 20}
    assert lag_total(committed, high) == 5
    assert lag_total(committed, {"t:0": 5, "t:1": 0}) == 0


def test_snapshot_total_records_reads_the_current_snapshot():
    metadata = {
        "current-snapshot-id": 2,
        "snapshots": [
            {"snapshot-id": 1, "summary": {"total-records": "3"}},
            {"snapshot-id": 2, "summary": {"total-records": "14"}},
        ],
    }
    assert snapshot_total_records(metadata) == 14


def test_snapshot_total_records_returns_none_without_a_match():
    assert snapshot_total_records({"current-snapshot-id": 9, "snapshots": []}) is None


def test_render_emits_prometheus_text_with_labels():
    text = render(
        {
            'writeops_gold_rows{table="llm_eval_set"}': 6,
            "writeops_ingest_freshness_seconds": 42.5,
        }
    )
    assert 'writeops_gold_rows{table="llm_eval_set"} 6' in text
    assert "writeops_ingest_freshness_seconds 42.5" in text
    assert text.endswith("\n")
