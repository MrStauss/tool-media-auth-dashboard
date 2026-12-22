"""Detect disclosed AI-generation signals from metadata, PNG chunks, and IPTC/XMP."""

from __future__ import annotations

import io
import re
from typing import Any, Dict, Iterable, List, Optional

from PIL import Image

# IPTC DigitalSourceType values that disclose algorithmic / AI generation.
AI_DIGITAL_SOURCE_TYPES = {
    "trainedalgorithmicmedia",
    "compositesynthetic",
    "compositewithtrainedalgorithmicmedia",
    "algorithmicmedia",
    "algorithmicallyenhanced",
    "digitalcreation",
}

CAPTURE_DIGITAL_SOURCE_TYPES = {
    "digitalcapture",
    "computationalcapture",
    "negativefilm",
    "positivefilm",
    "print",
}

AI_GENERATOR_PATTERNS = (
    r"stable[\s_-]?diffusion",
    r"automatic1111",
    r"comfyui",
    r"invokeai",
    r"fooocus",
    r"midjourney",
    r"dall[\s·-]?e",
    r"adobe\s*firefly",
    r"firefly",
    r"leonardo\.ai",
    r"ideogram",
    r"black\s*forest",
    r"flux\.1",
    r"novelai",
    r"craiyon",
    r"runwayml",
    r"chatgpt",
    r"openai",
    r"imagen",
    r"grok",
    r"gemini",
)

PNG_AI_KEYS = {
    "parameters",
    "prompt",
    "workflow",
    "sd-metadata",
    "dream",
    "invokeai",
    "generation_data",
    "ai_metadata",
}

PNG_AI_VALUE_HINTS = (
    "steps:",
    "sampler:",
    "cfg scale",
    "model hash",
    "seed:",
    "negative prompt",
    "comfyui",
    "stable diffusion",
)


def _normalize(value: Any) -> str:
    return str(value or "").strip()


def digital_source_type_token(value: str) -> str:
    text = value.strip().lower()
    if "/" in text:
        text = text.rsplit("/", 1)[-1]
    return re.sub(r"[^a-z0-9]", "", text)


def is_ai_digital_source_type(value: Optional[str]) -> bool:
    if not value:
        return False
    return digital_source_type_token(value) in AI_DIGITAL_SOURCE_TYPES


def is_capture_digital_source_type(value: Optional[str]) -> bool:
    if not value:
        return False
    return digital_source_type_token(value) in CAPTURE_DIGITAL_SOURCE_TYPES


def find_ai_generator_mentions(texts: Iterable[str]) -> List[str]:
    hits: List[str] = []
    for text in texts:
        lowered = text.lower()
        for pattern in AI_GENERATOR_PATTERNS:
            if re.search(pattern, lowered):
                hits.append(text.strip()[:180])
                break
    # Preserve order while dropping duplicates.
    seen = set()
    unique: List[str] = []
    for hit in hits:
        key = hit.lower()
        if key not in seen:
            seen.add(key)
            unique.append(hit)
    return unique


def extract_png_text(image: Image.Image) -> Dict[str, str]:
    info = getattr(image, "info", {}) or {}
    extracted: Dict[str, str] = {}
    for key, value in info.items():
        if isinstance(value, bytes):
            try:
                value = value.decode("utf-8", "replace")
            except Exception:
                continue
        if isinstance(value, str) and value.strip():
            extracted[str(key)] = value
    return extracted


def png_ai_fingerprints(png_text: Dict[str, str]) -> List[str]:
    findings: List[str] = []
    for key, value in png_text.items():
        key_l = key.lower()
        value_l = value.lower()
        if key_l in PNG_AI_KEYS:
            findings.append(f"PNG text chunk '{key}' contains generation metadata")
            continue
        if any(hint in value_l for hint in PNG_AI_VALUE_HINTS):
            findings.append(f"PNG text chunk '{key}' looks like AI sampler settings")
        if key_l == "workflow" or '"class_type"' in value_l or "comfyui" in value_l:
            findings.append("PNG workflow metadata matches a ComfyUI-style graph")
    findings.extend(find_ai_generator_mentions(png_text.values()))
    return list(dict.fromkeys(findings))


def extract_xmp_digital_source_types(data: bytes) -> List[str]:
    text = data.decode("latin-1", "ignore")
    matches = re.findall(
        r"DigitalSourceType[^>]*>\s*([^<\s]+)",
        text,
        flags=re.IGNORECASE,
    )
    matches += re.findall(
        r"digitalSourceType[\"'=\s:>]+([^\"'<\s]+)",
        text,
        flags=re.IGNORECASE,
    )
    return list(dict.fromkeys(matches))


def collect_ai_disclosure_signals(
    *,
    data: bytes,
    image: Optional[Image.Image],
    software: Optional[str],
    extra_texts: Optional[Iterable[str]] = None,
    digital_source_types: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    png_text: Dict[str, str] = {}
    if image is not None and (image.format or "").upper() == "PNG":
        png_text = extract_png_text(image)

    source_types = list(digital_source_types or [])
    source_types.extend(extract_xmp_digital_source_types(data))
    ai_source_types = [item for item in source_types if is_ai_digital_source_type(item)]

    texts: List[str] = []
    if software:
        texts.append(software)
    texts.extend(png_text.values())
    if extra_texts:
        texts.extend(str(item) for item in extra_texts if item)

    generator_hits = find_ai_generator_mentions(texts)
    png_hits = png_ai_fingerprints(png_text)

    disclosed = bool(ai_source_types or generator_hits or png_hits)
    reasons: List[str] = []
    if ai_source_types:
        reasons.append(
            "IPTC/XMP DigitalSourceType discloses algorithmic media: "
            + ", ".join(ai_source_types)
        )
    if png_hits:
        reasons.extend(png_hits)
    if generator_hits:
        reasons.append(
            "Metadata names an AI image generator: " + "; ".join(generator_hits[:3])
        )

    return {
        "disclosed": disclosed,
        "digital_source_types": source_types,
        "ai_digital_source_types": ai_source_types,
        "png_text_keys": sorted(png_text.keys()),
        "generator_mentions": generator_hits,
        "png_fingerprints": png_hits,
        "reasons": reasons,
    }


def open_image(data: bytes) -> Image.Image:
    image = Image.open(io.BytesIO(data))
    image.load()
    return image
