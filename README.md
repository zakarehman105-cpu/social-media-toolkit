# MediaKit — All-in-One Social Media Media Toolkit

A real, tested web application: social-media URL analyzer/downloader with genuine
quality options, audio extractor, frame-accurate trimmer, thumbnail extractor,
video converter, compressor, metadata inspector and preview player.

**Stack (justified simplification of the brief):** FastAPI + FFmpeg/FFprobe +
yt-dlp backend, dependency-free responsive frontend (dark/light) served by the
same app. No build step, no database needed (jobs/files are temporary by design),
so there is nothing to keep in sync and deployment is one container.

## Run locally
Requirements: Python 3.11+, FFmpeg + FFprobe on PATH.
```bash
cd social-media-toolkit
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn backend.app:app --host 0.0.0.0 --port 8000
# open http://localhost:8000
```

## Run with Docker (production)
```bash
cp .env.example .env
docker compose up -d --build
# open http://localhost:8000  — put nginx/Caddy + HTTPS in front for public use
```
Production notes: run behind a reverse proxy with HTTPS and a request-body limit
matching `MAX_UPLOAD_MB`; scale by adding workers/replicas with shared storage;
jobs are in-process, so use sticky sessions or move job state to Redis if you
scale beyond one instance. Logs: `docker compose logs -f`. Health: `GET /api/health`.

## Configuration (.env)
| Variable | Default | Meaning |
|---|---|---|
| MAX_UPLOAD_MB | 500 | Upload size limit |
| MAX_DOWNLOAD_MB | 1024 | URL-download size limit |
| FILE_TTL_SECONDS | 3600 | Auto-delete temp files after this |
| STORAGE_DIR | ./storage | Temporary processing storage |

No API keys are required. yt-dlp handles public-media extraction; if you later add
official platform integrations, keep keys in `.env` on the server only.

## API
- `GET /api/health` · `GET /api/platforms`
- `POST /api/analyze {url}` → platform, title, thumbnail(s), genuinely available formats
- `POST /api/download-url {url, format_id, audio_only}` → `{job_id}`
- `POST /api/upload` (multipart) → `{file_id, metadata, preview_url}`
- `POST /api/process/{file_id}` `{operation: trim|audio|convert|compress|thumbnail, …}` → `{job_id}`
- `GET /api/jobs/{id}` (real FFmpeg/yt-dlp progress) · `GET /api/jobs/{id}/download`
- `GET /api/thumbnail-proxy?url=…` → source thumbnail at genuine resolution

## Security
SSRF protection (private/loopback/link-local hosts blocked, including after
redirects), upload extension + FFprobe content validation, size limits,
per-IP rate limiting, temporary storage with automatic cleanup, no cookies or
credentials accepted, **no DRM/private/login bypass of any kind**.

## Known platform limitations (honest list)
- Only **public or otherwise authorized** media can be analyzed/downloaded.
  Private accounts, login walls, age gates, DRM and platform bot-blocks are
  refused with an explanation — use the platform's own export, then upload here.
- Snapchat: almost all content requires the official app; expect refusal.
- Facebook/Instagram/TikTok/LinkedIn frequently block automated access even for
  public posts; when they do, the error says so instead of faking a link.
- Quality options are exactly what the source offers (8K–240p only when real).
  Video-only formats are merged with the best available audio on download.
- Respect creators' rights and each platform's terms; download only media you
  own or are legally authorized to download.

## Tests
```bash
.venv/bin/uvicorn backend.app:app --port 8765 &
.venv/bin/python tests/run_tests.py http://127.0.0.1:8765
```
Generates a real 1280×720 sample with FFmpeg and exercises health, frontend,
platforms, invalid/unsupported/SSRF URLs, direct-URL analyze + download, upload,
metadata, preview, bad-type rejection, trim, audio (MP3 + original), convert,
compress, thumbnail, and invalid-trim errors. See TESTING.md for the recorded run.
