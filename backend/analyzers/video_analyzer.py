"""Sample video keyframes in memory/temp files and never retain the upload."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from config import video_frame_samples


def _suffix_for_mime(mime_type: Optional[str]) -> str:
    mapping = {
        "video/mp4": ".mp4",
        "video/quicktime": ".mov",
        "video/webm": ".webm",
        "video/x-m4v": ".m4v",
        "video/m4v": ".m4v",
    }
    return mapping.get(mime_type or "", ".mp4")


def write_temp_video(data: bytes, mime_type: Optional[str] = None) -> Path:
    handle = tempfile.NamedTemporaryFile(prefix="mediaauth_", suffix=_suffix_for_mime(mime_type), delete=False)
    try:
        handle.write(data)
        handle.flush()
        return Path(handle.name)
    finally:
        handle.close()


def exiftool_video_metadata(path: Path) -> Dict[str, Any]:
    if not shutil.which("exiftool"):
        return {}
    try:
        result = subprocess.run(
            ["exiftool", "-json", "-a", "-u", "-n", str(path)],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if result.returncode != 0 or not result.stdout.strip():
            return {}
        payload = __import__("json").loads(result.stdout)
        if isinstance(payload, list) and payload:
            return payload[0]
    except Exception:
        return {}
    return {}


def sample_keyframes(path: Path, max_frames: Optional[int] = None) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    max_frames = video_frame_samples() if max_frames is None else max_frames
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        capture.release()
        frames, error = _sample_with_ffmpeg(path, max_frames)
        if frames:
            return frames, None
        return [], error or "This video codec could not be decoded. No frames were sampled."

    frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
    indices: List[int]
    if frame_count > 0:
        if frame_count <= max_frames:
            indices = list(range(frame_count))
        else:
            indices = [int(round(i * (frame_count - 1) / (max_frames - 1))) for i in range(max_frames)]
            indices = list(dict.fromkeys(indices))
    else:
        indices = list(range(max_frames))

    sampled: List[Dict[str, Any]] = []
    for index in indices:
        if frame_count > 0:
            capture.set(cv2.CAP_PROP_POS_FRAMES, index)
        ok, frame = capture.read()
        if not ok or frame is None:
            continue
        encoded_ok, encoded = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
        if not encoded_ok:
            continue
        timestamp = (index / fps) if fps > 0 else None
        sampled.append(
            {
                "index": int(index),
                "timestamp_sec": round(timestamp, 3) if timestamp is not None else None,
                "jpeg_bytes": encoded.tobytes(),
            }
        )
    capture.release()
    if not sampled:
        frames, error = _sample_with_ffmpeg(path, max_frames)
        if frames:
            return frames, None
        return [], error or "No video frames could be decoded."
    return sampled, None


def _sample_with_ffmpeg(path: Path, max_frames: int) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    if not shutil.which("ffmpeg"):
        return [], "OpenCV could not decode this video and ffmpeg is not installed."
    out_dir = Path(tempfile.mkdtemp(prefix="mediaauth_frames_"))
    try:
        pattern = str(out_dir / "frame_%02d.jpg")
        result = subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(path),
                "-vf",
                f"fps=1,scale=640:-1",
                "-frames:v",
                str(max_frames),
                pattern,
            ],
            capture_output=True,
            timeout=30,
            check=False,
        )
        frames: List[Dict[str, Any]] = []
        for index, frame_path in enumerate(sorted(out_dir.glob("frame_*.jpg"))):
            frames.append({"index": index, "timestamp_sec": float(index), "jpeg_bytes": frame_path.read_bytes()})
        if frames:
            return frames, None
        detail = (result.stderr or b"").decode("utf-8", "replace")[:180]
        return [], detail or "ffmpeg could not decode this video."
    except Exception as exc:
        return [], f"ffmpeg sampling failed: {exc}"
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)


def aggregate_probabilities(values: List[float]) -> Dict[str, Optional[float]]:
    if not values:
        return {"highest": None, "median": None}
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        median = ordered[mid]
    else:
        median = (ordered[mid - 1] + ordered[mid]) / 2.0
    return {"highest": max(values), "median": median}
