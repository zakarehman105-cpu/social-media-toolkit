# MediaKit Knowledge Base (living document, started 28 Dec 2026)

## Verified state (evidence, not assumption)
- Live: https://mediakit-qntv.onrender.com v9.0.0, Render free Docker, spins down idle (~50s cold start).
- Suite 52/52 (28 Dec). SEO: canonical/OG/schema/robots/sitemap/privacy/terms/gzip live-verified.
- Platform blocks from datacenter IP: YouTube bot-check (oEmbed metadata fallback),
  RedNote login wall (adapter classifies), Bilibili 412/geo. No cookies/sessions/proxy (owner rules).

## Competitor research (28 Dec 2026, search evidence)
- RedNote niche: rednotevideodl.com, xiaohongshusaver.com, xiaohongshudownloader.com —
  single-platform pages, "no watermark / HD / no login" positioning, share-text parsing,
  iPhone/Android/PC sections, FAQ schema-style content.【5833039856500301477†L18-L20】
- Bilibili niche: bilivideodownloader.com, raptordownloader.com, downforge.com —
  BV/AV/b23.tv, multipart, quality tables, signed-out quality honesty (1080p cap claims),
  DASH merge explanation.【5688284575946858149†L50-L54】
- Pattern: competitors win on single-intent landing pages + tested claims + troubleshooting
  content, not generic homepage keywords. Several claim browser-side fetching (user IP),
  which sidesteps datacenter blocks — unverified for MediaKit, CORS/auth limits unknown.
- MediaKit differentiation available honestly: multi-platform + full Studio (trim/convert/
  compress/audio/thumbnail/inspector), genuine format table with bitrate/codec, classified
  errors, no fake buttons, no registration.

## Keyword map (intent observed; volumes UNAVAILABLE — not fabricated)
| Keyword | Intent | Evidence | Assigned URL | Priority |
|---|---|---|---|---|
| free online social media video downloader | tool | category norm | / | P1 |
| rednote video downloader | tool | competitor pages rank | /rednote.html | P1 |
| xiaohongshu video downloader | tool | competitor pages rank | /rednote.html | P1 |
| bilibili video downloader | tool | competitor pages rank | /bilibili.html | P1 |
| video downloader no registration | tool | competitor positioning | / | P2 |
| why is my download low quality | info | user complaint history | / (FAQ) | P2 |
| rednote link not working | troubleshooting | competitor guides | /rednote.html | P2 |

## SEO principles applied
- Crawl/index/rank are separate; sitemap submission != indexing (Search Central).
- One primary intent per page; internal links homepage <-> guides.
- No thin pages: guide pages carry real compatibility/restriction info.
- Search Console/Bing verification needs owner account — BLOCKED access.

## Unknowns
- Real search volumes, indexing status, field Core Web Vitals, browser-side fetch viability.
