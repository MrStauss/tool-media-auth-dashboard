"""Honest four-state verdict engine."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from config import (
    DETECTOR_COMBINED_THRESHOLD,
    DETECTOR_DISCLAIMER,
    DETECTOR_FAKE_THRESHOLD,
    ELA_STRONG_SCORE,
)

VERIFIED_ORIGIN = "Verified Origin"
AI_DISCLOSED = "AI-Generated (Disclosed)"
SUSPICIOUS = "Suspicious / Likely AI"
UNVERIFIED = "Unverified / Inconclusive"

FORBIDDEN_UNKNOWN_LABELS = {"authentic", "AUTHENTIC", "Authenticated"}


def _evidence(*items: Optional[str]) -> List[str]:
    return [item for item in items if item]


def _ai_probability(detector: Dict[str, Any]) -> Optional[float]:
    value = detector.get("ai_probability")
    if value is None:
        value = detector.get("fake_probability")
    if isinstance(value, (int, float)):
        return float(value)
    return None


def decide_verdict(
    *,
    c2pa: Dict[str, Any],
    metadata: Dict[str, Any],
    ela: Dict[str, Any],
    detector: Dict[str, Any],
    mime_type: Optional[str] = None,
) -> Dict[str, Any]:
    evidence: List[str] = []
    ai_disclosure = metadata.get("ai_disclosure") or {}
    c2pa_valid = bool(c2pa.get("exists") and c2pa.get("valid"))
    c2pa_ai = bool(c2pa.get("ai_generated"))
    disclosed_ai = bool(ai_disclosure.get("disclosed") or (c2pa_valid and c2pa_ai))
    ai_prob = _ai_probability(detector)
    detector_available = bool(detector.get("available") and ai_prob is not None)

    if c2pa.get("exists") and not c2pa.get("valid"):
        evidence.append(
            "A C2PA manifest is present, but the signature did not validate. "
            "Unsigned or invalid credentials are not treated as proof of origin."
        )
    elif not c2pa.get("exists"):
        evidence.append("No C2PA Content Credentials were found.")

    if metadata.get("editing_software"):
        software = (metadata.get("exif") or {}).get("software") or "unknown editor"
        evidence.append(
            f"Editing software is listed as {software}. "
            "That records editing history; it does not increase authenticity."
        )

    if metadata.get("metadata_stripped"):
        evidence.append("Camera and software metadata are missing or stripped.")

    # 1. Disclosed AI wins over a generic "verified" reading of a signed file.
    if disclosed_ai:
        if c2pa_valid and c2pa_ai:
            evidence.append(
                "A valid C2PA signature includes an AI-generation claim. "
                "This is labeled as disclosed AI, not as manipulated capture."
            )
        evidence.extend(ai_disclosure.get("reasons") or [])
        if not evidence or evidence[-1].startswith("No C2PA"):
            evidence.append("AI-generation metadata or generator fingerprints were found.")
        if detector_available and ai_prob is not None and ai_prob >= DETECTOR_FAKE_THRESHOLD:
            evidence.append(
                "The ML detector also reported a high AI probability, but disclosed "
                "AI metadata takes precedence over a probabilistic score."
            )
        return _result(AI_DISCLOSED, "high", 15.0, evidence, c2pa, metadata, ela, detector)

    # 2. Valid trusted capture credentials, no AI claim. ML never overrides this.
    if c2pa_valid and c2pa.get("capture_device") and not c2pa_ai:
        issuer = c2pa.get("issuer") or c2pa.get("claim_generator") or "the signing device"
        evidence.append(
            f"A valid C2PA signature from {issuer} confirms capture-device provenance "
            "and does not claim AI generation."
        )
        if detector_available and ai_prob is not None and ai_prob >= DETECTOR_FAKE_THRESHOLD:
            evidence.append(
                "The ML detector reported a high AI probability, but a cryptographically "
                "valid capture signature takes precedence. "
                f"{DETECTOR_DISCLAIMER}."
            )
        return _result(VERIFIED_ORIGIN, "high", 92.0, evidence, c2pa, metadata, ela, detector)

    if c2pa_valid and not c2pa.get("capture_device"):
        evidence.append(
            "C2PA signature validated, but the claim does not confirm a capture device. "
            "Origin is not treated as verified."
        )

    # 3. Strong probabilistic forensic / detector signals.
    strong_signals: List[str] = []
    ela_strong = False
    ela_score = ela.get("ela_score")
    jpeg_like = (mime_type or "").lower() in {"image/jpeg", "image/jpg"}
    if (
        jpeg_like
        and isinstance(ela_score, (int, float))
        and ela_score >= ELA_STRONG_SCORE
        and (ela.get("suspicious_regions") or [])
    ):
        ela_strong = True
        strong_signals.append(
            f"ELA found strong JPEG recompression differences (score {ela_score:.2f}). "
            "ELA is probabilistic and can also rise after ordinary re-saving — verify the source."
        )
    elif ela.get("error"):
        evidence.append(f"ELA could not run: {ela['error']}")
    else:
        evidence.append(
            "ELA did not find a strong recompression signal. "
            "ELA is probabilistic and is not used as proof of authenticity."
        )

    if detector_available and ai_prob is not None:
        band = detector.get("confidence_band") or "low"
        model_name = detector.get("model_name") or "configured model"
        provider = detector.get("provider") or "detector"
        score_text = (
            f"The {provider} detector ({model_name}) reported AI probability "
            f"{ai_prob:.2f} with {band} confidence. {DETECTOR_DISCLAIMER}."
        )
        if ai_prob >= DETECTOR_FAKE_THRESHOLD:
            strong_signals.append(score_text)
        elif ai_prob >= DETECTOR_COMBINED_THRESHOLD and ela_strong:
            strong_signals.append(
                score_text + " Combined with a strong ELA signal, this is treated as suspicious."
            )
        else:
            evidence.append(
                score_text + " This score is weak or borderline, so the image stays inconclusive."
            )
    else:
        evidence.append(
            detector.get("reason")
            or "ML deepfake detection is unavailable, so no detector score was used."
        )

    if strong_signals:
        evidence.extend(strong_signals)
        evidence.append("No valid capture-origin credentials were available to contradict these signals.")
        evidence.append(f"{DETECTOR_DISCLAIMER}. ML and forensic scores can be wrong.")
        confidence = "medium"
        if detector_available and (detector.get("confidence_band") == "high") and ai_prob is not None:
            if ai_prob >= DETECTOR_FAKE_THRESHOLD:
                confidence = "high"
        return _result(SUSPICIOUS, confidence, 28.0, evidence, c2pa, metadata, ela, detector)

    evidence.append(
        "There is no valid origin signature, no disclosed AI metadata, and no strong forensic signal. "
        "Unknown or stripped images are labeled inconclusive, never authentic."
    )
    return _result(UNVERIFIED, "low", 0.0, evidence, c2pa, metadata, ela, detector)


def _result(
    verdict: str,
    confidence: str,
    trust_score: float,
    evidence: List[str],
    c2pa: Dict[str, Any],
    metadata: Dict[str, Any],
    ela: Dict[str, Any],
    detector: Dict[str, Any],
) -> Dict[str, Any]:
    # Deduplicate while preserving order.
    bullets = list(dict.fromkeys(evidence))
    forensic_score = 0.0
    if isinstance(ela.get("ela_score"), (int, float)):
        forensic_score = round(float(ela["ela_score"]) * 100.0, 2)
    metadata_score = 100.0 if c2pa.get("valid") else (30.0 if not metadata.get("metadata_stripped") else 0.0)
    return {
        "verdict": verdict,
        "confidence": confidence,
        "trust_score": trust_score,
        "evidence": bullets,
        "why": bullets,
        "metadata_score": metadata_score,
        "forensic_score": forensic_score,
        "details": {
            "c2pa": {
                "exists": c2pa.get("exists"),
                "valid": c2pa.get("valid"),
                "issuer": c2pa.get("issuer"),
                "ai_generated": c2pa.get("ai_generated"),
                "validation_state": c2pa.get("validation_state"),
                "capture_device": c2pa.get("capture_device"),
            },
            "metadata": {
                "camera": " ".join(
                    part
                    for part in [
                        (metadata.get("exif") or {}).get("make"),
                        (metadata.get("exif") or {}).get("model"),
                    ]
                    if part
                )
                or None,
                "software": (metadata.get("exif") or {}).get("software"),
                "c2pa": bool(c2pa.get("exists")),
                "editing_software": metadata.get("editing_software"),
                "stripped": metadata.get("metadata_stripped"),
            },
            "forensic": {
                "ela_score": ela.get("ela_score"),
                "ela_probabilistic": True,
                "detector_available": bool(detector.get("available")),
                "detector_reason": detector.get("reason"),
                "detector_provider": detector.get("provider"),
                "detector_model": detector.get("model_name"),
                "ai_probability": detector.get("ai_probability", detector.get("fake_probability")),
                "confidence_band": detector.get("confidence_band"),
                "disclaimer": detector.get("disclaimer") or DETECTOR_DISCLAIMER,
            },
            "ai_disclosure": metadata.get("ai_disclosure"),
        },
    }
