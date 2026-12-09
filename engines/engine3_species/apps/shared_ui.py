#!/usr/bin/env python3
"""Shared mobile-first pure consumer UI chrome & Instant Checkout Modal (`apps/shared_ui.py`).

Zero external CDNs, zero raw emojis, zero internal vendor copy, zero secrets exposed to browser JS.
All card/Apple Pay checkout sessions are created server-side via `POST /api/species/checkout`.
Optional Base USDC transfers are verified on-chain via `POST /api/species/verify-unlock`.
"""
from __future__ import annotations

import html as html_lib
import json
from typing import Any, Dict, Mapping, Sequence, Tuple

BASE_PAY_TO = "0x3A12566500467fa34987BB54791E450680Aa4d7B"
BASE_USDC_CONTRACT = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"

SPECIES_BRAND_LABELS: Dict[str, str] = {
    "ai-glow-remix": "Glow Studio",
    "sub-bleed-killer": "Sub-Bleed Killer",
    "whale-copy-radar": "Whale Radar",
    "pulse-arena-pool": "Pulse Arena",
    "yield-card-arb": "Yield & Card Arb",
    "twist-drama-unlock": "TwistFate",
}

SHARED_CSS = (
    ":root{--bg:#FBFBF8;--surf:#F3F3EF;--card:#FFFFFF;--ink:#10110F;--mut:#5C5E58;"
    "--acc:#118453;--acc2:#0B613C;--warn:#B45309;--danger:#B91C1C;--bd:#E2E2DC;--sh:0 2px 10px rgba(16,17,15,.05)}"
    "*{box-sizing:border-box}"
    "body{margin:0;background:var(--bg);color:var(--ink);font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;line-height:1.5;-webkit-font-smoothing:antialiased}"
    ".wrap{max-width:1040px;margin:0 auto;padding:18px 16px 64px}"
    "nav.top{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding-bottom:14px;border-bottom:1px solid var(--bd);font-size:13px}"
    ".brand{font-weight:800;letter-spacing:-.02em;color:var(--ink);text-decoration:none;font-size:15px}"
    ".nav-links{display:flex;gap:10px;flex-wrap:wrap;align-items:center}"
    ".nav-links a{color:var(--mut);text-decoration:none;font-weight:600;padding:4px 8px;border-radius:6px;font-size:12px}"
    ".nav-links a:hover,.nav-links a.active{color:var(--acc);background:var(--surf)}"
    ".hero{padding:20px 0 14px}"
    ".pill{display:inline-block;font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.06em;color:var(--acc);background:#E7F6EE;padding:4px 10px;border-radius:999px}"
    "h1{font-size:clamp(24px,4vw,34px);line-height:1.18;letter-spacing:-.025em;margin:10px 0 8px}"
    "h2{font-size:19px;letter-spacing:-.015em;margin:22px 0 10px}"
    "h3{font-size:15px;margin:0 0 8px}"
    ".lead{color:var(--mut);font-size:15px;margin:0 0 14px;max-width:72ch}"
    ".grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:16px}"
    ".grid3{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}"
    ".panel{background:var(--card);border:1px solid var(--bd);border-radius:12px;padding:16px;box-shadow:var(--sh)}"
    ".surf{background:var(--surf);border:1px solid var(--bd);border-radius:10px;padding:14px}"
    ".btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;background:var(--acc);color:#fff;border:0;padding:10px 16px;border-radius:9px;font-weight:700;font-size:14px;cursor:pointer;text-decoration:none;transition:background .15s}"
    ".btn:hover{background:var(--acc2)}"
    ".btn.sec{background:var(--surf);color:var(--ink);border:1px solid var(--bd)}"
    ".btn.sec:hover{background:#E8E8E2}"
    ".btn.sm{padding:7px 12px;font-size:13px}"
    ".btn.full{width:100%}"
    "input,select,textarea{width:100%;padding:9px 11px;border:1px solid var(--bd);border-radius:8px;background:#fff;color:var(--ink);font:inherit;font-size:14px}"
    "label.fld{display:block;font-size:12px;font-weight:700;color:var(--mut);margin:10px 0 4px;text-transform:uppercase;letter-spacing:.03em}"
    ".kpi-row{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:12px 0}"
    ".kpi{background:var(--surf);border:1px solid var(--bd);border-radius:10px;padding:10px 12px}"
    ".kpi .lbl{font-size:11px;text-transform:uppercase;color:var(--mut);font-weight:700;letter-spacing:.04em}"
    ".kpi .val{font-size:20px;font-weight:800;margin-top:2px;letter-spacing:-.02em}"
    ".mut{color:var(--mut);font-size:13px}"
    ".ok-badge{display:inline-block;background:#E7F6EE;color:#0B613C;border:1px solid #B7E4CA;padding:4px 10px;border-radius:999px;font-size:12px;font-weight:700}"
    ".lock-box{border:1.5px dashed var(--acc);background:#F4FBF7;border-radius:12px;padding:16px;margin-top:14px}"
    "table{width:100%;border-collapse:collapse;font-size:13px}"
    "th,td{text-align:left;padding:9px 8px;border-bottom:1px solid var(--bd);vertical-align:top}"
    "th{font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:var(--mut);cursor:pointer;user-select:none}"
    "code{background:var(--surf);padding:2px 6px;border-radius:4px;font-size:12px;word-break:break-all}"
    ".modal-bg{position:fixed;inset:0;background:rgba(16,17,15,.55);display:none;align-items:center;justify-content:center;padding:16px;z-index:99}"
    ".modal-bg.open{display:flex}"
    ".modal{background:#fff;border-radius:14px;max-width:520px;width:100%;padding:20px;border:1px solid var(--bd);box-shadow:0 20px 50px rgba(0,0,0,.22);max-height:92vh;overflow:auto}"
    ".tier-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:10px 0}"
    ".tier-btn{border:1.5px solid var(--bd);background:var(--surf);border-radius:10px;padding:10px 8px;text-align:center;cursor:pointer;font-weight:700}"
    ".tier-btn.sel{border-color:var(--acc);background:#E7F6EE;color:var(--acc2)}"
    ".tier-btn small{display:block;font-weight:500;color:var(--mut);font-size:11px;margin-top:2px}"
    ".lang-bar{display:flex;gap:6px;flex-wrap:wrap;margin-top:28px;padding-top:16px;border-top:1px solid var(--bd);font-size:12px;align-items:center}"
    ".lang-bar a{color:var(--mut);text-decoration:none;padding:3px 7px;border-radius:5px;background:var(--surf)}"
    ".lang-bar a:hover{color:var(--acc)}"
    ".zb-footer{margin-top:14px;font-size:12px;color:var(--mut);display:flex;gap:8px;flex-wrap:wrap;align-items:center}"
    ".zb-footer a{color:var(--mut);text-decoration:none}"
    ".zb-footer a:hover{color:var(--acc);text-decoration:underline}"
    ".zb-banner{display:none;margin:0 0 14px;padding:12px 14px;border-radius:10px;border:1px solid #B7E4CA;background:#F2FBF6;color:#0B613C;font-size:13px;font-weight:600}"
    ".zb-banner.warn{border-color:#FCD34D;background:#FFFBEB;color:#92400E}"
    "details.zb-opt{background:var(--surf);border:1px solid var(--bd);border-radius:10px;padding:11px 13px;margin-top:10px}"
    "details.zb-opt summary{cursor:pointer;font-weight:600;font-size:13px;color:var(--ink);list-style:none}"
    "details.zb-opt summary::-webkit-details-marker{display:none}"
    "@media(max-width:600px){.tier-grid{grid-template-columns:1fr}.wrap{padding:12px 12px 48px}}"
)

NAV_ITEMS: Tuple[Tuple[str, str], ...] = (
    ("ai-glow-remix", "Glow Studio"),
    ("pulse-arena-pool", "Pulse Arena"),
    ("yield-card-arb", "Yield & Card Arb"),
    ("sub-bleed-killer", "Sub-Bleed Killer"),
    ("twist-drama-unlock", "TwistFate"),
    ("whale-copy-radar", "Whale Radar"),
)

FEATURED_LANG_LINKS: Tuple[Tuple[str, str], ...] = (
    ("en", "EN"),
    ("zh", "中文"),
    ("es", "ES"),
    ("ja", "日本語"),
    ("ko", "한국어"),
    ("de", "DE"),
    ("fr", "FR"),
    ("pt", "PT"),
    ("ar", "AR"),
    ("hi", "HI"),
    ("vi", "VI"),
    ("id", "ID"),
)


def render_app_shell(
    *,
    slug: str,
    title: str,
    badge: str,
    headline: str,
    lead: str,
    body_html: str,
    tiers: Sequence[Tuple[int, str, str]],
    app_script: str,
    lang: str = "en",
    extra_head: str = "",
) -> str:
    """Wrap any interactive pure-consumer species app with standalone branding, checkout modal, and unlock recovery."""
    brand_label = SPECIES_BRAND_LABELS.get(slug) or title.split("—", 1)[0].strip() or slug

    tier_btns = []
    default_tier = tiers[0][0] if tiers else 9
    for idx, (usd, tname, tsub) in enumerate(tiers):
        sel_cls = " sel" if idx == 0 else ""
        tier_btns.append(
            f"<button type='button' class='tier-btn{sel_cls}' data-tier='{int(usd)}' "
            f"onclick='window.__selectTier({int(usd)})'>${int(usd)}"
            f"<small>{html_lib.escape(tname)}</small>"
            f"<small>{html_lib.escape(tsub)}</small>"
            "<small style='color:var(--acc2);font-weight:600'>One-time · No renewal</small></button>"
        )

    lang_links = "".join(
        f"<a href='/app/{html_lib.escape(slug)}/{html_lib.escape(code)}'>{html_lib.escape(lbl)}</a>"
        for code, lbl in FEATURED_LANG_LINKS
    )

    modal_html = (
        "<div id='zb-checkout-modal' class='modal-bg' role='dialog' aria-modal='true'>"
        "<div class='modal'>"
        "<div style='display:flex;justify-content:space-between;align-items:center;gap:8px'>"
        "<h3 style='margin:0'>Instant Unlock — Card, Apple Pay &amp; Google Pay</h3>"
        "<button type='button' class='btn sec sm' onclick='window.__closeCheckout()'>Close</button>"
        "</div>"
        "<p class='mut' style='margin:6px 0 10px'><strong>One-time payment — no auto-renewal.</strong> "
        "Choose your pass below for instant access right in this browser.</p>"
        f"<div class='tier-grid'>{''.join(tier_btns)}</div>"
        "<div class='surf' style='margin-top:10px'>"
        f"<button type='button' id='zb-creem-btn' class='btn full' onclick='window.__launchCreemCheckout()'>Pay ${int(default_tier)} One-Time &mdash; Card / Apple Pay</button>"
        "<p class='mut' style='margin:6px 0 0;font-size:12px;text-align:center'>Instant browser unlock &middot; No account needed &middot; 14-day refund guarantee</p>"
        "<div id='zb-creem-status' class='mut' style='margin-top:8px'></div>"
        "</div>"
        "<details class='zb-opt'>"
        "<summary>Pay with Crypto (USDC on Base)</summary>"
        "<div style='margin-top:10px'>"
        f"<p class='mut' style='margin:4px 0'>Send exact USDC on Base network to:<br><code id='zb-pay-to'>{BASE_PAY_TO}</code></p>"
        "<div style='display:flex;gap:8px;flex-wrap:wrap;margin:8px 0'>"
        "<button type='button' class='btn sec sm' onclick='window.__copyPayTo()'>Copy Address</button>"
        "<a id='zb-eip681' class='btn sec sm' href='#'>Open Crypto Wallet</a>"
        "</div>"
        "<label class='fld' for='zb-tx-hash'>Paste Base Transaction Hash (0x...)</label>"
        "<div style='display:flex;gap:8px'>"
        "<input id='zb-tx-hash' placeholder='0x... (66 chars)' autocomplete='off'>"
        "<button type='button' class='btn sm' onclick='window.__verifyUsdcTx()'>Verify</button>"
        "</div>"
        "<div id='zb-usdc-status' class='mut' style='margin-top:8px'></div>"
        "</div>"
        "</details>"
        "<details class='zb-opt'>"
        "<summary style='color:var(--mut)'>Already unlocked? Paste your Unlock Key</summary>"
        "<div style='margin-top:10px'>"
        "<p class='mut' style='margin:0 0 8px;font-size:12px'>Restore your paid pass on this device or browser.</p>"
        "<div style='display:flex;gap:8px'>"
        "<input id='zb-restore-key' placeholder='zb_ord_...' autocomplete='off'>"
        "<button type='button' class='btn sec sm' onclick='window.__restoreUnlockKey()'>Restore</button>"
        "</div>"
        "<div id='zb-restore-status' class='mut' style='margin-top:6px'></div>"
        "</div>"
        "</details>"
        "</div></div>"
    )

    shared_js = (
        "(function(){"
        f"const SLUG={json.dumps(slug)};"
        f"const PAY_TO={json.dumps(BASE_PAY_TO)};"
        f"const USDC_ADDR={json.dumps(BASE_USDC_CONTRACT)};"
        f"const LANG={json.dumps(lang)};"
        f"let selectedTier={int(default_tier)};"
        "const STORE_KEY='zb_unlock_'+SLUG;"
        "const REF_KEY='zb_ref_'+SLUG;"
        "const LAST_ORDER_KEY='zb_last_order_'+SLUG;"
        "function showBanner(msg,isWarn){const b=document.getElementById('zb-checkout-banner');if(!b)return;"
        "if(!msg){b.style.display='none';b.textContent='';return;}"
        "b.className='zb-banner'+(isWarn?' warn':'');b.textContent=msg;b.style.display='block';}"
        "function detectRefChannel(){try{const p=new URLSearchParams(window.location.search);"
        "const r=(p.get('ref')||p.get('utm_source')||'').trim().replace(/[^a-zA-Z0-9_-]/g,'').slice(0,48);"
        "if(r){sessionStorage.setItem(REF_KEY,r);return r;}"
        "return sessionStorage.getItem(REF_KEY)||'';}catch(_){return '';}}"
        "function postSpeciesEvent(eventType,sourceChannel,externalRef){try{return fetch('/api/species/event',{method:'POST',"
        "headers:{'Content-Type':'application/json'},body:JSON.stringify({slug:SLUG,event_type:eventType||'click',"
        "amount_micros:0,source_channel:sourceChannel||'organic',external_ref:String(externalRef||'').slice(0,180)})});}catch(_){}}"
        "window.__postSpeciesEvent=postSpeciesEvent;"
        "window.__getRefChannel=detectRefChannel;"
        "window.__buildShareUrl=function(channel){const base=window.location.origin+'/app/'+SLUG;"
        "const ch=String(channel||'copy').replace(/[^a-zA-Z0-9_-]/g,'');"
        "return base+'?ref=share_'+ch;};"
        "window.__shareViral=function(channel,text,statusElId){const url=window.__buildShareUrl(channel);"
        "postSpeciesEvent('click','share_'+channel,url);"
        "const st=statusElId?document.getElementById(statusElId):null;"
        "if(channel==='x'){const u='https://twitter.com/intent/tweet?text='+encodeURIComponent(text)+'&url='+encodeURIComponent(url);"
        "window.open(u,'_blank','noopener');if(st)st.textContent='Opened X share composer.';}"
        "else if(channel==='tg'){const u='https://t.me/share/url?url='+encodeURIComponent(url)+'&text='+encodeURIComponent(text);"
        "window.open(u,'_blank','noopener');if(st)st.textContent='Opened Telegram share.';}"
        "else{const full=text+' '+url;if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(full).catch(function(){});}"
        "if(st)st.textContent='Copied share link to clipboard!';}};"
        "function getUnlock(){try{return JSON.parse(localStorage.getItem(STORE_KEY)||'null');}catch(_){return null;}}"
        "function setUnlock(rec){try{localStorage.setItem(STORE_KEY,JSON.stringify(rec));}catch(_){}"
        "const b=document.getElementById('zb-unlock-badge');"
        "if(b){b.style.display='inline-block';b.textContent='PRO UNLOCKED · $'+(rec.tier_usd||9);}"
        "if(typeof window.__onSpeciesUnlocked==='function'){window.__onSpeciesUnlocked(rec);}}"
        "function updateEip681(){const a=document.getElementById('zb-eip681');if(!a)return;"
        "const micros=selectedTier*1000000;"
        "a.href='ethereum:'+USDC_ADDR+'@8453/transfer?address='+PAY_TO+'&uint256='+micros;}"
        "function updateCreemBtnLabel(){const btn=document.getElementById('zb-creem-btn');"
        "if(btn&&!btn.disabled){btn.textContent='Pay $'+selectedTier+' One-Time — Card / Apple Pay';}}"
        "window.__getSpeciesUnlock=getUnlock;"
        "window.__selectTier=function(usd){selectedTier=Number(usd)||9;"
        "document.querySelectorAll('.tier-btn').forEach(b=>b.classList.toggle('sel',Number(b.dataset.tier)===selectedTier));"
        "updateEip681();updateCreemBtnLabel();};"
        "window.__openCheckout=function(usd){if(usd)window.__selectTier(usd);"
        "updateEip681();updateCreemBtnLabel();const m=document.getElementById('zb-checkout-modal');if(m)m.classList.add('open');"
        "if(!navigator.webdriver) postSpeciesEvent('checkout_start', 'modal_open_' + (detectRefChannel() || 'direct'), 'tier_' + selectedTier);};"
        "window.__closeCheckout=function(){const m=document.getElementById('zb-checkout-modal');if(m)m.classList.remove('open');};"
        "window.__quickCreemCheckout=async function(usd,triggerBtn){"
        "const tier=Number(usd)||selectedTier||9;window.__selectTier(tier);"
        "if(typeof window.__beforeCheckoutRedirect==='function'){try{window.__beforeCheckoutRedirect();}catch(_){}}"
        "const origTxt=triggerBtn?triggerBtn.textContent:'';"
        "if(triggerBtn){triggerBtn.disabled=true;triggerBtn.textContent='Opening $'+tier+' secure checkout...';}"
        "try{if(!navigator.webdriver) postSpeciesEvent('checkout_start','quick_creem_'+(detectRefChannel()||'direct'),'tier_'+tier);"
        "const r=await fetch('/api/species/checkout',{method:'POST',headers:{'Content-Type':'application/json'},"
        "body:JSON.stringify({slug:SLUG,tier_usd:tier,rail:'creem',locale:LANG,source_channel:detectRefChannel()||'web_app'})});"
        "const d=await r.json();"
        "if(d.ok&&d.checkout_url){"
        "try{if(d.order_id)sessionStorage.setItem(LAST_ORDER_KEY,String(d.order_id));}catch(_){}"
        "window.location.href=d.checkout_url;return;}"
        "if(triggerBtn){triggerBtn.disabled=false;triggerBtn.textContent=origTxt;}"
        "window.__openCheckout(tier);"
        "const st=document.getElementById('zb-creem-status');"
        "if(st)st.textContent='Checkout unavailable right now: '+(d.error||'please retry');"
        "}catch(e){if(triggerBtn){triggerBtn.disabled=false;triggerBtn.textContent=origTxt;}"
        "window.__openCheckout(tier);"
        "const st=document.getElementById('zb-creem-status');"
        "if(st)st.textContent='Network error: '+e;}};"
        "window.__copyPayTo=function(){if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(PAY_TO).catch(function(){});"
        "const el=document.getElementById('zb-usdc-status');if(el)el.textContent='Copied Base USDC address.';};"
        "window.__trackClick=function(label){try{fetch('/api/species/click',{method:'POST',"
        "headers:{'Content-Type':'application/json'},body:JSON.stringify({slug:SLUG,source_channel:label||'ui_cta'})});}catch(_){}};"
        "window.__launchCreemCheckout=async function(){"
        "if(typeof window.__beforeCheckoutRedirect==='function'){try{window.__beforeCheckoutRedirect();}catch(_){}}"
        "const st=document.getElementById('zb-creem-status');const btn=document.getElementById('zb-creem-btn');"
        "if(st)st.textContent='Opening $'+selectedTier+' secure checkout...';if(btn)btn.disabled=true;"
        "try{if(!navigator.webdriver) postSpeciesEvent('checkout_start', 'creem_redirect_' + (detectRefChannel() || 'direct'), 'tier_' + selectedTier);"
        "const r=await fetch('/api/species/checkout',{method:'POST',headers:{'Content-Type':'application/json'},"
        "body:JSON.stringify({slug:SLUG,tier_usd:selectedTier,rail:'creem',locale:LANG,source_channel:detectRefChannel()||'web_app'})});"
        "const d=await r.json();"
        "if(d.ok&&d.checkout_url){"
        "try{if(d.order_id)sessionStorage.setItem(LAST_ORDER_KEY,String(d.order_id));}catch(_){}"
        "if(st){st.textContent='Redirecting to secure checkout... ';const lnk=document.createElement('a');"
        "lnk.href=d.checkout_url;lnk.target='_blank';lnk.rel='noopener';lnk.textContent='Continue to Checkout';st.appendChild(lnk);}"
        "window.location.href=d.checkout_url;}else{if(st)st.textContent='Checkout unavailable right now: '+(d.error||'please retry');}"
        "}catch(e){if(st)st.textContent='Network error: '+e;}finally{if(btn){btn.disabled=false;updateCreemBtnLabel();}}};"
        "window.__verifyUsdcTx=async function(){"
        "const tx=(document.getElementById('zb-tx-hash')||{}).value||'';"
        "const st=document.getElementById('zb-usdc-status');"
        "if(!/^0x[0-9a-fA-F]{64}$/.test(tx.trim())){if(st)st.textContent='Enter a valid 66-char Base transaction hash (0x...).';return;}"
        "if(st)st.textContent='Verifying USDC transfer on Base...';"
        "try{if(!navigator.webdriver) postSpeciesEvent('checkout_start', 'usdc_verify_' + (detectRefChannel() || 'direct'), 'tier_' + selectedTier);"
        "const r=await fetch('/api/species/verify-unlock',{method:'POST',headers:{'Content-Type':'application/json'},"
        "body:JSON.stringify({slug:SLUG,tier_usd:selectedTier,tx_hash:tx.trim()})});"
        "const d=await r.json();"
        "if(d.ok&&d.unlock_token){setUnlock(d);if(st)st.textContent='Payment confirmed! Unlocked immediately.';"
        "setTimeout(()=>window.__closeCheckout(),700);}else{if(st)st.textContent='Verification failed: '+(d.error||'not confirmed yet');}"
        "}catch(e){if(st)st.textContent='Network error: '+e;}};"
        "window.__restoreUnlockKey=async function(){"
        "const inp=document.getElementById('zb-restore-key');const st=document.getElementById('zb-restore-status');"
        "const tok=(inp&&inp.value||'').trim();"
        "if(!tok){if(st)st.textContent='Paste your unlock key (starts with zb_).';return;}"
        "if(st)st.textContent='Verifying unlock key...';"
        "try{const r=await fetch('/api/species/order-status?unlock_token='+encodeURIComponent(tok)+'&slug='+encodeURIComponent(SLUG));"
        "const d=await r.json();"
        "if(r.ok&&d.ok&&d.unlock_token){setUnlock(d);if(st)st.textContent='Access restored!';"
        "setTimeout(()=>window.__closeCheckout(),600);}else{if(st)st.textContent='Invalid unlock key for this app.';}"
        "}catch(e){if(st)st.textContent='Network error: '+e;}};"
        "async function checkReturnOrder(){const params=new URLSearchParams(window.location.search);"
        "const cs=(params.get('checkout_status')||'').toLowerCase();"
        "if(cs==='cancelled'||cs==='canceled'){showBanner('Checkout was cancelled — your progress is saved. Unlock anytime when ready.',true);return;}"
        "let savedOid='';try{savedOid=sessionStorage.getItem(LAST_ORDER_KEY)||'';}catch(_){}"
        "const oid=params.get('zb_order_id')||(cs==='success'?savedOid:'')||params.get('order_id')||'';"
        "if(!oid)return;"
        "const cur=getUnlock();if(cur&&cur.unlock_token&&cur.order_id===oid){return;}"
        "showBanner('Confirming your payment...',false);"
        "for(let attempt=0;attempt<15;attempt++){"
        "try{const r=await fetch('/api/species/order-status?order_id='+encodeURIComponent(oid));const d=await r.json();"
        "if(d.ok&&d.status==='PAID'&&d.unlock_token){"
        "try{sessionStorage.removeItem(LAST_ORDER_KEY);}catch(_){}"
        "setUnlock(d);showBanner('Payment confirmed! Your pass is now unlocked.',false);return;}"
        "if(d.ok&&d.status==='EXPIRED'){showBanner('That checkout session expired. Please open Unlock to try again.',true);return;}"
        "}catch(_){}"
        "if(attempt<14){await new Promise(res=>setTimeout(res,2000));}}"
        "showBanner('Still confirming your payment. Please refresh in a few seconds, or paste your Unlock Key inside Unlock.',true);}"
        "window.addEventListener('DOMContentLoaded',function(){"
        "const existing=getUnlock();if(existing&&existing.unlock_token){setUnlock(existing);}"
        "const refCh=detectRefChannel();"
        "if(!navigator.webdriver){try{"
        "const pvKey='zb_pv_sent_'+SLUG;"
        "if(!sessionStorage.getItem(pvKey)){sessionStorage.setItem(pvKey,'1');"
        "const pvSrc=refCh?('ref_'+refCh):(document.referrer?'referral':'organic');"
        "const pvRef=(document.referrer||window.location.pathname).slice(0,180);"
        "postSpeciesEvent('pageview',pvSrc,pvRef);}"
        "}catch(_){}}"
        "if(refCh&&!navigator.webdriver){try{const sentKey='zb_ref_sent_'+SLUG+'_'+refCh;"
        "if(!sessionStorage.getItem(sentKey)){sessionStorage.setItem(sentKey,'1');postSpeciesEvent('click','ref_'+refCh,window.location.href);}"
        "}catch(_){}}"
        "const modalBg=document.getElementById('zb-checkout-modal');"
        "if(modalBg){modalBg.addEventListener('click',function(ev){if(ev.target===modalBg)window.__closeCheckout();});}"
        "document.addEventListener('keydown',function(ev){if(ev.key==='Escape')window.__closeCheckout();});"
        "updateCreemBtnLabel();checkReturnOrder();});"
        "})();"
    )

    return (
        f"<!doctype html><html lang='{html_lib.escape(lang)}'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html_lib.escape(title)}</title>"
        f"{extra_head}"
        f"<style>{SHARED_CSS}</style></head><body>"
        "<div class='wrap'>"
        "<nav class='top'>"
        f"<a class='brand' href='/app/{html_lib.escape(slug)}'>{html_lib.escape(brand_label)}</a>"
        "<div class='nav-links'><a href='/app'>More Apps</a></div>"
        "</nav>"
        "<div class='hero'>"
        f"<span class='pill'>{html_lib.escape(badge)}</span> "
        "<span id='zb-unlock-badge' class='ok-badge' style='display:none'></span>"
        f"<h1>{html_lib.escape(headline)}</h1>"
        f"<p class='lead'>{html_lib.escape(lead)}</p>"
        "</div>"
        "<div id='zb-checkout-banner' class='zb-banner' role='status' aria-live='polite'></div>"
        f"{body_html}"
        "<div class='lang-bar'><span class='mut'>Language:</span> "
        f"{lang_links}</div>"
        "<footer class='zb-footer'>"
        "<a href='/app/privacy'>Privacy</a><span>·</span>"
        "<a href='/app/terms'>Terms</a><span>·</span>"
        "<a href='/app/refund'>Refund Policy</a><span>·</span>"
        "<a href='mailto:support@fastmesh.dev'>Support</a>"
        "</footer>"
        "</div>"
        f"{modal_html}"
        f"<script>{shared_js}</script>"
        f"<script>{app_script}</script>"
        "</body></html>\n"
    )
