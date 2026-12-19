"""Paired statistics (handbook §14). Baseline and candidate run on the SAME cases, so we look at
per-case differences: case difficulty cancels out."""

from __future__ import annotations

import numpy as np


def paired_bootstrap_ci(
    baseline: np.ndarray | list[float],
    candidate: np.ndarray | list[float],
    *,
    n: int = 10_000,
    alpha: float = 0.05,
    seed: int = 7,
) -> tuple[float, float, float]:
    """(mean difference, CI low, CI high) of candidate - baseline. Seeded: reproducible."""
    a = np.asarray(baseline, dtype=float)
    b = np.asarray(candidate, dtype=float)
    if a.shape != b.shape:
        raise ValueError(f"paired arrays differ in shape: {a.shape} vs {b.shape}")
    if a.size == 0:
        raise ValueError("no cases")
    diffs = b - a
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, diffs.size, size=(n, diffs.size))
    boot = diffs[idx].mean(axis=1)
    lo, hi = np.quantile(boot, [alpha / 2, 1 - alpha / 2])
    return float(diffs.mean()), float(lo), float(hi)


def p95(values: list[float]) -> float:
    return float(np.percentile(np.asarray(values, dtype=float), 95)) if values else 0.0
