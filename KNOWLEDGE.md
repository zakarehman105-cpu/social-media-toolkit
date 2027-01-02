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

## Search Console verification plan (28 Dec 2026)
- Method: URL-prefix property https://mediakit-qntv.onrender.com/ — possible WITHOUT
  custom domain (domain property needs DNS, impossible on onrender subdomain).
- Verification: HTML meta tag (google-site-verification) added to homepage head,
  deployed, then Verify clicked in owner's Google account. No password/OTP shared.
- After: submit sitemap.xml, check processing status, URL-inspect /, /rednote.html,
  /bilibili.html; record indexing state honestly (submission != indexing).
- Bing: import from Search Console (easiest) or msvalidate.01 meta tag.

## 30-day plan (evidence-based, no ranking promises)
W1: verify GSC+Bing, sitemap, inspect pages. Success: verified + sitemap Success status.
W2: baseline impressions/queries (even if zero). Fix any crawl/canonical issue found.
W3: improve titles/meta only where CTR data exists; internal links; speed check.
W4: first data review; decide next pages from real queries, not guesses.
## 90-day strategy
Days 31-60: expand only clusters with impressions; troubleshooting content from real errors.
Days 61-90: outreach/directories legitimately; revisit custom domain decision with data;
monthly report: impressions, clicks, CTR, position, indexed pages, download success rate.

## Search Console record (28 Dec 2026)
- URL-prefix property verified via HTML meta tag (owner: zaka rehman). COMPLETED AND VERIFIED.
- Sitemap first submit: "Couldn't fetch", 0 pages (cold-start timeout suspected; sitemap
  independently verified 200/valid/fast when warm). Resubmit: Status Success, 5 discovered.
- Homepage + rednote.html: Discovered - currently not indexed. bilibili.html: unknown to
  Google at inspection time. Request indexing: daily quota exceeded (all 3) — retry next day.
- Indexing is NOT claimed. Next: recheck in 2-3 days, request indexing when quota resets.

## Indexing check 30 Dec 2026
- Performance: 0 clicks / 0 impressions. Homepage crawl 28 Dec: Server error (5xx).
- Request indexing rejected x3 (live test 5xx, then "Blocked by robots.txt"/noindex
  detected). Independently verified live: robots.txt Allow:/, meta index,follow,
  Googlebot UA gets 200. Conclusion: cold-start failures during Google fetch are the
  blocker, not site config. Sitemap resubmitted 30 Dec, status still Couldn't fetch.
- Fix options: keep-alive ping (free) vs paid always-on instance (owner approval).

## Domain + v10 (2 Jan 2027)
- User bought mediatoolkit.cv (ola.cv, 1 year, renews 1 Jan 2028). DNS: CNAME @ and www -> mediakit-qntv.onrender.com; TXT google-site-verification added. Render: both domains Verified, www redirects to root, https://mediatoolkit.cv live 200.
- Canonical/OG/JSON-LD/robots/sitemap updated to mediatoolkit.cv (commit 1c0e479).
- Search Console domain property sc-domain:mediatoolkit.cv ownership verified via DNS TXT 2 Jan 2027; sitemap submitted, status Success, 5 discovered; homepage indexing requested (priority crawl queue). Indexing NOT yet confirmed — submission is not indexing.
- v10.0.0 (commit 3437813): audit found ydl_opts never called, Bilibili download branch missing, RedNote streams discarded, silent /best downgrade to 360p, no JS runtime/impersonation, registry-only rejection, unbounded analyze. All fixed + gallery-dl image fallback, Deno in Dockerfile, 60/60 tests. Live: Streamable now works; YouTube still 0 formats (datacenter IP block confirmed after best legitimate attempt; no cookies/proxy per user rule).
- Repo research: gallery-dl adopted, aria2/bgutil/lux test-only, cobalt/Instaloader/you-get rejected (duplicate/login/dormant). No repo fixes IP blocks or ranking.
- Spin-down still open: static-frontend split (free, recommended) vs keep-alive ping vs paid always-on — user choice pending.
