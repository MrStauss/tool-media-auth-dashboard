"""Fetch a public media URL with SSRF checks, size caps, and content validation."""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple
from urllib.parse import urljoin, urlparse, urlunparse

import httpx
from fastapi import HTTPException

from config import url_fetch_max_bytes, url_fetch_timeout
from ssrf import assert_safe_redirect, validate_public_url
from upload_safety import detect_media_kind, looks_like_html

MAX_REDIRECTS = 5
HTML_MESSAGE = (
    "This link points to a webpage, not a direct image or video file. "
    "Save or share the original image or video, or use the external verification links."
)


def sanitize_source_url(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.hostname or ""
    netloc = host
    if parsed.port:
        netloc = f"{host}:{parsed.port}"
    path = parsed.path or "/"
    return urlunparse((parsed.scheme, netloc, path, "", "", ""))


def source_label_from_url(url: str) -> str:
    parsed = urlparse(sanitize_source_url(url))
    host = parsed.hostname or "link"
    path = parsed.path or "/"
    label = f"{host}{path}"
    return label[:180]


async def fetch_public_media(url: str) -> Dict[str, Any]:
    current = validate_public_url(url)
    timeout = url_fetch_timeout()
    max_bytes = url_fetch_max_bytes()
    headers = {"User-Agent": "MediaAuth-personal/2.2", "Accept": "*/*"}

    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, headers=headers) as client:
        for _ in range(MAX_REDIRECTS + 1):
            try:
                response = await client.get(current)
            except httpx.TimeoutException as exc:
                raise HTTPException(status_code=400, detail="The link timed out before media could be downloaded.") from exc
            except httpx.HTTPError as exc:
                raise HTTPException(status_code=400, detail="Could not download that link.") from exc

            if response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("location")
                if not location:
                    raise HTTPException(status_code=400, detail="The link redirected without a destination.")
                current = assert_safe_redirect(urljoin(current, location))
                continue

            if response.status_code >= 400:
                raise HTTPException(
                    status_code=400,
                    detail=f"The link returned HTTP {response.status_code}.",
                )

            content_type = (response.headers.get("content-type") or "").split(";")[0].strip().lower()
            data = response.content or b""
            if len(data) > max_bytes:
                raise HTTPException(status_code=413, detail="The linked file exceeds the download size limit.")
            if not data:
                raise HTTPException(status_code=400, detail="The link returned an empty file.")

            if looks_like_html(data, content_type):
                return {
                    "kind": "webpage",
                    "url": sanitize_source_url(current),
                    "content_type": content_type or "text/html",
                    "message": HTML_MESSAGE,
                }

            kind, mime = detect_media_kind(data, content_type=content_type)
            if kind is None:
                if content_type.startswith("text/") or content_type in {"application/json", "application/xhtml+xml"}:
                    return {
                        "kind": "webpage",
                        "url": sanitize_source_url(current),
                        "content_type": content_type,
                        "message": HTML_MESSAGE,
                    }
                raise HTTPException(
                    status_code=400,
                    detail="The link is not a supported image or video file.",
                )
            return {
                "kind": kind,
                "mime_type": mime,
                "data": data,
                "url": sanitize_source_url(current),
                "content_type": content_type or mime,
            }

    raise HTTPException(status_code=400, detail="The link redirected too many times.")
