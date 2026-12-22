from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
from PIL import Image, PngImagePlugin
from PIL.ExifTags import Base as ExifBase

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def jpeg_bytes(color=(40, 80, 120), size=(64, 64), software: str | None = None) -> bytes:
    image = Image.new("RGB", size, color)
    buffer = io.BytesIO()
    save_kwargs = {"format": "JPEG", "quality": 95}
    if software:
        exif = Image.Exif()
        exif[ExifBase.Software] = software
        save_kwargs["exif"] = exif
    image.save(buffer, **save_kwargs)
    return buffer.getvalue()


def pattern_image(size=(96, 96)) -> Image.Image:
    image = Image.new("RGB", size)
    pixels = image.load()
    width, height = size
    for y in range(height):
        for x in range(width):
            pixels[x, y] = ((x * 7) % 256, (y * 11) % 256, ((x * 3) + (y * 5)) % 256)
    return image


def pattern_jpeg_bytes(size=(96, 96), quality: int = 95) -> bytes:
    buffer = io.BytesIO()
    pattern_image(size).save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue()


def reencoded_pattern_jpeg_bytes(size=(96, 96), quality: int = 55) -> bytes:
    original = Image.open(io.BytesIO(pattern_jpeg_bytes(size=size, quality=95)))
    buffer = io.BytesIO()
    original.convert("RGB").save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue()


def resized_pattern_jpeg_bytes(size=(96, 96), resized=(90, 90), quality: int = 85) -> bytes:
    original = pattern_image(size).resize(resized, Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    original.save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue()


def png_bytes(color=(10, 20, 30), size=(64, 64), text: dict | None = None) -> bytes:
    image = Image.new("RGB", size, color)
    buffer = io.BytesIO()
    pnginfo = PngImagePlugin.PngInfo()
    for key, value in (text or {}).items():
        pnginfo.add_text(key, value)
    image.save(buffer, format="PNG", pnginfo=pnginfo)
    return buffer.getvalue()


def iptc_ai_png_bytes() -> bytes:
    image = Image.new("RGB", (48, 48), (200, 10, 10))
    buffer = io.BytesIO()
    pnginfo = PngImagePlugin.PngInfo()
    xmp = """<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?>
    <x:xmpmeta xmlns:x="adobe:ns:meta/">
      <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
        <rdf:Description rdf:about=""
          xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/"
          Iptc4xmpExt:DigitalSourceType="http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"/>
      </rdf:RDF>
    </x:xmpmeta>
    <?xpacket end="w"?>"""
    pnginfo.add_itxt("XML:com.adobe.xmp", xmp)
    image.save(buffer, format="PNG", pnginfo=pnginfo)
    return buffer.getvalue()


def _reload_app(monkeypatch, upload_dir: Path, cache_db: Path, max_upload_bytes: str):
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("MAX_UPLOAD_BYTES", max_upload_bytes)
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173")
    monkeypatch.setenv("SCAN_CACHE_DB_PATH", str(cache_db))
    monkeypatch.setenv("SCAN_CACHE_ENABLED", "true")
    monkeypatch.setenv("DETECTOR_PROVIDER", "auto")
    monkeypatch.delenv("HF_API_TOKEN", raising=False)
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.delenv("HF_DETECTOR_MODELS", raising=False)
    monkeypatch.delenv("DETECTOR_MODEL_PATH", raising=False)
    monkeypatch.delenv("ONNX_MODELS_JSON", raising=False)
    monkeypatch.delenv("ONNX_MODELS_CONFIG", raising=False)
    monkeypatch.setenv("MAX_VIDEO_SIZE_MB", "50")

    import importlib
    import config
    import upload_safety
    import scan_cache
    import scan_store
    import pipeline
    import main

    scan_cache.reset_cache_connections()
    importlib.reload(config)
    importlib.reload(upload_safety)
    importlib.reload(scan_cache)
    importlib.reload(scan_store)
    importlib.reload(pipeline)
    importlib.reload(main)
    return main


@pytest.fixture
def client(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    cache_db = tmp_path / "scan_cache.sqlite3"
    main = _reload_app(monkeypatch, upload_dir, cache_db, "2048")

    from fastapi.testclient import TestClient

    with TestClient(main.app) as test_client:
        test_client.upload_dir = upload_dir
        test_client.cache_db = cache_db
        yield test_client

    import scan_cache

    scan_cache.reset_cache_connections()


@pytest.fixture
def cache_client(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    cache_db = tmp_path / "scan_cache.sqlite3"
    main = _reload_app(monkeypatch, upload_dir, cache_db, str(2 * 1024 * 1024))

    from fastapi.testclient import TestClient

    with TestClient(main.app) as test_client:
        test_client.upload_dir = upload_dir
        test_client.cache_db = cache_db
        test_client.main = main
        yield test_client

    import scan_cache

    scan_cache.reset_cache_connections()
