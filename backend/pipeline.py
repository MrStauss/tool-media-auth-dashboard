"""In-memory analysis pipeline used by HTTP uploads and messaging webhooks."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from analyzers.deepfake_detector import Detector, get_detector
from analyzers.detectors.ensemble import model_agreement, model_entry
from analyzers.ela_analyzer import ELAAnalyzer
from analyzers.forensics.frequency import analyze_frequency, analyze_frequency_frames
from analyzers.metadata_analyzer import MetadataAnalyzer
from analyzers.provenance import read_c2pa
from analyzers.video_analyzer import (
    aggregate_probabilities,
    exiftool_video_metadata,
    sample_keyframes,
    write_temp_video,
)
from config import DETECTOR_FAKE_THRESHOLD
from scan_cache import cache_metadata, compute_hashes, lookup, store
from upload_safety import validate_image_bytes, validate_media_bytes
from verdict import decide_verdict, video_ml_persistent, video_single_frame_spike

_metadata = MetadataAnalyzer()
_ela = ELAAnalyzer()


async def _run_detector(detector: Detector, data: bytes) -> Dict[str, Any]:
    async_analyze = getattr(detector, "analyze_bytes_async", None)
    if callable(async_analyze):
        result = await async_analyze(data)
    else:
        result = detector.analyze_bytes(data)
    result = dict(result)
    if "models" not in result:
        result["models"] = [model_entry(result)]
    if "agreement" not in result:
        result["agreement"] = model_agreement(result.get("models") or [])
    return result


def _temporal_summary(frame_reports: List[Dict[str, Any]], probabilities: List[float]) -> Dict[str, Any]:
    aggregated = aggregate_probabilities(probabilities)
    per_frame_scores = [
        {
            "index": report.get("index"),
            "timestamp_sec": report.get("timestamp_sec"),
            "ai_probability": report.get("ai_probability"),
        }
        for report in frame_reports
    ]
    high_frames = [
        item
        for item in per_frame_scores
        if isinstance(item.get("ai_probability"), (int, float))
        and float(item["ai_probability"]) >= DETECTOR_FAKE_THRESHOLD
    ]
    sampled = len(frame_reports)
    scored = len([item for item in per_frame_scores if isinstance(item.get("ai_probability"), (int, float))])
    count = len(high_frames)
    ratio = (count / scored) if scored else 0.0
    summary = {
        "frames_sampled": sampled,
        "per_frame_scores": per_frame_scores,
        "median_ai_probability": aggregated["median"],
        "max_ai_probability": aggregated["highest"],
        "highest_ai_probability": aggregated["highest"],
        "high_score_frames": {
            "count": count,
            "ratio": round(ratio, 4),
            "threshold": DETECTOR_FAKE_THRESHOLD,
        },
    }
    summary["temporal_persistence"] = video_ml_persistent(summary)
    summary["single_frame_spike"] = video_single_frame_spike(summary)
    return summary


async def analyze_image_bytes(
    data: bytes,
    *,
    filename: str = "upload.bin",
    detector: Optional[Detector] = None,
) -> Dict[str, Any]:
    mime_type = validate_image_bytes(data)
    c2pa = read_c2pa(data, mime_type=mime_type)
    metadata = await _metadata.analyze(data, mime_type=mime_type)
    ela = _ela.analyze_bytes(data)
    frequency = analyze_frequency(data)
    active_detector = detector or get_detector()
    detector_result = await _run_detector(active_detector, data)
    verdict = decide_verdict(
        c2pa=c2pa,
        metadata=metadata,
        ela=ela,
        detector=detector_result,
        mime_type=mime_type,
        frequency=frequency,
        media_type="image",
    )
    details = dict(verdict.get("details") or {})
    details["models"] = detector_result.get("models") or []
    details["frequency"] = frequency
    details["agreement"] = detector_result.get("agreement")
    verdict["details"] = details
    return {
        "filename": filename,
        "mime_type": mime_type,
        "media_type": "image",
        "status": "completed",
        **verdict,
        "c2pa": c2pa,
        "metadata": metadata,
        "ela": {k: v for k, v in ela.items() if k != "heatmap_base64"},
        "detector": detector_result,
        "models": detector_result.get("models") or [],
        "agreement": detector_result.get("agreement"),
        "frequency": frequency,
        "heatmap_base64": ela.get("heatmap_base64"),
    }


def _video_metadata_payload(exif: Dict[str, Any]) -> Dict[str, Any]:
    software = exif.get("Software") or exif.get("CompressorName") or exif.get("Encoder")
    make = exif.get("Make")
    model = exif.get("Model")
    return {
        "exif": {
            "make": make,
            "model": model,
            "software": software,
            "datetime": exif.get("CreateDate") or exif.get("MediaCreateDate"),
            "digital_source_type": exif.get("DigitalSourceType"),
        },
        "editing_software": False,
        "metadata_stripped": not any([make, model, software, exif]),
        "ai_disclosure": {"disclosed": False, "reasons": []},
        "findings": [],
        "score": 0.0,
        "container": {
            "duration": exif.get("Duration"),
            "compressor": exif.get("CompressorID") or exif.get("CompressorName"),
        },
    }


async def analyze_video_bytes(
    data: bytes,
    *,
    filename: str = "upload.mp4",
    mime_type: str = "video/mp4",
    detector: Optional[Detector] = None,
) -> Dict[str, Any]:
    temp_path = write_temp_video(data, mime_type)
    try:
        c2pa = read_c2pa(data, mime_type=mime_type)
        metadata = _video_metadata_payload(exiftool_video_metadata(temp_path))
        frames, decode_error = sample_keyframes(temp_path)
        active_detector = detector or get_detector()
        frame_reports: List[Dict[str, Any]] = []
        ela_scores: List[float] = []
        probabilities: List[float] = []
        heatmaps: List[str] = []
        model_buckets: Dict[str, List[float]] = {}
        frame_jpegs: List[bytes] = []

        for frame in frames:
            jpeg = frame["jpeg_bytes"]
            frame_jpegs.append(jpeg)
            ela = _ela.analyze_bytes(jpeg)
            detector_result = await _run_detector(active_detector, jpeg)
            if isinstance(ela.get("ela_score"), (int, float)):
                ela_scores.append(float(ela["ela_score"]))
            if ela.get("heatmap_base64"):
                heatmaps.append(ela["heatmap_base64"])
            prob = detector_result.get("ai_probability", detector_result.get("fake_probability"))
            if isinstance(prob, (int, float)):
                probabilities.append(float(prob))
            for model in detector_result.get("models") or []:
                key = f"{model.get('provider')}::{model.get('model_name')}"
                if isinstance(model.get("ai_probability"), (int, float)):
                    model_buckets.setdefault(key, []).append(float(model["ai_probability"]))
            frame_reports.append(
                {
                    "index": frame["index"],
                    "timestamp_sec": frame["timestamp_sec"],
                    "ela_score": ela.get("ela_score"),
                    "ai_probability": prob if isinstance(prob, (int, float)) else None,
                    "confidence_band": detector_result.get("confidence_band"),
                    "models": detector_result.get("models") or [],
                    "agreement": detector_result.get("agreement"),
                }
            )

        temporal = _temporal_summary(frame_reports, probabilities)
        frequency = analyze_frequency_frames(frame_jpegs) if frame_jpegs else analyze_frequency(b"")
        detector_summary: Dict[str, Any]
        if temporal["median_ai_probability"] is None:
            detector_summary = await _run_detector(active_detector, frames[0]["jpeg_bytes"]) if frames else {
                "available": False,
                "reason": decode_error or "No frames could be sampled, so no ML score was produced.",
                "models": [],
                "agreement": "unavailable",
            }
            if not frames:
                detector_summary = {
                    "available": False,
                    "configured": False,
                    "provider": getattr(active_detector, "provider", "disabled"),
                    "model_name": None,
                    "ai_probability": None,
                    "fake_probability": None,
                    "confidence_band": None,
                    "reason": decode_error or "No frames could be sampled, so no ML score was produced.",
                    "models": [],
                    "agreement": "unavailable",
                    "disclaimer": "Probabilistic — verify source",
                }
        else:
            median = float(temporal["median_ai_probability"])
            detector_summary = {
                "available": True,
                "configured": True,
                "provider": "video-ensemble",
                "model_name": "sampled-frames",
                "prediction": "ai" if median >= 0.5 else "human",
                "ai_probability": round(median, 4),
                "fake_probability": round(median, 4),
                "median_ai_probability": round(median, 4),
                "max_ai_probability": round(float(temporal["max_ai_probability"]), 4)
                if temporal["max_ai_probability"] is not None
                else None,
                "confidence_band": None,
                "disclaimer": "Probabilistic — verify source",
                "reason": None,
                "models": [],
            }
            rebuilt = []
            seen = set()
            for report in frame_reports:
                for model in report.get("models") or []:
                    key = f"{model.get('provider')}::{model.get('model_name')}"
                    if key in seen:
                        continue
                    seen.add(key)
                    values = model_buckets.get(key) or []
                    entry = dict(model)
                    if values:
                        stats = aggregate_probabilities(values)
                        entry["ai_probability"] = round(float(stats["median"] or 0.0), 4)
                        entry["median_ai_probability"] = round(float(stats["median"] or 0.0), 4)
                        entry["max_ai_probability"] = round(float(stats["highest"] or 0.0), 4)
                    rebuilt.append(entry)
            detector_summary["models"] = rebuilt
            detector_summary["agreement"] = model_agreement(rebuilt)
            if rebuilt:
                detector_summary["provider"] = "ensemble" if len(rebuilt) > 1 else rebuilt[0].get("provider")
                detector_summary["model_name"] = ", ".join(
                    str(item.get("model_name") or item.get("provider")) for item in rebuilt
                )

        ela_summary = {
            "ela_score": max(ela_scores) if ela_scores else None,
            "median_ela_score": aggregate_probabilities(ela_scores)["median"] if ela_scores else None,
            "suspicious_regions": [],
            "probabilistic": True,
            "supporting_only": True,
            "note": (
                "ELA was run on sampled video frames as compression/re-save context. "
                "It is not proof of manipulation or AI generation."
            ),
        }
        if decode_error:
            ela_summary["error"] = decode_error

        video_payload = {
            **temporal,
            "decode_error": decode_error,
            "frames": [
                {k: v for k, v in report.items() if k != "jpeg_bytes"}
                for report in frame_reports
            ],
        }
        verdict = decide_verdict(
            c2pa=c2pa,
            metadata=metadata,
            ela=ela_summary,
            detector=detector_summary,
            mime_type="image/jpeg",
            frequency=frequency,
            video=video_payload,
            media_type="video",
        )
        evidence = list(verdict.get("evidence") or [])
        evidence.insert(
            0,
            f"Sampled {len(frame_reports)} video frame(s) for ELA, FFT, and detector checks."
            if frame_reports
            else (decode_error or "No video frames could be sampled."),
        )
        if temporal["median_ai_probability"] is not None:
            high = temporal["high_score_frames"]
            evidence.append(
                f"Video persistence summary: median AI probability {temporal['median_ai_probability']:.2f}; "
                f"max {temporal['max_ai_probability']:.2f}; "
                f"{high['count']} of {temporal['frames_sampled']} frames flagged. "
                "Probabilistic — verify source."
            )
        verdict["evidence"] = list(dict.fromkeys(evidence))
        verdict["why"] = verdict["evidence"]
        details = dict(verdict.get("details") or {})
        details["models"] = detector_summary.get("models") or []
        details["video"] = video_payload
        details["frequency"] = frequency
        details["agreement"] = detector_summary.get("agreement")
        verdict["details"] = details
        return {
            "filename": filename,
            "mime_type": mime_type,
            "media_type": "video",
            "status": "completed",
            **verdict,
            "c2pa": c2pa,
            "metadata": metadata,
            "ela": ela_summary,
            "detector": detector_summary,
            "models": detector_summary.get("models") or [],
            "agreement": detector_summary.get("agreement"),
            "frequency": frequency,
            "heatmap_base64": heatmaps[0] if heatmaps else None,
            "video": details["video"],
        }
    finally:
        temp_path.unlink(missing_ok=True)


async def analyze_bytes(
    data: bytes,
    *,
    filename: str = "upload.bin",
    detector: Optional[Detector] = None,
) -> Dict[str, Any]:
    kind, mime_type = validate_media_bytes(data)
    if kind == "video":
        return await analyze_video_bytes(data, filename=filename, mime_type=mime_type, detector=detector)
    return await analyze_image_bytes(data, filename=filename, detector=detector)


async def analyze_with_cache(
    data: bytes,
    *,
    filename: str = "upload.bin",
    detector: Optional[Detector] = None,
    bypass_cache: bool = False,
) -> Dict[str, Any]:
    kind, _mime = validate_media_bytes(data)
    perceptual = kind != "video"
    hashes = compute_hashes(data, perceptual=perceptual)
    if not bypass_cache:
        cached = lookup(data, perceptual=perceptual)
        if cached is not None:
            cached["filename"] = filename
            return cached

    payload = await analyze_bytes(data, filename=filename, detector=detector)
    stored = store(data, payload, perceptual=perceptual)
    if "cache" not in stored:
        stored["cache"] = cache_metadata(
            hit=False,
            sha256=hashes["sha256"],
            phash=hashes["phash"],
        )
    return stored


async def analyze_path(
    path: Union[str, Path],
    *,
    filename: Optional[str] = None,
    detector: Optional[Detector] = None,
) -> Dict[str, Any]:
    file_path = Path(path)
    data = file_path.read_bytes()
    return await analyze_bytes(
        data,
        filename=filename or file_path.name,
        detector=detector,
    )
