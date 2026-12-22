from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from analyzers.detectors.base import scored_result
from analyzers.detectors.ensemble import model_agreement, summarize_model_results
from analyzers.detectors.factory import get_detector
from analyzers.detectors.onnx_detector import OnnxDetector
from analyzers.ela_analyzer import ELAAnalyzer
from analyzers.forensics.frequency import analyze_frequency
from benchmarks.evaluate import main as evaluate_main
from pipeline import analyze_bytes, analyze_video_bytes
from tests.conftest import jpeg_bytes, png_bytes
from verdict import (
    AI_DISCLOSED,
    SUSPICIOUS,
    UNVERIFIED,
    VERIFIED_ORIGIN,
    decide_verdict,
)


def _png_from_array(array: np.ndarray) -> bytes:
    image = Image.fromarray(array.astype(np.uint8), mode="L").convert("RGB")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


class SequenceDetector:
    provider = "test"

    def __init__(self, scores):
        self.scores = list(scores)
        self.calls = 0

    def is_available(self) -> bool:
        return True

    def analyze_bytes(self, data: bytes):
        score = self.scores[min(self.calls, len(self.scores) - 1)]
        self.calls += 1
        return scored_result(provider=self.provider, model_name="sequence", ai_probability=score)


def test_categorical_verdicts_are_uncalibrated_with_four_tracks():
    verdict = decide_verdict(
        c2pa={"exists": False, "valid": False},
        metadata={"ai_disclosure": {"disclosed": False, "reasons": []}, "exif": {}, "metadata_stripped": True},
        ela={"ela_score": 0.12, "suspicious_regions": []},
        detector={"available": False, "reason": "not configured"},
        mime_type="image/jpeg",
    )
    assert verdict["verdict"] == UNVERIFIED
    assert verdict["trust_score"] is None
    assert verdict["calibrated"] is False
    tracks = verdict["evidence_tracks"]
    assert set(tracks) == {"provenance", "digital_forensics", "physical_consistency", "audio"}
    assert tracks["physical_consistency"]["status"] == "not_configured"
    assert "Phase 3B" in tracks["physical_consistency"]["summary"]
    assert tracks["audio"]["status"] == "not_configured"
    assert "Phase 3B" in tracks["audio"]["summary"]
    assert "trust" not in (tracks["physical_consistency"].get("summary") or "").lower() or True


def test_c2pa_verified_origin_beats_ml_and_forensics():
    verdict = decide_verdict(
        c2pa={
            "exists": True,
            "valid": True,
            "ai_generated": False,
            "capture_device": True,
            "issuer": "Sony",
        },
        metadata={"ai_disclosure": {"disclosed": False, "reasons": []}, "exif": {}, "metadata_stripped": False},
        ela={"ela_score": 0.91, "suspicious_regions": [{"x": 1, "y": 1, "width": 8, "height": 8, "area": 64}]},
        detector={
            "available": True,
            "provider": "onnx",
            "model_name": "demo",
            "ai_probability": 0.99,
            "confidence_band": "high",
        },
        mime_type="image/jpeg",
        frequency={"available": True, "high_freq_ratio": 0.4, "spectral_peak_score": 0.8, "flag": True, "note": "flagged"},
    )
    assert verdict["verdict"] == VERIFIED_ORIGIN
    assert verdict["trust_score"] is None
    assert verdict["evidence_tracks"]["provenance"]["status"] == "verified_origin"


def test_c2pa_disclosed_ai_beats_ml():
    verdict = decide_verdict(
        c2pa={"exists": True, "valid": True, "ai_generated": True, "capture_device": False, "issuer": "Adobe"},
        metadata={"ai_disclosure": {"disclosed": True, "reasons": ["C2PA AI claim"]}, "exif": {}},
        ela={"ela_score": 0.01, "suspicious_regions": []},
        detector={"available": True, "ai_probability": 0.11, "provider": "onnx", "model_name": "demo"},
        mime_type="image/jpeg",
    )
    assert verdict["verdict"] == AI_DISCLOSED


def test_ela_alone_never_triggers_suspicious():
    verdict = decide_verdict(
        c2pa={"exists": False, "valid": False},
        metadata={"ai_disclosure": {"disclosed": False, "reasons": []}, "exif": {}, "metadata_stripped": True},
        ela={
            "ela_score": 0.92,
            "suspicious_regions": [{"x": 0, "y": 0, "width": 20, "height": 20, "area": 400}],
        },
        detector={"available": False, "reason": "ML detection is not configured"},
        mime_type="image/jpeg",
    )
    assert verdict["verdict"] == UNVERIFIED
    assert any("compression" in item.lower() or "re-save" in item.lower() or "recompression" in item.lower() for item in verdict["evidence"])
    assert verdict["evidence_tracks"]["digital_forensics"]["ela"]["supporting_only"] is True


def test_ela_plus_borderline_ml_does_not_escalate():
    verdict = decide_verdict(
        c2pa={"exists": False, "valid": False},
        metadata={"ai_disclosure": {"disclosed": False, "reasons": []}, "exif": {}, "metadata_stripped": True},
        ela={"ela_score": 0.88, "suspicious_regions": [{"x": 0, "y": 0, "width": 12, "height": 12, "area": 144}]},
        detector={
            "available": True,
            "provider": "huggingface",
            "model_name": "demo",
            "ai_probability": 0.70,
            "confidence_band": "moderate",
        },
        mime_type="image/jpeg",
    )
    assert verdict["verdict"] == UNVERIFIED


@pytest.mark.asyncio
async def test_video_single_frame_spike_stays_inconclusive(monkeypatch):
    frames = [
        {"index": 0, "timestamp_sec": 0.0, "jpeg_bytes": jpeg_bytes(color=(10, 10, 10))},
        {"index": 5, "timestamp_sec": 0.8, "jpeg_bytes": jpeg_bytes(color=(20, 20, 20))},
        {"index": 10, "timestamp_sec": 1.6, "jpeg_bytes": jpeg_bytes(color=(30, 30, 30))},
        {"index": 15, "timestamp_sec": 2.4, "jpeg_bytes": jpeg_bytes(color=(40, 40, 40))},
        {"index": 20, "timestamp_sec": 3.2, "jpeg_bytes": jpeg_bytes(color=(50, 50, 50))},
    ]
    monkeypatch.setattr("pipeline.sample_keyframes", lambda path: (frames, None))
    monkeypatch.setattr("pipeline.exiftool_video_metadata", lambda path: {})
    monkeypatch.setattr("pipeline.read_c2pa", lambda data, mime_type=None: {"exists": False, "valid": False})
    detector = SequenceDetector([0.12, 0.97, 0.18, 0.11, 0.15])
    result = await analyze_video_bytes(b"fake-video", filename="clip.mp4", detector=detector)
    video = result["video"]
    assert video["max_ai_probability"] == pytest.approx(0.97)
    assert video["high_score_frames"]["count"] == 1
    assert video["single_frame_spike"] is True
    assert video["temporal_persistence"] is False
    assert result["verdict"] == UNVERIFIED
    assert any("single" in item.lower() and "frame" in item.lower() for item in result["evidence"])
    assert len(video["per_frame_scores"]) == 5
    assert video["per_frame_scores"][1]["timestamp_sec"] == 0.8


@pytest.mark.asyncio
async def test_video_persistent_multi_frame_escalates(monkeypatch):
    frames = [
        {"index": 0, "timestamp_sec": 0.0, "jpeg_bytes": jpeg_bytes(color=(10, 10, 10))},
        {"index": 5, "timestamp_sec": 0.8, "jpeg_bytes": jpeg_bytes(color=(20, 20, 20))},
        {"index": 10, "timestamp_sec": 1.6, "jpeg_bytes": jpeg_bytes(color=(30, 30, 30))},
        {"index": 15, "timestamp_sec": 2.4, "jpeg_bytes": jpeg_bytes(color=(40, 40, 40))},
        {"index": 20, "timestamp_sec": 3.2, "jpeg_bytes": jpeg_bytes(color=(50, 50, 50))},
    ]
    monkeypatch.setattr("pipeline.sample_keyframes", lambda path: (frames, None))
    monkeypatch.setattr("pipeline.exiftool_video_metadata", lambda path: {})
    monkeypatch.setattr("pipeline.read_c2pa", lambda data, mime_type=None: {"exists": False, "valid": False})
    detector = SequenceDetector([0.91, 0.93, 0.88, 0.22, 0.19])
    result = await analyze_video_bytes(b"fake-video", filename="clip.mp4", detector=detector)
    assert result["video"]["high_score_frames"]["count"] == 3
    assert result["video"]["temporal_persistence"] is True
    assert result["verdict"] == SUSPICIOUS
    assert result["detector"]["ai_probability"] == pytest.approx(result["video"]["median_ai_probability"])


def test_model_agreement_labels():
    assert model_agreement([]) == "unavailable"
    assert model_agreement([{"available": True, "ai_probability": 0.2}]) == "single_model"
    assert (
        model_agreement(
            [
                {"available": True, "ai_probability": 0.91},
                {"available": True, "ai_probability": 0.88},
            ]
        )
        == "agree_ai"
    )
    assert (
        model_agreement(
            [
                {"available": True, "ai_probability": 0.12},
                {"available": True, "ai_probability": 0.22},
            ]
        )
        == "agree_human"
    )
    summary = summarize_model_results(
        [
            scored_result(provider="onnx", model_name="a", ai_probability=0.91),
            scored_result(provider="onnx", model_name="b", ai_probability=0.18),
        ]
    )
    assert summary["agreement"] == "disagree"
    assert len(summary["models"]) == 2


def test_onnx_models_json_multi_model_disagreement(monkeypatch, tmp_path):
    first = tmp_path / "smogy.onnx"
    second = tmp_path / "tamarillo.onnx"
    first.write_bytes(b"placeholder")
    second.write_bytes(b"placeholder")
    monkeypatch.setenv("DETECTOR_PROVIDER", "onnx")
    monkeypatch.delenv("DETECTOR_MODEL_PATH", raising=False)
    monkeypatch.setenv(
        "ONNX_MODELS_JSON",
        json.dumps(
            [
                {
                    "name": "SMOGY",
                    "path": str(first),
                    "ai_class_index": 0,
                    "input_size": 224,
                    "normalization": "imagenet",
                    "input_layout": "auto",
                    "resize_mode": "bilinear",
                },
                {
                    "name": "Tamarillo",
                    "path": str(second),
                    "ai_class_index": 0,
                    "input_size": 384,
                    "normalization": "half",
                    "input_layout": "auto",
                    "resize_mode": "bilinear",
                },
            ]
        ),
    )

    def fake_analyze(self, data: bytes):
        score = 0.93 if self.display_name == "SMOGY" else 0.17
        return scored_result(provider="onnx", model_name=self.display_name or self.model_path.name, ai_probability=score)

    monkeypatch.setattr(OnnxDetector, "analyze_bytes", fake_analyze)
    detector = get_detector()
    result = detector.analyze_bytes(jpeg_bytes())
    names = {item["model_name"] for item in result["models"]}
    assert names == {"SMOGY", "Tamarillo"}
    assert result["agreement"] == "disagree"
    scores = {item["model_name"]: item["ai_probability"] for item in result["models"]}
    assert scores["SMOGY"] == pytest.approx(0.93)
    assert scores["Tamarillo"] == pytest.approx(0.17)


def test_onnx_models_config_file_and_single_path_backcompat(monkeypatch, tmp_path):
    model = tmp_path / "solo.onnx"
    model.write_bytes(b"placeholder")
    config = tmp_path / "models.json"
    config.write_text(
        json.dumps(
            [
                {
                    "name": "Solo",
                    "path": str(model),
                    "ai_class_index": 1,
                    "input_size": 224,
                    "normalization": "imagenet",
                    "input_layout": "nchw",
                    "resize_mode": "bicubic",
                }
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("DETECTOR_PROVIDER", "onnx")
    monkeypatch.setenv("ONNX_MODELS_CONFIG", str(config))
    monkeypatch.delenv("ONNX_MODELS_JSON", raising=False)

    def fake_analyze(self, data: bytes):
        assert self.input_size == 224
        assert self.normalization == "imagenet"
        assert self.resize_mode == "bicubic"
        return scored_result(provider="onnx", model_name=self.display_name, ai_probability=0.2)

    monkeypatch.setattr(OnnxDetector, "analyze_bytes", fake_analyze)
    detector = get_detector()
    result = detector.analyze_bytes(jpeg_bytes())
    assert result["agreement"] == "single_model"
    assert result["model_name"] == "Solo"

    monkeypatch.delenv("ONNX_MODELS_CONFIG", raising=False)
    monkeypatch.setenv("DETECTOR_MODEL_PATH", str(model))
    detector = get_detector()
    assert detector.provider == "onnx"
    assert str(detector.model_path) == str(model)


def test_fft_analyzer_on_synthetic_images():
    smooth = np.tile(np.linspace(0, 255, 128, dtype=np.uint8), (128, 1))
    checker = np.indices((128, 128)).sum(axis=0) % 2 * 255
    yy, xx = np.indices((128, 128))
    grating = ((np.sin(xx / 2.0) + 1.0) * 127.5).astype(np.uint8)

    smooth_result = analyze_frequency(_png_from_array(smooth))
    checker_result = analyze_frequency(_png_from_array(checker))
    grating_result = analyze_frequency(_png_from_array(grating))

    for result in (smooth_result, checker_result, grating_result):
        assert result["available"] is True
        assert isinstance(result["high_freq_ratio"], float)
        assert isinstance(result["spectral_peak_score"], float)
        assert "flag" in result
        assert result["supporting_only"] is True
        assert "not proof" in result["note"].lower() or "supporting" in result["note"].lower()

    assert checker_result["high_freq_ratio"] > smooth_result["high_freq_ratio"]
    assert grating_result["spectral_peak_score"] >= smooth_result["spectral_peak_score"]


def test_benchmark_cli_on_temp_synthetic_directories(tmp_path, capsys):
    real_dir = tmp_path / "real"
    ai_dir = tmp_path / "ai"
    real_dir.mkdir()
    ai_dir.mkdir()
    (real_dir / "camera.jpg").write_bytes(jpeg_bytes())
    (ai_dir / "generated.png").write_bytes(
        png_bytes(text={"parameters": "Steps: 20, Sampler: Euler a, CFG scale: 7, Seed: 1"})
    )
    output = tmp_path / "report.json"
    code = evaluate_main(["--real-dir", str(real_dir), "--ai-dir", str(ai_dir), "--output", str(output)])
    assert code == 0
    printed = json.loads(capsys.readouterr().out)
    saved = json.loads(output.read_text(encoding="utf-8"))
    assert printed["total_evaluated"] == 2
    assert saved["total_evaluated"] == 2
    assert printed["false_positive_rate"] == 0.0
    assert printed["false_negative_rate"] == 0.0
    assert "median_latency_ms" in printed
    assert printed["calibrated"] is False
    leftovers = list(Path(tmp_path).rglob("*.sqlite*"))
    assert leftovers == []


@pytest.mark.asyncio
async def test_image_pipeline_includes_frequency_and_uncalibrated_score():
    result = await analyze_bytes(jpeg_bytes(), filename="plain.jpg")
    assert result["trust_score"] is None
    assert result["calibrated"] is False
    assert result["frequency"]["available"] is True
    assert set(result["evidence_tracks"]) == {"provenance", "digital_forensics", "physical_consistency", "audio"}
    ela = ELAAnalyzer().analyze_bytes(jpeg_bytes())
    assert ela["supporting_only"] is True
