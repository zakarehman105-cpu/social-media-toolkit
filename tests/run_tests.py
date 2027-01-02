"""End-to-end tests against a running server: python tests/run_tests.py [base_url]"""
import subprocess, sys, time, pathlib
import httpx
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
c = httpx.Client(base_url=BASE, timeout=120, trust_env=False)
results = []
def check(name, cond, extra=""):
    results.append((name, bool(cond), extra)); print(("PASS " if cond else "FAIL ") + name, extra)

sample = pathlib.Path("/tmp/mediakit_sample.mp4")
subprocess.run(["ffmpeg","-y","-v","error","-f","lavfi","-i","testsrc2=size=1280x720:rate=30:duration=6",
                "-f","lavfi","-i","sine=frequency=440:duration=6","-c:v","libx264","-c:a","aac","-shortest",str(sample)],check=True)

r=c.get("/api/health"); check("health + ffmpeg", r.status_code==200 and r.json()["ffmpeg"], r.text[:120])
r=c.get("/"); check("frontend loads", r.status_code==200 and "MediaKit" in r.text)
r=c.get("/api/platforms"); check("platforms list", len(r.json()["platforms"])>=13)
r=c.post("/api/analyze",json={"url":"not a url"}); check("invalid URL rejected", r.status_code==400, r.text[:120])
r=c.post("/api/analyze",json={"url":"https://example.com/page"}); check("unsupported site rejected", r.status_code==422)
r=c.post("/api/analyze",json={"url":"http://127.0.0.1:8765/secret.mp4"}); check("SSRF localhost blocked", r.status_code==400)
r=c.post("/api/analyze",json={"url":"https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4"})
check("direct media analyze", r.status_code==200 and r.json()["formats"], r.text[:160])

with open(sample,"rb") as fh: r=c.post("/api/upload",files={"file":("sample.mp4",fh,"video/mp4")})
check("upload", r.status_code==200, r.text[:160]); d=r.json(); fid=d["file_id"]
check("metadata inspector", d["metadata"]["video"]["width"]==1280 and abs(d["metadata"]["duration"]-6)<0.6, str(d["metadata"])[:160])
r=c.get(d["preview_url"]); check("preview player source", r.status_code==200 and len(r.content)>10000)
r=c.post("/api/upload",files={"file":("evil.exe",b"MZ123","application/octet-stream")})
check("bad file type rejected", r.status_code==415)

def run_op(name, body, expect_ext=None):
    r=c.post(f"/api/process/{fid}",json=body); assert r.status_code==200, r.text
    jid=r.json()["job_id"]
    for _ in range(120):
        j=c.get(f"/api/jobs/{jid}").json()
        if j["status"] in ("done","error"): break
        time.sleep(0.5)
    ok=j["status"]=="done" and j["result"]["size"]>0
    dl=c.get(j["download_url"]) if ok else None
    check(name, ok and dl.status_code==200 and len(dl.content)==j["result"]["size"],
          f"{j.get('result')} err={j.get('error')}")
    if expect_ext: check(name+" extension", j["result"]["filename"].endswith(expect_ext))
    return j

j=run_op("trim 1-3s",{"operation":"trim","start":1,"end":3},".mp4")
check("trim duration ~2s", abs(j["result"]["metadata"]["duration"]-2)<0.4, str(j["result"]["metadata"]["duration"]))
run_op("audio mp3 192k",{"operation":"audio","format":"mp3","bitrate":192},".mp3")
run_op("audio original",{"operation":"audio","format":"original"})
run_op("convert webm 480p",{"operation":"convert","format":"webm","height":480},".webm")
j=run_op("compress 360p",{"operation":"compress","format":"mp4","height":360,"preset":"small"},".mp4")
check("compress reports sizes", j["result"]["original_size"]>0)
j=run_op("thumbnail png",{"operation":"thumbnail","format":"png","timestamp":2},".png")
check("thumbnail genuine 1280x720", j["result"]["width"]==1280 and j["result"]["height"]==720)
r=c.post(f"/api/process/{fid}",json={"operation":"trim","start":5,"end":2})
jid=r.json()["job_id"]; time.sleep(1)
check("invalid trim errors", c.get(f"/api/jobs/{jid}").json()["status"]=="error")

# Direct-URL download job (public CC0 sample)
r=c.post("/api/download-url",json={"url":"https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4","format_id":"direct"})
jid=r.json()["job_id"]
for _ in range(120):
    j=c.get(f"/api/jobs/{jid}").json()
    if j["status"] in ("done","error"): break
    time.sleep(0.5)
check("direct URL download", j["status"]=="done", str(j)[:200])

# --- v2: platform detection registry (incl. Chinese platforms) ---
DETECT = {
 "https://www.youtube.com/shorts/abc123":"youtube","https://www.tiktok.com/@a/video/1":"tiktok",
 "https://www.twitch.tv/videos/1":"twitch","https://www.threads.net/@a/post/1":"threads",
 "https://www.tumblr.com/a/1":"tumblr","https://likee.video/@a/video/1":"likee",
 "https://rumble.com/v1.html":"rumble","https://odysee.com/@a:1/b:2":"odysee",
 "https://www.xiaohongshu.com/explore/abc":"xiaohongshu","https://www.bilibili.com/video/BV1xx":"bilibili",
 "https://www.douyin.com/video/123":"douyin","https://www.kuaishou.com/short-video/abc":"kuaishou",
 "https://weibo.com/123/abc":"weibo","https://channels.weixin.qq.com/web/pages/feed":"wechat-channels",
 "https://www.ixigua.com/123":"xigua","https://haokan.baidu.com/v?vid=1":"haokan",
 "https://v.qq.com/x/cover/abc.html":"tencent-video","https://www.iqiyi.com/v_abc.html":"iqiyi",
 "https://v.youku.com/v_show/id_abc.html":"youku","https://www.mgtv.com/b/123.html":"mango-tv",
 "https://www.acfun.cn/v/ac123":"acfun","https://www.huya.com/123":"huya",
 "https://www.douyu.com/123":"douyu","https://example.com/x.m3u8":"direct"}
bad=[]
for url,pid in DETECT.items():
    d=c.post("/api/detect",json={"url":url}).json()
    if d.get("id")!=pid: bad.append((url,d.get("id")))
check(f"detect {len(DETECT)} platforms incl. Chinese", not bad, str(bad))
r=c.post("/api/analyze",json={"url":"https://www.kuaishou.com/short-video/abc"})
check("restricted platform honest refusal", r.status_code==422 and "not available" in r.text, r.text[:140])
run_op("audio opus",{"operation":"audio","format":"opus","bitrate":128},".opus")
run_op("convert hevc mp4",{"operation":"convert","format":"mp4","codec":"hevc","height":360},".mp4")
# cancel a job
r=c.post(f"/api/process/{fid}",json={"operation":"convert","format":"webm","height":720})
jid=r.json()["job_id"]; time.sleep(0.3)
d=c.delete(f"/api/jobs/{jid}").json(); time.sleep(1)
check("job cancel", d["status"]=="cancelled" and c.get(f"/api/jobs/{jid}").json()["status"]=="cancelled")

# --- v3: RedNote short links, share text, quality ranking ---
for url in ("https://xhslink.com/o/37QSRsQS2r0","https://xhslink.cn/abc","https://www.rednote.com/discovery/item/123"):
    d=c.post("/api/detect",json={"url":url}).json()
    check(f"detect RedNote {url.split('/')[2]}", d.get("id")=="xiaohongshu", str(d.get("id")))
d=c.post("/api/detect",json={"url":"Copy this link https://xhslink.com/o/37QSRsQS2r0 to open RedNote"}).json()
check("share-text URL extraction", d.get("id")=="xiaohongshu")
r=c.post("/api/analyze",json={"url":"https://xhslink.com/o/37QSRsQS2r0"})
body=r.json()
check("RedNote short link not 'unsupported'", "Unsupported URL" not in str(body.get("detail","")) and body.get("platform","").startswith("RedNote"),
      str(body)[:200])
check("RedNote resolved to post URL", "discovery/item/" in str(body.get("resolved_url","")), str(body.get("resolved_url"))[:120])

run_op("audio trim 1-3s mp3",{"operation":"audio","format":"mp3","start":1,"end":3},".mp3")
j=run_op("compress target 0.2MB",{"operation":"compress","format":"mp4","target_mb":0.2},".mp4")
check("compress target size honored", j["result"]["size"] < 0.45*1024*1024, str(j["result"]["size"]))
j=run_op("convert no upscale 2160p request",{"operation":"convert","format":"mp4","height":2160},".mp4")
check("never upscales", j["result"]["metadata"]["video"]["width"]==1280 and j["result"]["metadata"]["video"]["height"]==720,
      str(j["result"]["metadata"]["video"]))
d=c.post("/api/detect",json={"url":"https://vt.tiktok.com/abc/"}).json()
check("detect vt.tiktok.com", d.get("id")=="tiktok", str(d.get("id")))
d=c.post("/api/detect",json={"url":"https://videos.example.org/watch/1"}).json()
check("unknown host generic attempt", d.get("supported") is True and d.get("extractor")=="generic", str(d)[:120])
h=c.get("/api/health"); check("security headers", h.headers.get("x-content-type-options")=="nosniff")
check("version in health", h.json().get("version")=="10.0.0")

for path,needle in [("/robots.txt","Sitemap:"),("/sitemap.xml","<urlset"),("/privacy.html","Privacy Policy"),("/terms.html","Copyright"),("/","canonical"),("/favicon.svg","<svg"),("/rednote.html","RedNote"),("/bilibili.html","Bilibili")]:
    r=c.get(path); check(f"SEO {path}", r.status_code==200 and needle in r.text)

failed=[n for n,ok,_ in results if not ok]
print(f"\n{len(results)-len(failed)}/{len(results)} passed" + (f" — FAILED: {failed}" if failed else ""))
sys.exit(1 if failed else 0)
