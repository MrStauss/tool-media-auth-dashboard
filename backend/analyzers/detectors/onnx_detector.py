"""Optional local ONNX Runtime adapter. onnxruntime is not a core dependency."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np
from PIL import Image

from analyzers.detectors.base import scored_result, unavailable_result
from config import detector_model_path, onnx_ai_class_index, onnx_input_size

IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def _import_onnxruntime():
    try:
        import onnxruntime as ort  # type: ignore
    except ImportError:
        return None
    return ort


class OnnxDetector:
    provider = "onnx"

    def __init__(
        self,
        model_path: Optional[str] = None,
        *,
        ai_class_index: Optional[int] = None,
        input_size: Optional[int] = None,
    ):
        raw_path = model_path if model_path is not None else detector_model_path()
        self.model_path = Path(raw_path) if raw_path else Path()
        self.ai_class_index = onnx_ai_class_index() if ai_class_index is None else ai_class_index
        self.input_size = onnx_input_size() if input_size is None else input_size
        self._session = None
        self._load_error: Optional[str] = None

    def is_available(self) -> bool:
        return self._ensure_session() is not None

    def analyze_bytes(self, data: bytes) -> Dict[str, Any]:
        session = self._ensure_session()
        if session is None:
            return unavailable_result(
                self._load_error or "Local ONNX detector is unavailable. No ML score was produced.",
                provider=self.provider,
                configured=True,
                model_name=str(self.model_path) if str(self.model_path) else None,
            )
        try:
            tensor, input_name = self._prepare_input(session, data)
            outputs = session.run(None, {input_name: tensor})
            probability = self._ai_probability(outputs)
        except Exception as exc:
            return unavailable_result(
                f"Local ONNX detector failed while scoring the image: {exc}. No ML score was produced.",
                provider=self.provider,
                configured=True,
                model_name=self.model_path.name,
            )
        return scored_result(
            provider=self.provider,
            model_name=self.model_path.name,
            ai_probability=probability,
        )

    async def analyze_bytes_async(self, data: bytes) -> Dict[str, Any]:
        return self.analyze_bytes(data)

    def _ensure_session(self):
        if self._session is not None:
            return self._session
        if self._load_error:
            return None
        if not str(self.model_path) or str(self.model_path) in {".", ""}:
            self._load_error = (
                "ONNX detector is selected but DETECTOR_MODEL_PATH is empty. No ML score was produced."
            )
            return None
        if not self.model_path.is_file():
            self._load_error = (
                f"ONNX detector model file was not found: {self.model_path}. No ML score was produced."
            )
            return None
        ort = _import_onnxruntime()
        if ort is None:
            self._load_error = (
                "ONNX detector model path is set, but the optional onnxruntime package is not installed. "
                "Install backend/requirements-onnx.txt to enable local CPU inference. No ML score was produced."
            )
            return None
        try:
            self._session = ort.InferenceSession(
                str(self.model_path),
                providers=["CPUExecutionProvider"],
            )
        except Exception as exc:
            self._load_error = f"Could not load ONNX model {self.model_path}: {exc}. No ML score was produced."
            return None
        return self._session

    def _prepare_input(self, session, data: bytes):
        inputs = session.get_inputs()
        if not inputs:
            raise ValueError("ONNX model has no inputs")
        spec = inputs[0]
        image = Image.open(io.BytesIO(data)).convert("RGB")
        height, width, channels_first = _input_geometry(spec.shape, self.input_size)
        image = image.resize((width, height), Image.Resampling.BILINEAR)
        array = np.asarray(image, dtype=np.float32) / 255.0
        array = (array - IMAGENET_MEAN) / IMAGENET_STD
        if channels_first:
            array = np.transpose(array, (2, 0, 1))
        tensor = np.expand_dims(array, axis=0).astype(np.float32)
        return tensor, spec.name

    def _ai_probability(self, outputs) -> float:
        if not outputs:
            raise ValueError("ONNX model returned no outputs")
        values = np.asarray(outputs[0], dtype=np.float32).reshape(-1)
        if values.size == 0:
            raise ValueError("ONNX model returned an empty output")
        if values.size == 1:
            score = float(values[0])
            if score < 0.0 or score > 1.0:
                score = float(1.0 / (1.0 + np.exp(-score)))
            return score
        probs = _softmax(values)
        index = self.ai_class_index
        if index < 0 or index >= probs.size:
            raise ValueError(
                f"ONNX_AI_CLASS_INDEX={index} is outside the model output size {probs.size}"
            )
        return float(probs[index])


def _input_geometry(shape, fallback: int) -> tuple[int, int, bool]:
    dims = [dim if isinstance(dim, int) and dim > 0 else None for dim in (shape or [])]
    if len(dims) == 4:
        # NCHW if channel dim is 1 or 3; otherwise assume NHWC.
        if dims[1] in {1, 3}:
            height = dims[2] or fallback
            width = dims[3] or fallback
            return height, width, True
        height = dims[1] or fallback
        width = dims[2] or fallback
        return height, width, False
    return fallback, fallback, True


def _softmax(values: np.ndarray) -> np.ndarray:
    shifted = values - np.max(values)
    exp = np.exp(shifted)
    total = float(np.sum(exp))
    if total <= 0:
        raise ValueError("ONNX softmax produced a non-positive sum")
    return exp / total
