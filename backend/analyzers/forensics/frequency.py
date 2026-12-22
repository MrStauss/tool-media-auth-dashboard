"""Lightweight 2D FFT spectral analyzer.

This is supporting Digital Forensics context only. Heavy JPEG compression,
resizing, and ordinary re-saving also change high-frequency energy, so a
flagged spectrum is never standalone proof of AI generation.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import cv2
import numpy as np

FFT_SIZE = 256
HIGH_FREQ_INNER = 0.45
PEAK_ZSCORE = 4.5
PEAK_SCORE_FLAG = 0.55
HIGH_FREQ_FLAG = 0.22
NOTE = (
    "FFT frequency metrics are supporting Digital Forensics context, not proof of AI. "
    "Heavy JPEG compression, resizing, and ordinary re-saving also change high-frequency energy."
)


def _unavailable(reason: str) -> Dict[str, Any]:
    return {
        "available": False,
        "high_freq_ratio": None,
        "spectral_peak_score": None,
        "flag": False,
        "note": reason,
        "supporting_only": True,
    }


def _decode_gray(data: bytes) -> Optional[np.ndarray]:
    if not data:
        return None
    buffer = np.frombuffer(data, dtype=np.uint8)
    image = cv2.imdecode(buffer, cv2.IMREAD_GRAYSCALE)
    return image


def _radial_profile(magnitude: np.ndarray) -> np.ndarray:
    height, width = magnitude.shape
    cy, cx = (height - 1) / 2.0, (width - 1) / 2.0
    y, x = np.ogrid[:height, :width]
    radius = np.sqrt((y - cy) ** 2 + (x - cx) ** 2)
    max_radius = int(min(cy, cx))
    if max_radius < 4:
        return np.array([], dtype=np.float64)
    bins = np.clip(radius.astype(np.int32), 0, max_radius)
    totals = np.bincount(bins.ravel(), weights=magnitude.ravel(), minlength=max_radius + 1)
    counts = np.bincount(bins.ravel(), minlength=max_radius + 1)
    counts = np.maximum(counts, 1)
    return totals / counts


def analyze_frequency(data: bytes) -> Dict[str, Any]:
    gray = _decode_gray(data)
    if gray is None:
        return _unavailable("FFT could not decode this image. No frequency metrics were produced.")

    resized = cv2.resize(gray, (FFT_SIZE, FFT_SIZE), interpolation=cv2.INTER_AREA)
    window = np.hanning(FFT_SIZE).astype(np.float32)
    windowed = resized.astype(np.float32) * np.outer(window, window)
    spectrum = np.fft.fftshift(np.fft.fft2(windowed))
    magnitude = np.log1p(np.abs(spectrum)).astype(np.float64)

    cy, cx = FFT_SIZE // 2, FFT_SIZE // 2
    magnitude[cy, cx] = 0.0  # ignore DC

    profile = _radial_profile(magnitude)
    if profile.size < 8:
        return _unavailable("FFT radial profile was too small to score. No frequency metrics were produced.")

    radii = np.arange(profile.size, dtype=np.float64)
    total_energy = float(np.sum(profile[1:])) or 1.0
    high_mask = radii >= (HIGH_FREQ_INNER * (profile.size - 1))
    high_freq_ratio = float(np.sum(profile[high_mask]) / total_energy)

    # Periodic peaks: residual energy above a smoothed radial baseline.
    kernel = np.ones(5, dtype=np.float64) / 5.0
    baseline = np.convolve(profile, kernel, mode="same")
    residual = np.clip(profile - baseline, 0.0, None)
    residual[0] = 0.0
    spread = float(np.std(residual[1:])) or 1e-6
    peak_z = float(np.max(residual[1:]) / spread)
    spectral_peak_score = float(max(0.0, min(1.0, (peak_z - 2.0) / (PEAK_ZSCORE + 1.0))))

    # JPEG 8x8 block grids often create periodic peaks even on ordinary photos,
    # so a peak flag also needs some remaining high-frequency energy.
    flag = bool(
        high_freq_ratio >= HIGH_FREQ_FLAG
        or (spectral_peak_score >= PEAK_SCORE_FLAG and high_freq_ratio >= 0.08)
    )
    if flag:
        note = (
            "FFT found elevated high-frequency energy or periodic spectral peaks. "
            + NOTE
        )
    else:
        note = "FFT did not find a strong high-frequency or periodic-peak signal. " + NOTE

    return {
        "available": True,
        "high_freq_ratio": round(high_freq_ratio, 4),
        "spectral_peak_score": round(spectral_peak_score, 4),
        "flag": flag,
        "note": note,
        "supporting_only": True,
    }


def analyze_frequency_frames(frames: List[bytes]) -> Dict[str, Any]:
    reports = [analyze_frequency(frame) for frame in frames if frame]
    available = [item for item in reports if item.get("available")]
    if not available:
        reason = next((item.get("note") for item in reports if item.get("note")), None)
        return _unavailable(reason or "FFT could not run on sampled video frames.")

    ratios = [float(item["high_freq_ratio"]) for item in available]
    peaks = [float(item["spectral_peak_score"]) for item in available]
    flags = [bool(item.get("flag")) for item in available]
    high_freq_ratio = float(np.median(ratios))
    spectral_peak_score = float(np.median(peaks))
    flag = bool(sum(flags) >= max(1, int(np.ceil(0.4 * len(flags)))))
    note = (
        f"FFT ran on {len(available)} sampled video frame(s). "
        + (available[0].get("note") or NOTE)
    )
    return {
        "available": True,
        "high_freq_ratio": round(high_freq_ratio, 4),
        "spectral_peak_score": round(spectral_peak_score, 4),
        "flag": flag,
        "note": note,
        "supporting_only": True,
        "frames_scored": len(available),
    }
