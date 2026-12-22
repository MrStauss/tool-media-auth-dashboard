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
ALLOWED_VIDEO_MIME_TYPES = {
    "video/mp4",
    "video/quicktime",
    "video/webm",
    "video/x-m4v",
    "video/m4v",
}

TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
TWILIO_WHATSAPP_NUMBER = os.getenv("TWILIO_WHATSAPP_NUMBER", "")
TWILIO_CONTENT_SID = os.getenv("TWILIO_CONTENT_SID", "")
PUBLIC_APP_URL = os.getenv("PUBLIC_APP_URL", "http://localhost:5173").rstrip("/")
API_URL = os.getenv("API_URL", "http://localhost:8000").rstrip("/")

# ELA is probabilistic. Only extreme JPEG recompression error counts as a strong signal.
ELA_STRONG_SCORE = float(os.getenv("ELA_STRONG_SCORE", "0.45"))
DETECTOR_FAKE_THRESHOLD = float(os.getenv("DETECTOR_FAKE_THRESHOLD", "0.80"))
DETECTOR_COMBINED_THRESHOLD = float(os.getenv("DETECTOR_COMBINED_THRESHOLD", "0.65"))

DETECTOR_DISCLAIMER = "Probabilistic — verify source"
DEFAULT_HF_DETECTOR_MODEL = "Ateeqq/ai-vs-human-image-detector"
DEFAULT_HF_INFERENCE_URL = "https://router.huggingface.co/hf-inference/models"
VALID_DETECTOR_PROVIDERS = {"auto", "onnx", "huggingface", "disabled", "all"}


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def detector_provider() -> str:
    value = _env("DETECTOR_PROVIDER", "auto").lower() or "auto"
    return value if value in VALID_DETECTOR_PROVIDERS else "auto"


def detector_model_path() -> str:
    return _env("DETECTOR_MODEL_PATH")


def hf_api_token() -> str:
    return _env("HF_API_TOKEN") or _env("HF_TOKEN")


def hf_detector_model() -> str:
    return _env("HF_DETECTOR_MODEL", DEFAULT_HF_DETECTOR_MODEL) or DEFAULT_HF_DETECTOR_MODEL


def hf_detector_models() -> list[str]:
    raw = _env("HF_DETECTOR_MODELS")
    if raw:
        models = [item.strip() for item in raw.split(",") if item.strip()]
        if models:
            return list(dict.fromkeys(models))
    return [hf_detector_model()]


def hf_inference_url() -> str:
    return _env("HF_INFERENCE_URL", DEFAULT_HF_INFERENCE_URL) or DEFAULT_HF_INFERENCE_URL


def hf_inference_timeout() -> float:
    try:
        return float(_env("HF_INFERENCE_TIMEOUT", "20") or "20")
    except ValueError:
        return 20.0


def onnx_ai_class_index() -> int:
    try:
        return int(_env("ONNX_AI_CLASS_INDEX", "1") or "1")
    except ValueError:
        return 1


def onnx_input_size() -> int:
    try:
        size = int(_env("ONNX_INPUT_SIZE", "224") or "224")
    except ValueError:
        return 224
    return size if size > 0 else 224


VALID_ONNX_INPUT_LAYOUTS = {"auto", "nchw", "nhwc"}
VALID_ONNX_NORMALIZATION = {"imagenet", "half", "0.5", "neg1_1", "unit", "none"}
VALID_ONNX_RESIZE_MODES = {"bilinear", "bicubic"}


def onnx_input_layout() -> str:
    value = _env("ONNX_INPUT_LAYOUT", "auto").lower() or "auto"
    return value if value in VALID_ONNX_INPUT_LAYOUTS else "auto"


def onnx_normalization() -> str:
    value = _env("ONNX_NORMALIZATION", "imagenet").lower() or "imagenet"
    return value if value in VALID_ONNX_NORMALIZATION else "imagenet"


def onnx_resize_mode() -> str:
    value = _env("ONNX_RESIZE_MODE", "bilinear").lower() or "bilinear"
    return value if value in VALID_ONNX_RESIZE_MODES else "bilinear"


def scan_cache_db_path() -> Path:
    raw = _env("SCAN_CACHE_DB_PATH")
    if raw:
        return Path(raw)
    return BACKEND_DIR / "data" / "scan_cache.sqlite3"


def phash_max_distance() -> int:
    try:
        value = int(_env("PHASH_MAX_DISTANCE", "4") or "4")
    except ValueError:
        return 4
    return max(0, value)


def scan_cache_enabled() -> bool:
    return _env("SCAN_CACHE_ENABLED", "true").lower() not in {"0", "false", "no", "off"}


def max_video_bytes() -> int:
    raw = _env("MAX_VIDEO_SIZE_MB", "50") or "50"
    try:
        megabytes = float(raw)
    except ValueError:
        megabytes = 50.0
    return max(1, int(megabytes * 1024 * 1024))


def url_fetch_timeout() -> float:
    try:
        return float(_env("URL_FETCH_TIMEOUT", "15") or "15")
    except ValueError:
        return 15.0


def url_fetch_max_bytes() -> int:
    return max(max_video_bytes(), int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024))))


def video_frame_samples() -> int:
    try:
        value = int(_env("VIDEO_FRAME_SAMPLES", "5") or "5")
    except ValueError:
        return 5
    return min(8, max(1, value))


# Backwards-compatible module attribute used by older imports.
DETECTOR_MODEL_PATH = detector_model_path()


def cors_origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    origins = [item.strip() for item in raw.split(",") if item.strip()]
    return origins or ["http://localhost:5173"]


def cors_allow_credentials(origins: list[str]) -> bool:
    # Browsers reject credentialed requests when Access-Control-Allow-Origin is *.
    return "*" not in origins
