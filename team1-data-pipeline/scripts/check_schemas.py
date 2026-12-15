#!/usr/bin/env python3
"""Validate Avro contracts and enforce BACKWARD compatibility against a git revision.

Every event schema must repeat the canonical envelope fields from envelope.avsc. A schema that
breaks backward compatibility with the same file at --base is rejected. Set
SCHEMA_COMPAT_ALLOW_BREAK=1 only for a deliberate, reviewed contract change.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from avro.compatibility import ReaderWriterCompatibilityChecker, SchemaCompatibilityType
from avro.schema import Schema, parse

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = ROOT / "schemas" / "avro"
ENVELOPE_FILE = SCHEMA_DIR / "envelope.avsc"


def load(text: str) -> Schema:
    return parse(text)


def envelope_signature(schema: Schema) -> list[tuple[str, str, bool, str]]:
    fields = list(schema.fields)[:6]
    return [(f.name, str(f.type), f.has_default, json.dumps(f.default)) for f in fields]


def check_envelope(path: Path, schema: Schema, canonical: Schema) -> list[str]:
    if path.name == ENVELOPE_FILE.name:
        return []
    if envelope_signature(schema) != envelope_signature(canonical):
        return [
            f"{path.name}: the first six fields must match envelope.avsc "
            f"({[name for name, *_ in envelope_signature(canonical)]})"
        ]
    if "payload" not in [f.name for f in schema.fields]:
        return [f"{path.name}: missing payload field"]
    return []


def backward_compatible(new: Schema, old: Schema) -> tuple[bool, set[str]]:
    """BACKWARD means the new schema can read data written with the old schema."""
    result = ReaderWriterCompatibilityChecker().get_compatibility(new, old)
    return result.compatibility == SchemaCompatibilityType.compatible, result.messages


def git_show(base: str, path: Path) -> str | None:
    relative = path.relative_to(ROOT).as_posix()
    try:
        return subprocess.run(
            ["git", "show", f"{base}:{relative}"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    except subprocess.CalledProcessError:
        return None


def check(base: str | None) -> list[str]:
    errors: list[str] = []
    canonical = load(ENVELOPE_FILE.read_text())

    for path in sorted(SCHEMA_DIR.glob("*.avsc")):
        try:
            schema = load(path.read_text())
        except Exception as exc:  # noqa: BLE001 - report every bad file, not just the first
            errors.append(f"{path.name}: invalid Avro schema: {exc}")
            continue
        errors.extend(check_envelope(path, schema, canonical))

        if base is None:
            continue
        old_text = git_show(base, path)
        if old_text is None:
            continue
        try:
            old = load(old_text)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{path.name}: cannot parse {base} revision: {exc}")
            continue
        compatible, messages = backward_compatible(schema, old)
        if not compatible:
            details = "; ".join(sorted(messages)) or "unknown incompatibility"
            errors.append(f"{path.name}: not BACKWARD compatible with {base}: {details}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="HEAD", help="git revision to compare against")
    parser.add_argument("--no-base", action="store_true", help="only validate schemas")
    args = parser.parse_args(argv)

    if os.environ.get("SCHEMA_COMPAT_ALLOW_BREAK") == "1":
        print("schema-check: compatibility check skipped (SCHEMA_COMPAT_ALLOW_BREAK=1)")
        args.no_base = True

    base = None if args.no_base else args.base
    errors = check(base)
    if errors:
        for error in errors:
            print(f"schema-check: {error}", file=sys.stderr)
        return 1
    count = len(list(SCHEMA_DIR.glob("*.avsc")))
    print(f"schema-check: {count} schemas valid, BACKWARD compatible with {base or 'n/a'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
