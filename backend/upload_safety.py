"""Upload validation: sanitized names, size caps, magic bytes, and media decoding."""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Optional, Tuple

from fastapi import HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError

from config import ALLOWED_IMAGE_MIME_TYPES, ALLOWED_VIDEO_MIME_TYPES

try:
    import magic
except ImportError:  # pragma: no cover - optional if libmagic is missing
    magic = None


_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")

_MAGIC_SIGNATURES: Tuple[Tuple[bytes, str], ...] = (
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
    (b"II*\x00", "image/tiff"),
    (b"MM\x00*", "image/tiff"),
)


def sanitize_filename(filename: Optional[str]) -> str:
    """Return a basename with path traversal and unsafe characters removed."""
    raw = Path(filename or "upload.bin").name
    cleaned = _SAFE_NAME.sub("_", raw).strip("._")
    if not cleaned or cleaned in {".", ".."}:
        cleaned = "upload.bin"
    return cleaned[:180]


def detect_mime_from_magic(data: bytes) -> Optional[str]:
    if data.startswith(b"RIFF") and len(data) >= 12 and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"RIFF") and len(data) >= 12 and data[8:12] == b"AVI ":
        return "video/x-msvideo"
    if len(data) >= 12 and data[4:8] == b"ftyp":
        brand = data[8:12]
        if brand in {b"qt  ", b"moov"}:
            return "video/quicktime"
        if brand in {b"M4V ", b"M4VH", b"M4VP"}:
            return "video/x-m4v"
        return "video/mp4"
    if data.startswith(b"\x1aE\xdf\xa3"):
        return "video/webm"
    for signature, mime in _MAGIC_SIGNATURES:
        if data.startswith(signature):
            return mime
    if magic is not None:
        try:
            detected = magic.from_buffer(data[:2048], mime=True)
            if isinstance(detected, bytes):
                detected = detected.decode("utf-8", "replace")
            return detected
        except Exception:
            return None
    return None


def looks_like_html(data: bytes, content_type: Optional[str] = None) -> bool:
    ctype = (content_type or "").lower()
    if ctype in {"text/html", "application/xhtml+xml"}:
        return True
    head = data[:256].lstrip().lower()
    return head.startswith(b"<!doctype html") or head.startswith(b"<html") or head.startswith(b"<head")


def detect_media_kind(data: bytes, content_type: Optional[str] = None) -> Tuple[Optional[str], Optional[str]]:
    mime = detect_mime_from_magic(data)
    declared = (content_type or "").split(";")[0].strip().lower()
    if mime in ALLOWED_IMAGE_MIME_TYPES:
        return "image", mime
    if mime in ALLOWED_VIDEO_MIME_TYPES or (mime or "").startswith("video/"):
        if mime in ALLOWED_VIDEO_MIME_TYPES or declared in ALLOWED_VIDEO_MIME_TYPES:
            return "video", mime if mime in ALLOWED_VIDEO_MIME_TYPES else declared
        if mime in {"video/mp4", "video/quicktime", "video/webm", "video/x-m4v"}:
            return "video", mime
    if declared in ALLOWED_IMAGE_MIME_TYPES and mime in ALLOWED_IMAGE_MIME_TYPES:
        return "image", declared
    if declared in ALLOWED_VIDEO_MIME_TYPES and mime and mime.startswith("video/"):
        return "video", declared
    return None, mime


def decode_image(data: bytes) -> Image.Image:
    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()
        image = Image.open(io.BytesIO(data))
        image.load()
        return image
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="File is not a valid image") from exc


def current_max_upload_bytes() -> int:
    import os

    return int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))


def current_max_video_bytes() -> int:
    from config import max_video_bytes

    return max_video_bytes()


async def read_upload_bytes(file: UploadFile, max_bytes: int | None = None) -> bytes:
    max_bytes = max(current_max_upload_bytes(), current_max_video_bytes()) if max_bytes is None else max_bytes
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(64 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds the {max_bytes} byte upload limit",
            )
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise HTTPException(status_code=400, detail="Empty upload")
    return data


def validate_image_bytes(data: bytes) -> str:
    mime = detect_mime_from_magic(data)
    if mime not in ALLOWED_IMAGE_MIME_TYPES:
        raise HTTPException(
            status_code=400,
            detail="Unsupported or unrecognized file type. Upload a JPEG, PNG, WEBP, GIF, TIFF, MP4, MOV, WEBM, or M4V file.",
        )
    decode_image(data)
    return mime


def validate_media_bytes(data: bytes) -> Tuple[str, str]:
    kind, mime = detect_media_kind(data)
    if kind == "image" and mime:
        if len(data) > current_max_upload_bytes():
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds the {current_max_upload_bytes()} byte upload limit",
            )
        decode_image(data)
        return kind, mime
    if kind == "video" and mime:
        if len(data) > current_max_video_bytes():
            raise HTTPException(
                status_code=413,
                detail=f"Video exceeds the {current_max_video_bytes()} byte upload limit",
            )
        return kind, mime
    raise HTTPException(
        status_code=400,
        detail="Unsupported or unrecognized file type. Upload a JPEG, PNG, WEBP, GIF, TIFF, MP4, MOV, WEBM, or M4V file.",
    )
