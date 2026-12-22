"""Extract EXIF, PNG, IPTC/XMP, and editing-software metadata without authenticity boosts."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional, Union

from PIL import Image
from PIL.ExifTags import TAGS

from analyzers.ai_signals import collect_ai_disclosure_signals, extract_png_text, open_image

EDITING_SOFTWARE = (
    "gimp",
    "adobe photoshop",
    "photoshop",
    "affinity photo",
    "affinity",
    "pixelmator",
    "paint.net",
    "lightroom",
    "snapseed",
    "picsart",
)


def _exif_from_pillow(image: Image.Image) -> Dict[str, Any]:
    raw = {}
    try:
        exif = image.getexif()
    except Exception:
        exif = None
    if not exif:
        return raw
    for tag_id, value in exif.items():
        name = TAGS.get(tag_id, str(tag_id))
        if isinstance(value, bytes):
            try:
                value = value.decode("utf-8", "replace")
            except Exception:
                value = repr(value)
        raw[name] = value
    return raw


def _exiftool_json(path: Path) -> Dict[str, Any]:
    if not shutil.which("exiftool"):
        return {}
    try:
        result = subprocess.run(
            ["exiftool", "-json", "-a", "-u", "-n", str(path)],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if result.returncode != 0 or not result.stdout.strip():
            return {}
        payload = json.loads(result.stdout)
        if isinstance(payload, list) and payload:
            return payload[0]
    except Exception:
        return {}
    return {}


def is_editing_software(software: Optional[str]) -> bool:
    if not software:
        return False
    lowered = software.lower()
    return any(name in lowered for name in EDITING_SOFTWARE)


class MetadataAnalyzer:
    """Extract provenance-related metadata. Editing software never increases authenticity."""

    async def analyze(
        self,
        source: Union[Path, bytes],
        mime_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        if isinstance(source, Path):
            data = source.read_bytes()
            path = source
        else:
            data = source
            path = None

        image = open_image(data)
        pillow_exif = _exif_from_pillow(image)
        exiftool = _exiftool_json(path) if path is not None else {}
        png_text = extract_png_text(image) if (image.format or "").upper() == "PNG" else {}

        software = (
            exiftool.get("Software")
            or pillow_exif.get("Software")
            or png_text.get("Software")
            or image.info.get("Software")
        )
        make = exiftool.get("Make") or pillow_exif.get("Make")
        model = exiftool.get("Model") or pillow_exif.get("Model")
        digital_source = (
            exiftool.get("DigitalSourceType")
            or exiftool.get("Digital Source Type")
            or pillow_exif.get("DigitalSourceType")
        )

        extra_texts = []
        for key in ("Comment", "UserComment", "ImageDescription", "XPComment", "Parameters"):
            value = exiftool.get(key) or pillow_exif.get(key) or png_text.get(key)
            if value:
                extra_texts.append(str(value))

        ai_signals = collect_ai_disclosure_signals(
            data=data,
            image=image,
            software=str(software) if software else None,
            extra_texts=extra_texts,
            digital_source_types=[str(digital_source)] if digital_source else [],
        )

        edited = is_editing_software(str(software) if software else None)
        metadata_stripped = not any([make, model, software, pillow_exif, png_text, digital_source])
        # Completeness only. Editing software never increases this value.
        completeness = 0.3 if (make and model) else 0.0

        findings = []
        if edited:
            findings.append(
                f"Editing software is recorded in metadata ({software}). "
                "This does not prove the image is authentic."
            )
        if make and model:
            findings.append(f"Camera make/model present: {make} {model}")
        elif metadata_stripped:
            findings.append("Camera and software metadata are missing or stripped")
        findings.extend(ai_signals["reasons"])

        return {
            "exif": {
                "make": make,
                "model": model,
                "software": software,
                "datetime": exiftool.get("DateTimeOriginal") or pillow_exif.get("DateTimeOriginal"),
                "digital_source_type": digital_source,
            },
            "png_text": png_text,
            "editing_software": edited,
            "metadata_stripped": metadata_stripped,
            "ai_disclosure": ai_signals,
            "findings": findings,
            "exiftool_available": bool(exiftool) or shutil.which("exiftool") is not None,
            # Kept for API compatibility. This is a completeness score, not authenticity.
            "score": completeness,
        }
