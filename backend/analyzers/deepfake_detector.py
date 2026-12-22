"""Pluggable ML detector interface.

Phase 2 loads a Hugging Face Inference model or a local ONNX file when configured.
Random weights are never used. When no model is configured, or a provider fails,
the pipeline reports that ML detection is unavailable and does not invent a score.
"""

from __future__ import annotations

from typing import Optional

from analyzers.detectors.base import Detector
from analyzers.detectors.factory import get_detector as _get_detector
from analyzers.detectors.unavailable import UnavailableDetector

UnconfiguredDetector = UnavailableDetector


def get_detector(model_path: Optional[str] = None) -> Detector:
    return _get_detector(model_path=model_path)


# Backwards-compatible name used by older imports.
DeepfakeDetector = UnavailableDetector
