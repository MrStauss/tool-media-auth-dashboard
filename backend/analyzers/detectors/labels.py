"""Parse classifier labels into an AI probability without inventing a score."""

from __future__ import annotations

import re
from typing import Any, Iterable, List, Optional, Sequence, Tuple

AI_LABEL_PATTERNS = (
    r"^ai$",
    r"^artificial$",
    r"^fake$",
    r"^generated$",
    r"^synthetic$",
    r"ai[-_ ]?generated",
    r"ai[-_ ]?image",
    r"deepfake",
    r"diffusion",
    r"gan",
)

HUMAN_LABEL_PATTERNS = (
    r"^hum$",
    r"^human$",
    r"^real$",
    r"^natural$",
    r"^authentic$",
    r"^photo$",
    r"human[-_ ]?made",
    r"real[-_ ]?image",
    r"camera",
)


def _normalize_label(label: Any) -> str:
    return re.sub(r"\s+", " ", str(label or "").strip().lower())


def _matches(label: str, patterns: Sequence[str]) -> bool:
    return any(re.search(pattern, label) for pattern in patterns)


def classification_items(payload: Any) -> List[dict]:
    if isinstance(payload, dict):
        if "error" in payload:
            return []
        for key in ("labels", "results", "output", "predictions"):
            if key in payload:
                return classification_items(payload[key])
        if "label" in payload and "score" in payload:
            return [payload]
        return []
    if isinstance(payload, list):
        if payload and isinstance(payload[0], list):
            return classification_items(payload[0])
        return [item for item in payload if isinstance(item, dict)]
    return []


def ai_probability_from_labels(items: Iterable[dict]) -> Tuple[Optional[float], Optional[str]]:
    parsed: List[Tuple[str, float]] = []
    for item in items:
        label = _normalize_label(item.get("label"))
        try:
            score = float(item.get("score"))
        except (TypeError, ValueError):
            continue
        if not label:
            continue
        parsed.append((label, max(0.0, min(1.0, score))))

    if not parsed:
        return None, "Detector response did not include usable classification labels."

    ai_scores = [score for label, score in parsed if _matches(label, AI_LABEL_PATTERNS)]
    human_scores = [score for label, score in parsed if _matches(label, HUMAN_LABEL_PATTERNS)]

    if ai_scores:
        return max(ai_scores), None
    if human_scores:
        return max(0.0, min(1.0, 1.0 - max(human_scores))), None
    labels = ", ".join(label for label, _ in parsed[:6])
    return None, f"Detector labels could not be mapped to AI vs human classes: {labels}."
