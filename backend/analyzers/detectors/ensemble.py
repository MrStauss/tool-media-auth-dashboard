"""Run multiple detector models and keep each result visible."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from analyzers.detectors.base import unavailable_result
from config import DETECTOR_DISCLAIMER, DETECTOR_FAKE_THRESHOLD


class EnsembleDetector:
    provider = "ensemble"

    def __init__(self, detectors: List[Any]):
        self.detectors = detectors

    def is_available(self) -> bool:
        return any(getattr(detector, "is_available", lambda: False)() for detector in self.detectors)

    def analyze_bytes(self, data: bytes) -> Dict[str, Any]:
        results = [detector.analyze_bytes(data) for detector in self.detectors]
        return summarize_model_results(results)

    async def analyze_bytes_async(self, data: bytes) -> Dict[str, Any]:
        results = []
        for detector in self.detectors:
            async_analyze = getattr(detector, "analyze_bytes_async", None)
            if callable(async_analyze):
                results.append(await async_analyze(data))
            else:
                results.append(detector.analyze_bytes(data))
        return summarize_model_results(results)


def model_entry(result: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "provider": result.get("provider"),
        "model_name": result.get("model_name"),
        "available": bool(result.get("available")),
        "ai_probability": result.get("ai_probability", result.get("fake_probability")),
        "confidence_band": result.get("confidence_band"),
        "error": None if result.get("available") else result.get("reason"),
        "disclaimer": result.get("disclaimer") or DETECTOR_DISCLAIMER,
    }


def _score_of(item: Dict[str, Any]) -> Optional[float]:
    value = item.get("ai_probability", item.get("fake_probability"))
    if isinstance(value, (int, float)):
        return float(value)
    return None


def model_agreement(models: List[Dict[str, Any]], threshold: float = DETECTOR_FAKE_THRESHOLD) -> str:
    scored = [
        item
        for item in models
        if item.get("available") and _score_of(item) is not None
    ]
    if not scored:
        return "unavailable"
    if len(scored) == 1:
        return "single_model"
    votes = ["ai" if (_score_of(item) or 0.0) >= threshold else "human" for item in scored]
    if all(vote == "ai" for vote in votes):
        return "agree_ai"
    if all(vote == "human" for vote in votes):
        return "agree_human"
    return "disagree"


def summarize_model_results(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    models = [model_entry(item) for item in results]
    available = [item for item in results if item.get("available") and _score_of(item) is not None]
    agreement = model_agreement(models)
    if not available:
        reason = next((item.get("reason") for item in results if item.get("reason")), None)
        payload = unavailable_result(
            reason
            or "No configured detector produced a score. No ML score was produced.",
            provider="ensemble" if len(results) > 1 else (results[0].get("provider") if results else "disabled"),
            configured=any(item.get("configured") for item in results),
        )
        payload["models"] = models
        payload["agreement"] = "unavailable"
        return payload

    # Keep each model visible. Use the median available score rather than hiding
    # disagreement behind a single blended or max number.
    scores = sorted(_score_of(item) or 0.0 for item in available)
    mid = len(scores) // 2
    median = scores[mid] if len(scores) % 2 else (scores[mid - 1] + scores[mid]) / 2.0
    representative = min(available, key=lambda item: abs((_score_of(item) or 0.0) - median))
    summary = dict(representative)
    summary["ai_probability"] = round(float(median), 4)
    summary["fake_probability"] = round(float(median), 4)
    summary["models"] = models
    summary["agreement"] = agreement
    summary["provider"] = "ensemble" if len(models) > 1 else representative.get("provider")
    if len(models) > 1:
        names = ", ".join(str(item.get("model_name") or item.get("provider")) for item in models)
        summary["model_name"] = names
        summary["reason"] = None
        if agreement == "disagree":
            summary["prediction"] = "disagree"
    return summary
