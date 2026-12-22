from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from config import (
    PUBLIC_APP_URL,
    TWILIO_ACCOUNT_SID,
    TWILIO_AUTH_TOKEN,
    TWILIO_CONTENT_SID,
    TWILIO_WHATSAPP_NUMBER,
    cors_allow_credentials,
    cors_origins,
)
from integrations.whatsapp import WhatsAppIntegration
from pipeline import analyze_with_cache
from scan_store import clear_scans, delete_scan, get_scan as load_scan, list_scans, save_scan
from upload_safety import read_upload_bytes, sanitize_filename, validate_media_bytes
from url_fetch import fetch_public_media, sanitize_source_url, source_label_from_url

app = FastAPI(
    title="Media Authentication API",
    description="Personal media checker: provenance, metadata, forensics, optional ML detector, and local hash cache",
    version="2.2.0",
)

_origins = cors_origins()
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=cors_allow_credentials(_origins),
    allow_methods=["*"],
    allow_headers=["*"],
)


class AnalysisResult(BaseModel):
    id: str
    filename: str
    status: str
    trust_score: Optional[float] = None
    calibrated: bool = False
    verdict: str
    confidence: str
    metadata_score: float
    forensic_score: float
    details: Dict[str, Any]
    created_at: str
    evidence: List[str] = Field(default_factory=list)
    mime_type: Optional[str] = None
    media_type: Optional[str] = None
    cache: Optional[Dict[str, Any]] = None
    models: List[Dict[str, Any]] = Field(default_factory=list)
    agreement: Optional[str] = None
    evidence_tracks: Optional[Dict[str, Any]] = None
    frequency: Optional[Dict[str, Any]] = None
    source_type: Optional[str] = None
    source_label: Optional[str] = None
    source_url: Optional[str] = None
    video: Optional[Dict[str, Any]] = None


class AnalyzeUrlRequest(BaseModel):
    url: str
    bypass_cache: bool = False


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _store_result(
    analysis_id: str,
    filename: str,
    payload: Dict[str, Any],
    *,
    source_type: str = "upload",
    source_label: Optional[str] = None,
    source_url: Optional[str] = None,
) -> AnalysisResult:
    details = dict(payload.get("details") or {})
    details["evidence"] = payload.get("evidence") or []
    details["why"] = payload.get("why") or payload.get("evidence") or []
    details["c2pa_raw"] = payload.get("c2pa")
    details["ela"] = payload.get("ela")
    details["detector"] = payload.get("detector")
    details["cache"] = payload.get("cache")
    details["models"] = payload.get("models") or (payload.get("detector") or {}).get("models") or []
    details["video"] = payload.get("video") or details.get("video")
    details["heatmap_base64"] = payload.get("heatmap_base64")
    details["source_url"] = source_url
    details["evidence_tracks"] = payload.get("evidence_tracks") or details.get("evidence_tracks")
    details["frequency"] = payload.get("frequency") or details.get("frequency")
    details["agreement"] = payload.get("agreement") or details.get("agreement")
    details["calibrated"] = bool(payload.get("calibrated"))
    raw_trust = payload.get("trust_score")
    trust_score = float(raw_trust) if isinstance(raw_trust, (int, float)) else None
    result = AnalysisResult(
        id=analysis_id,
        filename=filename,
        status=payload.get("status", "completed"),
        trust_score=trust_score,
        calibrated=bool(payload.get("calibrated")),
        verdict=payload.get("verdict") or "Unverified / Inconclusive",
        confidence=payload.get("confidence") or "low",
        metadata_score=float(payload.get("metadata_score") or 0.0),
        forensic_score=float(payload.get("forensic_score") or 0.0),
        details=details,
        created_at=_utcnow(),
        evidence=payload.get("evidence") or [],
        mime_type=payload.get("mime_type"),
        media_type=payload.get("media_type") or "image",
        cache=payload.get("cache"),
        models=details["models"],
        agreement=details.get("agreement") or (payload.get("detector") or {}).get("agreement"),
        evidence_tracks=details.get("evidence_tracks"),
        frequency=details.get("frequency"),
        source_type=source_type,
        source_label=source_label or filename,
        source_url=source_url,
        video=details.get("video"),
    )
    save_scan(result.model_dump())
    return result


async def save_and_analyze(
    data: bytes,
    original_filename: str,
    *,
    bypass_cache: bool = False,
    source_type: str = "upload",
    source_url: Optional[str] = None,
) -> AnalysisResult:
    validate_media_bytes(data)
    analysis_id = str(uuid.uuid4())[:12]
    safe_name = sanitize_filename(original_filename)
    try:
        payload = await analyze_with_cache(
            data,
            filename=safe_name,
            bypass_cache=bypass_cache,
        )
        return _store_result(
            analysis_id,
            safe_name,
            payload,
            source_type=source_type,
            source_label=source_label_from_url(source_url) if source_url else safe_name,
            source_url=source_url,
        )
    except HTTPException:
        raise
    except Exception as exc:
        failed = AnalysisResult(
            id=analysis_id,
            filename=safe_name,
            status="failed",
            trust_score=None,
            calibrated=False,
            verdict="Unverified / Inconclusive",
            confidence="low",
            metadata_score=0.0,
            forensic_score=0.0,
            details={"error": str(exc)},
            created_at=_utcnow(),
            evidence=["Analysis failed before a verdict could be produced."],
            source_type=source_type,
            source_label=safe_name,
            source_url=source_url,
        )
        save_scan(failed.model_dump())
        return failed


def _notify_twilio(to_number: str, result: AnalysisResult) -> None:
    if not (to_number and TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN and TWILIO_CONTENT_SID):
        return
    try:
        from twilio.rest import Client

        client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
        content_vars = json.dumps(
            {
                "1": result.verdict,
                "2": "uncalibrated" if result.trust_score is None else f"{int(result.trust_score)}%",
                "3": f"{PUBLIC_APP_URL}/scans/{result.id}",
            }
        )
        client.messages.create(
            from_=TWILIO_WHATSAPP_NUMBER,
            to=to_number,
            content_sid=TWILIO_CONTENT_SID,
            content_variables=content_vars,
        )
    except Exception as exc:
        print(f"Twilio Template Error: {exc}")


@app.get("/health")
async def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.post("/analyze", response_model=AnalysisResult)
async def analyze_media(
    file: UploadFile = File(...),
    bypass_cache: bool = Query(False),
    bypass_cache_form: Optional[str] = Form(None, alias="bypass_cache"),
    source_type: Optional[str] = Form(None),
):
    data = await read_upload_bytes(file)
    force_fresh = _truthy(bypass_cache) or _truthy(bypass_cache_form)
    kind_source = source_type if source_type in {"upload", "paste", "url"} else "upload"
    return await save_and_analyze(
        data,
        file.filename or "upload.bin",
        bypass_cache=force_fresh,
        source_type=kind_source,
    )


@app.post("/analyze-url")
async def analyze_url(body: AnalyzeUrlRequest):
    fetched = await fetch_public_media(body.url)
    if fetched.get("kind") == "webpage":
        return JSONResponse(
            status_code=200,
            content={
                "status": "webpage",
                "verdict": "Unverified / Inconclusive",
                "media_type": None,
                "source_type": "url",
                "source_url": fetched.get("url"),
                "source_label": source_label_from_url(fetched.get("url") or body.url),
                "message": fetched.get("message"),
                "evidence": [fetched.get("message")],
            },
        )
    filename = source_label_from_url(fetched["url"]).replace("/", "_") or "linked_media"
    return await save_and_analyze(
        fetched["data"],
        filename,
        bypass_cache=body.bypass_cache,
        source_type="url",
        source_url=fetched["url"],
    )


@app.get("/scans")
async def list_scan_history(limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    return {"items": list_scans(limit=limit, offset=offset), "limit": limit, "offset": offset}


@app.delete("/scans")
async def clear_scan_history():
    deleted = clear_scans()
    return {"deleted": deleted}


@app.get("/scans/{scan_id}", response_model=AnalysisResult)
async def get_scan(scan_id: str):
    stored = load_scan(scan_id)
    if not stored:
        raise HTTPException(status_code=404, detail="Scan not found")
    return stored


@app.delete("/scans/{scan_id}")
async def delete_scan_history(scan_id: str):
    if not delete_scan(scan_id):
        raise HTTPException(status_code=404, detail="Scan not found")
    return {"deleted": True, "id": scan_id}


@app.get("/result/{scan_id}", response_model=AnalysisResult)
async def get_result_alias(scan_id: str):
    """Backward-compatible alias for older clients that still call /result/{id}."""
    return await get_scan(scan_id)


@app.post("/webhooks/whatsapp")
async def whatsapp_webhook(request: Request):
    integration = WhatsAppIntegration(analyze_callback=save_and_analyze)
    return await integration.handle_webhook(request)


@app.post("/webhooks/evolution")
async def evolution_webhook(request: Request):
    data = await request.json()
    if data.get("event") != "messages.upsert":
        return {"status": "ignored"}

    payload = data.get("data") or {}
    message = payload.get("message") or {}
    key = payload.get("key") or {}
    from_number = key.get("remoteJid")
    media_type = (
        "imageMessage"
        if "imageMessage" in message
        else "videoMessage"
        if "videoMessage" in message
        else None
    )
    if not media_type:
        return {"status": "ignored", "reason": "no media"}

    media = message.get(media_type) or {}
    media_url = media.get("url") or payload.get("mediaUrl") or data.get("mediaUrl")
    if not media_url:
        return {
            "status": "accepted",
            "analyzed": False,
            "reason": "Evolution media URL missing; sender id is not a file path",
            "from": from_number,
        }

    fetched = await fetch_public_media(media_url)
    if fetched.get("kind") == "webpage" or "data" not in fetched:
        return {"status": "accepted", "analyzed": False, "reason": fetched.get("message") or "not media"}

    result = await save_and_analyze(
        fetched["data"],
        media.get("fileName") or "whatsapp_media.jpg",
        source_type="url",
        source_url=sanitize_source_url(media_url),
    )
    if from_number:
        _notify_twilio(from_number, result)
    return {"status": "success", "id": result.id, "verdict": result.verdict}


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)
