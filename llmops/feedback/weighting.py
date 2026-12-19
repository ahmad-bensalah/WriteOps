"""Turn one feedback.received payload into weighted correction labels (handbook §12.4, §12.6).

    journalist tag (correction_tags)              weight 1.0
    classifier tag (auto_tags, confidence >= 0.7) weight 0.6
    correction_type alone (no tags, e.g. data
    platform seed or older producers)             weight 1.0
A label keeps its highest weight. Unknown labels become `other`.
"""

from __future__ import annotations

TAXONOMY = ("factual_error", "missing_info", "style", "grammar", "structure", "tone", "other")
HUMAN = 1.0
CLASSIFIER = 0.6
CLASSIFIER_MIN_CONFIDENCE = 0.7


def _clean(label: str) -> str:
    return label if label in TAXONOMY else "other"


def weighted_labels(payload: dict) -> dict[str, float]:
    labels: dict[str, float] = {}

    def add(label: str, weight: float) -> None:
        label = _clean(label)
        labels[label] = max(labels.get(label, 0.0), weight)

    for tag in payload.get("correction_tags") or []:
        add(tag, HUMAN)
    for auto in payload.get("auto_tags") or []:
        if float(auto.get("confidence", 0)) >= CLASSIFIER_MIN_CONFIDENCE:
            add(auto.get("label", "other"), CLASSIFIER)
    if not labels and payload.get("correction_type"):
        add(payload["correction_type"], HUMAN)
    return labels
