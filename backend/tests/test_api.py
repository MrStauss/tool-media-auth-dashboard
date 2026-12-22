from __future__ import annotations

from tests.conftest import jpeg_bytes, png_bytes
from verdict import AI_DISCLOSED, UNVERIFIED


def test_analyze_stripped_jpeg(client):
    response = client.post(
        "/analyze",
        files={"file": ("../../stripped.jpg", jpeg_bytes(), "image/jpeg")},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "completed"
    assert payload["verdict"] == UNVERIFIED
    assert payload["verdict"].lower() != "authentic"
    assert payload["filename"] == "stripped.jpg"
    assert payload["evidence"]
    heatmap = (payload.get("details") or {}).get("heatmap_base64")
    assert isinstance(heatmap, str) and heatmap.startswith("data:image/png;base64,")
    scan = client.get(f"/scans/{payload['id']}")
    assert scan.status_code == 200
    assert (scan.json().get("details") or {}).get("heatmap_base64") == heatmap
    alias = client.get(f"/result/{payload['id']}")
    assert alias.status_code == 200
    assert alias.json()["verdict"] == UNVERIFIED


def test_analyze_png_generator_metadata(client):
    data = png_bytes(text={"parameters": "Steps: 30, Sampler: DPM++ 2M, CFG scale: 5, Seed: 9"})
    response = client.post("/analyze", files={"file": ("gen.png", data, "image/png")})
    assert response.status_code == 200
    assert response.json()["verdict"] == AI_DISCLOSED


def test_rejects_non_image(client):
    response = client.post(
        "/analyze",
        files={"file": ("notes.txt", b"this is not an image", "text/plain")},
    )
    assert response.status_code == 400


def test_rejects_oversize_upload(client):
    huge = jpeg_bytes(size=(400, 400))
    assert len(huge) > 2048
    response = client.post("/analyze", files={"file": ("big.jpg", huge, "image/jpeg")})
    assert response.status_code == 413


def test_uploaded_files_are_deleted(client):
    response = client.post("/analyze", files={"file": ("keepme.jpg", jpeg_bytes(), "image/jpeg")})
    assert response.status_code == 200
    leftovers = list(client.upload_dir.glob("*"))
    assert leftovers == []


def test_editing_software_upload_is_not_authentic(client):
    response = client.post(
        "/analyze",
        files={"file": ("ps.jpg", jpeg_bytes(software="Adobe Photoshop"), "image/jpeg")},
    )
    assert response.status_code == 200
    verdict = response.json()["verdict"]
    assert verdict != "Verified Origin"
    assert "authentic" not in verdict.lower()
