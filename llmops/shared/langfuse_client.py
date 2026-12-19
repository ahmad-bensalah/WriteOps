"""Langfuse access: scores on traces, and prompt labels.

Trace ids follow the AI application (ai-application/agent/tracing.py):
    trace_id = Langfuse.create_trace_id(seed=execution_id)
A score sent to the raw execution_id would land on no trace, so always go through
trace_id_for().

SDK: langfuse 5.3.0, the version the AI application locks.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Protocol

from shared.config import Settings


class Scores(Protocol):
    def score(self, execution_id: str, name: str, value: float, comment: str | None) -> None: ...


class LangfuseScores:
    def __init__(self, settings: Settings) -> None:
        from langfuse import Langfuse

        self._cls = Langfuse
        self.lf = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host,
        )

    def trace_id_for(self, execution_id: str) -> str:
        return self._cls.create_trace_id(seed=execution_id)

    def score(self, execution_id: str, name: str, value: float, comment: str | None) -> None:
        self.lf.create_score(
            trace_id=self.trace_id_for(execution_id),
            name=name,
            value=float(value),
            data_type="NUMERIC",
            comment=comment,
            # one score per (trace, name): a replayed feedback event overwrites, never doubles
            score_id=hashlib.sha256(f"{execution_id}:{name}".encode()).hexdigest()[:32],
        )

    def flush(self) -> None:
        self.lf.flush()


@dataclass
class FakeScores:
    sent: list[tuple[str, str, float, str | None]] = field(default_factory=list)

    def score(self, execution_id: str, name: str, value: float, comment: str | None) -> None:
        self.sent.append((execution_id, name, float(value), comment))

    def flush(self) -> None:
        return None


def get_scores(settings: Settings) -> Scores:
    if settings.langfuse_public_key and settings.langfuse_secret_key:
        return LangfuseScores(settings)
    return FakeScores()
