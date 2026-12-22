"""Local SQLite scan cache. Stores hashes and verdict metadata, never raw images."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from config import phash_max_distance, scan_cache_db_path, scan_cache_enabled
from image_hash import dhash_hex, hamming_distance, sha256_hex

_LOCK = threading.Lock()
_CONNECTIONS: Dict[str, sqlite3.Connection] = {}

CACHE_MISS = {
    "hit": False,
    "match_type": None,
    "hamming_distance": None,
}


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def compute_hashes(data: bytes, *, perceptual: bool = True) -> Dict[str, str]:
    digest = sha256_hex(data)
    if not perceptual:
        return {"sha256": digest, "phash": digest[:16]}
    return {"sha256": digest, "phash": dhash_hex(data)}


def cache_metadata(
    *,
    hit: bool,
    sha256: str,
    phash: str,
    match_type: Optional[str] = None,
    distance: Optional[int] = None,
    cached_at: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "hit": hit,
        "match_type": match_type,
        "hamming_distance": 0 if hit and match_type == "exact" else distance,
        "sha256": sha256,
        "phash": phash,
        "cached_at": cached_at,
    }


def _connect(path: Path) -> sqlite3.Connection:
    key = str(path.resolve()) if path.parent.exists() or path.exists() else str(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    key = str(path.resolve())
    conn = _CONNECTIONS.get(key)
    if conn is not None:
        return conn
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS scan_cache (
            sha256 TEXT PRIMARY KEY,
            phash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            cached_at TEXT NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_scan_cache_phash ON scan_cache(phash)")
    conn.commit()
    _CONNECTIONS[key] = conn
    return conn


def reset_cache_connections() -> None:
    with _LOCK:
        for conn in _CONNECTIONS.values():
            try:
                conn.close()
            except Exception:
                pass
        _CONNECTIONS.clear()


def _sanitize_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    cleaned = json.loads(json.dumps(payload, default=str))
    for key in ("raw", "image_bytes", "file_bytes", "data", "upload_bytes"):
        cleaned.pop(key, None)
    cleaned.pop("cache", None)
    return cleaned


def lookup(data: bytes, *, perceptual: bool = True) -> Optional[Dict[str, Any]]:
    if not scan_cache_enabled():
        return None
    hashes = compute_hashes(data, perceptual=perceptual)
    path = scan_cache_db_path()
    with _LOCK:
        conn = _connect(path)
        row = conn.execute(
            "SELECT sha256, phash, payload_json, cached_at FROM scan_cache WHERE sha256 = ?",
            (hashes["sha256"],),
        ).fetchone()
        if row:
            payload = json.loads(row["payload_json"])
            payload["cache"] = cache_metadata(
                hit=True,
                sha256=hashes["sha256"],
                phash=hashes["phash"],
                match_type="exact",
                distance=0,
                cached_at=row["cached_at"],
            )
            return payload

        if not perceptual:
            return None

        max_distance = phash_max_distance()
        best = None
        best_distance = max_distance + 1
        for candidate in conn.execute(
            "SELECT sha256, phash, payload_json, cached_at FROM scan_cache"
        ):
            distance = hamming_distance(hashes["phash"], candidate["phash"])
            if distance <= max_distance and distance < best_distance:
                best = candidate
                best_distance = distance
        if best is None:
            return None
        payload = json.loads(best["payload_json"])
        payload["cache"] = cache_metadata(
            hit=True,
            sha256=hashes["sha256"],
            phash=hashes["phash"],
            match_type="perceptual",
            distance=best_distance,
            cached_at=best["cached_at"],
        )
        return payload


def store(data: bytes, payload: Dict[str, Any], *, perceptual: bool = True) -> Dict[str, Any]:
    hashes = compute_hashes(data, perceptual=perceptual)
    cached_at = _utcnow()
    metadata = cache_metadata(
        hit=False,
        sha256=hashes["sha256"],
        phash=hashes["phash"],
        cached_at=cached_at,
    )
    if not scan_cache_enabled():
        result = dict(payload)
        result["cache"] = metadata
        return result

    cleaned = _sanitize_payload(payload)
    path = scan_cache_db_path()
    with _LOCK:
        conn = _connect(path)
        conn.execute(
            """
            INSERT INTO scan_cache (sha256, phash, payload_json, cached_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(sha256) DO UPDATE SET
                phash = excluded.phash,
                payload_json = excluded.payload_json,
                cached_at = excluded.cached_at
            """,
            (hashes["sha256"], hashes["phash"], json.dumps(cleaned), cached_at),
        )
        conn.commit()
    result = dict(payload)
    result["cache"] = metadata
    return result


def cache_contains_raw_bytes(data: bytes) -> bool:
    """Return True if the SQLite file appears to contain the raw upload bytes."""
    path = scan_cache_db_path()
    if not path.exists() or not data:
        return False
    blob = path.read_bytes()
    return data in blob
