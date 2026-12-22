from __future__ import annotations

import httpx
import pytest

from analyzers.detectors.factory import get_detector, resolve_provider
from analyzers.detectors.huggingface import HuggingFaceDetector
from analyzers.detectors.labels import ai_probability_from_labels
from analyzers.detectors.onnx_detector import OnnxDetector
from pipeline import analyze_bytes
from tests.conftest import jpeg_bytes
from verdict import SUSPICIOUS, UNVERIFIED, VERIFIED_ORIGIN, decide_verdict


def _hf_transport(payload, status_code: int = 200):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json=payload)

    return httpx.MockTransport(handler)


def test_label_parser_maps_ai_and_human_scores():
    probability, error = ai_probability_from_labels(
        [{"label": "ai", "score": 0.91}, {"label": "hum", "score": 0.09}]
    )
    assert error is None
    assert probability == pytest.approx(0.91)

    probability, error = ai_probability_from_labels(
        [{"label": "human", "score": 0.88}, {"label": "artificial", "score": 0.12}]
    )
    assert error is None
    assert probability == pytest.approx(0.12)


def test_provider_selection_auto_prefers_onnx_then_hf(monkeypatch):
    monkeypatch.setenv("DETECTOR_PROVIDER", "auto")
    monkeypatch.delenv("HF_API_TOKEN", raising=False)
    monkeypatch.delenv("DETECTOR_MODEL_PATH", raising=False)
    assert resolve_provider(model_path="", token="") == "disabled"
    assert resolve_provider(model_path="", token="hf_test") == "huggingface"
    assert resolve_provider(model_path="/tmp/model.onnx", token="hf_test") == "all"
    assert resolve_provider(provider="all", model_path="/tmp/model.onnx", token="hf_test") == "all"
    assert resolve_provider(provider="disabled", model_path="/tmp/model.onnx", token="hf_test") == "disabled"
    assert resolve_provider(provider="huggingface", model_path="", token="") == "huggingface"
    assert resolve_provider(provider="onnx", model_path="", token="hf_test") == "onnx"


def test_unconfigured_auto_detector_is_honest(monkeypatch):
    monkeypatch.setenv("DETECTOR_PROVIDER", "auto")
    monkeypatch.delenv("HF_API_TOKEN", raising=False)
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.delenv("DETECTOR_MODEL_PATH", raising=False)
    detector = get_detector()
    result = detector.analyze_bytes(jpeg_bytes())
    assert result["available"] is False
    assert result["ai_probability"] is None
    assert result["fake_probability"] is None
    assert "HF_API_TOKEN" in result["reason"]
    assert "DETECTOR_MODEL_PATH" in result["reason"]
    assert "ONNX_MODELS_JSON" in result["reason"]


@pytest.mark.asyncio
async def test_huggingface_high_ai_score_is_suspicious():
    detector = HuggingFaceDetector(
        token="hf_test_token",
        model="Ateeqq/ai-vs-human-image-detector",
        transport=_hf_transport([{"label": "ai", "score": 0.94}, {"label": "hum", "score": 0.06}]),
    )
    result = await analyze_bytes(jpeg_bytes(), filename="ai.jpg", detector=detector)
    scored = result["detector"]
    assert scored["available"] is True
    assert scored["provider"] == "huggingface"
    assert scored["model_name"] == "Ateeqq/ai-vs-human-image-detector"
    assert scored["ai_probability"] == pytest.approx(0.94)
    assert scored["confidence_band"] == "high"
    assert scored["disclaimer"] == "Probabilistic — verify source"
    assert result["verdict"] == SUSPICIOUS
    assert any("Probabilistic — verify source" in item for item in result["evidence"])
    assert any("0.94" in item for item in result["evidence"])


@pytest.mark.asyncio
async def test_huggingface_low_ai_score_stays_inconclusive():
    detector = HuggingFaceDetector(
        token="hf_test_token",
        model="Ateeqq/ai-vs-human-image-detector",
        transport=_hf_transport([{"label": "ai", "score": 0.12}, {"label": "hum", "score": 0.88}]),
    )
    result = await analyze_bytes(jpeg_bytes(), filename="photo.jpg", detector=detector)
    assert result["detector"]["available"] is True
    assert result["detector"]["ai_probability"] == pytest.approx(0.12)
    assert result["detector"]["confidence_band"] == "high"
    assert result["verdict"] == UNVERIFIED
    assert result["verdict"].lower() != "authentic"


@pytest.mark.asyncio
async def test_huggingface_timeout_falls_back_without_score():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("timed out", request=request)

    detector = HuggingFaceDetector(
        token="hf_test_token",
        model="Ateeqq/ai-vs-human-image-detector",
        transport=httpx.MockTransport(handler),
    )
    result = await detector.analyze_bytes_async(jpeg_bytes())
    assert result["available"] is False
    assert result["ai_probability"] is None
    assert "timed out" in result["reason"].lower()


@pytest.mark.asyncio
async def test_huggingface_http_error_falls_back_without_score():
    detector = HuggingFaceDetector(
        token="hf_test_token",
        model="Ateeqq/ai-vs-human-image-detector",
        transport=_hf_transport({"error": "unavailable"}, status_code=503),
    )
    result = await detector.analyze_bytes_async(jpeg_bytes())
    assert result["available"] is False
    assert result["fake_probability"] is None
    assert "503" in result["reason"]


def test_verified_origin_beats_high_ml_score():
    verdict = decide_verdict(
        c2pa={
            "exists": True,
            "valid": True,
            "ai_generated": False,
            "capture_device": True,
            "issuer": "Sony",
            "claim_generator": "Sony Camera",
        },
        metadata={"ai_disclosure": {"disclosed": False, "reasons": []}, "exif": {}, "metadata_stripped": False},
        ela={"ela_score": 0.02, "suspicious_regions": []},
        detector={
            "available": True,
            "provider": "huggingface",
            "model_name": "Ateeqq/ai-vs-human-image-detector",
            "ai_probability": 0.97,
            "fake_probability": 0.97,
            "confidence_band": "high",
            "disclaimer": "Probabilistic — verify source",
        },
        mime_type="image/jpeg",
    )
    assert verdict["verdict"] == VERIFIED_ORIGIN
    assert any("takes precedence" in item.lower() for item in verdict["evidence"])


def test_onnx_missing_file_and_package_are_honest(tmp_path, monkeypatch):
    missing = tmp_path / "missing.onnx"
    detector = OnnxDetector(str(missing))
    result = detector.analyze_bytes(jpeg_bytes())
    assert result["available"] is False
    assert result["ai_probability"] is None
    assert "not found" in result["reason"].lower()

    model = tmp_path / "detector.onnx"
    model.write_bytes(b"not-a-real-onnx-model")
    monkeypatch.setattr("analyzers.detectors.onnx_detector._import_onnxruntime", lambda: None)
    detector = OnnxDetector(str(model))
    result = detector.analyze_bytes(jpeg_bytes())
    assert result["available"] is False
    assert "onnxruntime" in result["reason"]
    assert result["fake_probability"] is None


def test_onnx_provider_without_path_is_unavailable(monkeypatch):
    monkeypatch.setenv("DETECTOR_PROVIDER", "onnx")
    monkeypatch.delenv("DETECTOR_MODEL_PATH", raising=False)
    detector = get_detector(model_path="")
    result = detector.analyze_bytes(jpeg_bytes())
    assert detector.provider == "onnx"
    assert result["available"] is False
    assert "DETECTOR_MODEL_PATH" in result["reason"]
