"""Team 4's correction classifier (Step 12, handbook §16.2, Team 4 §7).

    POST {CLASSIFIER_URL}/v1/classify   [{"before": "...", "after": "..."}]
    ->  [{"label": "factual_error", "confidence": 0.81, "model_version": "3"}]

It guesses WHAT KIND of correction the human made (factual_error, style, ...). We use it to
pre-select tags in the feedback form; the journalist confirms or changes them.

Rule from both handbooks: 500 ms max. Down, slow or a strange answer -> no tags, never an error.
"""

import logging

import httpx

from app.config import get_settings

log = logging.getLogger("app.classifier")

TAGS = {"factual_error", "missing_info", "style", "grammar", "structure", "tone", "other"}


async def suggest_tags(before: str | None, after: str | None,
                       client: httpx.AsyncClient | None = None) -> list[dict]:
    """[{label, confidence, model_version}] or [] (no edit, classifier off, down or too slow)."""
    if not before or not after or before.strip() == after.strip():
        return []  # the human changed nothing: nothing to classify
    s = get_settings()
    if not s.classifier_url:
        return []
    try:
        async with (client or httpx.AsyncClient(timeout=s.classifier_timeout_seconds)) as http:
            r = await http.post(f"{s.classifier_url.rstrip('/')}/v1/classify",
                                json=[{"before": before, "after": after}],
                                timeout=s.classifier_timeout_seconds)
            r.raise_for_status()
            return [{"label": p["label"], "confidence": float(p["confidence"]),
                     "model_version": str(p.get("model_version", ""))}
                    for p in r.json() if p.get("label") in TAGS]
    except Exception as e:  # noqa: BLE001  (timeout, refused, 5xx, bad JSON: all = no tags)
        log.info("classifier unavailable, no auto tags", extra={"error": type(e).__name__})
        return []
