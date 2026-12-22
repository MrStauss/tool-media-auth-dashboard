# tool-media-auth-dashboard

> Public AI/media authenticity checker: drop, paste, or photograph an image and get an honest four-state verdict from provenance, metadata, and forensic checks.

## Overview

tool-media-auth-dashboard is a React + TypeScript checker (Vite, Tailwind) wired to a Python FastAPI backend. The public page at `/` needs no login. The backend reads C2PA Content Credentials, EXIF/IPTC metadata, Error Level Analysis, and an optional ML detector, then returns one of:

- **Verified Origin** — valid C2PA signature confirming a capture device, with no AI claim
- **AI-Generated (Disclosed)** — valid C2PA AI claim, IPTC `DigitalSourceType`, or generator metadata
- **Suspicious / Likely AI** — no valid origin plus strong forensic/detector signals (probabilistic)
- **Unverified / Inconclusive** — stripped metadata, no C2PA, no strong signal. Unknown images are never labeled authentic

Uploaded files are validated, analyzed, and deleted immediately after processing.

## Quickstart

### Backend (Python 3.10+)

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # optional Twilio credentials for WhatsApp
uvicorn main:app --reload --port 8000
```

### Frontend

```bash
cp .env.example .env.local  # VITE_API_URL=http://localhost:8000
npm i
npm run dev
```

Open `http://localhost:5173`. The checker talks to `VITE_API_URL` (`POST /analyze`, then `GET /scans/{id}` if a scan is still processing).

### Tests and build

```bash
npm run typecheck
npm test
npm run build
cd backend && pytest -q
```

### Deploy

`railway.json` starts the backend with `cd backend && uvicorn main:app --host 0.0.0.0 --port $PORT`. Set secrets in the hosting provider, never in the repository. Point the frontend `VITE_API_URL` at the deployed API and allow the site origin in `CORS_ORIGINS`.

## Configuration

| Variable | Where | Purpose |
|---|---|---|
| `TWILIO_ACCOUNT_SID` | backend | Twilio account SID |
| `TWILIO_AUTH_TOKEN` | backend | Twilio auth token |
| `TWILIO_WHATSAPP_NUMBER` | backend | WhatsApp sender, e.g. `whatsapp:+10000000000` |
| `CORS_ORIGINS` | backend | Browser origins allowed to call the API |
| `PORT` | backend | Server port (default 8000) |
| `VITE_API_URL` | frontend | Backend base URL (default `http://localhost:8000`) |

See `backend/.env.example` and `.env.example`.

## Project structure

```
├── backend/
│   ├── main.py                 # FastAPI app: /analyze, /scans/{id}, webhooks
│   ├── pipeline.py             # In-memory provenance, metadata, ELA, detector
│   ├── verdict.py              # Honest four-state verdict engine
│   └── tests/
├── src/
│   ├── app/App.tsx             # Public checker on /
│   ├── components/             # Dropzone and evidence results
│   └── services/api.ts         # API client (VITE_API_URL)
├── index.html, vite.config.ts, package.json
└── railway.json
```

## Disclaimer

Prototype for research and education. Detection results are probabilistic and can be wrong; do not rely on them as the sole basis for decisions about the authenticity of media.

## License

Copyright (c) 2026 MrStauss. **All rights reserved.** No license is granted to copy, modify or redistribute this code. Third-party components keep their own licenses; see [ATTRIBUTIONS.md](ATTRIBUTIONS.md).
