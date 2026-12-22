"""Environment-backed configuration. Never hardcode secrets or personal URLs."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BACKEND_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(BACKEND_DIR / "uploads")))

MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
ALLOWED_IMAGE_MIME_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/gif",
    "image/tiff",
}

TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
TWILIO_WHATSAPP_NUMBER = os.getenv("TWILIO_WHATSAPP_NUMBER", "")
TWILIO_CONTENT_SID = os.getenv("TWILIO_CONTENT_SID", "")
PUBLIC_APP_URL = os.getenv("PUBLIC_APP_URL", "http://localhost:5173").rstrip("/")
API_URL = os.getenv("API_URL", "http://localhost:8000").rstrip("/")
DETECTOR_MODEL_PATH = os.getenv("DETECTOR_MODEL_PATH", "").strip()

# ELA is probabilistic. Only extreme JPEG recompression error counts as a strong signal.
ELA_STRONG_SCORE = float(os.getenv("ELA_STRONG_SCORE", "0.45"))
DETECTOR_FAKE_THRESHOLD = float(os.getenv("DETECTOR_FAKE_THRESHOLD", "0.80"))


def cors_origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    origins = [item.strip() for item in raw.split(",") if item.strip()]
    return origins or ["http://localhost:5173"]


def cors_allow_credentials(origins: list[str]) -> bool:
    # Browsers reject credentialed requests when Access-Control-Allow-Origin is *.
    return "*" not in origins
