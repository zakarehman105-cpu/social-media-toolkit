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

def ydl_opts(extra=None):
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True,
            "socket_timeout": 30, "retries": 2,
            "extractor_args": {"youtube": {"player_client": ["android_vr","ios","tv","web_safari","mweb"]}}}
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

app = FastAPI(title="Social Media Media Toolkit", version="9.0.0")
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


SHORT_LINK_HOSTS = ("xhslink.com","xhslink.cn","b23.tv","fb.watch","dai.ly","pin.it","redd.it","vm.tiktok.com")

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
    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    if not any(host == h or host.endswith("."+h) for h in SHORT_LINK_HOSTS):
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
    if out["has_video_stream"]: out["content_type"] = "video"
    elif out["images"]: out["content_type"] = "image"
    else: out["content_type"] = "login_required"
    return out


def bilibili_adapter(url):
    """Bilibili public-API fallback (no login): view + playurl endpoints.
    Returns formats list or None. Quality tiers above public limits stay
    unavailable without an account, exactly as Bilibili serves them."""
    m = re.search(r"(BV[0-9A-Za-z]+)", url)
    if not m: return None
    bvid = m.group(1)
    hdr = {"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
           "Referer":"https://www.bilibili.com/"}
    def get(u):
        req = urllib.request.Request(u, headers=hdr)
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.loads(r.read().decode("utf-8","ignore"))
    try:
        view = get(f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}")
        data = view.get("data") or {}
        cid = data.get("cid"); title = data.get("title")
        if not cid: return None
        play = get(f"https://api.bilibili.com/x/player/playurl?bvid={bvid}&cid={cid}&qn=116&fnval=4048&fourk=1")
        dash = (play.get("data") or {}).get("dash") or {}
        formats = []
        for v in dash.get("video") or []:
            formats.append({"format_id":f"bili-v{v.get('id')}","label":None,"ext":"mp4",
                "width":v.get("width"),"height":v.get("height"),"fps":v.get("frameRate"),
                "filesize":None,"has_video":True,"has_audio":False,
                "vcodec":v.get("codecs"),"acodec":None,"abr":None,
                "tbr":(v.get("bandwidth") or 0)//1000 or None,"vbr":(v.get("bandwidth") or 0)//1000 or None,
                "quality":f"{v.get('height')}p" if v.get("height") else None,"direct_url":v.get("baseUrl")})
        audios = dash.get("audio") or []
        best_audio = max(audios, key=lambda a: a.get("bandwidth") or 0, default=None)
        if not formats: return None
        return {"title":title,"duration":data.get("duration"),
                "thumbnail":data.get("pic"),"formats":formats,
                "audio_url":(best_audio or {}).get("baseUrl")}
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

def classify_error(msg, pname):
    m = (msg or "").lower()
    if "no video formats" in m:
        return "login_required", f"{pname} returned the post page without any video stream — this usually means login/region verification is required for this post. The link itself is recognized and resolved correctly. No bypass is attempted; upload your own copy to use the Studio tools."
    if any(k in m for k in ("login","sign in","cookies","authentication","private")):
        return "login_required", f"{pname} requires login for this content. This tool does not bypass authentication — open it in the app, or upload your own copy."
    if any(k in m for k in ("timed out","timeout","transporterror","connection")):
        return "network_blocked", f"{pname} did not respond to this server (network/region restriction is common for Chinese platforms from datacenter IPs). The link is recognized correctly — try again, or upload your own copy."
    if any(k in m for k in ("captcha","412","403","429","blocked","bot")):
        return "platform_blocked", f"{pname} blocked automated access from this server (anti-bot/rate limit). Try again later, or upload your own copy."
    if any(k in m for k in ("404","not found","deleted","expired","unavailable")):
        return "not_found", f"This {pname} post was not found — it may be deleted, expired, or the share link is no longer valid."
    if "drm" in m:
        return "drm", f"This {pname} content is DRM-protected and cannot be downloaded."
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
        ip=request.client.host if request.client else "unknown"; now=time.time(); q=rate[ip]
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
    return {"status":"ok","version":"9.0.0","ffmpeg":bool(shutil.which("ffmpeg")),"ffprobe":bool(shutil.which("ffprobe")),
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
    info=platform_info(pid,pname); info["supported"]=pid!="unknown"
    if pid=="unknown":
        info["message"]="This site is not recognized. Paste a supported platform URL, a direct media URL, or upload the file."
    elif not info["extractor"] and pid!="direct":
        info["message"]=f"{pname} is recognized but has no authorized download integration ({info['auth']}). Upload the file to use the Studio tools."
    else:
        info["message"]=f"{pname} detected. Public/authorized media can be analyzed; private, login-walled or DRM content will be refused."
    return info

class DownloadIn(BaseModel): url:str; format_id:str="best"; audio_only:bool=False

def youtube_id(url):
    p=urlparse(url); q=parse_qs(p.query)
    if q.get("v"): return q["v"][0]
    m=re.search(r"/(?:shorts|embed|live)/([\w-]{6,})",p.path) or re.search(r"youtu\.be/([\w-]{6,})",url)
    return m.group(1) if m else None

@app.post("/api/analyze")
def analyze(body:UrlIn):
    url=extract_url(body.url); pid,pname=detect(url)
    if pid!="unknown": check_ssrf(url)
    elif not urlparse(url).hostname or urlparse(url).scheme not in ("http","https"): raise HTTPException(400,"Enter a valid http(s) media URL.")
    if pid=="unknown":
        raise HTTPException(422,f"Unsupported site ({urlparse(url).hostname}). See the platform list below, use a direct media URL, or upload the file instead.")
    _info=platform_info(pid,pname)
    if pid!="direct" and not _info["extractor"]:
        raise HTTPException(422,f"{pname} is recognized, but downloading from it is not available: {_info['auth']}. No bypass is attempted — upload your own copy to use trim/audio/convert/compress/thumbnail.")
    if pid=="direct":
        try:
            req=urllib.request.Request(url,method="HEAD",headers={"User-Agent":"Mozilla/5.0"})
            with urllib.request.urlopen(req,timeout=20) as r:
                size=r.headers.get("Content-Length"); ctype=r.headers.get("Content-Type","")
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
        opts={"quiet":True,"no_warnings":True,"skip_download":True,"noplaylist":True,"socket_timeout":30,
              "prefer_system_certs":bool(os.getenv("SSL_CERT_FILE"))}
        with yt_dlp.YoutubeDL(opts) as ydl: info=ydl.extract_info(url,download=False)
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
                fmts = ba.pop("formats"); audio_url = ba.pop("audio_url", None)
                fmts.sort(key=lambda f: ((f["height"] or 0),(f["tbr"] or 0)), reverse=True)
                if fmts: fmts[0]["recommended"] = True
                return {"platform":pname,"capabilities":_info["capabilities"],"resolved_url":url,
                        "title":ba["title"],"duration":ba["duration"],"formats":fmts,
                        "thumbnails":[{"url":ba["thumbnail"]}] if ba.get("thumbnail") else [],
                        "note":"Formats via Bilibili public API (no login). Higher tiers may need an account."}
        if pid == "xiaohongshu":
            ad = rednote_adapter(url); extra = {"rednote": ad}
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
          "quality":qlabel(f.get("height")),"has_video":f.get("vcodec") not in (None,"none"),"has_audio":f.get("acodec") not in (None,"none"),
          "vcodec":f.get("vcodec"),"acodec":f.get("acodec"),"abr":f.get("abr"),"tbr":f.get("tbr"),"vbr":f.get("vbr"),"dynamic_range":f.get("dynamic_range")})
    # Quality intelligence: rank by resolution, fps, then real bitrate
    # (two 720p streams are NOT equal); drop only true duplicates
    # (same size/fps/codec/bitrate/audio), keep technically different ones.
    seen, deduped = {}, []
    for f in fmts:
        key = (f["width"],f["height"],f["fps"],(f["vcodec"] or "").split(".")[0],
               round(f["tbr"] or 0),f["has_audio"])
        if key in seen:
            i = seen[key]
            if (f["filesize"] or 0) > (deduped[i]["filesize"] or 0): deduped[i] = f
        else:
            seen[key] = len(deduped); deduped.append(f)
    def rank(f):
        return (f["has_video"], f["height"] or 0, f["width"] or 0, f["fps"] or 0,
                f["tbr"] or 0, f["has_audio"])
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
    url=extract_url(body.url); check_ssrf(url); pid,_=detect(url)
    url,_note = resolve_short_link(url)
    if pid=="unknown": raise HTTPException(422,"Unsupported site for downloading. Upload the file instead.")
    jid=new_job("download")
    def fn(progress):
        out_base=STORAGE/f"{jid}_download"
        if pid=="direct":
            ext=Path(urlparse(url).path).suffix or ".mp4"; out=out_base.with_suffix(ext)
            req=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0"})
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
        fmt="bestaudio/best" if body.audio_only else (
            "bestvideo+bestaudio/best" if body.format_id in ("best","") else f"{body.format_id}+bestaudio/{body.format_id}/best")
        opts={"quiet":True,"no_warnings":True,"noplaylist":True,"format":fmt,
              "outtmpl":str(out_base)+".%(ext)s","socket_timeout":60,"prefer_system_certs":bool(os.getenv("SSL_CERT_FILE")),
              "progress_hooks":[lambda d: progress(d.get("downloaded_bytes",0)*100/(d.get("total_bytes") or d.get("total_bytes_estimate"))) if (d.get("total_bytes") or d.get("total_bytes_estimate")) else None]}
        try:
            with yt_dlp.YoutubeDL(opts) as ydl: ydl.download([url])
        except Exception as e:
            raise HTTPException(422,"Download was refused or failed (private, login-walled, DRM, or platform block). No bypass is attempted. Upload your own copy instead. Detail: "+str(e)[:300])
        outs=sorted(STORAGE.glob(jid+"_download.*"),key=lambda p:p.stat().st_mtime)
        if not outs: raise HTTPException(500,"Download finished but no output file was produced.")
        out=outs[-1]
        if out.stat().st_size>MAX_DOWNLOAD: out.unlink(); raise HTTPException(413,"File exceeds the download size limit.")
        return {"filename":out.name,"size":out.stat().st_size,"metadata":probe(out)}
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
    height:int|None=None; fps:int|None=None; preset:str="balanced"; timestamp:float=1; accurate:bool=True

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
        if op=="trim":
            end=body.end if body.end is not None else dur
            if body.start<0 or end<=body.start or (dur and end>dur+0.5):
                raise HTTPException(400,f"Invalid trim range {body.start}–{end}s for a {dur:.1f}s file.")
            out=STORAGE/f"{jid}_trim.mp4"
            if body.accurate:
                cmd=["-ss",str(body.start),"-i",str(src),"-t",str(end-body.start),
                     "-c:v","libx264","-preset","veryfast","-crf","18","-c:a","aac","-movflags","+faststart",str(out)]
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
            if body.height: vf.append(f"scale=-2:{body.height}")
            if body.fps: vf.append(f"fps={body.fps}")
            codec=(body.codec or "h264").lower()
            if fmt=="webm": vc=["-c:v","libvpx-vp9","-crf",str(crf),"-b:v","0","-deadline","good","-cpu-used","4","-c:a","libopus"]
            elif fmt=="avi": vc=["-c:v","mpeg4","-q:v","5","-c:a","libmp3lame"]
            elif codec in ("hevc","h265"):
                if "libx265" not in ENCODERS: raise HTTPException(422,"HEVC (libx265) encoder is not available on this server.")
                vc=["-c:v","libx265","-preset","veryfast","-crf",str(crf),"-tag:v","hvc1","-c:a","aac"]
            elif codec=="av1":
                enc="libsvtav1" if "libsvtav1" in ENCODERS else "libaom-av1" if "libaom-av1" in ENCODERS else None
                if not enc: raise HTTPException(422,"AV1 encoder is not available on this server.")
                vc=["-c:v",enc,"-crf",str(crf+8),"-c:a","aac"] + (["-preset","8"] if enc=="libsvtav1" else ["-b:v","0","-cpu-used","6"])
            elif codec=="h264": vc=["-c:v","libx264","-preset","veryfast","-crf",str(crf),"-c:a","aac"]
            else: raise HTTPException(400,"Codec must be h264, hevc or av1.")
            cmd=["-i",str(src)]+(["-vf",",".join(vf)] if vf else [])+vc
            if body.bitrate and op=="compress": cmd+=["-b:v",f"{body.bitrate}k","-maxrate",f"{body.bitrate}k","-bufsize",f"{body.bitrate*2}k"]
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
        return {"filename":out.name,"size":out.stat().st_size,"original_size":src.stat().st_size,
                "metadata":om,"verification":{"ok":not warnings,"warnings":warnings}}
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
