"""Run multiple detector models and keep each result visible."""

from __future__ import annotations

from typing import Any, Dict, List

from analyzers.detectors.base import unavailable_result
from config import DETECTOR_DISCLAIMER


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


def summarize_model_results(results: List[Dict[str, Any]]) -> Dict[str, Any]:
    models = [model_entry(item) for item in results]
    available = [item for item in results if item.get("available") and isinstance(item.get("ai_probability", item.get("fake_probability")), (int, float))]
    if not available:
        reason = next((item.get("reason") for item in results if item.get("reason")), None)
        payload = unavailable_result(
            reason
            or "No configured detector produced a score. No ML score was produced.",
            provider="ensemble" if len(results) > 1 else (results[0].get("provider") if results else "disabled"),
            configured=any(item.get("configured") for item in results),
        )
        payload["models"] = models
        return payload

    # Keep the strongest available AI score for verdicting, but never hide the others.
    best = max(
        available,
        key=lambda item: float(item.get("ai_probability", item.get("fake_probability") or 0.0)),
    )
    summary = dict(best)
    summary["models"] = models
    summary["provider"] = "ensemble" if len(models) > 1 else best.get("provider")
    if len(models) > 1:
        names = ", ".join(str(item.get("model_name") or item.get("provider")) for item in models)
        summary["model_name"] = names
        summary["reason"] = None
    return summary
