"""Candidate validation (lifecycle step Draft -> Validated). Pure functions, no services.

A candidate is checked against its baseline (the version `production` points to):
  - same variables: the agent fills exactly the baseline's variables
  - every {{variable}} used is declared, every declared one is used
  - every {{skill:x}} exists and is listed in `includes`
  - the prompt-injection guard is not dropped
  - no secret-like strings (the generator's output is untrusted)
  - not more than 1.5x the baseline length (cost gate G4 is checked later, this stops runaway text)
"""

from __future__ import annotations

import re
from collections.abc import Callable

from registry.labels import VAR

SECRET = re.compile(
    r"(sk-[A-Za-z0-9]{16,}|gsk_[A-Za-z0-9]{16,}|nvapi-[A-Za-z0-9_-]{16,}|pk-lf-[a-z0-9-]{8,}"
    r"|sk-lf-[a-z0-9-]{8,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----)"
)
INJECTION_GUARD = "skill:prompt-injection-guard"
MAX_GROWTH = 1.5


def _text(content: dict) -> str:
    return "\n".join(m.get("content", "") for m in content.get("messages") or [])


def _refs(content: dict) -> tuple[set[str], set[str]]:
    refs = set(VAR.findall(_text(content)))
    skills = {r for r in refs if r.startswith("skill:")}
    return refs - skills, skills


def lint(
    candidate: dict,
    baseline: dict | None,
    *,
    name: str,
    skill_exists: Callable[[str], bool],
) -> list[str]:
    problems: list[str] = []
    if candidate.get("name") != name:
        problems.append(f"name is {candidate.get('name')!r}, expected {name!r}")
    messages = candidate.get("messages") or []
    if not messages:
        problems.append("no messages")
    for i, m in enumerate(messages):
        if m.get("role") not in {"system", "user", "assistant"}:
            problems.append(f"message {i}: role {m.get('role')!r}")
        if not (m.get("content") or "").strip():
            problems.append(f"message {i}: empty content")

    used, skills = _refs(candidate)
    declared = set(candidate.get("variables") or [])
    if used - declared:
        problems.append(f"undeclared variables used: {sorted(used - declared)}")
    if declared - used:
        problems.append(f"declared variables never used: {sorted(declared - used)}")
    includes = set(candidate.get("includes") or [])
    if skills - includes:
        problems.append(f"skills used but not in includes: {sorted(skills - includes)}")
    for skill in sorted(skills):
        if not skill_exists(skill[6:]):
            problems.append(f"skill file missing: {skill}")

    if SECRET.search(_text(candidate)):
        problems.append("secret-like string in prompt text")

    if baseline is not None:
        base_vars = set(baseline.get("variables") or [])
        if declared != base_vars:
            problems.append(
                f"variables differ from baseline: {sorted(declared)} vs {sorted(base_vars)}"
            )
        _, base_skills = _refs(baseline)
        if INJECTION_GUARD in base_skills and INJECTION_GUARD not in skills:
            problems.append("prompt-injection guard removed")
        base_len, cand_len = len(_text(baseline)), len(_text(candidate))
        if base_len and cand_len > MAX_GROWTH * base_len:
            problems.append(f"prompt grew {cand_len / base_len:.1f}x (max {MAX_GROWTH}x)")
    return problems
