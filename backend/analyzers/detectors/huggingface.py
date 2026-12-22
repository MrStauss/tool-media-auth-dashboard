"""Hugging Face Inference API adapter for AI-vs-human image classification."""

from __future__ import annotations

from typing import Any, Dict, Optional

import httpx

from analyzers.detectors.base import scored_result, unavailable_result
from analyzers.detectors.labels import ai_probability_from_labels, classification_items
from config import (
    hf_api_token,
    hf_detector_model,
    hf_inference_timeout,
    hf_inference_url,
)


def inference_endpoint(model: str, base_url: Optional[str] = None) -> str:
    base = (base_url or hf_inference_url()).rstrip("/")
    if base.endswith("/models"):
        return f"{base}/{model}"
    if model in base:
        return base
    return f"{base}/{model}"


class HuggingFaceDetector:
    provider = "huggingface"

    def __init__(
        self,
        *,
        token: Optional[str] = None,
        model: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: Optional[float] = None,
        transport: Optional[httpx.BaseTransport] = None,
    ):
        self.token = token if token is not None else hf_api_token()
        self.model = model or hf_detector_model()
        self.base_url = base_url or hf_inference_url()
        self.timeout = timeout if timeout is not None else hf_inference_timeout()
        self.transport = transport

    def is_available(self) -> bool:
        return bool(self.token)

    def analyze_bytes(self, data: bytes) -> Dict[str, Any]:
        if not self.token:
            return unavailable_result(
                "Hugging Face detector is selected but HF_API_TOKEN is not set. No ML score was produced.",
                provider=self.provider,
                configured=False,
                model_name=self.model,
            )
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
                response = client.post(
                    inference_endpoint(self.model, self.base_url),
                    headers=self._headers(),
                    content=data,
                )
        except httpx.TimeoutException:
            return self._failure("Hugging Face detector request timed out. No ML score was produced.")
        except httpx.HTTPError as exc:
            return self._failure(f"Hugging Face detector request failed: {exc}. No ML score was produced.")
        return self._parse_response(response)

    async def analyze_bytes_async(self, data: bytes) -> Dict[str, Any]:
        if not self.token:
            return unavailable_result(
                "Hugging Face detector is selected but HF_API_TOKEN is not set. No ML score was produced.",
                provider=self.provider,
                configured=False,
                model_name=self.model,
            )
        try:
            async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as client:
                response = await client.post(
                    inference_endpoint(self.model, self.base_url),
                    headers=self._headers(),
                    content=data,
                )
        except httpx.TimeoutException:
            return self._failure("Hugging Face detector request timed out. No ML score was produced.")
        except httpx.HTTPError as exc:
            return self._failure(f"Hugging Face detector request failed: {exc}. No ML score was produced.")
        return self._parse_response(response)

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/octet-stream",
            "Accept": "application/json",
        }

    def _failure(self, reason: str) -> Dict[str, Any]:
        return unavailable_result(
            reason,
            provider=self.provider,
            configured=True,
            model_name=self.model,
        )

    def _parse_response(self, response: httpx.Response) -> Dict[str, Any]:
        if response.status_code >= 400:
            detail = _error_detail(response)
            return self._failure(
                f"Hugging Face detector returned HTTP {response.status_code}"
                + (f": {detail}" if detail else "")
                + ". No ML score was produced."
            )
        try:
            payload = response.json()
        except ValueError:
            return self._failure("Hugging Face detector returned a non-JSON response. No ML score was produced.")

        if isinstance(payload, dict) and payload.get("error"):
            return self._failure(
                f"Hugging Face detector error: {payload.get('error')}. No ML score was produced."
            )

        items = classification_items(payload)
        probability, error = ai_probability_from_labels(items)
        if probability is None:
            return self._failure(error or "Hugging Face detector labels could not be parsed. No ML score was produced.")
        return scored_result(
            provider=self.provider,
            model_name=self.model,
            ai_probability=probability,
            extra={"labels": items},
        )


def _error_detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        text = (response.text or "").strip()
        return text[:180]
    if isinstance(payload, dict):
        return str(payload.get("error") or payload.get("message") or "")[:180]
    return str(payload)[:180]
