"""Twilio WhatsApp handler that returns real pipeline verdicts."""

from __future__ import annotations

import os
from typing import Awaitable, Callable, Optional

import aiohttp
from fastapi import Request
from twilio.rest import Client
from twilio.twiml.messaging_response import MessagingResponse

from config import (
    PUBLIC_APP_URL,
    TWILIO_ACCOUNT_SID,
    TWILIO_AUTH_TOKEN,
    TWILIO_WHATSAPP_NUMBER,
)

AnalyzeCallback = Callable[..., Awaitable[object]]


class WhatsAppIntegration:
    def __init__(self, analyze_callback: Optional[AnalyzeCallback] = None):
        self.account_sid = TWILIO_ACCOUNT_SID
        self.auth_token = TWILIO_AUTH_TOKEN
        self.from_number = TWILIO_WHATSAPP_NUMBER
        self.analyze_callback = analyze_callback
        self.client = (
            Client(self.account_sid, self.auth_token)
            if self.account_sid and self.auth_token
            else None
        )

    async def handle_webhook(self, request: Request) -> str:
        form = await request.form()
        from_number = str(form.get("From", "")).replace("whatsapp:", "")
        num_media = int(form.get("NumMedia", 0) or 0)
        response = MessagingResponse()

        if num_media == 0:
            response.message(
                "Welcome to Media Authenticator.\n\n"
                "Send an image and I will check Content Credentials, disclosed AI metadata, "
                "and forensic signals. Unknown images are labeled inconclusive, never authentic."
            )
            return str(response)

        for i in range(num_media):
            media_url = form.get(f"MediaUrl{i}")
            media_type = str(form.get(f"MediaContentType{i}") or "")
            if media_type.startswith("image/"):
                result = await self._process_and_respond(str(media_url), media_type, from_number)
                response.message(self._format_result_message(result))
            else:
                response.message(f"Unsupported file type: {media_type}")
        return str(response)

    async def _process_and_respond(self, media_url: str, media_type: str, to_number: str):
        if not media_url:
            return {"status": "failed", "verdict": "Unverified / Inconclusive", "trust_score": 0}

        auth = None
        if self.account_sid and self.auth_token:
            auth = aiohttp.BasicAuth(self.account_sid, self.auth_token)

        async with aiohttp.ClientSession() as session:
            async with session.get(media_url, auth=auth) as resp:
                if resp.status != 200:
                    return {
                        "status": "failed",
                        "verdict": "Unverified / Inconclusive",
                        "trust_score": 0,
                        "evidence": ["Could not download the WhatsApp media."],
                    }
                content = await resp.read()

        if self.analyze_callback is None:
            from pipeline import analyze_bytes

            payload = await analyze_bytes(content, filename="whatsapp_media")
            result = payload
        else:
            stored = await self.analyze_callback(content, "whatsapp_media")
            result = stored.model_dump() if hasattr(stored, "model_dump") else dict(stored)

        if self.client and self.from_number and to_number:
            self.client.messages.create(
                from_=self.from_number,
                body=self._format_result_message(result),
                to=f"whatsapp:{to_number}",
            )
        return result

    def _format_result_message(self, result: dict) -> str:
        score = result.get("trust_score")
        calibrated = bool(result.get("calibrated"))
        verdict = result.get("verdict", "Unverified / Inconclusive")
        evidence = result.get("evidence") or (result.get("details") or {}).get("evidence") or []
        scan_id = result.get("id", "")
        report_url = f"{PUBLIC_APP_URL}/scans/{scan_id}" if scan_id else PUBLIC_APP_URL
        bullets = "\n".join(f"• {item}" for item in evidence[:4]) or "• No evidence bullets were produced."
        if calibrated and isinstance(score, (int, float)):
            score_line = f"*Trust Score:* {score}/100\n\n"
        else:
            score_line = "*Trust Score:* uncalibrated (categorical verdict only)\n\n"
        return (
            f"*Analysis Complete*\n\n"
            f"*Verdict:* {verdict}\n"
            f"{score_line}"
            f"*Why we labeled it this way:*\n{bullets}\n\n"
            f"View detailed report: {report_url}"
        )
