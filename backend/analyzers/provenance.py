"""C2PA Content Credentials reader with real signature validation."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Union

from analyzers.ai_signals import (
    find_ai_generator_mentions,
    is_ai_digital_source_type,
    is_capture_digital_source_type,
)

VALID_STATES = {"valid", "trusted"}
AI_ASSERTION_MARKERS = (
    "c2pa.ai_generated",
    "c2pa.ai-generated",
    "trainedalgorithmicmedia",
    "compositesynthetic",
)


def _as_list(value: Any) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _walk_strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _walk_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk_strings(item)


def _collect_digital_source_types(manifest: Dict[str, Any]) -> List[str]:
    found: List[str] = []
    for text in _walk_strings(manifest):
        lowered = text.lower()
        if "digitalsourcetype" in lowered or "cv.iptc.org/newscodes/digitalsourcetype" in lowered:
            found.append(text)
        elif is_ai_digital_source_type(text) or is_capture_digital_source_type(text):
            found.append(text)
    # Also inspect structured action objects.
    for assertion in _as_list(manifest.get("assertions")):
        data = assertion.get("data") if isinstance(assertion, dict) else None
        if not isinstance(data, dict):
            continue
        for action in _as_list(data.get("actions")):
            if isinstance(action, dict):
                dst = action.get("digitalSourceType") or action.get("digital_source_type")
                if dst:
                    found.append(str(dst))
    return list(dict.fromkeys(found))


def _validation_failures(store: Dict[str, Any], manifest: Dict[str, Any]) -> List[Dict[str, Any]]:
    failures: List[Dict[str, Any]] = []
    for source in (
        store.get("validation_status"),
        manifest.get("validation_status"),
        (store.get("validation_results") or {}).get("activeManifest", {}).get("failure")
        if isinstance(store.get("validation_results"), dict)
        else None,
    ):
        for item in _as_list(source):
            if not isinstance(item, dict):
                continue
            success = item.get("success")
            code = str(item.get("code") or item.get("status") or "").lower()
            if success is False or "fail" in code or code in {"invalid", "error"}:
                failures.append(item)
    return failures


def is_signature_valid(store: Dict[str, Any], manifest: Dict[str, Any], validation_state: Optional[str]) -> bool:
    """A manifest is valid only when the SDK reports a successful validation state.

    Presence of a manifest is never treated as proof of a valid signature.
    """
    failures = _validation_failures(store, manifest)
    if failures:
        return False
    state = (validation_state or store.get("validation_state") or "").strip().lower()
    if state:
        return state in VALID_STATES
    # Older stores may omit validation_state. Require an explicit success list.
    statuses = _as_list(store.get("validation_status") or manifest.get("validation_status"))
    if statuses:
        return all(isinstance(item, dict) and item.get("success") is True for item in statuses)
    return False


def _empty_result(error: Optional[str] = None) -> Dict[str, Any]:
    result = {
        "exists": False,
        "valid": False,
        "trusted": False,
        "validation_state": None,
        "validation_status": [],
        "issuer": None,
        "claim_generator": None,
        "ai_generated": False,
        "capture_device": False,
        "digital_source_types": [],
        "assertions": [],
        "error": error,
    }
    return result


def parse_manifest_store(store: Dict[str, Any], validation_state: Optional[str] = None) -> Dict[str, Any]:
    active_id = store.get("active_manifest")
    manifests = store.get("manifests") or {}
    manifest = manifests.get(active_id) if active_id else None
    if not isinstance(manifest, dict):
        # Some SDK shapes return the active manifest directly.
        if "assertions" in store or "claim_generator" in store:
            manifest = store
        else:
            return _empty_result("C2PA data present but no active manifest")

    state = validation_state or store.get("validation_state")
    valid = is_signature_valid(store, manifest, state)
    trusted = str(state or "").strip().lower() == "trusted"
    signature_info = manifest.get("signature_info") or {}
    assertions = [
        item.get("label")
        for item in _as_list(manifest.get("assertions"))
        if isinstance(item, dict) and item.get("label")
    ]
    source_types = _collect_digital_source_types(manifest)
    claim_generator = manifest.get("claim_generator")
    if not claim_generator:
        info = manifest.get("claim_generator_info")
        if isinstance(info, list) and info and isinstance(info[0], dict):
            claim_generator = info[0].get("name")

    blob = " ".join(_walk_strings(manifest)).lower()
    ai_generated = any(is_ai_digital_source_type(item) for item in source_types)
    ai_generated = ai_generated or any(marker in blob for marker in AI_ASSERTION_MARKERS)
    ai_generated = ai_generated or bool(find_ai_generator_mentions([str(claim_generator or ""), blob]))

    capture_device = any(is_capture_digital_source_type(item) for item in source_types)
    if not capture_device:
        created = False
        for assertion in _as_list(manifest.get("assertions")):
            if not isinstance(assertion, dict):
                continue
            data = assertion.get("data") if isinstance(assertion.get("data"), dict) else {}
            for action in _as_list(data.get("actions")):
                if isinstance(action, dict) and str(action.get("action", "")).endswith("created"):
                    created = True
        issuer = str(signature_info.get("issuer") or "")
        camera_issuers = ("sony", "leica", "nikon", "canon", "fujifilm", "pixel", "samsung")
        if created and any(name in issuer.lower() or name in str(claim_generator or "").lower() for name in camera_issuers):
            capture_device = True

    return {
        "exists": True,
        "valid": valid,
        "trusted": trusted or valid,
        "validation_state": state,
        "validation_status": store.get("validation_status") or manifest.get("validation_status") or [],
        "issuer": signature_info.get("issuer"),
        "claim_generator": claim_generator,
        "ai_generated": bool(ai_generated),
        "capture_device": bool(capture_device) and not ai_generated,
        "digital_source_types": source_types,
        "assertions": assertions,
        "title": manifest.get("title"),
        "format": manifest.get("format"),
        "error": None,
    }


def read_c2pa(source: Union[str, Path, bytes], mime_type: Optional[str] = None) -> Dict[str, Any]:
    """Read and validate a C2PA manifest store from a path or raw bytes."""
    try:
        from c2pa import Reader
    except ImportError:
        return _empty_result("c2pa-python is not installed")

    reader = None
    try:
        if isinstance(source, (bytes, bytearray)):
            stream = io.BytesIO(source)
            reader = Reader.try_create(mime_type or "image/jpeg", stream)
        else:
            reader = Reader.try_create(str(source))
        if reader is None:
            return _empty_result()

        store = json.loads(reader.json())
        state = None
        if hasattr(reader, "get_validation_state"):
            state = reader.get_validation_state()
        parsed = parse_manifest_store(store, state)
        if hasattr(reader, "get_validation_results"):
            parsed["validation_results"] = reader.get_validation_results()
        return parsed
    except Exception as exc:
        message = str(exc)
        if "no JUMBF" in message or "ManifestNotFound" in type(exc).__name__:
            return _empty_result()
        return _empty_result(message)
    finally:
        if reader is not None:
            try:
                reader.close()
            except Exception:
                pass


def verify_content_credentials(file_path: Union[str, Path]) -> Dict[str, Any]:
    """Backward-compatible wrapper around the unified C2PA reader."""
    result = read_c2pa(file_path)
    if not result["exists"]:
        return {"status": "Unsigned", "trust_score": 0, "error": "No Content Credentials found", **result}
    if result["ai_generated"]:
        status = "AI Generated"
    elif result["valid"] and result["capture_device"]:
        status = "Verified Origin"
    elif result["valid"]:
        status = "Signed"
    else:
        status = "Invalid signature"
    return {"status": status, **result}
