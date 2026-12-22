"""In-memory analysis pipeline used by HTTP uploads and messaging webhooks."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from analyzers.deepfake_detector import Detector, get_detector
from analyzers.detectors.ensemble import model_entry
from analyzers.ela_analyzer import ELAAnalyzer
from analyzers.metadata_analyzer import MetadataAnalyzer
from analyzers.provenance import read_c2pa
from analyzers.video_analyzer import (
    aggregate_probabilities,
    exiftool_video_metadata,
    sample_keyframes,
    write_temp_video,
)
from scan_cache import cache_metadata, compute_hashes, lookup, store
from upload_safety import validate_image_bytes, validate_media_bytes
from verdict import decide_verdict

_metadata = MetadataAnalyzer()
_ela = ELAAnalyzer()


async def _run_detector(detector: Detector, data: bytes) -> Dict[str, Any]:
    async_analyze = getattr(detector, "analyze_bytes_async", None)
    if callable(async_analyze):
        result = await async_analyze(data)
    else:
        result = detector.analyze_bytes(data)
    if "models" not in result:
        result = dict(result)
        result["models"] = [model_entry(result)]
    return result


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
    active_detector = detector or get_detector()
    detector_result = await _run_detector(active_detector, data)
    verdict = decide_verdict(
        c2pa=c2pa,
        metadata=metadata,
        ela=ela,
        detector=detector_result,
        mime_type=mime_type,
    )
    details = dict(verdict.get("details") or {})
    details["models"] = detector_result.get("models") or []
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

        for frame in frames:
            jpeg = frame["jpeg_bytes"]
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
                }
            )

        aggregated = aggregate_probabilities(probabilities)
        highest = aggregated["highest"]
        detector_summary: Dict[str, Any]
        if highest is None:
            detector_summary = await _run_detector(active_detector, frames[0]["jpeg_bytes"]) if frames else {
                "available": False,
                "reason": decode_error or "No frames could be sampled, so no ML score was produced.",
                "models": [],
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
                    "disclaimer": "Probabilistic — verify source",
                }
        else:
            # Use the strongest frame-level ensemble result as the video summary.
            strongest = max(
                frame_reports,
                key=lambda item: item["ai_probability"] if isinstance(item["ai_probability"], (int, float)) else -1,
            )
            detector_summary = {
                "available": True,
                "configured": True,
                "provider": "video-ensemble",
                "model_name": "sampled-frames",
                "prediction": "ai" if highest >= 0.5 else "human",
                "ai_probability": round(float(highest), 4),
                "fake_probability": round(float(highest), 4),
                "median_ai_probability": round(float(aggregated["median"]), 4) if aggregated["median"] is not None else None,
                "confidence_band": strongest.get("confidence_band"),
                "disclaimer": "Probabilistic — verify source",
                "reason": None,
                "models": [],
            }
            # Rebuild per-model summary from frame maxima so disagreement stays visible.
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
                        entry["ai_probability"] = round(max(values), 4)
                        entry["median_ai_probability"] = round(aggregate_probabilities(values)["median"] or 0.0, 4)
                    rebuilt.append(entry)
            detector_summary["models"] = rebuilt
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
            "note": "ELA was run on sampled video frames and is not proof of manipulation.",
        }
        if decode_error:
            ela_summary["error"] = decode_error

        verdict = decide_verdict(
            c2pa=c2pa,
            metadata=metadata,
            ela=ela_summary,
            detector=detector_summary,
            mime_type="image/jpeg",
        )
        evidence = list(verdict.get("evidence") or [])
        evidence.insert(
            0,
            f"Sampled {len(frame_reports)} video frame(s) for ELA and detector checks."
            if frame_reports
            else (decode_error or "No video frames could be sampled."),
        )
        if aggregated["highest"] is not None:
            evidence.append(
                f"Highest sampled-frame AI probability {aggregated['highest']:.2f}; "
                f"median {aggregated['median']:.2f}. Probabilistic — verify source."
            )
        verdict["evidence"] = list(dict.fromkeys(evidence))
        verdict["why"] = verdict["evidence"]
        details = dict(verdict.get("details") or {})
        details["models"] = detector_summary.get("models") or []
        details["video"] = {
            "frames_sampled": len(frame_reports),
            "highest_ai_probability": aggregated["highest"],
            "median_ai_probability": aggregated["median"],
            "decode_error": decode_error,
            "frames": [
                {k: v for k, v in report.items() if k != "jpeg_bytes"}
                for report in frame_reports
            ],
        }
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
