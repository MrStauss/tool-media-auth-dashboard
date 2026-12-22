"""In-memory analysis pipeline used by HTTP uploads and messaging webhooks."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional, Union

from analyzers.deepfake_detector import Detector, get_detector
from analyzers.ela_analyzer import ELAAnalyzer
from analyzers.metadata_analyzer import MetadataAnalyzer
from analyzers.provenance import read_c2pa
from scan_cache import cache_metadata, compute_hashes, lookup, store
from upload_safety import validate_image_bytes
from verdict import decide_verdict

_metadata = MetadataAnalyzer()
_ela = ELAAnalyzer()


async def _run_detector(detector: Detector, data: bytes) -> Dict[str, Any]:
    async_analyze = getattr(detector, "analyze_bytes_async", None)
    if callable(async_analyze):
        return await async_analyze(data)
    return detector.analyze_bytes(data)


async def analyze_bytes(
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
    return {
        "filename": filename,
        "mime_type": mime_type,
        "status": "completed",
        **verdict,
        "c2pa": c2pa,
        "metadata": metadata,
        "ela": {k: v for k, v in ela.items() if k != "heatmap_base64"},
        "detector": detector_result,
        "heatmap_base64": ela.get("heatmap_base64"),
    }


async def analyze_with_cache(
    data: bytes,
    *,
    filename: str = "upload.bin",
    detector: Optional[Detector] = None,
    bypass_cache: bool = False,
) -> Dict[str, Any]:
    hashes = compute_hashes(data)
    if not bypass_cache:
        cached = lookup(data)
        if cached is not None:
            cached["filename"] = filename
            return cached

    payload = await analyze_bytes(data, filename=filename, detector=detector)
    stored = store(data, payload)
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
