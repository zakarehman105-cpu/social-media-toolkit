# Testing report — 27 Dec 2026 (run in the build environment)

Server actually run: `uvicorn backend.app:app --port 8765`
(FFmpeg 9.1, FastAPI 0.168.5, yt-dlp 2026.12.12, Python 3.12)
Frontend JS syntax: `node --check frontend/app.js` — OK.
Responsive: CSS breakpoints at 640px (nav collapses, URL box wraps, table
columns drop); no headless browser was available in the sandbox, so a visual
mobile screenshot/console check was NOT performed — verify once on your phone.

## Automated suite: 27/27 passed (`tests/run_tests.py`)
Real 6s 1280x720 sample generated with FFmpeg (testsrc2 + sine), then:
health/FFmpeg, frontend load, platforms list, invalid URL (400), unsupported
site (422), SSRF localhost blocked (400), direct-media analyze, upload,
metadata (1280x720, 6.0s), preview source, bad file type (415),
trim 1-3s -> exactly 2.0s MP4, audio MP3 192k, audio original stream-copy M4A,
convert WebM 854x480 VP9/Opus, compress 640x360 (2.32MB -> 176KB, sizes
reported), thumbnail PNG at genuine 1280x720, invalid trim -> job error,
direct-URL download (MDN CC0 flower.mp4, 1.13MB, probed OK).
Every download was byte-compared against the reported size.

## Extra manual checks
- Large-file error: second instance with MAX_UPLOAD_MB=1 rejected the 2.3MB
  sample with "File is larger than the 1 MB upload limit."
- YouTube analyze (public Blender "Big Buck Bunny 60fps 4K"): returned the real
  title, 635s duration and 49 genuine formats incl. 3840x2160@60 MP4/WebM.
  A 360p download job ran and progressed (sandbox proxy made it slow; it was
  stopped at ~31% to fix the progress hook, which now uses estimated totals).
- Bugs found & fixed during testing: httpx proxy env in tests, rate limit too
  low for progress polling (120 -> 600/min), VP9 encode speed flags, unknown
  sites now rejected before DNS, yt-dlp progress using total_bytes_estimate,
  corporate/proxy CA bundle (SSL_CERT_FILE) now trusted by yt-dlp.
  Sandbox note: TRUST_PROXY_DNS=1 was needed only because this sandbox's DNS
  returns 198.18.0.0/15 proxy addresses; do not set it in production.

## v2 run — 27 Dec 2026: 34/34 passed
Added: detection of 24 representative URLs covering every Chinese platform +
new international ones + M3U8 direct; restricted-platform (Kuaishou) honest
422 refusal; Opus audio extraction; HEVC MP4 conversion; job cancellation.
Bilibili live analyze: HTTP 412 anti-bot from sandbox IP (documented in
PLATFORM_REPORT.md, error surfaced honestly by the API).

## v3 run — 27 Dec 2026: 40/40 passed
Added: RedNote detection (xhslink.com/.cn, rednote.com), share-text URL
extraction, real xhslink example resolves to the discovery/item post URL and
is no longer "unsupported" (network_blocked from sandbox, honestly reported).
