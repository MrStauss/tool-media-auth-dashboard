from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from analyzers.ela_analyzer import ELAAnalyzer
from analyzers.metadata_analyzer import MetadataAnalyzer, is_editing_software
from analyzers.provenance import parse_manifest_store
from pipeline import analyze_bytes
from tests.conftest import iptc_ai_png_bytes, jpeg_bytes, png_bytes
from upload_safety import sanitize_filename
from verdict import (
    AI_DISCLOSED,
    SUSPICIOUS,
    UNVERIFIED,
    VERIFIED_ORIGIN,
    decide_verdict,
)


@pytest.mark.asyncio
async def test_stripped_image_is_unverified_never_authentic():
    result = await analyze_bytes(jpeg_bytes(), filename="stripped.jpg")
    assert result["verdict"] == UNVERIFIED
    assert result["verdict"].lower() != "authentic"
    assert "authentic" not in result["verdict"].lower()
    assert result["evidence"]
    assert any("never authentic" in item.lower() or "inconclusive" in item.lower() for item in result["evidence"])


@pytest.mark.asyncio
async def test_editing_software_does_not_boost_authenticity():
    analyzer = MetadataAnalyzer()
    plain = await analyzer.analyze(jpeg_bytes())
    edited = await analyzer.analyze(jpeg_bytes(software="Adobe Photoshop 25.0"))
    assert is_editing_software("Adobe Photoshop 25.0")
    assert edited["editing_software"] is True
    assert edited["score"] <= plain["score"]
    assert edited["score"] == 0.0
    assert any("does not prove" in item.lower() or "does not increase" in item.lower() for item in edited["findings"])

    result = await analyze_bytes(jpeg_bytes(software="GIMP 2.10"), filename="edited.jpg")
    assert result["verdict"] != VERIFIED_ORIGIN
    assert result["verdict"].lower() != "authentic"
    assert result["verdict"] in {UNVERIFIED, SUSPICIOUS, AI_DISCLOSED}


@pytest.mark.asyncio
async def test_png_ai_parameters_are_disclosed():
    data = png_bytes(
        text={
            "parameters": "a cat\nSteps: 20, Sampler: Euler a, CFG scale: 7, Seed: 123, Model hash: abc123",
            "Software": "ComfyUI",
        }
    )
    result = await analyze_bytes(data, filename="generated.png")
    assert result["verdict"] == AI_DISCLOSED
    assert any("ai" in item.lower() or "comfy" in item.lower() or "png" in item.lower() for item in result["evidence"])


@pytest.mark.asyncio
async def test_iptc_digital_source_type_is_disclosed():
    result = await analyze_bytes(iptc_ai_png_bytes(), filename="iptc.png")
    assert result["verdict"] == AI_DISCLOSED


def test_c2pa_manifest_is_not_valid_without_validation_status():
    store = {
        "active_manifest": "urn:uuid:1",
        "manifests": {
            "urn:uuid:1": {
                "claim_generator": "ExampleCam/1.0",
                "assertions": [{"label": "c2pa.actions", "data": {"actions": [{"action": "c2pa.created"}]}}],
                "signature_info": {"issuer": "Example"},
            }
        },
    }
    parsed = parse_manifest_store(store)
    assert parsed["exists"] is True
    assert parsed["valid"] is False


def test_c2pa_ai_claim_with_valid_signature_is_not_capture():
    store = {
        "active_manifest": "urn:uuid:2",
        "validation_state": "Valid",
        "manifests": {
            "urn:uuid:2": {
                "claim_generator": "Adobe Firefly",
                "assertions": [
                    {
                        "label": "c2pa.actions",
                        "data": {
                            "actions": [
                                {
                                    "action": "c2pa.created",
                                    "digitalSourceType": "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia",
                                }
                            ]
                        },
                    }
                ],
                "signature_info": {"issuer": "Adobe"},
            }
        },
    }
    parsed = parse_manifest_store(store, "Valid")
    assert parsed["valid"] is True
    assert parsed["ai_generated"] is True
    verdict = decide_verdict(
        c2pa=parsed,
        metadata={"ai_disclosure": {"disclosed": True, "reasons": ["C2PA AI claim"]}, "exif": {}},
        ela={"ela_score": 0.01, "suspicious_regions": []},
        detector={"available": False, "reason": "not configured"},
        mime_type="image/jpeg",
    )
    assert verdict["verdict"] == AI_DISCLOSED


def test_verified_origin_requires_valid_capture_claim():
    c2pa = {
        "exists": True,
        "valid": True,
        "ai_generated": False,
        "capture_device": True,
        "issuer": "Sony",
        "claim_generator": "Sony Camera",
    }
    verdict = decide_verdict(
        c2pa=c2pa,
        metadata={"ai_disclosure": {"disclosed": False, "reasons": []}, "exif": {}, "metadata_stripped": False},
        ela={"ela_score": 0.02, "suspicious_regions": []},
        detector={"available": False, "reason": "ML detection is not configured"},
        mime_type="image/jpeg",
    )
    assert verdict["verdict"] == VERIFIED_ORIGIN


def test_sanitize_filename_strips_paths():
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert ".." not in sanitize_filename("..\\secret.png")
    assert sanitize_filename("holiday photo!!.jpg") == "holiday_photo_.jpg"


def test_concurrent_ela_is_isolated():
    analyzer = ELAAnalyzer()
    images = [
        jpeg_bytes(color=(255, 0, 0), size=(80, 80)),
        jpeg_bytes(color=(0, 255, 0), size=(96, 64)),
        jpeg_bytes(color=(0, 0, 255), size=(70, 90)),
        png_bytes(color=(12, 34, 56), size=(50, 50)),
    ]

    def run(data: bytes):
        return analyzer.analyze_bytes(data)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(run, images * 4))

    assert all("error" not in result for result in results)
    assert all(result["ela_score"] is not None for result in results)
    # Identical inputs must keep producing identical scores under concurrency.
    red_scores = [results[i]["ela_score"] for i in range(0, len(results), 4)]
    assert len(set(red_scores)) == 1


def test_ela_rejects_undecodable_bytes():
    result = ELAAnalyzer().analyze_bytes(b"not-an-image")
    assert result["ela_score"] is None
    assert "error" in result
