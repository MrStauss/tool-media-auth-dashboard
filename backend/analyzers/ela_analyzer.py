"""In-memory Error Level Analysis. No shared /tmp files."""

from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import Any, Dict, Union

import cv2
import numpy as np
from PIL import Image


class ELAAnalyzer:
    """Error Level Analysis for JPEG recompression artifacts."""

    def __init__(self, quality: int = 90):
        self.quality = quality

    def analyze_bytes(self, data: bytes) -> Dict[str, Any]:
        if not data:
            return {"error": "Empty image buffer", "ela_score": None}

        buffer = np.frombuffer(data, dtype=np.uint8)
        original = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
        if original is None:
            return {"error": "Could not decode image for ELA", "ela_score": None}

        ok, encoded = cv2.imencode(
            ".jpg",
            original,
            [int(cv2.IMWRITE_JPEG_QUALITY), int(self.quality)],
        )
        if not ok:
            return {"error": "Could not recompress image for ELA", "ela_score": None}

        compressed = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
        if compressed is None:
            return {"error": "Could not decode recompressed ELA image", "ela_score": None}

        if compressed.shape != original.shape:
            compressed = cv2.resize(compressed, (original.shape[1], original.shape[0]))

        diff = cv2.absdiff(original, compressed)
        diff_enhanced = cv2.convertScaleAbs(diff, alpha=10, beta=0)
        diff_gray = cv2.cvtColor(diff, cv2.COLOR_BGR2GRAY)

        _, thresh = cv2.threshold(diff_gray, 50, 255, cv2.THRESH_BINARY)
        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        min_area = (original.shape[0] * original.shape[1]) * 0.001
        suspicious_regions = []
        for contour in contours:
            area = cv2.contourArea(contour)
            if area > min_area:
                x, y, w, h = cv2.boundingRect(contour)
                suspicious_regions.append(
                    {"x": int(x), "y": int(y), "width": int(w), "height": int(h), "area": float(area)}
                )

        mean_diff = float(np.mean(diff_gray) / 255.0)
        max_diff = float(np.max(diff_gray) / 255.0)
        ela_score = min(mean_diff * 5.0, 1.0)

        return {
            "ela_score": round(ela_score, 4),
            "max_difference": round(max_diff, 4),
            "mean_difference": round(mean_diff, 4),
            "suspicious_regions": suspicious_regions[:10],
            "heatmap_base64": self._generate_heatmap_base64(diff_enhanced),
            "probabilistic": True,
            "supporting_only": True,
            "note": (
                "ELA is compression/re-save context only. Social-media recompression and ordinary "
                "JPEG edits often raise ELA, so it is not proof of AI generation."
            ),
        }

    async def analyze(self, image_path: Union[Path, bytes]) -> Dict[str, Any]:
        if isinstance(image_path, (bytes, bytearray)):
            return self.analyze_bytes(bytes(image_path))
        path = Path(image_path)
        if not path.exists():
            return {"error": "Image path does not exist", "ela_score": None}
        return self.analyze_bytes(path.read_bytes())

    def _generate_heatmap_base64(self, diff_image: np.ndarray) -> str:
        heatmap = cv2.applyColorMap(diff_image, cv2.COLORMAP_JET)
        pil_img = Image.fromarray(cv2.cvtColor(heatmap, cv2.COLOR_BGR2RGB))
        buffered = io.BytesIO()
        pil_img.save(buffered, format="PNG")
        img_str = base64.b64encode(buffered.getvalue()).decode()
        return f"data:image/png;base64,{img_str}"
