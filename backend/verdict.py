"""Honest four-state verdict engine."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from config import (
    DETECTOR_DISCLAIMER,
    DETECTOR_FAKE_THRESHOLD,
    VIDEO_HIGH_SCORE_MIN_FRAMES,
    VIDEO_HIGH_SCORE_MIN_RATIO,
)

VERIFIED_ORIGIN = "Verified Origin"
AI_DISCLOSED = "AI-Generated (Disclosed)"
SUSPICIOUS = "Suspicious / Likely AI"
UNVERIFIED = "Unverified / Inconclusive"

FORBIDDEN_UNKNOWN_LABELS = {"authentic", "AUTHENTIC", "Authenticated"}

PHYSICAL_NOTE = (
    "World-model and geometry checks are not configured. "
    "Physical consistency analysis is planned for Phase 3B."
)
AUDIO_NOTE = (
    "Speech and AV-sync checks are not configured. "
    "Audio analysis is planned for Phase 3B."
)
ELA_CONTEXT_NOTE = (
    "ELA is compression/re-save context only. Social-media recompression and ordinary "
    "JPEG edits often raise ELA, so ELA anomalies never prove AI generation and never "
    "push a verdict to Suspicious / Likely AI by themselves."
)


def _evidence(*items: Optional[str]) -> List[str]:
    return [item for item in items if item]


def _ai_probability(detector: Dict[str, Any]) -> Optional[float]:
    value = detector.get("ai_probability")
    if value is None:
        value = detector.get("fake_probability")
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _track(
    *,
    status: str,
    summary: str,
    signals: Optional[List[str]] = None,
    **extra: Any,
) -> Dict[str, Any]:
    payload = {
        "status": status,
        "summary": summary,
        "signals": signals or [],
    }
    payload.update(extra)
    return payload


def _not_configured_tracks() -> Dict[str, Any]:
    return {
        "physical_consistency": _track(
            status="not_configured",
            summary=PHYSICAL_NOTE,
            note=PHYSICAL_NOTE,
        ),
        "audio": _track(
            status="not_configured",
            summary=AUDIO_NOTE,
            note=AUDIO_NOTE,
        ),
    }


def _provenance_track(
    c2pa: Dict[str, Any],
    metadata: Dict[str, Any],
    disclosed_ai: bool,
    c2pa_valid: bool,
    c2pa_ai: bool,
) -> Dict[str, Any]:
    signals: List[str] = []
    if c2pa.get("exists") and not c2pa.get("valid"):
        signals.append("C2PA manifest present but signature did not validate.")
    elif not c2pa.get("exists"):
        signals.append("No C2PA Content Credentials were found.")
    if metadata.get("metadata_stripped"):
        signals.append("Camera and software metadata are missing or stripped.")
    disclosure = metadata.get("ai_disclosure") or {}
    signals.extend(disclosure.get("reasons") or [])

    if disclosed_ai:
        return _track(
            status="disclosed_ai",
            summary="The file discloses AI generation through C2PA, IPTC, or generator metadata.",
            signals=signals,
            c2pa_valid=c2pa_valid,
            c2pa_ai=c2pa_ai,
        )
    if c2pa_valid and c2pa.get("capture_device") and not c2pa_ai:
        issuer = c2pa.get("issuer") or c2pa.get("claim_generator") or "the signing device"
        return _track(
            status="verified_origin",
            summary=f"A valid C2PA signature from {issuer} confirms capture-device provenance.",
            signals=signals,
            c2pa_valid=True,
            capture_device=True,
        )
    if c2pa.get("exists"):
        return _track(
            status="inconclusive",
            summary="C2PA credentials were present but did not confirm a trusted capture origin.",
            signals=signals,
            c2pa_valid=c2pa_valid,
        )
    return _track(
        status="missing",
        summary="No cryptographic origin credentials were found.",
        signals=signals,
        c2pa_valid=False,
    )


def _ela_context(ela: Dict[str, Any], mime_type: Optional[str]) -> Dict[str, Any]:
    score = ela.get("ela_score")
    jpeg_like = (mime_type or "").lower() in {"image/jpeg", "image/jpg", ""}
    elevated = isinstance(score, (int, float)) and float(score) >= 0.45 and bool(ela.get("suspicious_regions") or jpeg_like)
    if ela.get("error"):
        summary = f"ELA could not run: {ela['error']}"
        status = "unavailable"
    elif isinstance(score, (int, float)):
        summary = (
            f"ELA recompression score {float(score):.2f}. {ELA_CONTEXT_NOTE}"
        )
        status = "elevated_compression" if elevated or float(score) >= 0.45 else "compression_context"
    else:
        summary = ELA_CONTEXT_NOTE
        status = "compression_context"
    return {
        "status": status,
        "ela_score": score if isinstance(score, (int, float)) else None,
        "summary": summary,
        "supporting_only": True,
        "note": ELA_CONTEXT_NOTE,
    }


def _frequency_context(frequency: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    payload = dict(frequency or {})
    if not payload:
        return {
            "available": False,
            "high_freq_ratio": None,
            "spectral_peak_score": None,
            "flag": False,
            "note": "FFT frequency analysis was not run.",
            "supporting_only": True,
        }
    payload.setdefault("supporting_only", True)
    return payload


def video_ml_persistent(video: Optional[Dict[str, Any]], threshold: float = DETECTOR_FAKE_THRESHOLD) -> bool:
    if not video:
        return False
    sampled = int(video.get("frames_sampled") or 0)
    if sampled < 2:
        return False
    median = video.get("median_ai_probability")
    high = video.get("high_score_frames") or {}
    count = int(high.get("count") or 0)
    ratio = float(high.get("ratio") or 0.0)
    if isinstance(median, (int, float)) and float(median) >= threshold:
        return True
    if count >= VIDEO_HIGH_SCORE_MIN_FRAMES or ratio >= VIDEO_HIGH_SCORE_MIN_RATIO:
        # A single spiked frame can exceed 40% only when very few frames were sampled.
        # Require at least two high frames so one false-positive frame cannot escalate.
        return count >= VIDEO_HIGH_SCORE_MIN_FRAMES
    return False


def video_single_frame_spike(video: Optional[Dict[str, Any]], threshold: float = DETECTOR_FAKE_THRESHOLD) -> bool:
    if not video:
        return False
    high = video.get("high_score_frames") or {}
    count = int(high.get("count") or 0)
    sampled = int(video.get("frames_sampled") or 0)
    return sampled >= 2 and count == 1 and not video_ml_persistent(video, threshold)


def decide_verdict(
    *,
    c2pa: Dict[str, Any],
    metadata: Dict[str, Any],
    ela: Dict[str, Any],
    detector: Dict[str, Any],
    mime_type: Optional[str] = None,
    frequency: Optional[Dict[str, Any]] = None,
    video: Optional[Dict[str, Any]] = None,
    media_type: Optional[str] = None,
) -> Dict[str, Any]:
    evidence: List[str] = []
    ai_disclosure = metadata.get("ai_disclosure") or {}
    c2pa_valid = bool(c2pa.get("exists") and c2pa.get("valid"))
    c2pa_ai = bool(c2pa.get("ai_generated"))
    disclosed_ai = bool(ai_disclosure.get("disclosed") or (c2pa_valid and c2pa_ai))
    ai_prob = _ai_probability(detector)
    detector_available = bool(detector.get("available") and ai_prob is not None)
    agreement = detector.get("agreement") or (
        "unavailable" if not detector_available else "single_model"
    )
    is_video = (media_type or "").lower() == "video" or bool(video)
    ela_info = _ela_context(ela, mime_type)
    fft_info = _frequency_context(frequency)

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

    provenance = _provenance_track(c2pa, metadata, disclosed_ai, c2pa_valid, c2pa_ai)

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
        return _result(
            AI_DISCLOSED,
            "high",
            evidence,
            c2pa,
            metadata,
            ela,
            detector,
            provenance=provenance,
            ela_info=ela_info,
            fft_info=fft_info,
            video=video,
            agreement=agreement,
            forensics_status="supporting_context",
            forensics_summary="Provenance already discloses AI generation. Forensic scores cannot override that label.",
        )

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
        return _result(
            VERIFIED_ORIGIN,
            "high",
            evidence,
            c2pa,
            metadata,
            ela,
            detector,
            provenance=provenance,
            ela_info=ela_info,
            fft_info=fft_info,
            video=video,
            agreement=agreement,
            forensics_status="supporting_context",
            forensics_summary="A valid C2PA capture signature takes precedence over ML and forensic scores.",
        )

    if c2pa_valid and not c2pa.get("capture_device"):
        evidence.append(
            "C2PA signature validated, but the claim does not confirm a capture device. "
            "Origin is not treated as verified."
        )

    # 3. Supporting compression / frequency context. Never escalate on these alone.
    evidence.append(ela_info["summary"])
    if fft_info.get("available"):
        evidence.append(
            fft_info.get("note")
            or "FFT frequency metrics are supporting Digital Forensics context, not proof of AI."
        )
    elif fft_info.get("note"):
        evidence.append(str(fft_info["note"]))

    strong_signals: List[str] = []
    forensics_status = "no_strong_signal"
    forensics_summary = "No persistent ML detector signal was strong enough to escalate this file."

    if detector_available and ai_prob is not None:
        band = detector.get("confidence_band") or "low"
        model_name = detector.get("model_name") or "configured model"
        provider = detector.get("provider") or "detector"
        score_text = (
            f"The {provider} detector ({model_name}) reported AI probability "
            f"{ai_prob:.2f} with {band} confidence. {DETECTOR_DISCLAIMER}."
        )
        if agreement == "disagree":
            evidence.append(
                score_text
                + " Configured models disagree, so the disagreement is preserved and the file stays inconclusive."
            )
            forensics_status = "model_disagreement"
            forensics_summary = "Local detectors disagree. Disagreement is shown instead of a blended score."
        elif is_video:
            persistent = video_ml_persistent(video)
            spike = video_single_frame_spike(video)
            high = (video or {}).get("high_score_frames") or {}
            sampled = int((video or {}).get("frames_sampled") or 0)
            median = (video or {}).get("median_ai_probability")
            max_score = (video or {}).get("max_ai_probability")
            median_text = f"{float(median):.2f}" if isinstance(median, (int, float)) else "n/a"
            max_text = f"{float(max_score):.2f}" if isinstance(max_score, (int, float)) else "n/a"
            persist_text = f"Video ML persistence: median {median_text}, max {max_text}"
            persist_text += (
                f", {int(high.get('count') or 0)} of {sampled} sampled frames at or above "
                f"{DETECTOR_FAKE_THRESHOLD:.2f}."
            )
            if persistent:
                strong_signals.append(score_text)
                strong_signals.append(persist_text + " Temporal persistence is required before a video is escalated.")
                forensics_status = "persistent_ml_signal"
                forensics_summary = "Multiple sampled frames stayed above the ML threshold."
            elif spike:
                evidence.append(
                    persist_text
                    + " Only a single sampled frame spiked while the others stayed low, "
                    "so the video stays Unverified / Inconclusive. Inspect that frame."
                )
                forensics_status = "single_frame_spike"
                forensics_summary = "A single sampled frame spiked; temporal persistence was not met."
            else:
                evidence.append(
                    score_text + " " + persist_text + " This score is weak or not persistent, so the video stays inconclusive."
                )
        elif ai_prob >= DETECTOR_FAKE_THRESHOLD:
            strong_signals.append(score_text)
            forensics_status = "ml_signal"
            forensics_summary = "The ML detector reported a high AI probability. This remains probabilistic."
        else:
            evidence.append(
                score_text + " This score is weak or borderline, so the image stays inconclusive."
            )
    else:
        evidence.append(
            detector.get("reason")
            or "ML deepfake detection is unavailable, so no detector score was used."
        )
        forensics_status = "unavailable"
        forensics_summary = "ML detection is unavailable. ELA and FFT stay supporting context only."

    if strong_signals:
        evidence.extend(strong_signals)
        evidence.append("No valid capture-origin credentials were available to contradict these signals.")
        evidence.append(f"{DETECTOR_DISCLAIMER}. ML and forensic scores can be wrong.")
        confidence = "medium"
        if detector_available and (detector.get("confidence_band") == "high") and ai_prob is not None:
            if ai_prob >= DETECTOR_FAKE_THRESHOLD:
                confidence = "high"
        return _result(
            SUSPICIOUS,
            confidence,
            evidence,
            c2pa,
            metadata,
            ela,
            detector,
            provenance=provenance,
            ela_info=ela_info,
            fft_info=fft_info,
            video=video,
            agreement=agreement,
            forensics_status=forensics_status,
            forensics_summary=forensics_summary,
        )

    evidence.append(
        "There is no valid origin signature, no disclosed AI metadata, and no strong forensic signal. "
        "Unknown or stripped images are labeled inconclusive, never authentic."
    )
    return _result(
        UNVERIFIED,
        "low",
        evidence,
        c2pa,
        metadata,
        ela,
        detector,
        provenance=provenance,
        ela_info=ela_info,
        fft_info=fft_info,
        video=video,
        agreement=agreement,
        forensics_status=forensics_status,
        forensics_summary=forensics_summary,
    )


def _result(
    verdict: str,
    confidence: str,
    evidence: List[str],
    c2pa: Dict[str, Any],
    metadata: Dict[str, Any],
    ela: Dict[str, Any],
    detector: Dict[str, Any],
    *,
    provenance: Dict[str, Any],
    ela_info: Dict[str, Any],
    fft_info: Dict[str, Any],
    video: Optional[Dict[str, Any]],
    agreement: str,
    forensics_status: str,
    forensics_summary: str,
) -> Dict[str, Any]:
    bullets = list(dict.fromkeys(evidence))
    forensic_score = 0.0
    if isinstance(ela.get("ela_score"), (int, float)):
        forensic_score = round(float(ela["ela_score"]) * 100.0, 2)
    metadata_score = 100.0 if c2pa.get("valid") else (30.0 if not metadata.get("metadata_stripped") else 0.0)
    tracks = {
        "provenance": provenance,
        "digital_forensics": _track(
            status=forensics_status,
            summary=forensics_summary,
            detector={
                "available": bool(detector.get("available")),
                "ai_probability": detector.get("ai_probability", detector.get("fake_probability")),
                "agreement": agreement,
                "models": detector.get("models") or [],
            },
            ela=ela_info,
            frequency=fft_info,
            video=video,
        ),
        **_not_configured_tracks(),
    }
    return {
        "verdict": verdict,
        "confidence": confidence,
        "trust_score": None,
        "calibrated": False,
        "evidence": bullets,
        "why": bullets,
        "metadata_score": metadata_score,
        "forensic_score": forensic_score,
        "evidence_tracks": tracks,
        "agreement": agreement,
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
                "ela_supporting_only": True,
                "detector_available": bool(detector.get("available")),
                "detector_reason": detector.get("reason"),
                "detector_provider": detector.get("provider"),
                "detector_model": detector.get("model_name"),
                "ai_probability": detector.get("ai_probability", detector.get("fake_probability")),
                "confidence_band": detector.get("confidence_band"),
                "disclaimer": detector.get("disclaimer") or DETECTOR_DISCLAIMER,
                "agreement": agreement,
                "frequency": fft_info,
            },
            "ai_disclosure": metadata.get("ai_disclosure"),
            "evidence_tracks": tracks,
            "calibrated": False,
        },
    }
