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

failed=[n for n,ok,_ in results if not ok]
print(f"\n{len(results)-len(failed)}/{len(results)} passed" + (f" — FAILED: {failed}" if failed else ""))
sys.exit(1 if failed else 0)
