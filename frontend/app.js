const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const fmtSize=b=>!b?"—":b>1e9?(b/1e9).toFixed(2)+" GB":b>1e6?(b/1e6).toFixed(1)+" MB":Math.round(b/1e3)+" KB";
const fmtDur=s=>s==null?"—":`${Math.floor(s/60)}:${String(Math.floor(s%60)).padStart(2,"0")}`;
function setStatus(el,msg,cls=""){el.textContent=msg;el.className="status "+cls}
async function api(path,opts={},timeoutMs=60000){
  const ctl=new AbortController();const timer=timeoutMs?setTimeout(()=>ctl.abort(),timeoutMs):null;
  let r;try{r=await fetch(path,{...opts,signal:ctl.signal})}
  catch(e){if(e.name==="AbortError")throw new Error("Request timed out — the platform or server took too long to respond. Try again, or upload your own copy.");throw e}
  finally{if(timer)clearTimeout(timer)}
  let d=null;try{d=await r.json()}catch(e){}
  if(!r.ok)throw Object.assign(new Error((d&&(d.detail||d.error))||("Request failed ("+r.status+")")),{data:d});return d}

// Theme
$("#themeBtn").onclick=()=>{const h=document.documentElement;const next=h.dataset.theme==="dark"?"light":"dark";
  h.dataset.theme=next;$("#themeBtn").textContent=next==="dark"?"☀ Light":"☾ Dark";localStorage.setItem("theme",next)};
if(localStorage.getItem("theme")==="light")$("#themeBtn").click();

// Platforms (real list from backend)
let ALL_PLATFORMS=[];
const PLAT_STYLE={
 youtube:["#ff3b30","▶"],instagram:["#e1306c","◎"],facebook:["#1877f2","f"],tiktok:["#25f4ee","♪"],
 x:["#e7e9ea","𝕏"],vimeo:["#1ab7ea","v"],dailymotion:["#0a6cff","d"],reddit:["#ff4500","●"],
 pinterest:["#e60023","P"],linkedin:["#0a66c2","in"],twitch:["#9146ff","▣"],snapchat:["#f5d90a","◐"],
 threads:["#c9c9c9","@ "],tumblr:["#5b7fa6","t"],likee:["#ff5c8a","♥"],rumble:["#85c742","▶"],
 odysee:["#ef1970","◉"],xiaohongshu:["#a855f7","✎"],bilibili:["#00b5e5","▦"],douyin:["#fe2c55","♪"],
 kuaishou:["#ff7a1a","◑"],weibo:["#e6162d","◍"],"wechat-channels":["#07c160","✉"],xigua:["#ff4d4f","◒"],
 haokan:["#3b82f6","▶"],"tencent-video":["#ff8a00","▶"],iqiyi:["#00c853","i"],youku:["#29b6f6","y"],
 "mango-tv":["#ffb300","M"],acfun:["#fd4c5d","A"],huya:["#ff8f00","H"],douyu:["#ff5d23","D"],
 upload:["#f59e0b","⬆"],direct:["#22c7a9","⬇"]};
function renderPlatforms(filter=""){
  const groups={};ALL_PLATFORMS.filter(p=>p.name.toLowerCase().includes(filter.toLowerCase()))
    .forEach(p=>{(groups[p.region]=groups[p.region]||[]).push(p)});
  $("#platformGrid").innerHTML=Object.entries(groups).map(([region,ps])=>
   `<h3>${region} platforms (${ps.length})</h3><div class="grid">${ps.map(p=>{
     const caps=p.capabilities||{};const badge=(k,label)=>`<span class="badge ${caps[k]?"on":"off"}">${label}</span>`;
     const [acc,ico]=PLAT_STYLE[p.id]||["#f59e0b","▶"];
     return `<div class="plat" style="--plat:${acc}"><b><span class="plat-ico" aria-hidden="true">${ico}</span>${p.name}</b><span>${p.auth||""}</span>
     <span>${badge("metadata","Info")}${badge("download","Download")}${badge("quality","Quality")}${badge("audio","Audio")}${badge("thumbnail","Thumbnail")}</span></div>`}).join("")}</div>`).join("")
   ||"<p class='fine'>No platform matches that search.</p>"}
api("/api/platforms").then(d=>{ALL_PLATFORMS=d.platforms;renderPlatforms()})
 .catch(()=>{$("#platformGrid").innerHTML="<p class='fine'>Could not load platform list — is the backend running?</p>"});
$("#platformSearch").addEventListener("input",e=>renderPlatforms(e.target.value));
// Smart detection as you paste/type (debounced, fetches nothing from the platform)
let detectTimer=null;
$("#urlInput").addEventListener("input",e=>{clearTimeout(detectTimer);const url=e.target.value.trim();
  if(!url)return;detectTimer=setTimeout(async()=>{try{const d=await api("/api/detect",
    {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({url})});
    setStatus($("#analyzeStatus"),d.message,d.supported?"ok":"err")}catch(err){}},600)});

// Paste + Analyze
$("#pasteBtn").onclick=async()=>{try{$("#urlInput").value=await navigator.clipboard.readText();$("#urlInput").focus()}
 catch(e){setStatus($("#analyzeStatus"),"Clipboard access was denied by the browser — paste with Ctrl/Cmd+V instead.","err")}};
let lastUrl="",lastFormats=[];
$("#analyzeBtn").onclick=async()=>{
  const url=$("#urlInput").value.trim(),st=$("#analyzeStatus"),box=$("#result");
  if(!url)return setStatus(st,"Paste a media URL first.","err");
  const ab=$("#analyzeBtn");ab.disabled=true;ab.dataset.label=ab.textContent;ab.innerHTML='<span class="spinner" aria-hidden="true"></span>Analyzing…';box.classList.add("hidden");setStatus(st,"Analyzing — checking the platform and its real formats…");
  try{const d=await api("/api/analyze",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({url})},150000);
    lastFormats=d.formats||[];
    lastUrl=url;setStatus(st,`Found on ${d.platform}.`,"ok");
    const rows=d.formats.map((f,i)=>`<tr><td><input type="radio" name="fmt" value="${f.format_id}" ${i===0?"checked":""}></td>
      <td><b>${f.quality||(f.height?f.height+"p":(f.has_video?"Video":"Audio"))}</b> ${f.width?f.width+"×"+f.height:""}${f.fps?" · "+f.fps+" fps":""}</td>
      <td>${(f.ext||"").toUpperCase()}${f.vcodec?" · "+f.vcodec.split(".")[0]:""}${f.dynamic_range&&f.dynamic_range!=="SDR"?" · "+f.dynamic_range:""}</td>
      <td>${f.tbr?Math.round(f.tbr)+" kbps":"—"}</td>
      <td>${f.has_video&&f.has_audio?"Video + audio":f.has_video?"Video (best audio merged)":"Audio only"}</td>
      <td>${fmtSize(f.filesize)}${f.recommended?' <span class="badge on">★ Best quality</span>':""}</td></tr>`).join("");
    box.innerHTML=`${d.thumbnail?`<img class="resultimg" src="${d.thumbnail}" alt="">`:""}
      <h3>${d.title||"Untitled"}</h3><p class="fine">${d.platform}${d.uploader?" · "+d.uploader:""} · Duration ${fmtDur(d.duration)}</p>
      ${d.note?`<p class="fine">${d.note}</p>`:""}
      <table><tr><th></th><th>Quality (actual)</th><th>Format · Codec</th><th>Bitrate</th><th>Streams</th><th>Size</th></tr>${rows}</table>
      <div class="row"><button class="primary" id="dlBtn">Download selected</button>
      <button class="ghost" id="dlAudioBtn">Download audio only</button></div>
      <div id="dlStatus" class="status"></div><div class="progress hidden" id="dlProg"><div id="dlBar" style="height:100%;width:0;background:var(--accent2)"></div></div><div id="dlResult"></div>
      ${d.thumbnails&&d.thumbnails.length?`<h4>Thumbnails (genuine source size)</h4><div class="thumbs">${d.thumbnails.map(t=>
        `<figure><img src="${t.url}" alt=""><figcaption class="fine">${t.width?t.width+"×"+t.height:"source size"} ·
        <a href="/api/thumbnail-proxy?url=${encodeURIComponent(t.url)}">Download</a></figcaption></figure>`).join("")}</div>`:""}`;
    box.classList.remove("hidden");
    const start=audio=>runDownload(audio);
    $("#dlBtn").onclick=()=>start(false);$("#dlAudioBtn").onclick=()=>start(true);
  }catch(e){setStatus(st,e.message,"err");
    if(e.data&&e.data.thumbnails&&e.data.thumbnails.length){
      box.innerHTML=`<h3>Thumbnails still available</h3><div class="thumbs">${e.data.thumbnails.map(t=>
       `<figure><img src="${t.url}" alt=""><figcaption class="fine">${t.label||""} ·
       <a href="/api/thumbnail-proxy?url=${encodeURIComponent(t.url)}">Download</a></figcaption></figure>`).join("")}</div>`;
      box.classList.remove("hidden")}}
  const ab2=$("#analyzeBtn");ab2.disabled=false;ab2.textContent=ab2.dataset.label||"Analyze URL"};
$("#urlInput").addEventListener("keydown",e=>{if(e.key==="Enter")$("#analyzeBtn").click()});

async function pollJob(jobId,{statusEl,barWrap,bar,resultEl}){
  barWrap.classList.remove("hidden");
  let cancelBtn=document.createElement("button");cancelBtn.textContent="Cancel job";cancelBtn.className="ghost";
  cancelBtn.onclick=async()=>{await api("/api/jobs/"+jobId,{method:"DELETE"});cancelBtn.remove()};
  statusEl.after(cancelBtn);
  while(true){const j=await api("/api/jobs/"+jobId);
    bar.style.width=j.progress+"%";setStatus(statusEl,`${j.kind}: ${j.status} — ${j.progress}%`);
    if(j.status==="done"){cancelBtn.remove();setStatus(statusEl,"Done — your file is ready.","ok");
      const r=j.result,m=r.metadata||{};
      resultEl.innerHTML=`<div class="card"><b>${r.filename}</b><p class="fine">Size ${fmtSize(r.size)}
        ${r.original_size?` · original ${fmtSize(r.original_size)} (${Math.round((1-r.size/r.original_size)*100)}% change)`:""}
        ${m.duration?" · "+fmtDur(m.duration):""}${m.video&&m.video.width?" · "+m.video.width+"×"+m.video.height:""}
        ${r.width?" · "+r.width+"×"+r.height:""}</p>
        ${/\.(jpg|png|webp)$/.test(r.filename)?`<img class="resultimg" src="${j.download_url}">`:""}
        ${/\.(mp3|wav|aac|m4a|flac|ogg)$/.test(r.filename)?`<audio controls src="${j.download_url}" style="width:100%"></audio>`:""}
        ${r.note?`<p class="fine">${r.note}</p>`:""}
        ${r.verification?`<p class="fine">${r.verification.ok?"✓ Output verified against source (resolution/duration/audio).":"⚠ Verification: "+r.verification.warnings.join("; ")}</p>`:""}
        <a class="dl" href="${j.download_url}" download>⬇ Download file</a></div>`;return j}
    if(j.status==="error"||j.status==="cancelled"){cancelBtn.remove();setStatus(statusEl,j.error||"Processing failed.","err");throw new Error(j.error)}
    await new Promise(r=>setTimeout(r,700))}}
async function runDownload(audioOnly){
  const sel=document.querySelector("input[name=fmt]:checked");
  try{const {job_id}=await api("/api/download-url",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({url:lastUrl,format_id:sel?sel.value:"best",audio_only:audioOnly,
      vcodec:(lastFormats.find(f=>f.format_id===(sel&&sel.value))||{}).vcodec||null,
      acodec:(lastFormats.find(f=>f.format_id===(sel&&sel.value))||{}).acodec||null})});
    await pollJob(job_id,{statusEl:$("#dlStatus"),barWrap:$("#dlProg"),bar:$("#dlBar"),resultEl:$("#dlResult")});
  }catch(e){setStatus($("#dlStatus"),e.message,"err")}}

// Upload studio
let fileId=null,duration=0,fps=30;
const drop=$("#drop"),input=$("#fileInput");
["dragover","dragleave","drop"].forEach(ev=>drop.addEventListener(ev,e=>{e.preventDefault();
  drop.classList.toggle("over",ev==="dragover");if(ev==="drop"&&e.dataTransfer.files[0])upload(e.dataTransfer.files[0])}));
input.onchange=()=>input.files[0]&&upload(input.files[0]);
async function upload(file){
  const st=$("#uploadStatus");setStatus(st,`Uploading ${file.name} (${fmtSize(file.size)})…`);
  const fd=new FormData();fd.append("file",file);
  try{const d=await api("/api/upload",{method:"POST",body:fd},0);fileId=d.file_id;
    const m=d.metadata;duration=m.duration||0;fps=(m.video&&m.video.fps)||30;
    $("#player").src=d.preview_url;$("#studioBody").classList.remove("hidden");
    $("#meta").innerHTML=`<b>${d.name}</b><p class="fine">Duration ${fmtDur(m.duration)} · Size ${fmtSize(m.size)} · Container ${m.format||"—"}
      ${m.video?` · Video ${m.video.codec} ${m.video.width}×${m.video.height} @ ${m.video.fps||"?"} fps`:" · No video stream"}
      ${m.audio?` · Audio ${m.audio.codec} ${m.audio.sample_rate||""} Hz ${m.audio.channels||""}ch`:" · No audio stream"}
      ${m.video&&m.video.pix_fmt?` · Pixel format ${m.video.pix_fmt}`:""}${m.video&&m.video.color_space?` · Color ${m.video.color_space}`:""}
      ${m.bit_rate?` · Overall bitrate ${Math.round(m.bit_rate/1000)} kbps`:""}</p>`;
    for(const id of ["#trimStart","#trimEnd"]){$(id).max=duration}
    $("#trimStart").value=0;$("#trimEnd").value=duration;$("#startNum").value=0;$("#endNum").value=duration.toFixed(1);
    syncTrim();setStatus(st,"Upload ready — preview and all tools below work on this file.","ok");
    $("#studio").scrollIntoView({behavior:"smooth"});
  }catch(e){setStatus(st,e.message,"err")}}

// Tabs + quick-access links
function showTab(name){$$(".tab").forEach(t=>t.classList.toggle("active",t.dataset.tab===name));
  $$(".panel").forEach(p=>p.classList.toggle("hidden",p.id!=="panel-"+name))}
$$(".tab").forEach(t=>t.onclick=()=>showTab(t.dataset.tab));
$$("[data-tool]").forEach(a=>a.onclick=()=>showTab(a.dataset.tool));

// Trimmer sync + preview + frame step
function syncTrim(){const s=+$("#trimStart").value,e=+$("#trimEnd").value;
  $("#startLabel").textContent=s.toFixed(1)+"s";$("#endLabel").textContent=e.toFixed(1)+"s";
  $("#startNum").value=s.toFixed(1);$("#endNum").value=e.toFixed(1)}
$("#trimStart").oninput=syncTrim;$("#trimEnd").oninput=syncTrim;
$("#startNum").onchange=e=>{$("#trimStart").value=e.target.value;syncTrim()};
$("#endNum").onchange=e=>{$("#trimEnd").value=e.target.value;syncTrim()};
let segTimer=null;
$("#previewSeg").onclick=()=>{const p=$("#player");p.currentTime=+$("#trimStart").value;p.play();
  clearInterval(segTimer);segTimer=setInterval(()=>{if(p.currentTime>=+$("#trimEnd").value){p.pause();clearInterval(segTimer)}},100)};
$("#frameBack").onclick=()=>{$("#player").pause();$("#player").currentTime=Math.max(0,$("#player").currentTime-1/fps)};
$("#frameFwd").onclick=()=>{$("#player").pause();$("#player").currentTime=Math.min(duration,$("#player").currentTime+1/fps)};
$("#thumbNow").onclick=()=>{$("#thumbTs").value=$("#player").currentTime.toFixed(1)};

// Run studio operations
$$(".run").forEach(btn=>btn.onclick=async()=>{
  if(!fileId)return setStatus($("#jobStatus"),"Upload a file first.","err");
  const op=btn.dataset.op;let body={operation:op};
  if(op==="trim")body={...body,start:+$("#startNum").value,end:+$("#endNum").value,accurate:$("#accurate").checked};
  if(op==="audio")body={...body,format:$("#audioFmt").value,bitrate:+$("#audioBr").value||null,start:+$("#audioStart").value||0,end:$("#audioEnd").value?+$("#audioEnd").value:null};
  if(op==="convert")body={...body,format:$("#convFmt").value,height:+$("#convH").value||null,fps:+$("#convFps").value||null,preset:$("#convPreset").value,codec:$("#convCodec").value};
  if(op==="compress")body={...body,format:"mp4",height:+$("#compH").value||null,preset:$("#compPreset").value,bitrate:+$("#compBr").value||null,target_mb:$("#compTarget").value?+$("#compTarget").value:null};
  if(op==="thumbnail")body={...body,format:$("#thumbFmt").value,timestamp:+$("#thumbTs").value};
  btn.disabled=true;$("#jobResult").innerHTML="";
  try{const {job_id}=await api("/api/process/"+fileId,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
    await pollJob(job_id,{statusEl:$("#jobStatus"),barWrap:$("#progressWrap"),bar:$("#progressBar"),resultEl:$("#jobResult")});
  }catch(e){setStatus($("#jobStatus"),e.message,"err")}
  btn.disabled=false});

// Cinematic hero parallax (background 0.3x, panel 0.6x, text 1x); off for reduced motion
(function(){
  const hero=document.querySelector(".hero");if(!hero)return;
  if(window.matchMedia("(prefers-reduced-motion: reduce)").matches)return;
  const scene=hero.querySelector(".hero-scene"),panel=hero.querySelector(".hero-panel"),inner=hero.querySelector(".hero-inner");
  let ticking=false;
  function update(){ticking=false;const y=window.scrollY;
    if(y>hero.offsetHeight+200)return;
    if(scene)scene.style.transform=`translate3d(0,${y*0.3}px,0)`;
    if(panel)panel.style.transform=`translate3d(0,${y*0.08}px,0)`;
    if(inner)inner.style.transform=`translate3d(0,${y*0.0}px,0)`}
  window.addEventListener("scroll",()=>{if(!ticking){ticking=true;requestAnimationFrame(update)}},{passive:true});
  update();
})();
