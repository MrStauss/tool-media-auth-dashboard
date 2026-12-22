"""Persistent SQLite scan history. Stores structured results, never raw media bytes."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from scan_cache import _LOCK, _connect
from config import scan_cache_db_path


def _ensure_schema(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS scans (
            id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            source_type TEXT,
            source_label TEXT,
            media_type TEXT,
            verdict TEXT,
            confidence_band TEXT,
            ai_probability REAL,
            cache_hit INTEGER,
            payload_json TEXT NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_scans_created_at ON scans(created_at DESC)")
    conn.commit()


def _conn():
    conn = _connect(scan_cache_db_path())
    _ensure_schema(conn)
    return conn


def save_scan(record: Dict[str, Any]) -> Dict[str, Any]:
    payload = json.loads(json.dumps(record, default=str))
    for key in ("raw", "image_bytes", "file_bytes", "data", "upload_bytes", "video_bytes"):
        payload.pop(key, None)
    detector = (payload.get("details") or {}).get("detector") or payload.get("detector") or {}
    cache = payload.get("cache") or (payload.get("details") or {}).get("cache") or {}
    with _LOCK:
        conn = _conn()
        conn.execute(
            """
            INSERT INTO scans (
                id, created_at, source_type, source_label, media_type, verdict,
                confidence_band, ai_probability, cache_hit, payload_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                created_at = excluded.created_at,
                source_type = excluded.source_type,
                source_label = excluded.source_label,
                media_type = excluded.media_type,
                verdict = excluded.verdict,
                confidence_band = excluded.confidence_band,
                ai_probability = excluded.ai_probability,
                cache_hit = excluded.cache_hit,
                payload_json = excluded.payload_json
            """,
            (
                payload["id"],
                payload.get("created_at"),
                payload.get("source_type"),
                payload.get("source_label") or payload.get("filename"),
                payload.get("media_type"),
                payload.get("verdict"),
                detector.get("confidence_band") or payload.get("confidence"),
                detector.get("ai_probability", detector.get("fake_probability")),
                1 if cache.get("hit") else 0,
                json.dumps(payload),
            ),
        )
        conn.commit()
    return payload


def get_scan(scan_id: str) -> Optional[Dict[str, Any]]:
    with _LOCK:
        conn = _conn()
        row = conn.execute("SELECT payload_json FROM scans WHERE id = ?", (scan_id,)).fetchone()
    if not row:
        return None
    return json.loads(row["payload_json"])


def list_scans(*, limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
    limit = min(100, max(1, int(limit)))
    offset = max(0, int(offset))
    with _LOCK:
        conn = _conn()
        rows = conn.execute(
            """
            SELECT id, created_at, source_type, source_label, media_type, verdict,
                   confidence_band, ai_probability, cache_hit, payload_json
            FROM scans
            ORDER BY created_at DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ).fetchall()
    items: List[Dict[str, Any]] = []
    for row in rows:
        payload = json.loads(row["payload_json"])
        evidence = payload.get("evidence") or (payload.get("details") or {}).get("evidence") or []
        items.append(
            {
                "id": row["id"],
                "created_at": row["created_at"],
                "source_type": row["source_type"] or "upload",
                "source_label": row["source_label"] or payload.get("filename"),
                "media_type": row["media_type"] or payload.get("media_type") or "image",
                "verdict": row["verdict"],
                "confidence_band": row["confidence_band"],
                "ai_probability": row["ai_probability"],
                "cache_hit": bool(row["cache_hit"]),
                "evidence": evidence[:3],
                "filename": payload.get("filename"),
            }
        )
    return items


def delete_scan(scan_id: str) -> bool:
    with _LOCK:
        conn = _conn()
        cursor = conn.execute("DELETE FROM scans WHERE id = ?", (scan_id,))
        conn.commit()
        return cursor.rowcount > 0


def clear_scans() -> int:
    with _LOCK:
        conn = _conn()
        cursor = conn.execute("DELETE FROM scans")
        conn.commit()
        return cursor.rowcount
