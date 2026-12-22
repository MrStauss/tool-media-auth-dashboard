# tool-media-auth-dashboard

> Personal smartphone-first media verification workbench: check photos, videos, pastes, and direct links, then review history without storing raw media.

## Overview

tool-media-auth-dashboard is a React + TypeScript checker (Vite, Tailwind) wired to a Python FastAPI backend. This copy is for **personal / self-use**. The page at `/` needs no login. The backend reads C2PA Content Credentials, EXIF/IPTC metadata, Error Level Analysis, and an optional ML detector, then returns one of:

- **Verified Origin** — valid C2PA signature confirming a capture device, with no AI claim
- **AI-Generated (Disclosed)** — valid C2PA AI claim, IPTC `DigitalSourceType`, or generator metadata
- **Suspicious / Likely AI** — no valid origin plus strong forensic/detector signals (probabilistic)
- **Unverified / Inconclusive** — stripped metadata, no C2PA, no strong signal. Unknown images are never labeled authentic

A cryptographically valid C2PA capture signature or explicit AI disclosure is never overridden by a probabilistic ML score.

Results are categorical until a real labeled dataset is used for calibration: `trust_score` is `null` and `calibrated` is `false`. Evidence is split into four tracks: Provenance, Digital Forensics, Physical Consistency, and Audio. Physical Consistency and Audio stay `not_configured` until Phase 3B. ELA and FFT are supporting Digital Forensics context only.

### Local benchmark

From `backend/`, evaluate personal folders of known-real and known-AI images without storing or uploading the raw files:

```bash
python -m benchmarks.evaluate --real-dir /path/to/camera --ai-dir /path/to/ai --output report.json
```

Uploaded files are validated, analyzed in memory, and discarded immediately after processing. A local SQLite cache stores SHA-256 / perceptual hashes plus verdict metadata only — never raw image bytes.

## Quickstart

### Backend (Python 3.10+)

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn main:app --reload --port 8000
```

Optional detector setup for personal use:

```bash
# Hugging Face Inference (needs a token with Inference Providers permission)
# HF_API_TOKEN=...
# HF_DETECTOR_MODEL=Ateeqq/ai-vs-human-image-detector

# Or a local ONNX model (CPU)
pip install -r requirements-onnx.txt
# DETECTOR_MODEL_PATH=/absolute/path/to/detector.onnx
```

If neither is configured, the checker still runs and honestly reports that ML detection is unavailable. It never invents a score.

### Frontend

```bash
cp .env.example .env.local  # VITE_API_URL=http://localhost:8000
npm i
npm run dev
```

Open `http://localhost:5173`. The checker talks to `VITE_API_URL` (`POST /analyze`, then `GET /scans/{id}` if a scan is still processing). Use **Re-scan fresh** to send `bypass_cache=true` after swapping models or thresholds.

### Tests and build

```bash
npm run typecheck
npm test
npm run build
cd backend && pytest -q
```

### Deploy

This project is not being published as a public service. If you later host it for yourself, `railway.json` starts the backend with `cd backend && uvicorn main:app --host 0.0.0.0 --port $PORT`. Set secrets in the hosting provider, never in the repository. Point the frontend `VITE_API_URL` at the API and allow the site origin in `CORS_ORIGINS`.

## Configuration

| Variable | Where | Purpose |
|---|---|---|
| `DETECTOR_PROVIDER` | backend | `auto` (default), `onnx`, `huggingface`, `all`, or `disabled` |
| `HF_API_TOKEN` | backend | Hugging Face token; enables the Inference API adapter |
| `HF_DETECTOR_MODEL` | backend | Public AI-vs-human classification model id |
| `HF_DETECTOR_MODELS` | backend | Optional comma-separated model ids for side-by-side comparison |
| `MAX_VIDEO_SIZE_MB` | backend | Video upload cap (default `50`) |
| `HF_INFERENCE_URL` | backend | Inference base URL (default Hugging Face router) |
| `HF_INFERENCE_TIMEOUT` | backend | Seconds before a remote detector request fails closed |
| `DETECTOR_MODEL_PATH` | backend | Local `.onnx` file for the optional CPU adapter |
| `ONNX_AI_CLASS_INDEX` | backend | Output index treated as the AI class (default `1`). Hugging Face models such as SMOGY, Organika, and Tamarillo use `0` for artificial |
| `ONNX_INPUT_SIZE` | backend | Fallback square size when the ONNX graph leaves H/W symbolic (default `224`) |
| `ONNX_INPUT_LAYOUT` | backend | `auto` (default), `nchw`, or `nhwc`. Symbolic 4D Hugging Face inputs default to NCHW |
| `ONNX_NORMALIZATION` | backend | `imagenet` (default), `half` / `0.5` / `neg1_1`, or `unit` / `none` |
| `ONNX_RESIZE_MODE` | backend | `bilinear` (default) or `bicubic` |
| `ONNX_MODELS_JSON` | backend | JSON array of local ONNX model configs for a side-by-side CPU ensemble |
| `ONNX_MODELS_CONFIG` | backend | Path to a JSON file with the same multi-model array |
| `DETECTOR_FAKE_THRESHOLD` | backend | AI probability treated as a strong ML signal (default `0.80`) |
| `SCAN_CACHE_DB_PATH` | backend | SQLite path for hash + verdict cache |
| `PHASH_MAX_DISTANCE` | backend | Max Hamming distance for a perceptual near-duplicate (default `4`) |
| `CORS_ORIGINS` | backend | Browser origins allowed to call the API |
| `PORT` | backend | Server port (default 8000) |
| `VITE_API_URL` | frontend | Backend base URL (default `http://localhost:8000`) |
| `TWILIO_*` | backend | Optional WhatsApp integration |

See `backend/.env.example` and `.env.example`. Never commit real tokens.

## Project structure

```
├── backend/
│   ├── main.py                 # FastAPI app: /analyze, /scans/{id}, webhooks
│   ├── pipeline.py             # Image/video provenance, metadata, ELA, detector, cache
│   ├── verdict.py              # Honest four-state verdict engine
│   ├── scan_cache.py           # SHA-256 + perceptual hash SQLite cache
│   ├── scan_store.py           # Persistent scan history without raw media
│   ├── url_fetch.py            # SSRF-safe POST /analyze-url downloads
│   ├── analyzers/detectors/    # Hugging Face, ONNX, and honest fallback providers
│   ├── analyzers/forensics/    # FFT frequency-domain supporting analyzer
│   ├── benchmarks/evaluate.py  # Local FPR/FNR calibration CLI
│   └── tests/
├── src/
│   ├── app/App.tsx             # Personal checker on /
│   ├── components/             # Dropzone and evidence results
│   └── services/api.ts         # API client (VITE_API_URL)
├── index.html, vite.config.ts, package.json
└── railway.json
```

## Disclaimer

Prototype for personal research. Detection results are probabilistic and can be wrong; do not rely on them as the sole basis for decisions about the authenticity of media.

## License

Copyright (c) 2026 MrStauss. **All rights reserved.** No license is granted to copy, modify or redistribute this code. Third-party components keep their own licenses; see [ATTRIBUTIONS.md](ATTRIBUTIONS.md).
