from __future__ import annotations

import tempfile
from pathlib import Path

import cv2
import httpx
import numpy as np
import pytest

from tests.conftest import jpeg_bytes, pattern_jpeg_bytes
from verdict import SUSPICIOUS, UNVERIFIED


def tiny_mp4_bytes(path: Path) -> bytes:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 6.0, (64, 64))
    assert writer.isOpened()
    for index in range(12):
        frame = np.zeros((64, 64, 3), dtype=np.uint8)
        frame[:, :] = ((index * 20) % 256, 80, 160)
        frame[10:30, 10:40] = (200, 40, 40)
        writer.write(frame)
    writer.release()
    data = path.read_bytes()
    path.unlink(missing_ok=True)
    return data


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/secret.jpg",
        "http://127.0.0.1/photo.jpg",
        "http://169.254.169.254/latest/meta-data",
        "http://10.0.0.1/internal.jpg",
        "file:///etc/passwd",
        "ftp://example.com/image.jpg",
    ],
)
def test_analyze_url_blocks_ssrf_targets(cache_client, url):
    response = cache_client.post("/analyze-url", json={"url": url})
    assert response.status_code == 400
    assert response.json()["detail"]


def test_analyze_url_fetches_mocked_image(cache_client, monkeypatch):
    image = pattern_jpeg_bytes()

    async def fake_fetch(url: str):
        return {
            "kind": "image",
            "mime_type": "image/jpeg",
            "data": image,
            "url": "https://cdn.example.com/photo.jpg",
            "content_type": "image/jpeg",
        }

    monkeypatch.setattr("main.fetch_public_media", fake_fetch)
    response = cache_client.post(
        "/analyze-url",
        json={"url": "https://cdn.example.com/photo.jpg?token=secret"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "completed"
    assert payload["source_type"] == "url"
    assert payload["source_url"] == "https://cdn.example.com/photo.jpg"
    assert "token=secret" not in (payload.get("source_url") or "")
    assert payload["verdict"] == UNVERIFIED


def test_analyze_url_webpage_is_helpful_not_500(cache_client, monkeypatch):
    async def fake_fetch(url: str):
        return {
            "kind": "webpage",
            "url": "https://news.example.com/story",
            "content_type": "text/html",
            "message": (
                "This link points to a webpage, not a direct image or video file. "
                "Save or share the original image or video, or use the external verification links."
            ),
        }

    monkeypatch.setattr("main.fetch_public_media", fake_fetch)
    response = cache_client.post("/analyze-url", json={"url": "https://news.example.com/story"})
    assert response.status_code < 500
    payload = response.json()
    assert payload["status"] == "webpage"
    assert "webpage" in payload["message"].lower()
    assert "original" in payload["message"].lower()


def test_video_upload_samples_frames_and_retains_no_raw_file(cache_client, tmp_path):
    video = tiny_mp4_bytes(tmp_path / "clip.mp4")
    response = cache_client.post("/analyze", files={"file": ("clip.mp4", video, "video/mp4")})
    assert response.status_code == 200
    payload = response.json()
    assert payload["media_type"] == "video"
    video_info = payload.get("video") or (payload.get("details") or {}).get("video") or {}
    assert video_info.get("frames_sampled", 0) >= 1
    assert payload["verdict"] in {UNVERIFIED, SUSPICIOUS, "AI-Generated (Disclosed)", "Verified Origin"}
    assert list(cache_client.upload_dir.glob("*")) == []
    leftovers = list(Path(tempfile.gettempdir()).glob("mediaauth_*"))
    assert leftovers == []
    db_blob = cache_client.cache_db.read_bytes()
    assert video not in db_blob


def test_scan_history_persists_and_deletes(cache_client):
    first = cache_client.post("/analyze", files={"file": ("hist.jpg", jpeg_bytes(), "image/jpeg")})
    assert first.status_code == 200
    scan_id = first.json()["id"]

    listed = cache_client.get("/scans?limit=50&offset=0")
    assert listed.status_code == 200
    items = listed.json()["items"]
    assert any(item["id"] == scan_id for item in items)
    match = next(item for item in items if item["id"] == scan_id)
    assert match["source_type"] == "upload"
    assert match["media_type"] == "image"
    assert match["verdict"]
    assert "cache_hit" in match

    # Simulate a backend restart by clearing any leftover in-memory assumptions.
    detail = cache_client.get(f"/scans/{scan_id}")
    assert detail.status_code == 200
    assert detail.json()["id"] == scan_id
    assert detail.json()["evidence"]

    deleted = cache_client.delete(f"/scans/{scan_id}")
    assert deleted.status_code == 200
    missing = cache_client.get(f"/scans/{scan_id}")
    assert missing.status_code == 404

    cache_client.post("/analyze", files={"file": ("again.jpg", jpeg_bytes(), "image/jpeg")})
    cleared = cache_client.delete("/scans")
    assert cleared.status_code == 200
    assert cache_client.get("/scans").json()["items"] == []


def test_multi_model_results_are_returned_side_by_side(cache_client, monkeypatch):
    from analyzers.detectors.ensemble import EnsembleDetector
    from analyzers.detectors.huggingface import HuggingFaceDetector

    def transport_for(score_ai: float):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json=[{"label": "ai", "score": score_ai}, {"label": "hum", "score": 1.0 - score_ai}],
            )

        return httpx.MockTransport(handler)

    ensemble = EnsembleDetector(
        [
            HuggingFaceDetector(token="hf_test", model="model-a", transport=transport_for(0.91)),
            HuggingFaceDetector(token="hf_test", model="model-b", transport=transport_for(0.22)),
        ]
    )
    monkeypatch.setattr("pipeline.get_detector", lambda: ensemble)

    response = cache_client.post(
        "/analyze",
        files={"file": ("multi.jpg", jpeg_bytes(), "image/jpeg")},
    )
    assert response.status_code == 200
    payload = response.json()
    models = payload.get("models") or (payload.get("details") or {}).get("models") or []
    assert len(models) == 2
    names = {item["model_name"] for item in models}
    assert names == {"model-a", "model-b"}
    scores = {item["model_name"]: item["ai_probability"] for item in models}
    assert scores["model-a"] == pytest.approx(0.91)
    assert scores["model-b"] == pytest.approx(0.22)
    assert payload.get("agreement") == "disagree" or (payload.get("details") or {}).get("agreement") == "disagree"
    assert payload["verdict"] == UNVERIFIED
    assert payload.get("trust_score") is None
    assert payload.get("calibrated") is False
