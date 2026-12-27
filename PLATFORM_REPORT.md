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
