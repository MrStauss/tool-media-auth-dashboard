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


@pytest.fixture
def client(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "2048")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173")

    import importlib
    import config
    import upload_safety
    import pipeline
    import main

    importlib.reload(config)
    importlib.reload(upload_safety)
    importlib.reload(pipeline)
    importlib.reload(main)
    main.UPLOAD_DIR = upload_dir
    main.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    main.analysis_db.clear()

    from fastapi.testclient import TestClient

    with TestClient(main.app) as test_client:
        test_client.upload_dir = upload_dir
        yield test_client
