"""Select a detector provider from DETECTOR_PROVIDER and related env vars."""

from __future__ import annotations

from typing import Optional

from analyzers.detectors.huggingface import HuggingFaceDetector
from analyzers.detectors.onnx_detector import OnnxDetector
from analyzers.detectors.unavailable import UnavailableDetector
from config import detector_model_path, detector_provider, hf_api_token

UNCONFIGURED_REASON = (
    "No ML detector is configured. Set HF_API_TOKEN to use Hugging Face Inference, "
    "or set DETECTOR_MODEL_PATH to a local .onnx file. No score is produced until then."
)


def resolve_provider(
    *,
    provider: Optional[str] = None,
    model_path: Optional[str] = None,
    token: Optional[str] = None,
) -> str:
    selected = (provider if provider is not None else detector_provider()).strip().lower() or "auto"
    path = detector_model_path() if model_path is None else model_path.strip()
    api_token = hf_api_token() if token is None else token.strip()

    if selected == "disabled":
        return "disabled"
    if selected == "onnx":
        return "onnx"
    if selected == "huggingface":
        return "huggingface"
    # auto: prefer a local ONNX file when a path is set, otherwise Hugging Face.
    if path:
        return "onnx"
    if api_token:
        return "huggingface"
    return "disabled"


def get_detector(
    model_path: Optional[str] = None,
    *,
    provider: Optional[str] = None,
    token: Optional[str] = None,
):
    path = detector_model_path() if model_path is None else (model_path or "").strip()
    api_token = hf_api_token() if token is None else (token or "").strip()
    selected = resolve_provider(provider=provider, model_path=path, token=api_token)

    if selected == "onnx":
        return OnnxDetector(path)
    if selected == "huggingface":
        if not api_token:
            return UnavailableDetector(
                "Hugging Face detector is selected but HF_API_TOKEN is not set. No ML score was produced.",
                provider="huggingface",
                configured=False,
            )
        return HuggingFaceDetector(token=api_token)
    if (provider or detector_provider()) == "disabled":
        return UnavailableDetector(
            "ML detection is disabled (DETECTOR_PROVIDER=disabled). No ML score was produced.",
            provider="disabled",
            configured=False,
        )
    return UnavailableDetector(UNCONFIGURED_REASON, provider="disabled", configured=False)
