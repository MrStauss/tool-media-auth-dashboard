"""Evaluate the local pipeline on folders of known-real and known-AI images.

Usage (from backend/):

    python -m benchmarks.evaluate --real-dir /path/to/camera --ai-dir /path/to/ai --output report.json

The CLI reads files in place, runs the local analyzers, and writes only summary
metrics. Raw media is never copied, stored in SQLite, or uploaded.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from pipeline import analyze_bytes  # noqa: E402
from verdict import AI_DISCLOSED, SUSPICIOUS, UNVERIFIED  # noqa: E402

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".tif", ".tiff"}
AI_VERDICTS = {SUSPICIOUS, AI_DISCLOSED}


def _iter_images(folder: Path) -> List[Path]:
    if not folder.is_dir():
        raise FileNotFoundError(f"Directory not found: {folder}")
    files = [
        path
        for path in sorted(folder.rglob("*"))
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
    ]
    return files


def _predicted_ai(verdict: str) -> bool:
    return verdict in AI_VERDICTS


def _model_breakdown(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    buckets: Dict[str, List[float]] = {}
    for row in rows:
        for model in row.get("models") or []:
            name = str(model.get("model_name") or model.get("provider") or "unknown")
            score = model.get("ai_probability")
            if isinstance(score, (int, float)):
                buckets.setdefault(name, []).append(float(score))
    summary = {}
    for name, scores in buckets.items():
        summary[name] = {
            "count": len(scores),
            "median_ai_probability": round(float(statistics.median(scores)), 4),
            "mean_ai_probability": round(float(statistics.mean(scores)), 4),
        }
    return summary


async def _evaluate_file(path: Path, label: str) -> Dict[str, Any]:
    data = path.read_bytes()
    started = time.perf_counter()
    result = await analyze_bytes(data, filename=path.name)
    latency_ms = (time.perf_counter() - started) * 1000.0
    verdict = result.get("verdict") or UNVERIFIED
    return {
        "label": label,
        "verdict": verdict,
        "predicted_ai": _predicted_ai(verdict),
        "inconclusive": verdict == UNVERIFIED,
        "agreement": result.get("agreement") or (result.get("detector") or {}).get("agreement"),
        "models": result.get("models") or [],
        "latency_ms": latency_ms,
        "calibrated": bool(result.get("calibrated")),
        "trust_score": result.get("trust_score"),
    }


async def evaluate_folders(real_dir: Path, ai_dir: Path) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    for path in _iter_images(real_dir):
        rows.append(await _evaluate_file(path, "real"))
    for path in _iter_images(ai_dir):
        rows.append(await _evaluate_file(path, "ai"))

    real_rows = [row for row in rows if row["label"] == "real"]
    ai_rows = [row for row in rows if row["label"] == "ai"]
    total = len(rows)
    false_positives = sum(1 for row in real_rows if row["predicted_ai"])
    false_negatives = sum(1 for row in ai_rows if not row["predicted_ai"])
    inconclusive = sum(1 for row in rows if row["inconclusive"])
    agreements = [row.get("agreement") for row in rows if row.get("agreement")]
    agreed = sum(1 for item in agreements if item in {"agree_ai", "agree_human", "single_model"})
    latencies = [float(row["latency_ms"]) for row in rows]

    return {
        "total_evaluated": total,
        "real_evaluated": len(real_rows),
        "ai_evaluated": len(ai_rows),
        "false_positive_rate": round(false_positives / len(real_rows), 4) if real_rows else None,
        "false_negative_rate": round(false_negatives / len(ai_rows), 4) if ai_rows else None,
        "inconclusive_rate": round(inconclusive / total, 4) if total else None,
        "per_model": _model_breakdown(rows),
        "model_agreement_rate": round(agreed / len(agreements), 4) if agreements else None,
        "median_latency_ms": round(float(statistics.median(latencies)), 2) if latencies else None,
        "calibrated": False,
        "notes": [
            "Positive predictions are Suspicious / Likely AI or AI-Generated (Disclosed).",
            "Unverified / Inconclusive counts toward the inconclusive rate and as a miss on known-AI files.",
            "Raw media was read locally and was not stored or uploaded.",
            "trust_score remains uncalibrated until a real labeled dataset is used to fit thresholds.",
        ],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the local media-auth pipeline over known-real and known-AI image folders.",
    )
    parser.add_argument("--real-dir", required=True, help="Folder of known-real photos, e.g. a personal camera archive")
    parser.add_argument("--ai-dir", required=True, help="Folder of known-AI images")
    parser.add_argument("--output", help="Optional path to write the JSON summary")
    return parser


def main(argv: Optional[Iterable[str]] = None) -> int:
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    summary = asyncio.run(evaluate_folders(Path(args.real_dir), Path(args.ai_dir)))
    text = json.dumps(summary, indent=2)
    print(text)
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
