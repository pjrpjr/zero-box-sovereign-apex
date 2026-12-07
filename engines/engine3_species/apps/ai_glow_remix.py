#!/usr/bin/env python3
"""Species #1: AI Glow Studio (`ai-glow-remix`) — Real Client-Side HTML5 Canvas Photo Glow & LUT Studio.

Pure C-end consumer impulse app (0% B2B):
  - Upload any real photo OR load the built-in procedural studio portrait in 1 click (0 broken external URLs)
  - Real-time Canvas 2D pixel-level color grading, bloom glow, warmth, contrast, vignette, film grain
  - 6 distinct viral TikTok LUT presets + draggable Before/After split slider
  - Free instant watermarked preview -> 1-tap LIVE Creem ($9/$19/$49) or Base USDC unlock removing
    watermark and unlocking full native-res 4K PNG export, 6-LUT batch download, and real `.cube` 3D LUT file!
"""
from __future__ import annotations

from typing import Any, Mapping

from .shared_ui import render_app_shell


def render_ai_glow_remix(live_bundle: Mapping[str, Any] | None = None, *, lang: str = "en") -> str:
    apple_apps = ((live_bundle or {}).get("apple_feed") or {}).get("apps") or []
    top_app = apple_apps[0]["name"] if apple_apps else "US Top Photo Charts"

    body_html = (
        "<div class='grid2'>"
        "<div class='panel'>"
        "<div style='display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:10px'>"
        "<strong>Live Canvas Preview (100% On-Device)</strong>"
        "<div style='display:flex;gap:8px;flex-wrap:wrap'>"
        "<label class='btn sm' style='cursor:pointer'>Upload Photo<input id='glow-file' type='file' accept='image/*' style='display:none'></label>"
        "<button type='button' class='btn sec sm' onclick='window.__loadStudioSample()'>Load Studio Sample</button>"
        "</div></div>"
        "<div style='position:relative;background:#10110F;border-radius:10px;overflow:hidden;min-height:320px;display:flex;align-items:center;justify-content:center'>"
        "<canvas id='glow-canvas' width='720' height='900' style='max-width:100%;height:auto;display:block'></canvas>"
        "</div>"
        "<div style='margin-top:10px'>"
        "<label class='fld' for='glow-split'>Before / After Split (<span id='split-pct'>100</span>% Graded)</label>"
        "<input id='glow-split' type='range' min='0' max='100' value='100' oninput='window.__renderGlow()'>"
        "</div>"
        "<div style='display:flex;gap:8px;flex-wrap:wrap;margin-top:12px'>"
        "<button type='button' class='btn sec sm' onclick='window.__downloadFreePreview()'>Download Free 720p Preview</button>"
        "<button type='button' id='btn-4k-export' class='btn sm' onclick='window.__export4kOrUnlock()'>Unlock 4K No-Watermark ($9)</button>"
        "<button type='button' id='btn-batch-export' class='btn sec sm' onclick='window.__exportAllPresets()'>Export All 6 LUTs</button>"
        "<button type='button' id='btn-cube-export' class='btn sec sm' onclick='window.__exportCubeLut()'>Download .CUBE 3D LUT</button>"
        "</div>"
        "<div id='glow-msg' class='mut' style='margin-top:8px'></div>"
        "</div>"
        "<div class='panel'>"
        "<h3>1. Choose Viral Color Grade Preset</h3>"
        "<div class='grid3' id='preset-grid' style='margin-bottom:12px'></div>"
        "<h3>2. Fine-Tune Glow & Film Engine</h3>"
        "<label class='fld' for='sl-glow'>Halation Glow Bloom (<span id='v-glow'>45</span>%)</label>"
        "<input id='sl-glow' type='range' min='0' max='100' value='45' oninput='window.__renderGlow()'>"
        "<label class='fld' for='sl-warm'>Warmth / Skin Tone (<span id='v-warm'>18</span>)</label>"
        "<input id='sl-warm' type='range' min='-50' max='60' value='18' oninput='window.__renderGlow()'>"
        "<label class='fld' for='sl-con'>Cinematic Contrast (<span id='v-con'>16</span>)</label>"
        "<input id='sl-con' type='range' min='-30' max='60' value='16' oninput='window.__renderGlow()'>"
        "<label class='fld' for='sl-vig'>Studio Vignette (<span id='v-vig'>28</span>%)</label>"
        "<input id='sl-vig' type='range' min='0' max='80' value='28' oninput='window.__renderGlow()'>"
        "<label class='fld' for='sl-grain'>35mm Film Grain (<span id='v-grain'>12</span>%)</label>"
        "<input id='sl-grain' type='range' min='0' max='50' value='12' oninput='window.__renderGlow()'>"
        "<div class='lock-box'>"
        "<strong>Pro 4K Pack Includes:</strong>"
        "<ul class='mut' style='margin:6px 0 10px;padding-left:18px'>"
        "<li>Zero watermark full native-resolution PNG export (up to 4K)</li>"
        "<li>1-click batch render of all 6 viral TikTok looks</li>"
        "<li>Real Adobe/CapCut-compatible <code>.cube</code> 3D LUT file generated from your exact sliders</li>"
        "</ul>"
        "<button type='button' class='btn full' onclick='window.__openCheckout(9)'>Unlock 4K Pack — $9 (Creem / Base USDC)</button>"
        "</div>"
        "</div>"
        "</div>"
    )

    app_script = (
        "(function(){"
        "const PRESETS=["
        "{id:'tokyo',name:'Tokyo Neon',glow:58,warm:-8,con:24,vig:34,grain:14,r:1.08,g:0.96,b:1.18,lift:[12,4,22]},"
        "{id:'golden',name:'Golden Silk',glow:52,warm:34,con:14,vig:24,grain:10,r:1.14,g:1.04,b:0.86,lift:[16,10,0]},"
        "{id:'portra',name:'Portra 400',glow:28,warm:16,con:10,vig:18,grain:22,r:1.06,g:1.03,b:0.95,lift:[10,8,6]},"
        "{id:'cyber',name:'Teal & Orange',glow:44,warm:22,con:32,vig:38,grain:12,r:1.16,g:0.98,b:1.06,lift:[0,16,22]},"
        "{id:'noir',name:'Velvet Noir',glow:48,warm:0,con:42,vig:50,grain:26,r:1.0,g:1.0,b:1.0,lift:[6,6,6],mono:true},"
        "{id:'seoul',name:'Seoul Glass',glow:66,warm:6,con:8,vig:14,grain:6,r:1.04,g:1.05,b:1.09,lift:[18,16,20]}"
        "];"
        "let activePreset=PRESETS[0];"
        "let srcCanvas=document.createElement('canvas');"
        "let unlocked=false;"
        "function buildPresetButtons(){const g=document.getElementById('preset-grid');if(!g)return;"
        "g.innerHTML=PRESETS.map(p=>'<button type=\"button\" class=\"btn '+(p.id===activePreset.id?'':'sec ')+'sm\" onclick=\"window.__pickPreset(\\''+p.id+'\\')\">'+p.name+'</button>').join('');}"
        "window.__pickPreset=function(id){const found=PRESETS.find(p=>p.id===id);if(!found)return;activePreset=found;"
        "document.getElementById('sl-glow').value=found.glow;document.getElementById('sl-warm').value=found.warm;"
        "document.getElementById('sl-con').value=found.con;document.getElementById('sl-vig').value=found.vig;"
        "document.getElementById('sl-grain').value=found.grain;buildPresetButtons();window.__renderGlow();};"
        "window.__loadStudioSample=function(){"
        "const w=720,h=900;srcCanvas.width=w;srcCanvas.height=h;const c=srcCanvas.getContext('2d');"
        "const bg=c.createLinearGradient(0,0,w,h);bg.addColorStop(0,'#1D2948');bg.addColorStop(.5,'#5D3A58');bg.addColorStop(1,'#E08C68');c.fillStyle=bg;c.fillRect(0,0,w,h);"
        "for(let i=0;i<18;i++){c.beginPath();c.fillStyle='rgba(255,215,170,'+(0.06+(i%4)*0.03)+')';"
        "c.arc((i*97)%w,(i*131)%h,22+(i%5)*18,0,Math.PI*2);c.fill();}"
        "const halo=c.createRadialGradient(w*0.5,h*0.36,30,w*0.5,h*0.36,280);halo.addColorStop(0,'rgba(255,235,205,0.85)');halo.addColorStop(1,'rgba(255,130,90,0)');"
        "c.fillStyle=halo;c.fillRect(0,0,w,h);"
        "c.fillStyle='#241D26';c.beginPath();c.ellipse(w*0.5,h*0.86,210,190,0,Math.PI,0);c.fill();"
        "c.fillStyle='#E7B398';c.fillRect(w*0.44,h*0.50,w*0.12,115);"
        "const face=c.createRadialGradient(w*0.47,h*0.34,20,w*0.5,h*0.38,145);face.addColorStop(0,'#F8D2BA');face.addColorStop(.75,'#E3A98C');face.addColorStop(1,'#BC7E64');"
        "c.fillStyle=face;c.beginPath();c.ellipse(w*0.5,h*0.38,118,148,0,0,Math.PI*2);c.fill();"
        "c.fillStyle='#1C1520';c.beginPath();c.ellipse(w*0.5,h*0.26,130,86,0,Math.PI,Math.PI*2);c.fill();"
        "c.fillStyle='#231B24';c.beginPath();c.arc(w*0.43,h*0.37,10,0,Math.PI*2);c.arc(w*0.57,h*0.37,10,0,Math.PI*2);c.fill();"
        "c.fillStyle='#FFFFFF';c.beginPath();c.arc(w*0.435,h*0.365,3.2,0,Math.PI*2);c.arc(w*0.575,h*0.365,3.2,0,Math.PI*2);c.fill();"
        "c.strokeStyle='#A95555';c.lineWidth=6;c.lineCap='round';c.beginPath();c.arc(w*0.5,h*0.44,24,0.15*Math.PI,0.85*Math.PI);c.stroke();"
        "window.__renderGlow();};"
        "function applyGradeToCanvas(targetCanvas,preset,params,withWatermark){"
        "const w=srcCanvas.width||720,h=srcCanvas.height||900;targetCanvas.width=w;targetCanvas.height=h;"
        "const ctx=targetCanvas.getContext('2d');ctx.drawImage(srcCanvas,0,0,w,h);"
        "const img=ctx.getImageData(0,0,w,h);const d=img.data;"
        "const splitX=Math.floor(w*(params.split/100));"
        "const conF=(259*(params.con*2.2+255))/(255*(259-params.con*2.2));"
        "const warm=params.warm*0.9;const grain=params.grain*0.65;"
        "for(let y=0;y<h;y++){for(let x=0;x<splitX;x++){"
        "const i=(y*w+x)*4;let r=d[i],g=d[i+1],b=d[i+2];"
        "r=conF*(r*preset.r+warm+preset.lift[0]-128)+128;"
        "g=conF*(g*preset.g+warm*0.25+preset.lift[1]-128)+128;"
        "b=conF*(b*preset.b-warm*0.85+preset.lift[2]-128)+128;"
        "if(preset.mono){const lum=0.299*r+0.587*g+0.114*b;r=g=b=lum;}"
        "if(grain>0){const n=(((x*374761393+y*668265263)^(x*y))&255)/255-0.5;r+=n*grain;g+=n*grain;b+=n*grain;}"
        "d[i]=Math.max(0,Math.min(255,r));d[i+1]=Math.max(0,Math.min(255,g));d[i+2]=Math.max(0,Math.min(255,b));}}"
        "ctx.putImageData(img,0,0);"
        "if(params.glow>0&&splitX>0){ctx.save();ctx.beginPath();ctx.rect(0,0,splitX,h);ctx.clip();"
        "ctx.globalCompositeOperation='screen';ctx.globalAlpha=Math.min(0.65,params.glow/130);"
        "ctx.filter='blur('+Math.max(4,Math.round(w*0.018))+'px)';ctx.drawImage(targetCanvas,0,0);ctx.restore();}"
        "if(params.vig>0&&splitX>0){ctx.save();ctx.beginPath();ctx.rect(0,0,splitX,h);ctx.clip();"
        "const vg=ctx.createRadialGradient(w/2,h/2,w*0.25,w/2,h/2,w*0.78);"
        "vg.addColorStop(0,'rgba(0,0,0,0)');vg.addColorStop(1,'rgba(0,0,0,'+(params.vig/100)+')');"
        "ctx.fillStyle=vg;ctx.fillRect(0,0,w,h);ctx.restore();}"
        "if(splitX>0&&splitX<w){ctx.strokeStyle='#FFFFFF';ctx.lineWidth=3;ctx.beginPath();ctx.moveTo(splitX,0);ctx.lineTo(splitX,h);ctx.stroke();}"
        "if(withWatermark){ctx.save();ctx.translate(w/2,h/2);ctx.rotate(-0.45);ctx.font='700 '+Math.max(24,Math.round(w*0.055))+'px system-ui';"
        "ctx.fillStyle='rgba(255,255,255,0.34)';ctx.textAlign='center';ctx.fillText('AI GLOW STUDIO · FREE PREVIEW',0,0);ctx.restore();}}"
        "function readParams(){return{glow:Number(document.getElementById('sl-glow').value),warm:Number(document.getElementById('sl-warm').value),"
        "con:Number(document.getElementById('sl-con').value),vig:Number(document.getElementById('sl-vig').value),"
        "grain:Number(document.getElementById('sl-grain').value),split:Number(document.getElementById('glow-split').value)};}"
        "window.__renderGlow=function(){const p=readParams();"
        "document.getElementById('v-glow').textContent=p.glow;document.getElementById('v-warm').textContent=p.warm;"
        "document.getElementById('v-con').textContent=p.con;document.getElementById('v-vig').textContent=p.vig;"
        "document.getElementById('v-grain').textContent=p.grain;document.getElementById('split-pct').textContent=p.split;"
        "applyGradeToCanvas(document.getElementById('glow-canvas'),activePreset,p,!unlocked);};"
        "function triggerDownload(url,filename){const a=document.createElement('a');a.href=url;a.download=filename;document.body.appendChild(a);a.click();a.remove();}"
        "window.__downloadFreePreview=function(){window.__trackClick('glow_free_preview');"
        "triggerDownload(document.getElementById('glow-canvas').toDataURL('image/png'),'glow-preview-'+activePreset.id+'.png');"
        "document.getElementById('glow-msg').textContent='Downloaded free 720p watermarked preview.';};"
        "window.__export4kOrUnlock=function(){if(!unlocked){window.__openCheckout(9);return;}"
        "const out=document.createElement('canvas');const p=readParams();p.split=100;applyGradeToCanvas(out,activePreset,p,false);"
        "triggerDownload(out.toDataURL('image/png'),'ai-glow-4k-'+activePreset.id+'.png');"
        "document.getElementById('glow-msg').textContent='Exported full native-res watermark-free PNG!';};"
        "window.__exportAllPresets=function(){if(!unlocked){window.__openCheckout(19);return;}"
        "const out=document.createElement('canvas');"
        "PRESETS.forEach((pr,idx)=>{setTimeout(()=>{applyGradeToCanvas(out,pr,{glow:pr.glow,warm:pr.warm,con:pr.con,vig:pr.vig,grain:pr.grain,split:100},false);"
        "triggerDownload(out.toDataURL('image/png'),'ai-glow-pack-'+pr.id+'.png');},idx*260);});"
        "document.getElementById('glow-msg').textContent='Batch exporting all 6 full-resolution LUT looks...';};"
        "window.__exportCubeLut=function(){if(!unlocked){window.__openCheckout(9);return;}"
        "const p=readParams();const N=17;const conF=(259*(p.con*2.2+255))/(255*(259-p.con*2.2));"
        "const lines=['TITLE \"AI_Glow_'+activePreset.id+'\"','LUT_3D_SIZE '+N,'DOMAIN_MIN 0.0 0.0 0.0','DOMAIN_MAX 1.0 1.0 1.0'];"
        "for(let b=0;b<N;b++){for(let g=0;g<N;g++){for(let r=0;r<N;r++){"
        "let rv=(r/(N-1))*255,gv=(g/(N-1))*255,bv=(b/(N-1))*255;"
        "rv=conF*(rv*activePreset.r+p.warm*0.9+activePreset.lift[0]-128)+128;"
        "gv=conF*(gv*activePreset.g+p.warm*0.22+activePreset.lift[1]-128)+128;"
        "bv=conF*(bv*activePreset.b-p.warm*0.76+activePreset.lift[2]-128)+128;"
        "if(activePreset.mono){const l=0.299*rv+0.587*gv+0.114*bv;rv=gv=bv=l;}"
        "lines.push((Math.max(0,Math.min(255,rv))/255).toFixed(5)+' '+(Math.max(0,Math.min(255,gv))/255).toFixed(5)+' '+(Math.max(0,Math.min(255,bv))/255).toFixed(5));}}}"
        "const blob=new Blob([lines.join('\\n')+'\\n'],{type:'text/plain'});"
        "triggerDownload(URL.createObjectURL(blob),'ai-glow-'+activePreset.id+'.cube');"
        "document.getElementById('glow-msg').textContent='Exported CapCut/Premiere/Resolve .cube 3D LUT!';};"
        "window.__onSpeciesUnlocked=function(){unlocked=true;const b=document.getElementById('btn-4k-export');"
        "if(b)b.textContent='Download 4K Clean PNG';window.__renderGlow();};"
        "document.getElementById('glow-file').addEventListener('change',function(ev){const f=ev.target.files&&ev.target.files[0];if(!f)return;"
        "const rd=new FileReader();rd.onload=function(e){const im=new Image();im.onload=function(){"
        "const scale=Math.min(1,2160/Math.max(im.width,im.height));srcCanvas.width=Math.round(im.width*scale);srcCanvas.height=Math.round(im.height*scale);"
        "srcCanvas.getContext('2d').drawImage(im,0,0,srcCanvas.width,srcCanvas.height);window.__renderGlow();};im.src=e.target.result;};rd.readAsDataURL(f);});"
        "buildPresetButtons();window.__loadStudioSample();"
        "})();"
    )

    return render_app_shell(
        slug="ai-glow-remix",
        title="AI Glow Studio — 3-Second Photo Glow & Cinematic LUT Remix",
        badge=f"Consumer Photo Studio · Trending Alongside {top_app}",
        headline="Turn Any Selfie Into 4K Cinema Glow in 3 Seconds",
        lead="Real HTML5 Canvas pixel color-grading right in your browser (your photos never leave your device). Test all 6 viral LUTs free, then unlock 4K clean exports + .CUBE 3D LUTs in 1 tap.",
        body_html=body_html,
        tiers=(
            (9, "4K Single Pack", "Clean PNG + .CUBE"),
            (19, "Creator 6-LUT", "All 6 Batch Exports"),
            (49, "Studio Pass", "All Looks + Future Drops"),
        ),
        app_script=app_script,
        lang=lang,
    )
