from __future__ import annotations

import json
import sqlite3

from image_hash import dhash_hex, hamming_distance, sha256_hex
from tests.conftest import (
    jpeg_bytes,
    pattern_jpeg_bytes,
    reencoded_pattern_jpeg_bytes,
    resized_pattern_jpeg_bytes,
)
from verdict import UNVERIFIED


def test_dhash_near_duplicates_are_close():
    original = pattern_jpeg_bytes()
    reencoded = reencoded_pattern_jpeg_bytes()
    resized = resized_pattern_jpeg_bytes()
    assert sha256_hex(original) != sha256_hex(reencoded)
    assert sha256_hex(original) != sha256_hex(resized)
    assert hamming_distance(dhash_hex(original), dhash_hex(reencoded)) <= 4
    assert hamming_distance(dhash_hex(original), dhash_hex(resized)) <= 4


def test_exact_sha256_cache_hit_skips_pipeline(cache_client, monkeypatch):
    import pipeline

    calls = {"count": 0}
    original = pipeline.analyze_bytes

    async def wrapped(*args, **kwargs):
        calls["count"] += 1
        return await original(*args, **kwargs)

    monkeypatch.setattr(pipeline, "analyze_bytes", wrapped)

    data = pattern_jpeg_bytes()
    first = cache_client.post("/analyze", files={"file": ("pattern.jpg", data, "image/jpeg")})
    assert first.status_code == 200
    first_payload = first.json()
    assert first_payload["verdict"] == UNVERIFIED
    assert first_payload["cache"]["hit"] is False
    assert first_payload["cache"]["sha256"] == sha256_hex(data)
    assert calls["count"] == 1

    second = cache_client.post("/analyze", files={"file": ("pattern.jpg", data, "image/jpeg")})
    assert second.status_code == 200
    payload = second.json()
    assert payload["cache"]["hit"] is True
    assert payload["cache"]["match_type"] == "exact"
    assert payload["cache"]["hamming_distance"] == 0
    assert payload["cache"]["sha256"] == sha256_hex(data)
    assert payload["cache"]["phash"] == dhash_hex(data)
    assert payload["cache"]["cached_at"]
    assert payload["verdict"] == first_payload["verdict"]
    assert calls["count"] == 1


def test_perceptual_near_duplicate_cache_hit(cache_client, monkeypatch):
    import pipeline

    calls = {"count": 0}
    original = pipeline.analyze_bytes

    async def wrapped(*args, **kwargs):
        calls["count"] += 1
        return await original(*args, **kwargs)

    monkeypatch.setattr(pipeline, "analyze_bytes", wrapped)

    original_bytes = pattern_jpeg_bytes()
    first = cache_client.post(
        "/analyze",
        files={"file": ("pattern.jpg", original_bytes, "image/jpeg")},
    )
    assert first.status_code == 200
    assert calls["count"] == 1

    near = reencoded_pattern_jpeg_bytes()
    second = cache_client.post("/analyze", files={"file": ("pattern-reencoded.jpg", near, "image/jpeg")})
    assert second.status_code == 200
    payload = second.json()
    assert payload["cache"]["hit"] is True
    assert payload["cache"]["match_type"] == "perceptual"
    assert payload["cache"]["hamming_distance"] <= 4
    assert payload["cache"]["sha256"] == sha256_hex(near)
    assert calls["count"] == 1

    resized = resized_pattern_jpeg_bytes()
    third = cache_client.post("/analyze", files={"file": ("pattern-resized.jpg", resized, "image/jpeg")})
    assert third.status_code == 200
    resized_payload = third.json()
    assert resized_payload["cache"]["hit"] is True
    assert resized_payload["cache"]["match_type"] == "perceptual"
    assert calls["count"] == 1


def test_bypass_cache_forces_fresh_scan_and_updates_entry(cache_client, monkeypatch):
    import pipeline

    calls = {"count": 0}
    original = pipeline.analyze_bytes

    async def wrapped(*args, **kwargs):
        calls["count"] += 1
        result = await original(*args, **kwargs)
        result["verdict"] = "Unverified / Inconclusive"
        result["evidence"] = list(result.get("evidence") or []) + [f"fresh-scan-{calls['count']}"]
        return result

    monkeypatch.setattr(pipeline, "analyze_bytes", wrapped)

    data = pattern_jpeg_bytes()
    first = cache_client.post("/analyze", files={"file": ("pattern.jpg", data, "image/jpeg")})
    assert first.status_code == 200
    assert calls["count"] == 1
    assert any("fresh-scan-1" in item for item in first.json()["evidence"])

    cached = cache_client.post("/analyze", files={"file": ("pattern.jpg", data, "image/jpeg")})
    assert cached.json()["cache"]["hit"] is True
    assert calls["count"] == 1

    fresh = cache_client.post(
        "/analyze?bypass_cache=true",
        files={"file": ("pattern.jpg", data, "image/jpeg")},
    )
    assert fresh.status_code == 200
    fresh_payload = fresh.json()
    assert fresh_payload["cache"]["hit"] is False
    assert calls["count"] == 2
    assert any("fresh-scan-2" in item for item in fresh_payload["evidence"])

    updated = cache_client.post("/analyze", files={"file": ("pattern.jpg", data, "image/jpeg")})
    assert updated.json()["cache"]["hit"] is True
    assert any("fresh-scan-2" in item for item in updated.json()["evidence"])
    assert calls["count"] == 2

    form_bypass = cache_client.post(
        "/analyze",
        files={"file": ("pattern.jpg", data, "image/jpeg")},
        data={"bypass_cache": "true"},
    )
    assert form_bypass.status_code == 200
    assert form_bypass.json()["cache"]["hit"] is False
    assert calls["count"] == 3


def test_cache_and_upload_dir_do_not_retain_raw_images(cache_client):
    data = pattern_jpeg_bytes()
    response = cache_client.post("/analyze", files={"file": ("keepme.jpg", data, "image/jpeg")})
    assert response.status_code == 200
    assert list(cache_client.upload_dir.glob("*")) == []

    db_path = cache_client.cache_db
    assert db_path.exists()
    blob = db_path.read_bytes()
    assert data not in blob

    conn = sqlite3.connect(str(db_path))
    rows = conn.execute("SELECT sha256, phash, payload_json FROM scan_cache").fetchall()
    conn.close()
    assert len(rows) == 1
    sha256, phash, payload_json = rows[0]
    assert sha256 == sha256_hex(data)
    assert phash == dhash_hex(data)
    payload = json.loads(payload_json)
    serialized = json.dumps(payload)
    assert "raw" not in payload
    assert data.hex() not in serialized
    assert payload["verdict"]
    assert payload["evidence"]


def test_existing_stripped_upload_still_uncached_on_first_scan(client):
    response = client.post("/analyze", files={"file": ("stripped.jpg", jpeg_bytes(), "image/jpeg")})
    assert response.status_code == 200
    payload = response.json()
    assert payload["verdict"] == UNVERIFIED
    assert payload["cache"]["hit"] is False
    assert list(client.upload_dir.glob("*")) == []
