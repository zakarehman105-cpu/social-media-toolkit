"""
All-in-One Social Media Media Toolkit — backend.
FastAPI + FFmpeg/FFprobe + yt-dlp (public / authorized media only).
No DRM, private-account, or authentication bypass is implemented.
"""
import ipaddress, json, os, re, shutil, socket, subprocess, threading, time, uuid
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import urlparse, parse_qs, unquote, urljoin
import urllib.request, urllib.error, urllib.parse

from fastapi import FastAPI, UploadFile, File, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
STORAGE = Path(os.getenv("STORAGE_DIR", ROOT / "storage")); STORAGE.mkdir(parents=True, exist_ok=True)

BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

def ydl_opts(extra=None, analyze=False):
    """Single source of yt-dlp options for analyze AND download.
    No cookies/credentials ever. format_sort prefers real resolution/fps/
    bitrate, then H.264+AAC for player compatibility (never upscales)."""
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True,
            "socket_timeout": 15 if analyze else 60,
            "retries": 1 if analyze else 3,
            "fragment_retries": 1 if analyze else 5,
            "extractor_retries": 1 if analyze else 2,
            "concurrent_fragment_downloads": 4,
            "http_headers": {"User-Agent": BROWSER_UA,
                             "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.7"},
            "format_sort": ["res", "fps", "br", "vcodec:h264", "acodec:aac"],
            "prefer_system_certs": bool(os.getenv("SSL_CERT_FILE")),
            "extractor_args": {"youtube": {"player_client": ["android_vr","ios","tv","web_safari","mweb"]}}}
    if not analyze:
        opts["max_filesize"] = MAX_DOWNLOAD
    if extra: opts.update(extra)
    return opts

MAX_UPLOAD = int(os.getenv("MAX_UPLOAD_MB", "500")) * 1024 * 1024
MAX_DOWNLOAD = int(os.getenv("MAX_DOWNLOAD_MB", "1024")) * 1024 * 1024
TTL = int(os.getenv("FILE_TTL_SECONDS", "3600"))
ALLOWED_EXT = {".mp4",".mov",".mkv",".webm",".avi",".m4v",".mp3",".wav",".m4a",".aac",".flac",".ogg"}


# Corporate/proxy CA support: if SSL_CERT_FILE points at a CA bundle, make
# yt-dlp trust it too (it otherwise only uses certifi).
if os.getenv("SSL_CERT_FILE") and Path(os.environ["SSL_CERT_FILE"]).exists():
    try:
        from yt_dlp.networking import _helper as _yh
        _orig = _yh.ssl_load_certs
        def _patched(context, use_certifi=True, _orig=_orig):
            _orig(context, use_certifi)
            context.load_verify_locations(cafile=os.environ["SSL_CERT_FILE"])
        _yh.ssl_load_certs = _patched
    except Exception:
        pass

try:
    ENCODERS = subprocess.run(["ffmpeg","-hide_banner","-encoders"],capture_output=True,text=True,timeout=15).stdout
except Exception:
    ENCODERS = ""

from starlette.middleware.base import BaseHTTPMiddleware
class SecurityHeaders(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        r = await call_next(request)
        r.headers["X-Content-Type-Options"]="nosniff"
        r.headers["X-Frame-Options"]="DENY"
        r.headers["Referrer-Policy"]="no-referrer"
        r.headers["Permissions-Policy"]="camera=(), microphone=(), geolocation=()"
        return r

app = FastAPI(title="Social Media Media Toolkit", version="10.0.0")
app.add_middleware(SecurityHeaders)
from fastapi.middleware.gzip import GZipMiddleware
app.add_middleware(GZipMiddleware, minimum_size=1024)
jobs, files, job_procs = {}, {}, {}
JOB_SEMAPHORE = threading.Semaphore(2)
rate = defaultdict(deque)

# Capability registry. "extractor" = a yt-dlp extractor exists for this platform
# (verified against yt-dlp --list-extractors, 2026-12-27); that means public/
# authorized media can be analyzed/downloaded when the platform serves it.
# Platforms without an extractor are detected and honestly reported as
# restricted instead of pretending to work.
# caps: metadata / download / quality / audio / thumbnail (best case, public media)
def _caps(m=1,d=1,q=1,a=1,t=1): return {"metadata":bool(m),"download":bool(d),"quality":bool(q),"audio":bool(a),"thumbnail":bool(t)}
PLATFORMS = [
 # id, name, domains, region, extractor, auth note, caps
 ("youtube","YouTube",("youtube.com","youtu.be","youtube-nocookie.com"),"International","youtube","Public videos; age/private need account",_caps()),
 ("instagram","Instagram",("instagram.com",),"International","instagram","Public posts/reels; often login-walled",_caps()),
 ("facebook","Facebook",("facebook.com","fb.watch","fb.com"),"International","facebook","Public videos/reels; often login-walled",_caps()),
 ("tiktok","TikTok",("tiktok.com",),"International","tiktok","Public videos; region blocks possible",_caps()),
 ("x","X (Twitter)",("x.com","twitter.com"),"International","twitter","Public posts with video",_caps()),
 ("vimeo","Vimeo",("vimeo.com",),"International","vimeo","Public videos; private needs password",_caps()),
 ("dailymotion","Dailymotion",("dailymotion.com","dai.ly"),"International","dailymotion","Public videos",_caps()),
 ("reddit","Reddit",("reddit.com","redd.it"),"International","reddit","Public posts",_caps()),
 ("pinterest","Pinterest",("pinterest.com","pin.it"),"International","pinterest","Public pins",_caps()),
 ("linkedin","LinkedIn",("linkedin.com",),"International","linkedin","Public posts; mostly login-walled",_caps()),
 ("twitch","Twitch",("twitch.tv",),"International","twitch","Public VODs/clips; live = stream capture",_caps()),
 ("snapchat","Snapchat",("snapchat.com",),"International","snapchat:spotlight","Spotlight only; most content app-only",_caps(1,1,0,1,1)),
 ("threads","Threads",("threads.net","threads.com"),"International",None,"No extractor; detection only, upload file instead",_caps(0,0,0,0,0)),
 ("tumblr","Tumblr",("tumblr.com",),"International","tumblr","Public posts",_caps()),
 ("likee","Likee",("likee.video","l.likee.video"),"International","likee","Public videos",_caps()),
 ("rumble","Rumble",("rumble.com",),"International","rumble","Public videos",_caps()),
 ("odysee","Odysee",("odysee.com",),"International",None,"No extractor; direct stream URL or upload instead",_caps(0,0,0,0,0)),
 ("xiaohongshu","RedNote / Xiaohongshu 小红书",("xiaohongshu.com","xhslink.com","xhslink.cn","rednote.com"),"Chinese","xiaohongshu","Public notes; login/region checks common",_caps()),
 ("bilibili","Bilibili 哔哩哔哩",("bilibili.com","b23.tv"),"Chinese","bilibili","Public videos; some quality tiers need account/VIP",_caps()),
 ("douyin","Douyin 抖音",("douyin.com","iesdouyin.com"),"Chinese","douyin","Public videos; anti-bot checks common",_caps()),
 ("kuaishou","Kuaishou 快手",("kuaishou.com","gifshow.com"),"Chinese",None,"No extractor; detection only, upload file instead",_caps(0,0,0,0,0)),
 ("weibo","Weibo 微博",("weibo.com","weibo.cn"),"Chinese","weibo","Public posts/videos",_caps()),
 ("wechat-channels","WeChat Channels 微信视频号",("channels.weixin.qq.com","weixin.qq.com"),"Chinese",None,"No public web access; app-only, upload file instead",_caps(0,0,0,0,0)),
 ("xigua","Xigua Video 西瓜视频",("ixigua.com",),"Chinese","ixigua","Public videos",_caps()),
 ("haokan","Haokan Video 好看视频",("haokan.baidu.com",),"Chinese",None,"No extractor; detection only, upload file instead",_caps(0,0,0,0,0)),
 ("tencent-video","Tencent Video 腾讯视频",("v.qq.com",),"Chinese","vqq","Public/free episodes; VIP/DRM refused",_caps()),
 ("iqiyi","iQIYI 爱奇艺",("iqiyi.com",),"Chinese","iqiyi","Public/free content; VIP/DRM refused",_caps()),
 ("youku","Youku 优酷",("youku.com",),"Chinese","youku","Public/free content; VIP/DRM refused",_caps()),
 ("mango-tv","Mango TV 芒果TV",("mgtv.com",),"Chinese","mangotv","Public/free content; VIP/DRM refused",_caps()),
 ("acfun","AcFun",("acfun.cn",),"Chinese","acfun","Public videos",_caps()),
 ("huya","Huya 虎牙",("huya.com",),"Chinese","huya","Public videos/live",_caps()),
 ("douyu","Douyu 斗鱼",("douyu.com",),"Chinese","douyu","Public videos/live",_caps()),
]
PLATFORM_BY_ID = {p[0]: p for p in PLATFORMS}

def platform_info(pid, pname):
    row = PLATFORM_BY_ID.get(pid)
    if not row:
        if pid == "unknown":
            return {"id":pid,"name":pname,"region":"Other","extractor":"generic",
                    "auth":"Unlisted site: generic public-media extraction is attempted; success depends on the site",
                    "capabilities":_caps()}
        return {"id":pid,"name":pname,"region":"Other","extractor":None,
                "auth":"Public http(s) media file" if pid=="direct" else "Unsupported",
                "capabilities":_caps() if pid=="direct" else _caps(0,0,0,0,0)}
    return {"id":row[0],"name":pname,"region":row[3],"extractor":row[4],
            "auth":row[5],"capabilities":row[6]}

def detect(url):
    host=(urlparse(url).hostname or "").lower().removeprefix("www.")
    for pid,name,domains,*_ in PLATFORMS:
        if any(host==d or host.endswith("."+d) for d in domains):
            kind=name
            if pid=="youtube" and "/shorts/" in url: kind="YouTube Shorts"
            if pid=="facebook" and "/reel" in url: kind="Facebook Reels"
            if pid=="instagram" and "/reel" in url: kind="Instagram Reels"
            return pid,kind
    if re.search(r"\.(mp4|mov|mkv|webm|m4v|mp3|wav|m4a|m3u8|mpd)(\?|$)",url,re.I):
        return "direct","Direct media / stream URL"
    return "unknown","Unknown / unsupported"


SHORT_LINK_HOSTS = ("xhslink.com","xhslink.cn","b23.tv","fb.watch","dai.ly","pin.it","redd.it",
                    "vm.tiktok.com","vt.tiktok.com")

def _is_short_link(url):
    u = urlparse(url); host = (u.hostname or "").lower().removeprefix("www.")
    if any(host == h or host.endswith("."+h) for h in SHORT_LINK_HOSTS): return True
    if host.endswith("tiktok.com") and u.path.startswith("/t/"): return True
    if (host.endswith("facebook.com") or host == "fb.com") and "/share" in u.path: return True
    if host.endswith("instagram.com") and u.path.startswith("/share"): return True
    return False

def extract_url(text):
    """Accept share-message text: pull the first http(s) URL out of it."""
    m = re.search(r"https?://[^\s<>\"']+", text or "")
    return m.group(0).rstrip(").,，。") if m else (text or "").strip()

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl): return None

def resolve_short_link(url):
    """Follow short-link redirects safely (SSRF-checked each hop), unwrap
    login redirects (RedNote: /login?redirectPath=<real post URL>) and
    preserve share parameters such as xsec_token. Returns (final_url, note)."""
    if not _is_short_link(url):
        return url, None
    opener = urllib.request.build_opener(_NoRedirect)
    current, note = url, None
    for _ in range(6):
        check_ssrf(current)
        req = urllib.request.Request(current, headers={
            "User-Agent":"Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15"})
        try:
            with opener.open(req, timeout=20) as r:
                loc = r.headers.get("Location")
                if r.status not in (301,302,303,307,308) or not loc: break
        except urllib.error.HTTPError as e:
            loc = e.headers.get("Location") if e.headers else None
            if e.code not in (301,302,303,307,308) or not loc: break
        except Exception:
            break
        current = urljoin(current, loc)
        # yt-dlp's XiaoHongShu extractor matches xiaohongshu.com, not rednote.com
        _cp = urlparse(current)
        if _cp.hostname and _cp.hostname.endswith("rednote.com") and "/login" not in _cp.path:
            current = "https://www.xiaohongshu.com" + _cp.path + ("?"+_cp.query if _cp.query else "")
        # RedNote login wall wraps the real post in redirectPath
        q = parse_qs(urlparse(current).query)
        if "/login" in urlparse(current).path and q.get("redirectPath"):
            target = unquote(q["redirectPath"][0])
            tp = urlparse(target)
            if tp.hostname and tp.hostname.endswith("rednote.com"):
                target = "https://www.xiaohongshu.com" + tp.path + ("?"+tp.query if tp.query else "")
            current, note = target, "login_redirect_unwrapped"
            break
    return current, note


def rednote_adapter(url):
    """Dedicated RedNote adapter: fetch the public post page, parse
    window.__INITIAL_STATE__, and classify the post honestly:
    video / image / login_required / unavailable. Never bypasses login."""
    m = re.search(r"/(?:explore|discovery/item)/([0-9a-f]+)", url)
    post_id = m.group(1) if m else None
    out = {"post_id": post_id, "content_type": "unknown", "title": None,
           "images": [], "has_video_stream": False}
    try:
        check_ssrf(url)
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
})
        with urllib.request.urlopen(req, timeout=25) as r:
            html = r.read(3_000_000).decode("utf-8", "ignore")
            out["http_status"] = r.status
            out["final_url"] = r.geturl()
    except Exception as e:
        out["content_type"] = "network_error"; out["detail"] = str(e)[:200]; return out
    if "/login" in urlparse(out.get("final_url","")).path:
        out["content_type"] = "login_required"; return out
    mm = re.search(r"window\.__INITIAL_STATE__\s*=\s*(\{.*?)</script>", html, re.S)
    if not mm:
        out["content_type"] = "login_required"; return out
    try:
        state = json.loads(mm.group(1).replace("undefined", "null"))
    except Exception:
        out["content_type"] = "unavailable"; return out
    note = (((state.get("note") or {}).get("noteDetailMap") or {}).get(post_id) or {}).get("note")
    if not note:
        out["content_type"] = "login_required"; return out
    out["title"] = note.get("title") or note.get("desc")
    out["type"] = note.get("type")
    for img in note.get("imageList") or []:
        u = img.get("urlDefault") or img.get("urlPre")
        if u: out["images"].append({"url": u, "width": img.get("width"), "height": img.get("height")})
    stream = (((note.get("video") or {}).get("media") or {}).get("stream") or {})
    out["has_video_stream"] = any(stream.values())
    fmts = []
    for codec_key, entries in stream.items():
        for i, e in enumerate(entries or []):
            u = e.get("masterUrl") or (e.get("backupUrls") or [None])[0]
            if not u: continue
            br = e.get("videoBitrate") or e.get("avgBitrate")
            fmts.append({"format_id": f"xhs-{codec_key}-{i}", "label": codec_key,
                "ext": "mp4", "width": e.get("width"), "height": e.get("height"),
                "fps": e.get("fps"), "filesize": e.get("size"),
                "has_video": True, "has_audio": True, "vcodec": codec_key,
                "acodec": "aac", "abr": None,
                "tbr": (br//1000 if br and br > 10000 else br),
                "vbr": (br//1000 if br and br > 10000 else br),
                "quality": f"{min(e['width'],e['height'])}p" if e.get("width") and e.get("height") else None,
                "direct_url": u})
    fmts.sort(key=lambda f: (min(f["width"] or 0, f["height"] or 0),
                             (f["width"] or 0)*(f["height"] or 0), f["tbr"] or 0), reverse=True)
    if fmts: fmts[0]["recommended"] = True
    out["formats"] = fmts
    if out["has_video_stream"]: out["content_type"] = "video"
    elif out["images"]: out["content_type"] = "image"
    else: out["content_type"] = "login_required"
    return out


def bilibili_adapter(url):
    """Bilibili public-API fallback (no login): view + playurl endpoints.
    Returns formats list or None. Quality tiers above public limits stay
    unavailable without an account, exactly as Bilibili serves them."""
    m = re.search(r"(BV[0-9A-Za-z]+)", url)
    av = re.search(r"/video/av(\d+)", url, re.I)
    if not m and not av: return None
    bvid = m.group(1) if m else None
    idq = f"bvid={bvid}" if bvid else f"aid={av.group(1)}"
    page = int((parse_qs(urlparse(url).query).get("p") or ["1"])[0] or 1)
    hdr = {"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
           "Referer":"https://www.bilibili.com/"}
    def get(u):
        req = urllib.request.Request(u, headers=hdr)
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.loads(r.read().decode("utf-8","ignore"))
    try:
        view = get(f"https://api.bilibili.com/x/web-interface/view?{idq}")
        data = view.get("data") or {}
        pages = data.get("pages") or []
        cid = (pages[page-1].get("cid") if 1 <= page <= len(pages) else data.get("cid"))
        title = data.get("title")
        if not cid: return None
        play = get(f"https://api.bilibili.com/x/player/playurl?{idq}&cid={cid}&qn=116&fnval=4048&fourk=1")
        dash = (play.get("data") or {}).get("dash") or {}
        formats = []
        for v in dash.get("video") or []:
            _fam = (v.get("codecs") or "v").split(".")[0]
            formats.append({"format_id":f"bili-v{v.get('id')}-{_fam}","label":_fam,"ext":"mp4",
                "width":v.get("width"),"height":v.get("height"),"fps":v.get("frameRate"),
                "filesize":None,"has_video":True,"has_audio":False,
                "vcodec":v.get("codecs"),"acodec":None,"abr":None,
                "tbr":(v.get("bandwidth") or 0)//1000 or None,"vbr":(v.get("bandwidth") or 0)//1000 or None,
                "quality":f"{v.get('height')}p" if v.get("height") else None,"direct_url":v.get("baseUrl")})
        audios = dash.get("audio") or []
        best_audio = max(audios, key=lambda a: a.get("bandwidth") or 0, default=None)
        if not formats: return None
        audio_info = None
        if best_audio:
            audio_info = {"format_id":"bili-audio","ext":"m4a","has_video":False,
                "has_audio":True,"acodec":best_audio.get("codecs"),
                "abr":(best_audio.get("bandwidth") or 0)//1000 or None,
                "tbr":(best_audio.get("bandwidth") or 0)//1000 or None,
                "direct_url":best_audio.get("baseUrl")}
        return {"title":title,"duration":data.get("duration"),
                "thumbnail":data.get("pic"),"formats":formats,
                "audio":audio_info,"audio_url":(best_audio or {}).get("baseUrl")}
    except Exception:
        return None


def youtube_oembed(url):
    """Official public oEmbed endpoint: title/author/thumbnail, no key,
    no credentials. Metadata only — YouTube offers no download API."""
    try:
        u="https://www.youtube.com/oembed?format=json&url="+urllib.parse.quote(url,safe="")
        req=urllib.request.Request(u,headers={"User-Agent":"MediaKit/7.0"})
        with urllib.request.urlopen(req,timeout=20) as r:
            d=json.loads(r.read().decode("utf-8","ignore"))
        return {"title":d.get("title"),"uploader":d.get("author_name"),
                "thumbnail":d.get("thumbnail_url")}
    except Exception:
        return None

def gallery_dl_images(url):
    """Image-post fallback (Instagram/Pinterest/Reddit/Tumblr): list public
    images with gallery-dl, no cookies/credentials, bounded time/count.
    Returns [{'url','width','height'}] or []."""
    import sys
    try:
        r = subprocess.run([sys.executable, "-m", "gallery_dl", "-j",
                            "--range", "1-20", "--config-ignore", url],
                           capture_output=True, text=True, timeout=40)
        entries = json.loads(r.stdout or "[]")
    except Exception:
        return []
    imgs = []
    for e in entries if isinstance(entries, list) else []:
        if isinstance(e, list) and len(e) >= 3 and e[0] == 3 and isinstance(e[1], str):
            if re.search(r"\.(jpe?g|png|webp)(\?|$)", e[1], re.I):
                meta = e[2] if isinstance(e[2], dict) else {}
                imgs.append({"url": e[1], "width": meta.get("width"),
                             "height": meta.get("height")})
    return imgs[:20]

def classify_error(msg, pname):
    m = (msg or "").lower()
    if "drm" in m or "widevine" in m:
        return "drm", f"This {pname} content is DRM-protected and cannot be downloaded."
    if any(k in m for k in ("captcha","412","403","429","blocked","bot","sign in to confirm")):
        return "platform_blocked", f"{pname} blocked automated access from this server (anti-bot/rate limit). Try again later, or upload your own copy."
    if "no video formats" in m:
        return "login_required", f"{pname} returned the post page without any video stream — this usually means login/region verification is required for this post. The link itself is recognized and resolved correctly. No bypass is attempted; upload your own copy to use the Studio tools."
    if any(k in m for k in ("login","sign in","cookies","authentication","private")):
        return "login_required", f"{pname} requires login for this content. This tool does not bypass authentication — open it in the app, or upload your own copy."
    if any(k in m for k in ("timed out","timeout","transporterror","connection")):
        return "network_blocked", f"{pname} did not respond to this server (network/region restriction is common for Chinese platforms from datacenter IPs). The link is recognized correctly — try again, or upload your own copy."
    if any(k in m for k in ("404","not found","deleted","expired","unavailable")):
        return "not_found", f"This {pname} post was not found — it may be deleted, expired, or the share link is no longer valid."
    return "platform_error", f"Could not retrieve downloadable formats from {pname}. The content may be private, login-walled, region-locked or DRM-protected. No bypass is attempted — upload your own copy instead."

def check_ssrf(url):
    p=urlparse(url)
    if p.scheme not in ("http","https") or not p.hostname:
        raise HTTPException(400,"Enter a valid http(s) media URL.")
    host=p.hostname.lower()
    if host in ("localhost",) or host.endswith(".local") or host.endswith(".internal"):
        raise HTTPException(400,"Local/internal URLs are blocked for security (SSRF protection).")
    try:
        infos=socket.getaddrinfo(host,None)
    except Exception:
        raise HTTPException(400,"Could not resolve that host. Check the URL.")
    for info in infos:
        ip=ipaddress.ip_address(info[4][0])
        if os.getenv("TRUST_PROXY_DNS")=="1" and ip in ipaddress.ip_network("198.18.0.0/15"): continue
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
            raise HTTPException(400,"That URL resolves to a private/internal address and is blocked.")
    return p

@app.middleware("http")
async def limiter(request:Request, call_next):
    if request.url.path.startswith("/api/"):
        xff=request.headers.get("x-forwarded-for","").split(",")[0].strip()
        ip=xff or (request.client.host if request.client else "unknown"); now=time.time(); q=rate[ip]
        while q and q[0]<now-60: q.popleft()
        if len(q)>=600: return JSONResponse({"detail":"Rate limit reached. Wait a minute and retry."},429)
        q.append(now)
    return await call_next(request)

def probe(path:Path):
    r=subprocess.run(["ffprobe","-v","quiet","-print_format","json","-show_format","-show_streams",str(path)],
                     capture_output=True,text=True,timeout=60)
    if r.returncode!=0: raise HTTPException(422,"That file could not be read as media. It may be corrupt or an unsupported format.")
    d=json.loads(r.stdout); fmt=d.get("format",{}); streams=d.get("streams",[])
    v=next((s for s in streams if s.get("codec_type")=="video"),{})
    a=next((s for s in streams if s.get("codec_type")=="audio"),{})
    fps=None
    if v.get("avg_frame_rate") and "/" in v["avg_frame_rate"]:
        n,den=v["avg_frame_rate"].split("/"); fps=round(int(n)/int(den),3) if int(den) else None
    return {"duration":float(fmt.get("duration",0) or 0),"size":int(fmt.get("size",path.stat().st_size)),
      "format":fmt.get("format_name"),"bit_rate":fmt.get("bit_rate"),
      "video":{"codec":v.get("codec_name"),"width":v.get("width"),"height":v.get("height"),"fps":fps,
               "bit_rate":v.get("bit_rate"),"pix_fmt":v.get("pix_fmt"),
               "color_space":v.get("color_space"),"color_transfer":v.get("color_transfer"),"bits_per_raw_sample":v.get("bits_per_raw_sample"),"hdr":(v.get("color_transfer") in ("smpte2084","arib-std-b67"))} if v else None,
      "audio":{"codec":a.get("codec_name"),"sample_rate":a.get("sample_rate"),"channels":a.get("channels"),
               "bit_rate":a.get("bit_rate")} if a else None,
      "streams":[{"type":s.get("codec_type"),"codec":s.get("codec_name"),"width":s.get("width"),"height":s.get("height")} for s in streams]}

def cleanup():
    while True:
        time.sleep(300); now=time.time()
        for p in STORAGE.iterdir():
            try:
                if now-p.stat().st_mtime>TTL: p.unlink()
            except Exception: pass
threading.Thread(target=cleanup,daemon=True).start()

@app.get("/api/health")
def health():
    return {"status":"ok","version":"10.0.0","ffmpeg":bool(shutil.which("ffmpeg")),"ffprobe":bool(shutil.which("ffprobe")),
            "yt_dlp":_ytdlp_version(),"max_upload_mb":MAX_UPLOAD//1024//1024}

def _ytdlp_version():
    try:
        import yt_dlp; return yt_dlp.version.__version__
    except Exception: return None

@app.get("/api/platforms")
def platforms():
    out=[platform_info(p[0],p[1]) for p in PLATFORMS]
    out.append(platform_info("direct","Direct media / stream URL (MP4, WebM, MOV, M3U8, MPD)"))
    out.append({"id":"upload","name":"Uploaded local file","region":"Other","extractor":None,
                "auth":"Your own media, processed then auto-deleted","capabilities":_caps()})
    return {"platforms":out}

class UrlIn(BaseModel): url:str

@app.post("/api/detect")
def detect_endpoint(body:UrlIn):
    """Smart detection only: identifies platform + capabilities, fetches nothing."""
    url=extract_url(body.url); pid,pname=detect(url)
    info=platform_info(pid,pname); info["supported"]=True
    if pid=="unknown":
        info["message"]="Unlisted site — generic public-media extraction will be attempted. If the site serves no public stream, upload the file instead."
    elif not info["extractor"] and pid!="direct":
        info["message"]=f"{pname} is recognized but has no authorized download integration ({info['auth']}). Upload the file to use the Studio tools."
    else:
        info["message"]=f"{pname} detected. Public/authorized media can be analyzed; private, login-walled or DRM content will be refused."
    return info

class DownloadIn(BaseModel):
    url:str; format_id:str="best"; audio_only:bool=False
    vcodec:str|None=None; acodec:str|None=None

def youtube_id(url):
    p=urlparse(url); q=parse_qs(p.query)
    if q.get("v"): return q["v"][0]
    m=re.search(r"/(?:shorts|embed|live)/([\w-]{6,})",p.path) or re.search(r"youtu\.be/([\w-]{6,})",url)
    return m.group(1) if m else None

@app.post("/api/analyze")
def analyze(body:UrlIn):
    url=extract_url(body.url); pid,pname=detect(url)
    check_ssrf(url)  # SSRF-checked for every host, listed or not
    if pid=="unknown":
        pname=urlparse(url).hostname or pname
    _info=platform_info(pid,pname)
    if pid!="direct" and not _info["extractor"]:
        raise HTTPException(422,f"{pname} is recognized, but downloading from it is not available: {_info['auth']}. No bypass is attempted — upload your own copy to use trim/audio/convert/compress/thumbnail.")
    is_stream = bool(re.search(r"\.(m3u8|mpd)(\?|$)", url, re.I))
    if pid=="direct" and not is_stream:
        size=ctype=None
        try:
            req=urllib.request.Request(url,method="HEAD",headers={"User-Agent":BROWSER_UA})
            with urllib.request.urlopen(req,timeout=20) as r:
                check_ssrf(r.geturl())
                size=r.headers.get("Content-Length"); ctype=r.headers.get("Content-Type","")
        except Exception:
            try:  # HEAD refused: 1-byte ranged GET fallback
                req=urllib.request.Request(url,headers={"User-Agent":BROWSER_UA,"Range":"bytes=0-0"})
                with urllib.request.urlopen(req,timeout=20) as r:
                    check_ssrf(r.geturl()); r.read(1)
                    cr=r.headers.get("Content-Range","")
                    size=cr.rsplit("/",1)[-1] if "/" in cr else r.headers.get("Content-Length")
                    ctype=r.headers.get("Content-Type","")
            except Exception as e:
                raise HTTPException(422,f"Direct media URL could not be reached: {e}")
        return {"platform":pname,"capabilities":_info["capabilities"],"title":Path(urlparse(url).path).name,"thumbnail":None,"duration":None,
          "formats":[{"format_id":"direct","label":"Original file","ext":Path(urlparse(url).path).suffix.lstrip("."),
                      "width":None,"height":None,"fps":None,"filesize":int(size) if size else None,
                      "has_video":not ctype.startswith("audio"),"has_audio":True,"note":ctype}],"thumbnails":[]}
    # Resolve short links (RedNote xhslink, b23.tv, ...) preserving share tokens
    resolved, resolve_note = resolve_short_link(url)
    if resolved != url:
        url = resolved; pid2,pname2 = detect(url)
        if pid2 != "unknown": pid,pname = pid2,pname2
    # yt-dlp extraction for public/authorized media; no cookies/auth bypass.
    try:
        import yt_dlp
        with yt_dlp.YoutubeDL(ydl_opts({"skip_download":True}, analyze=True)) as ydl:
            info=ydl.extract_info(url,download=False)
    except Exception as e:
        msg=str(e)
        etype, hint = classify_error(msg, pname)
        thumbs=[]
        if pid=="youtube" and youtube_id(url):
            vid=youtube_id(url)
            thumbs=[{"url":f"https://i.ytimg.com/vi/{vid}/{n}.jpg","label":n} for n in ("maxresdefault","hqdefault","mqdefault")]
        extra = {}
        if pid == "youtube":
            oe = youtube_oembed(url)
            if oe and oe.get("title"):
                return {"platform":pname,"capabilities":_info["capabilities"],"resolved_url":url,
                        "title":oe["title"],"uploader":oe["uploader"],"formats":[],
                        "thumbnails":[{"url":oe["thumbnail"]}] if oe.get("thumbnail") else [],
                        "note":"Metadata via YouTube's official oEmbed. YouTube provides no official download API, and this server's IP is bot-checked, so no video stream is available here. Upload your own copy to use the Studio tools."}
        if pid == "bilibili":
            ba = bilibili_adapter(url)
            if ba:
                fmts = ba.pop("formats"); audio_url = ba.pop("audio_url", None); audio = ba.pop("audio", None)
                fmts.sort(key=lambda f: (min(f["width"] or 0,f["height"] or 0),
                                         (f["width"] or 0)*(f["height"] or 0),(f["tbr"] or 0)), reverse=True)
                if fmts: fmts[0]["recommended"] = True
                return {"platform":pname,"capabilities":_info["capabilities"],"resolved_url":url,
                        "title":ba["title"],"duration":ba["duration"],"formats":fmts,
                        "audio":audio,"audio_url":audio_url,
                        "thumbnails":[{"url":ba["thumbnail"]}] if ba.get("thumbnail") else [],
                        "note":"Formats via Bilibili public API (no login); best audio is merged on download. Higher tiers may need an account."}
        if pid == "xiaohongshu":
            ad = rednote_adapter(url); extra = {"rednote": ad}
            if ad["content_type"] == "video" and ad.get("formats"):
                return {"platform":pname,"capabilities":_info["capabilities"],"resolved_url":url,
                        "title":ad["title"],"content_type":"video","formats":ad["formats"],
                        "thumbnails":[{"url":i["url"],"width":i["width"],"height":i["height"]} for i in ad["images"][:1]],
                        "note":"Real stream formats from the public RedNote post page (no login used).",
                        "rednote":{k:v for k,v in ad.items() if k!="formats"}}
            if ad["content_type"] == "image":
                return {"platform":pname,"capabilities":_info["capabilities"],"resolved_url":url,
                        "title":ad["title"],"content_type":"image","formats":[],
                        "thumbnails":[{"url":i["url"],"width":i["width"],"height":i["height"]} for i in ad["images"]],
                        "note":"This RedNote post is an image post (no video). Its images are shown below at original resolution.",
                        "rednote":ad}
            if ad["content_type"] == "login_required":
                etype = "login_required"
                hint = ("RedNote recognized the post (" + str(ad.get("post_id")) + ") but returned no public video stream to this server — login/region verification is required for this post. "
                        "This is a platform restriction, not a broken link. No bypass is attempted; upload your own copy to use the Studio tools.")
        if pid in ("instagram","pinterest","reddit","tumblr"):
            imgs = gallery_dl_images(url)
            if imgs:
                return {"platform":pname,"capabilities":_info["capabilities"],"resolved_url":url,
                        "title":None,"content_type":"image","formats":[],
                        "thumbnails":imgs,
                        "note":"This post has no public video stream; its public images are shown below at source resolution."}
        return JSONResponse({"platform":pname,"error_type":etype,"resolved_url":url,"error":hint,"detail":msg[:400],"thumbnails":thumbs,**extra},status_code=422)
    def qlabel(h):
        return {4320:"8K",2160:"4K UHD",1440:"2K / 1440p",1080:"Full HD 1080p",720:"HD 720p",
                480:"480p",360:"360p",240:"240p"}.get(h, f"{h}p" if h else None)
    fmts=[]
    for f in info.get("formats",[]):
        if f.get("vcodec")=="none" and f.get("acodec")=="none": continue
        fmts.append({"format_id":str(f.get("format_id")),"label":f.get("format_note") or f.get("format") or str(f.get("format_id")),
          "ext":f.get("ext"),"width":f.get("width"),"height":f.get("height"),"fps":f.get("fps"),
          "filesize":f.get("filesize") or f.get("filesize_approx"),
          "quality":qlabel(min(f["width"],f["height"]) if f.get("width") and f.get("height") else f.get("height")),"has_video":f.get("vcodec") not in (None,"none"),"has_audio":f.get("acodec") not in (None,"none"),
          "vcodec":f.get("vcodec"),"acodec":f.get("acodec"),"abr":f.get("abr"),"tbr":f.get("tbr"),"vbr":f.get("vbr"),"dynamic_range":f.get("dynamic_range"),
          "watermarked":bool(re.search(r"watermark",str(f.get("format_note") or "")+" "+str(f.get("format_id") or ""),re.I))})
    # Quality intelligence: rank by resolution, fps, then real bitrate
    # (two 720p streams are NOT equal); drop only true duplicates
    # (same size/fps/codec/bitrate/audio), keep technically different ones.
    seen, deduped = {}, []
    for f in fmts:
        _br = f["tbr"] or f["vbr"]
        key = (f["width"],f["height"],f["fps"],(f["vcodec"] or "").split(".")[0],
               round(_br) if _br else f"fs{f['filesize']}",f["has_audio"],
               f.get("dynamic_range"),f.get("watermarked"))
        if key in seen:
            i = seen[key]
            if (f["filesize"] or 0) > (deduped[i]["filesize"] or 0): deduped[i] = f
        else:
            seen[key] = len(deduped); deduped.append(f)
    def rank(f):
        w,h = f["width"] or 0, f["height"] or 0
        return (f["has_video"], not f.get("watermarked"), min(w,h) or h, w*h,
                f["fps"] or 0, bool(f.get("dynamic_range") and f["dynamic_range"]!="SDR"),
                f["tbr"] or f["vbr"] or 0, f["has_audio"])
    deduped.sort(key=rank, reverse=True)
    if deduped and deduped[0]["has_video"]: deduped[0]["recommended"] = True
    fmts = deduped
    thumbs=[{"url":t.get("url"),"width":t.get("width"),"height":t.get("height")} for t in info.get("thumbnails",[]) if t.get("url")][-8:]
    return {"platform":pname,"capabilities":_info["capabilities"],"auth":_info["auth"],"resolved_url":url,"title":info.get("title"),"uploader":info.get("uploader"),
      "duration":info.get("duration"),"thumbnail":info.get("thumbnail"),"thumbnails":thumbs,
      "formats":fmts,"note":"Only formats the source actually offers are listed. Video-only formats are merged with the best audio on download."}

def new_job(kind):
    jid=uuid.uuid4().hex[:16]
    jobs[jid]={"id":jid,"kind":kind,"status":"queued","progress":0,"error":None,"result":None,"created":time.time()}
    return jid

def run_job(jid, fn):
    def work():
        with JOB_SEMAPHORE:
            _work()
    def _work():
        CURRENT_JOB.jid=jid
        jobs[jid]["status"]="running"
        try:
            out=fn(lambda pct: jobs[jid].update(progress=max(0,min(99,int(pct)))))
            if jobs[jid]["status"]!="cancelled": jobs[jid].update(status="done",progress=100,result=out)
        except HTTPException as e:
            if jobs[jid]["status"]!="cancelled": jobs[jid].update(status="error",error=str(e.detail))
        except Exception as e:
            if jobs[jid]["status"]!="cancelled": jobs[jid].update(status="error",error=str(e)[:500])
    threading.Thread(target=work,daemon=True).start(); return {"job_id":jid}

@app.post("/api/download-url")
def download_url(body:DownloadIn):
    url=extract_url(body.url); check_ssrf(url); pid,pname=detect(url)
    url,_note = resolve_short_link(url)
    pid2,pname2 = detect(url)
    if pid2 != "unknown": pid,pname = pid2,pname2
    jid=new_job("download")
    def fn(progress):
        out_base=STORAGE/f"{jid}_download"
        # Adapter formats (Bilibili DASH / RedNote streams): re-fetch fresh
        # signed URLs, then stream-copy merge with platform headers.
        if body.format_id.startswith(("bili-","xhs-")) or (pid=="bilibili" and body.format_id in ("best","")):
            hdr = "User-Agent: "+BROWSER_UA+"\r\nReferer: "+(
                "https://www.bilibili.com/" if pid=="bilibili" else "https://www.xiaohongshu.com/")+"\r\n"
            if pid=="bilibili":
                ba = bilibili_adapter(url)
                if not ba: raise HTTPException(422,"Bilibili formats could not be re-fetched (geo/login restriction). No bypass is attempted.")
                if body.audio_only or body.format_id=="bili-audio":
                    if not ba.get("audio_url"): raise HTTPException(422,"No public Bilibili audio stream for this video.")
                    out=out_base.with_suffix(".m4a")
                    ffmpeg_run(["-headers",hdr,"-i",ba["audio_url"],"-c","copy",str(out)],ba.get("duration"),progress)
                else:
                    fmts=sorted(ba["formats"],key=lambda f:(min(f["width"] or 0,f["height"] or 0),f["tbr"] or 0),reverse=True)
                    sel=next((f for f in fmts if f["format_id"]==body.format_id), fmts[0] if body.format_id in ("best","") else None)
                    if not sel: raise HTTPException(422,f"Selected Bilibili format {body.format_id} is no longer offered; re-analyze and pick a current format. No silent downgrade was made.")
                    out=out_base.with_suffix(".mp4")
                    cmd=["-headers",hdr,"-i",sel["direct_url"]]
                    if ba.get("audio_url"): cmd+=["-headers",hdr,"-i",ba["audio_url"],"-map","0:v:0","-map","1:a:0"]
                    ffmpeg_run(cmd+["-c","copy","-movflags","+faststart",str(out)],ba.get("duration"),progress)
            else:
                ad = rednote_adapter(url)
                sel=next((f for f in ad.get("formats",[]) if f["format_id"]==body.format_id), None)
                if not sel: raise HTTPException(422,"Selected RedNote format is no longer offered (login/region check may now apply); re-analyze. No silent downgrade was made.")
                out=out_base.with_suffix(".mp4")
                ffmpeg_run(["-headers",hdr,"-i",sel["direct_url"],"-c","copy","-movflags","+faststart",str(out)],None,progress)
            if not out.exists() or out.stat().st_size==0:
                raise HTTPException(500,"Merge finished but no output file was produced.")
            if out.stat().st_size>MAX_DOWNLOAD: out.unlink(); raise HTTPException(413,"File exceeds the download size limit.")
            return {"filename":out.name,"size":out.stat().st_size,"metadata":probe(out),
                    "verification":{"ok":True,"warnings":[]}}
        if pid=="direct" and not re.search(r"\.(m3u8|mpd)(\?|$)",url,re.I):
            ext=Path(urlparse(url).path).suffix or ".mp4"; out=out_base.with_suffix(ext)
            req=urllib.request.Request(url,headers={"User-Agent":BROWSER_UA})
            with urllib.request.urlopen(req,timeout=60) as r, open(out,"wb") as fh:
                check_ssrf(r.geturl()); total=int(r.headers.get("Content-Length") or 0); done=0
                while True:
                    chunk=r.read(1024*256)
                    if not chunk: break
                    done+=len(chunk)
                    if done>MAX_DOWNLOAD: fh.close(); out.unlink(missing_ok=True); raise HTTPException(413,"File exceeds the download size limit.")
                    fh.write(chunk); progress(done*100/total if total else 50)
            return {"filename":out.name,"size":out.stat().st_size,"metadata":probe(out)}
        import yt_dlp
        # Original stream preservation: best video + best audio merged by
        # stream copy; container follows the codecs (no forced MP4 remux
        # that could fail or transcode VP9/Opus).
        # No /best fallback: the exact selected quality or a loud failure,
        # never a silent downgrade.
        fmt="bestaudio" if body.audio_only else (
            "bestvideo+bestaudio" if body.format_id in ("best","") else f"{body.format_id}+bestaudio")
        extra={"format":fmt,"outtmpl":str(out_base)+".%(ext)s",
              "progress_hooks":[lambda d: progress(d.get("downloaded_bytes",0)*100/(d.get("total_bytes") or d.get("total_bytes_estimate"))) if (d.get("total_bytes") or d.get("total_bytes_estimate")) else None]}
        _vc=(body.vcodec or "").lower()
        if _vc.startswith(("avc","h264","hev","h265")) and (body.acodec or "aac").lower().startswith(("mp4a","aac","mp3","none")):
            extra["merge_output_format"]="mp4"  # only where codecs are MP4-compatible
        opts=ydl_opts(extra)
        try:
            with yt_dlp.YoutubeDL(opts) as ydl: ydl.download([url])
        except Exception as e:
            raise HTTPException(422,"Download was refused or failed (private, login-walled, DRM, platform block, or the exact selected format is unavailable — no lower quality was substituted). Re-analyze and pick a current format, or upload your own copy. Detail: "+str(e)[:300])
        outs=[p for p in STORAGE.glob(jid+"_download.*")
              if not p.name.endswith((".part",".ytdl")) and ".part-" not in p.name and p.stat().st_size>0]
        outs.sort(key=lambda p:p.stat().st_mtime)
        if not outs: raise HTTPException(500,"Download finished but no complete merged output file was produced.")
        out=outs[-1]
        _m=probe(out)
        if not body.audio_only and not _m.get("video"):
            out.unlink(missing_ok=True)
            raise HTTPException(500,"Merged output has no video stream; it was discarded instead of delivering a broken file.")
        if out.stat().st_size>MAX_DOWNLOAD: out.unlink(); raise HTTPException(413,"File exceeds the download size limit.")
        return {"filename":out.name,"size":out.stat().st_size,"metadata":_m,
                "verification":{"ok":True,"warnings":[]}}
    return run_job(jid,fn)

@app.post("/api/upload")
async def upload(file:UploadFile=File(...)):
    ext=Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXT: raise HTTPException(415,f"Unsupported file type '{ext or 'none'}'. Allowed: {', '.join(sorted(ALLOWED_EXT))}")
    fid=uuid.uuid4().hex[:16]; dest=STORAGE/f"{fid}{ext}"; size=0
    with open(dest,"wb") as fh:
        while chunk:=await file.read(1024*1024):
            size+=len(chunk)
            if size>MAX_UPLOAD:
                fh.close(); dest.unlink(missing_ok=True)
                raise HTTPException(413,f"File is larger than the {MAX_UPLOAD//1024//1024} MB upload limit.")
            fh.write(chunk)
    try: meta=probe(dest)
    except HTTPException: dest.unlink(missing_ok=True); raise
    files[fid]={"path":str(dest),"name":file.filename,"metadata":meta}
    return {"file_id":fid,"name":file.filename,"metadata":meta,"preview_url":f"/api/files/{fid}/preview"}

@app.get("/api/files/{fid}/preview")
def preview(fid:str):
    info=files.get(fid)
    if not info or not Path(info["path"]).exists(): raise HTTPException(404,"File not found or already cleaned up.")
    return FileResponse(info["path"])

class ProcessIn(BaseModel):
    operation:str; start:float=0; end:float|None=None; format:str="mp4"; bitrate:int|None=None; codec:str="h264"; target_mb:float|None=None
    height:int|None=None; fps:int|None=None; preset:str="high"; timestamp:float=1; accurate:bool=True

CURRENT_JOB = threading.local()
def ffmpeg_run(cmd,duration,progress):
    cmd=["ffmpeg","-y","-hide_banner","-progress","pipe:1","-nostats"]+cmd
    p=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    if getattr(CURRENT_JOB,"jid",None): job_procs[CURRENT_JOB.jid]=p
    err=[]
    def drain():
        for line in p.stderr: err.append(line)
    threading.Thread(target=drain,daemon=True).start()
    for line in p.stdout:
        if line.startswith("out_time_ms=") and duration:
            try: progress(int(line.split("=")[1])/1e6/duration*100)
            except Exception: pass
    p.wait(timeout=3600)
    if p.returncode!=0: raise HTTPException(500,"FFmpeg failed: "+"".join(err)[-400:])

@app.post("/api/process/{fid}")
def process(fid:str, body:ProcessIn):
    info=files.get(fid)
    if not info or not Path(info["path"]).exists(): raise HTTPException(404,"Upload not found or already cleaned up. Upload again.")
    src=Path(info["path"]); meta=info["metadata"]; dur=meta["duration"] or 0
    jid=new_job(body.operation)
    def fn(progress):
        op=body.operation; fmt=body.format.lower().lstrip(".")
        src_abr = None
        if meta.get("audio") and meta["audio"].get("bit_rate"):
            src_abr = max(64, min(320, round(int(meta["audio"]["bit_rate"])/1000)))
        audio_br = src_abr or 192  # preserve source audio bitrate where feasible
        if op=="trim":
            end=body.end if body.end is not None else dur
            if body.start<0 or end<=body.start or (dur and end>dur+0.5):
                raise HTTPException(400,f"Invalid trim range {body.start}–{end}s for a {dur:.1f}s file.")
            out=STORAGE/f"{jid}_trim.mp4"
            if body.accurate:
                cmd=["-ss",str(body.start),"-i",str(src),"-t",str(end-body.start),
                     "-c:v","libx264","-preset","veryfast","-crf","18","-c:a","aac","-b:a",f"{audio_br}k","-movflags","+faststart",str(out)]
            else:
                cmd=["-ss",str(body.start),"-i",str(src),"-t",str(end-body.start),"-c","copy",str(out)]
            ffmpeg_run(cmd,end-body.start,progress)
        elif op=="audio":
            if not meta.get("audio"): raise HTTPException(422,"This file has no audio stream to extract.")
            codecs={"mp3":["-codec:a","libmp3lame"],"wav":["-codec:a","pcm_s16le"],"aac":["-codec:a","aac"],
                    "m4a":["-codec:a","aac"],"flac":["-codec:a","flac"],"opus":["-codec:a","libopus"],
                    "ogg":["-codec:a","libvorbis"],"original":["-codec:a","copy"]}
            if fmt not in codecs: raise HTTPException(400,"Audio format must be mp3, wav, aac, m4a, flac, opus, ogg or original.")
            ext=fmt if fmt!="original" else ({"aac":"m4a","mp3":"mp3","opus":"ogg"}.get(meta["audio"]["codec"],"m4a"))
            out=STORAGE/f"{jid}_audio.{ext}"
            cmd=[]
            if body.start: cmd+=["-ss",str(body.start)]
            cmd+=["-i",str(src)]
            if body.end and body.end>(body.start or 0): cmd+=["-t",str(body.end-(body.start or 0))]
            cmd+=["-vn"]+codecs[fmt]
            if body.bitrate and fmt in ("mp3","aac","m4a","opus","ogg"): cmd+=["-b:a",f"{body.bitrate}k"]
            ffmpeg_run(cmd+[str(out)],dur,progress)
        elif op in ("convert","compress"):
            if fmt not in ("mp4","webm","mov","mkv","avi"): raise HTTPException(400,"Video format must be mp4, webm, mov, mkv or avi.")
            out=STORAGE/f"{jid}_{op}.{fmt}"
            crf={"small":32,"balanced":24,"high":18,"original":16}.get(body.preset,24)
            if op=="compress" and body.preset=="balanced": crf=28
            vf=[]
            if body.height and meta.get("video"):
                sw,sh = meta["video"]["width"], meta["video"]["height"]
                short = min(sw,sh)
                if body.height < short:  # downscale only; never upscale
                    f_ = body.height/short
                    tw = max(2, round(sw*f_/2)*2); th = max(2, round(sh*f_/2)*2)
                    vf.append(f"scale={tw}:{th}")
            src_fps = (meta.get("video") or {}).get("fps")
            if body.fps and (not src_fps or body.fps < src_fps): vf.append(f"fps={body.fps}")
            codec=(body.codec or "h264").lower()
            if fmt=="webm": vc=["-c:v","libvpx-vp9","-crf",str(crf),"-b:v","0","-deadline","good","-cpu-used","4","-c:a","libopus","-b:a",f"{audio_br}k"]
            elif fmt=="avi": vc=["-c:v","mpeg4","-q:v","5","-c:a","libmp3lame","-b:a",f"{audio_br}k"]
            elif codec in ("hevc","h265"):
                if "libx265" not in ENCODERS: raise HTTPException(422,"HEVC (libx265) encoder is not available on this server.")
                vc=["-c:v","libx265","-preset","veryfast","-crf",str(crf),"-tag:v","hvc1","-c:a","aac","-b:a",f"{audio_br}k"]
            elif codec=="av1":
                enc="libsvtav1" if "libsvtav1" in ENCODERS else "libaom-av1" if "libaom-av1" in ENCODERS else None
                if not enc: raise HTTPException(422,"AV1 encoder is not available on this server.")
                vc=["-c:v",enc,"-crf",str(crf+8),"-c:a","aac","-b:a",f"{audio_br}k"] + (["-preset","8"] if enc=="libsvtav1" else ["-b:v","0","-cpu-used","6"])
            elif codec=="h264": vc=["-c:v","libx264","-preset","veryfast","-crf",str(crf),"-c:a","aac","-b:a",f"{audio_br}k"]
            else: raise HTTPException(400,"Codec must be h264, hevc or av1.")
            cmd=["-i",str(src)]+(["-vf",",".join(vf)] if vf else [])+vc
            target_note=None
            if op=="compress" and body.target_mb and dur:
                # target_mb was previously accepted but unused — now real:
                # total bitrate from target size, minus audio allowance,
                # CRF dropped so the bitrate cap governs (single-pass
                # estimate; actual size is verified and reported).
                a_kbps = min(audio_br, 128)
                total_kbps = body.target_mb*8*1024/dur
                v_kbps = max(100, int(total_kbps - a_kbps))
                cmd = [c for i,c in enumerate(cmd)
                       if c != "-crf" and not (i and cmd[i-1] == "-crf")]
                if "-b:v" in cmd:  # webm branch sets -b:v 0 for CRF mode
                    cmd[cmd.index("-b:v")+1] = f"{v_kbps}k"
                else:
                    cmd += ["-b:v", f"{v_kbps}k"]
                cmd += ["-maxrate", f"{v_kbps}k", "-bufsize", f"{v_kbps*2}k"]
                if "-b:a" in cmd: cmd[cmd.index("-b:a")+1] = f"{a_kbps}k"
                target_note = (f"Target {body.target_mb} MB: video {v_kbps} kbps + "
                               f"audio {a_kbps} kbps (single-pass estimate; actual size shown).")
            elif body.bitrate and op=="compress":
                cmd = [c for i,c in enumerate(cmd)
                       if c != "-crf" and not (i and cmd[i-1] == "-crf")]
                if "-b:v" in cmd: cmd[cmd.index("-b:v")+1] = f"{body.bitrate}k"
                else: cmd += ["-b:v", f"{body.bitrate}k"]
                cmd += ["-maxrate", f"{body.bitrate}k", "-bufsize", f"{body.bitrate*2}k"]
            if fmt in ("mp4","mov"): cmd+=["-movflags","+faststart"]
            ffmpeg_run(cmd+[str(out)],dur,progress)
        elif op=="thumbnail":
            if fmt not in ("jpg","png","webp"): raise HTTPException(400,"Thumbnail format must be jpg, png or webp.")
            if dur and not (0<=body.timestamp<dur): raise HTTPException(400,f"Timestamp must be between 0 and {dur:.1f}s.")
            out=STORAGE/f"{jid}_thumbnail.{fmt}"
            ffmpeg_run(["-ss",str(body.timestamp),"-i",str(src),"-frames:v","1",str(out)],1,progress)
            m=probe(out); return {"filename":out.name,"size":out.stat().st_size,"metadata":m,
                                  "width":(m.get("video") or {}).get("width"),"height":(m.get("video") or {}).get("height")}
        else: raise HTTPException(400,"Unknown operation. Use trim, audio, convert, compress or thumbnail.")
        om=probe(out); warnings=[]
        if meta.get("video") and om.get("video") and not body.height:
            if (om["video"]["width"],om["video"]["height"])!=(meta["video"]["width"],meta["video"]["height"]):
                warnings.append(f"Resolution changed {meta['video']['width']}x{meta['video']['height']} -> {om['video']['width']}x{om['video']['height']}")
        if meta.get("audio") and not om.get("audio") and op!="audio": warnings.append("Output has no audio stream")
        if op in ("convert","compress") and dur and abs(om["duration"]-dur)>1.0:
            warnings.append(f"Duration changed {dur:.1f}s -> {om['duration']:.1f}s")
        res={"filename":out.name,"size":out.stat().st_size,"original_size":src.stat().st_size,
                "metadata":om,"verification":{"ok":not warnings,"warnings":warnings}}
        if op=="compress" and body.target_mb:
            res["note"]=locals().get("target_note"); res["target_mb"]=body.target_mb
        return res
    return run_job(jid,fn)

@app.get("/api/jobs/{jid}")
def job(jid:str):
    if jid not in jobs: raise HTTPException(404,"Job not found.")
    j=dict(jobs[jid])
    if j["status"]=="done": j["download_url"]=f"/api/jobs/{jid}/download"
    return j

@app.delete("/api/jobs/{jid}")
def job_cancel(jid:str):
    j=jobs.get(jid)
    if not j: raise HTTPException(404,"Job not found.")
    if j["status"] in ("done","error","cancelled"): return {"id":jid,"status":j["status"]}
    j["status"]="cancelled"; j["error"]="Cancelled by user."
    p=job_procs.get(jid)
    if p and p.poll() is None: p.terminate()
    return {"id":jid,"status":"cancelled"}

@app.get("/api/jobs/{jid}/download")
def job_download(jid:str):
    j=jobs.get(jid)
    if not j or j["status"]!="done": raise HTTPException(404,"Result is not ready.")
    path=STORAGE/j["result"]["filename"]
    if not path.exists(): raise HTTPException(404,"Result file was cleaned up. Run the tool again.")
    return FileResponse(path,filename=path.name)

@app.get("/api/thumbnail-proxy")
def thumb_proxy(url:str):
    """Download a source thumbnail at its genuine resolution (no upscale)."""
    check_ssrf(url)
    try:
        req=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0"})
        with urllib.request.urlopen(req,timeout=30) as r:
            check_ssrf(r.geturl()); data=r.read(20*1024*1024); ctype=r.headers.get("Content-Type","image/jpeg")
    except Exception as e: raise HTTPException(422,f"Thumbnail could not be fetched: {e}")
    ext={"image/png":"png","image/webp":"webp"}.get(ctype.split(";")[0],"jpg")
    out=STORAGE/f"thumb_{uuid.uuid4().hex[:10]}.{ext}"; out.write_bytes(data)
    return FileResponse(out,filename=out.name,media_type=ctype)

if FRONTEND.exists():
    app.mount("/",StaticFiles(directory=FRONTEND,html=True),name="frontend")
