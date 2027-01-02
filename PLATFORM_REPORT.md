# Audit + Platform Compatibility Report — v2 (27 Dec 2026)

## Audit of existing v1 (preserved, not replaced)
Stack found: FastAPI + FFmpeg/FFprobe + yt-dlp, dependency-free frontend,
Docker/Render blueprint, in-process background jobs with real progress,
SSRF/rate-limit/size validation, temp-file cleanup. 27/27 tests passed and the
site was live. Weaknesses fixed in v2: only 11 platforms detected, no Chinese
platforms, no capability model, inspector missing pixel-format/color/bitrates,
no Opus/OGG, no HEVC/AV1 choice, no job cancellation, no output verification,
no smart detection while pasting.

## How "support" is judged
A platform is "integrated" only if yt-dlp ships an extractor for it (verified
with `yt-dlp --list-extractors` on 2026-12-27) — public/authorized media then
flows through analyze -> genuine formats -> download. Platforms with no
extractor are detected and honestly refused with the reason; the Studio tools
still work on uploaded files. No DRM/private/login bypass anywhere.

## International
Integrated: YouTube (+Shorts), Instagram (+Reels), Facebook (+Reels), TikTok,
X, Vimeo, Dailymotion, Reddit, Pinterest, LinkedIn, Twitch, Snapchat
(Spotlight only), Tumblr, Likee, Rumble.
Detected-only (no extractor): Threads, Odysee.

## Chinese (priority)
Integrated: RedNote/Xiaohongshu 小红书, Bilibili 哔哩哔哩, Douyin 抖音,
Weibo 微博, Xigua 西瓜视频, Tencent Video 腾讯视频 (vqq), iQIYI 爱奇艺,
Youku 优酷, Mango TV 芒果TV, AcFun, Huya 虎牙, Douyu 斗鱼.
Detected-only (no extractor / app-only): Kuaishou 快手, WeChat Channels
微信视频号, Haokan 好看视频.
Other: direct MP4/WebM/MOV/M3U8/MPD URLs, uploaded files.

## Live evidence & limits (honest)
- YouTube analyze verified live in v1 (49 real formats incl. 4K60).
- Bilibili analyze attempted 2026-12-27 from the build sandbox: platform
  returned HTTP 412 (anti-bot) to the datacenter IP. Extractor exists, but
  Chinese platforms frequently block non-residential IPs and may require
  login/region access — when blocked, the API returns that exact error
  instead of a fake result. VIP/DRM tiers on Tencent/iQIYI/Youku/Mango are
  refused; only free/public content can work.
- Detection for all 35 registry entries is unit-tested (see TESTING.md).

## v2 quality engine
Original stream-copy preserved for downloads/audio-original/lossless trim;
quality labels (8K/4K/2K/1080p...) only from real heights; converter codec
choice H.264/HEVC/AV1 gated on actual encoder availability; every processed
output is FFprobe-verified against the source (resolution/duration/audio)
with warnings surfaced in the UI; jobs can be cancelled.

## v3 — RedNote short-link repair + quality intelligence (27 Dec 2026)
Root cause of "unsupported URL" for https://xhslink.com/o/37QSRsQS2r0:
the short link redirects to rednote.com/login?redirectPath=<real post>, and
yt-dlp followed it to the login page. Fix: safe short-link resolver
(SSRF-checked hops) unwraps the login redirect, preserves xsec_token/
xsec_source, rewrites rednote.com -> xiaohongshu.com (the host yt-dlp's
XiaoHongShu extractor matches), and classifies errors (login_required /
platform_blocked / network_blocked / not_found / drm). Verified: the example
link now resolves to xiaohongshu.com/discovery/item/6b24e1a1000000000401a667
with its token; from the build sandbox the post page itself times out
(network/region restriction), reported honestly as network_blocked.
Quality: formats ranked by resolution -> fps -> real bitrate, true duplicates
removed (same size/fps/codec/bitrate/audio), codec+bitrate shown, best marked
★, download merge no longer forces MP4 (stream-copy, container follows codecs).

## v4 — root-cause trace (27 Dec 2026)
Quality pipeline traced end-to-end with a direct media file: source
1,128,375 bytes -> downloaded 1,128,375 bytes, FFprobe 960x540 h264
1,538 kbps + AAC 256 kbps — byte-identical, zero transcoding. Conclusion:
no quality is lost inside MediaKit; the square 1080x1080/720x720 entries in
the screenshot are the source platform's own representations (its maximum
was 1080x1080), now ranked by bitrate with ★ Best marked. Download results
now include FFprobe verification metadata.
RedNote: yt-dlp 2026.12.12 is the latest release (pinned in
requirements.txt). Its XiaoHongShu extractor parses
window.__INITIAL_STATE__ -> note.video.media.stream; for the example post
the server receives no note/stream (login/region wall), hence "No video
formats found". New dedicated adapter parses the same state itself and
classifies video/image/login_required; image posts now return their images
instead of a video error.
Production reality check: YouTube ("Sign in to confirm you're not a bot")
and Vimeo (logged-in web client) also block the Render datacenter IP.
Fixing that requires a residential proxy or user cookies — neither is
bypassed silently; errors are classified and reported.

## v7 — Security-first review (27 Dec 2026)
Owner decision: NO personal cookies/session tokens/passwords on the server.
All cookie support removed from code (verified: zero references).
Official API findings:
- YouTube Data API v3: metadata/thumbnails only, no download endpoint;
  developer policies prohibit downloading without written approval.
  MediaKit now falls back to official oEmbed for title/author/thumbnail
  when the stream is bot-checked. Own uploads: YouTube Studio/Takeout.
- RedNote: open platform is e-commerce/login only (mainland-China
  companies); no API for public notes/media. Login-required posts are
  classified honestly; image posts return public images; upload fallback.
- Bilibili: Open Platform is for authorized creators' own videos
  (companies, ARC_BASE); no public download API. Internal endpoints are
  undocumented, WBI-signed, risk-controlled (-412); geo/IP restrictions
  originate from server location and are reported as such.

## v8 (27 Dec 2026)
Audio trimming (start/end), compressor target-size mode + % smaller display,
inspector bit-depth/HDR fields, security headers (nosniff, frame-deny,
referrer/permissions policy), max-2 concurrent jobs guard, version in
health. Suite 46/46. Target-size is an estimate (single-pass bitrate),
actual size always reported and verified.

## v9 — SEO foundation (28 Dec 2026)
Canonical, robots meta, Open Graph/Twitter, WebApplication JSON-LD (truthful,
no fake ratings), favicon, robots.txt (API disallowed), sitemap.xml,
privacy + terms/copyright pages (draft, legal review noted), gzip.
Brand note: "MediaKit" is a generic name with press-kit/marketing ambiguity;
descriptive title/positioning distinguishes the downloader. No domain
purchase without owner approval. Search Console/Bing verification requires
owner account access — not claimed. Keyword volumes not fabricated.

## v10 — quality/reliability fixes (2 Jan 2027)
- yt-dlp options unified (ydl_opts now actually used by analyze+download):
  browser UA, player_client extractor args, bounded retries (analyze 1),
  socket timeouts, 4 concurrent fragments, max_filesize cap, format_sort
  preferring resolution/fps/bitrate then H.264+AAC compatibility.
- yt-dlp[default,curl-cffi] + gallery-dl in requirements; Deno JS runtime
  (pinned v2.5.6) in Dockerfile for YouTube JS challenges.
- No silent downgrade: format selector has no /best fallback; unavailable
  selected format fails loudly. Merge to MP4 only for MP4-compatible codecs.
  Download integrity: .part files excluded, merged output must exist and
  contain a video stream.
- Bilibili: download branch for bili-* format IDs (unique per codec),
  DASH video+best-audio stream-copy merge with Referer/UA headers, AV IDs
  and multipart (?p=) support, audio info returned by analyze.
- RedNote: real stream URLs extracted from note.video.media.stream and
  returned as downloadable formats when the public page serves them.
- Unknown hosts go to yt-dlp's generic extractor (SSRF checks still apply)
  instead of registry-only 422. Short links: vt.tiktok.com, tiktok.com/t/,
  facebook/fb.com /share, instagram /share added.
- Ranking by short-side/pixels/fps/HDR/bitrate, watermarked variants
  penalized, dedupe fixed for unknown bitrate. Portrait-aware quality label.
- Direct media: ranged-GET fallback when HEAD fails; .m3u8/.mpd routed
  through yt-dlp. Error classification order fixed (DRM, bot/captcha before
  login). Rate limiter keyed on X-Forwarded-For first IP.
- Studio: never upscales (portrait-aware, short-side based), FPS never
  increased, convert default preset High (CRF 18), source audio bitrate
  preserved, target_mb compress implemented for real (it was previously
  accepted but unused; single-pass estimate, actual size verified/reported).
- Image posts: gallery-dl fallback for Instagram/Pinterest/Reddit/Tumblr
  when no public video stream exists (public only, no cookies).
- Frontend: AbortController timeouts with clear message (analyze 150s).
- Suite 60/60. Honest limits unchanged: YouTube/RedNote/Bilibili may still
  block the Render datacenter IP (bot/login/geo walls are external and are
  reported as such, never bypassed; no cookies/proxy/credentials used).
