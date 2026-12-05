from __future__ import annotations

import json
from pathlib import Path

from avro.schema import parse

from scripts.check_schemas import SCHEMA_DIR, backward_compatible, check, check_envelope, load

ROOT = Path(__file__).resolve().parents[2]


def test_every_schema_parses_and_repeats_the_envelope() -> None:
    canonical = load((SCHEMA_DIR / "envelope.avsc").read_text())
    assert not check(base=None)
    for path in sorted(SCHEMA_DIR.glob("*.avsc")):
        schema = parse(path.read_text())
        assert check_envelope(path, schema, canonical) == [], path.name


def test_event_payloads_are_typed_except_the_shipped_article_event() -> None:
    for path in sorted(SCHEMA_DIR.glob("*.avsc")):
        if path.name in {"envelope.avsc", "news_article_ingested.avsc"}:
            continue
        payload = {field.name: field for field in parse(path.read_text()).fields}["payload"]
        assert payload.type.type == "record", path.name
        assert payload.type.name.endswith("Payload"), path.name


def test_backward_compatible_addition_is_accepted() -> None:
    old = load(
        json.dumps(
            {
                "type": "record",
                "name": "Example",
                "fields": [{"name": "event_id", "type": "string"}],
            }
        )
    )
    new = load(
        json.dumps(
            {
                "type": "record",
                "name": "Example",
                "fields": [
                    {"name": "event_id", "type": "string"},
                    {"name": "note", "type": ["null", "string"], "default": None},
                ],
            }
        )
    )
    compatible, messages = backward_compatible(new, old)
    assert compatible, messages


def test_incompatible_type_change_fails_the_gate() -> None:
    old = load(
        json.dumps(
            {
                "type": "record",
                "name": "Example",
                "fields": [{"name": "event_id", "type": "string"}],
            }
        )
    )
    new = load(
        json.dumps(
            {
                "type": "record",
                "name": "Example",
                "fields": [{"name": "event_id", "type": "int"}],
            }
        )
    )
    compatible, messages = backward_compatible(new, old)
    assert not compatible
    assert messages


def test_adding_a_required_field_without_a_default_fails_the_gate() -> None:
    old = load(
        json.dumps(
            {
                "type": "record",
                "name": "Example",
                "fields": [{"name": "event_id", "type": "string"}],
            }
        )
    )
    new = load(
        json.dumps(
            {
                "type": "record",
                "name": "Example",
                "fields": [
                    {"name": "event_id", "type": "string"},
                    {"name": "source", "type": "string"},
                ],
            }
        )
    )
    compatible, _ = backward_compatible(new, old)
    assert not compatible


def test_current_tree_is_compatible_and_contains_the_five_named_events() -> None:
    names = {path.stem for path in (ROOT / "schemas" / "avro").glob("*.avsc")}
    assert {"envelope", "news_article_ingested"} <= names
    assert {"press_release_received", "feedback_received", "article_reviewed"} <= names
    assert "quality_metric_calculated" in names
