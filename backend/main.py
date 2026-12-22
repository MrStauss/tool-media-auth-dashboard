from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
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
from upload_safety import read_upload_bytes, sanitize_filename, validate_image_bytes

app = FastAPI(
    title="Media Authentication API",
    description="Personal media checker: provenance, metadata, forensics, optional ML detector, and local hash cache",
    version="2.1.0",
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
    trust_score: float
    verdict: str
    confidence: str
    metadata_score: float
    forensic_score: float
    details: Dict[str, Any]
    created_at: str
    evidence: List[str] = Field(default_factory=list)
    mime_type: Optional[str] = None
    cache: Optional[Dict[str, Any]] = None


analysis_db: Dict[str, AnalysisResult] = {}


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _store_result(analysis_id: str, filename: str, payload: Dict[str, Any]) -> AnalysisResult:
    details = dict(payload.get("details") or {})
    details["evidence"] = payload.get("evidence") or []
    details["why"] = payload.get("why") or payload.get("evidence") or []
    details["c2pa_raw"] = payload.get("c2pa")
    details["ela"] = payload.get("ela")
    details["detector"] = payload.get("detector")
    details["cache"] = payload.get("cache")
    # Heatmap is stripped from the ELA summary; keep it on the stored scan so the
    # checker UI can toggle the probabilistic visual aid.
    details["heatmap_base64"] = payload.get("heatmap_base64")
    result = AnalysisResult(
        id=analysis_id,
        filename=filename,
        status=payload.get("status", "completed"),
        trust_score=float(payload.get("trust_score") or 0.0),
        verdict=payload.get("verdict") or "Unverified / Inconclusive",
        confidence=payload.get("confidence") or "low",
        metadata_score=float(payload.get("metadata_score") or 0.0),
        forensic_score=float(payload.get("forensic_score") or 0.0),
        details=details,
        created_at=_utcnow(),
        evidence=payload.get("evidence") or [],
        mime_type=payload.get("mime_type"),
        cache=payload.get("cache"),
    )
    analysis_db[analysis_id] = result
    return result


async def save_and_analyze(
    data: bytes,
    original_filename: str,
    *,
    bypass_cache: bool = False,
) -> AnalysisResult:
    validate_image_bytes(data)
    analysis_id = str(uuid.uuid4())[:12]
    safe_name = sanitize_filename(original_filename)
    pending = AnalysisResult(
        id=analysis_id,
        filename=safe_name,
        status="processing",
        trust_score=0.0,
        verdict="pending",
        confidence="low",
        metadata_score=0.0,
        forensic_score=0.0,
        details={},
        created_at=_utcnow(),
    )
    analysis_db[analysis_id] = pending
    try:
        payload = await analyze_with_cache(
            data,
            filename=safe_name,
            bypass_cache=bypass_cache,
        )
        return _store_result(analysis_id, safe_name, payload)
    except HTTPException:
        raise
    except Exception as exc:
        failed = AnalysisResult(
            id=analysis_id,
            filename=safe_name,
            status="failed",
            trust_score=0.0,
            verdict="Unverified / Inconclusive",
            confidence="low",
            metadata_score=0.0,
            forensic_score=0.0,
            details={"error": str(exc)},
            created_at=_utcnow(),
            evidence=["Analysis failed before a verdict could be produced."],
        )
        analysis_db[analysis_id] = failed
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
                "2": f"{int(result.trust_score)}%",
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
):
    data = await read_upload_bytes(file)
    force_fresh = _truthy(bypass_cache) or _truthy(bypass_cache_form)
    return await save_and_analyze(
        data,
        file.filename or "upload.bin",
        bypass_cache=force_fresh,
    )


@app.get("/scans/{scan_id}", response_model=AnalysisResult)
async def get_scan(scan_id: str):
    if scan_id not in analysis_db:
        raise HTTPException(status_code=404, detail="Scan not found")
    return analysis_db[scan_id]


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

    import httpx

    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.get(media_url)
        response.raise_for_status()
        media_bytes = response.content

    result = await save_and_analyze(media_bytes, media.get("fileName") or "whatsapp_media.jpg")
    if from_number:
        _notify_twilio(from_number, result)
    return {"status": "success", "id": result.id, "verdict": result.verdict}


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)
