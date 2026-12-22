"""Select a detector provider from DETECTOR_PROVIDER and related env vars."""

from __future__ import annotations

from typing import List, Optional

from analyzers.detectors.ensemble import EnsembleDetector
from analyzers.detectors.huggingface import HuggingFaceDetector
from analyzers.detectors.onnx_detector import OnnxDetector
from analyzers.detectors.unavailable import UnavailableDetector
from config import detector_model_path, detector_provider, hf_api_token, hf_detector_models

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
    if selected == "all":
        return "all"
    # auto: run every configured backend so agreement is visible.
    if path and api_token:
        return "all"
    if path:
        return "onnx"
    if api_token:
        return "huggingface"
    return "disabled"


def build_detectors(
    *,
    model_path: Optional[str] = None,
    provider: Optional[str] = None,
    token: Optional[str] = None,
) -> List:
    path = detector_model_path() if model_path is None else (model_path or "").strip()
    api_token = hf_api_token() if token is None else (token or "").strip()
    selected = resolve_provider(provider=provider, model_path=path, token=api_token)
    detectors = []

    wants_onnx = selected in {"onnx", "all"}
    wants_hf = selected in {"huggingface", "all"}

    if wants_onnx:
        detectors.append(OnnxDetector(path))
    if wants_hf:
        if not api_token:
            detectors.append(
                UnavailableDetector(
                    "Hugging Face detector is selected but HF_API_TOKEN is not set. No ML score was produced.",
                    provider="huggingface",
                    configured=False,
                )
            )
        else:
            for model_name in hf_detector_models():
                detectors.append(HuggingFaceDetector(token=api_token, model=model_name))
    if not detectors:
        if (provider or detector_provider()) == "disabled":
            detectors.append(
                UnavailableDetector(
                    "ML detection is disabled (DETECTOR_PROVIDER=disabled). No ML score was produced.",
                    provider="disabled",
                    configured=False,
                )
            )
        else:
            detectors.append(UnavailableDetector(UNCONFIGURED_REASON, provider="disabled", configured=False))
    return detectors


def get_detector(
    model_path: Optional[str] = None,
    *,
    provider: Optional[str] = None,
    token: Optional[str] = None,
):
    detectors = build_detectors(model_path=model_path, provider=provider, token=token)
    if len(detectors) == 1:
        return detectors[0]
    return EnsembleDetector(detectors)
