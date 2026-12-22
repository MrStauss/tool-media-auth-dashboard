"""Honest stand-in used when no detector is configured or a provider fails."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Union

from analyzers.detectors.base import unavailable_result


class UnavailableDetector:
    def __init__(
        self,
        reason: str,
        *,
        provider: str = "disabled",
        configured: bool = False,
        model_name: str | None = None,
    ):
        self.reason = reason
        self.provider = provider
        self.configured = configured
        self.model_name = model_name

    def is_available(self) -> bool:
        return False

    def analyze_bytes(self, data: bytes) -> Dict[str, Any]:
        return unavailable_result(
            self.reason,
            provider=self.provider,
            configured=self.configured,
            model_name=self.model_name,
        )

    async def analyze_bytes_async(self, data: bytes) -> Dict[str, Any]:
        return self.analyze_bytes(data)

    async def analyze_image(self, image_path: Union[Path, bytes]) -> Dict[str, Any]:
        data = image_path if isinstance(image_path, (bytes, bytearray)) else Path(image_path).read_bytes()
        return self.analyze_bytes(bytes(data))
