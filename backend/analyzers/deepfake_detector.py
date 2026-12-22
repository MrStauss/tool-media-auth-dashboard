"""Pluggable ML detector interface.

Phase 1 does not ship a trained deepfake model. Random ImageNet/EfficientNet
weights must never be used as a detector. When no model is configured, the
pipeline reports that ML detection is unavailable.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional, Protocol, Union

from config import DETECTOR_MODEL_PATH


class Detector(Protocol):
    def is_available(self) -> bool: ...

    def analyze_bytes(self, data: bytes) -> Dict[str, Any]: ...


class UnconfiguredDetector:
    """Honest stand-in used until a Phase 2 ONNX/HF model is configured."""

    reason = (
        "ML deepfake detection is not configured. "
        "No score is produced until a trained ONNX or Hugging Face model is installed."
    )

    def is_available(self) -> bool:
        return False

    def analyze_bytes(self, data: bytes) -> Dict[str, Any]:
        return {
            "available": False,
            "configured": False,
            "prediction": None,
            "fake_probability": None,
            "reason": self.reason,
        }

    async def analyze_image(self, image_path: Union[Path, bytes]) -> Dict[str, Any]:
        data = image_path if isinstance(image_path, (bytes, bytearray)) else Path(image_path).read_bytes()
        return self.analyze_bytes(bytes(data))


class ConfiguredModelDetector:
    """Placeholder for a future local model file.

    The path is recorded so Phase 2 can load ONNX/HF weights. Until a runtime
    loader exists, this still refuses to invent a score.
    """

    def __init__(self, model_path: str):
        self.model_path = Path(model_path)

    def is_available(self) -> bool:
        return False

    def analyze_bytes(self, data: bytes) -> Dict[str, Any]:
        exists = self.model_path.exists()
        reason = (
            f"Detector model path is set ({self.model_path}) but the Phase 2 runtime "
            "loader is not installed yet. No ML score is produced."
            if exists
            else f"Detector model path is set but the file was not found: {self.model_path}"
        )
        return {
            "available": False,
            "configured": True,
            "model_path": str(self.model_path),
            "prediction": None,
            "fake_probability": None,
            "reason": reason,
        }


def get_detector(model_path: Optional[str] = None) -> Detector:
    path = (model_path if model_path is not None else DETECTOR_MODEL_PATH).strip()
    if path:
        return ConfiguredModelDetector(path)
    return UnconfiguredDetector()


# Backwards-compatible name used by older imports.
DeepfakeDetector = UnconfiguredDetector
