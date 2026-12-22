"""Exact SHA-256 and perceptual dHash using hashlib, Pillow, and numpy."""

from __future__ import annotations

import hashlib
import io

import numpy as np
from PIL import Image


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def dhash_hex(data: bytes, hash_size: int = 8) -> str:
    """Return a 64-bit difference hash as 16 hex characters."""
    with Image.open(io.BytesIO(data)) as image:
        gray = image.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
        pixels = np.asarray(gray, dtype=np.int16)
    diff = pixels[:, 1:] > pixels[:, :-1]
    value = 0
    for bit in diff.flatten():
        value = (value << 1) | int(bool(bit))
    width = (hash_size * hash_size + 3) // 4
    return f"{value:0{width}x}"


def hamming_distance(left: str, right: str) -> int:
    if not left or not right or len(left) != len(right):
        return 64
    return int(bin(int(left, 16) ^ int(right, 16)).count("1"))
