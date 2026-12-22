"""Shared detector contract and honest unavailable results."""

from __future__ import annotations

from typing import Any, Dict, Optional, Protocol

from config import DETECTOR_DISCLAIMER


class Detector(Protocol):
    provider: str

    def is_available(self) -> bool: ...

    def analyze_bytes(self, data: bytes) -> Dict[str, Any]: ...


def confidence_band(ai_probability: float) -> str:
    distance = abs(float(ai_probability) - 0.5)
    if distance >= 0.35:
        return "high"
    if distance >= 0.20:
        return "moderate"
    return "low"


def unavailable_result(
    reason: str,
    *,
    provider: str = "disabled",
    configured: bool = False,
    model_name: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "available": False,
        "configured": configured,
        "provider": provider,
        "model_name": model_name,
        "prediction": None,
        "ai_probability": None,
        "fake_probability": None,
        "confidence_band": None,
        "disclaimer": DETECTOR_DISCLAIMER,
        "reason": reason,
        "agreement": "unavailable",
    }


def scored_result(
    *,
    provider: str,
    model_name: str,
    ai_probability: float,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    probability = max(0.0, min(1.0, float(ai_probability)))
    band = confidence_band(probability)
    if probability >= 0.5:
        prediction = "ai"
    else:
        prediction = "human"
    payload = {
        "available": True,
        "configured": True,
        "provider": provider,
        "model_name": model_name,
        "prediction": prediction,
        "ai_probability": round(probability, 4),
        "fake_probability": round(probability, 4),
        "confidence_band": band,
        "disclaimer": DETECTOR_DISCLAIMER,
        "reason": None,
        "agreement": "single_model",
    }
    if extra:
        payload.update(extra)
    return payload
