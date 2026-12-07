#!/usr/bin/env python3
"""Species #2: Pulse Arena Pool (`pulse-arena-pool`) — Live Polymarket/Crypto Odds Pulse & Base USDC Pool Calculator.

Pure C-end consumer prediction & trading utility (0% B2B):
  - Hydrated with LIVE Polymarket top 24h volume events & implied YES/NO probabilities
    plus live Hyperliquid BTC/ETH/SOL mark prices
  - Interactive stake & pari-mutuel pool payout calculator (exact 2.5% / 250 bps Base USDC pool rake,
    implied multiplier, quarter-Kelly sizing, net USDC payout, EIP-681 wallet deep link)
  - 1-tap LIVE Creem ($9/$19/$49) + Base Mainnet USDC checkout unlocking multi-leg parlay EV builder
    and live odds-divergence JSON export.
"""
from __future__ import annotations

import json
from typing import Any, Mapping

from .shared_ui import BASE_PAY_TO, BASE_USDC_CONTRACT, render_app_shell


def render_pulse_arena_pool(live_bundle: Mapping[str, Any] | None = None, *, lang: str = "en") -> str:
    events = ((live_bundle or {}).get("polymarket_feed") or {}).get("events") or []
    majors = ((live_bundle or {}).get("funding_feed") or {}).get("majors") or []

    majors_strip = "".join(
        f"<div class='kpi'><div class='lbl'>{m['coin']} Perp</div>"
        f"<div class='val'>${float(m.get('mark_px') or 0):,.2f}</div>"
        f"<div class='mut'>Funding APR: {m.get('funding_apr_pct')}%</div></div>"
        for m in majors[:4]
    )
    if not majors_strip:
        majors_strip = (
            "<div class='kpi'><div class='lbl'>Live Market Pulse</div>"
            "<div class='val'>Polymarket + Base USDC</div>"
            "<div class='mut'>2.5% transparent pool rake</div></div>"
        )

    body_html = (
        f"<div class='kpi-row'>{majors_strip}</div>"
        "<div class='grid2'>"
        "<div class='panel'>"
        "<div style='display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px'>"
        "<strong>Live Top-Volume Markets (Click to Load Pool)</strong>"
        "<button type='button' class='btn sec sm' onclick='window.__refreshPulseLive()'>Refresh Live</button>"
        "</div>"
        "<input id='pulse-search' placeholder='Filter live Polymarket events...' oninput='window.__renderMarkets()' style='margin-bottom:10px'>"
        "<div id='pulse-markets' style='max-height:460px;overflow:auto'></div>"
        "</div>"
        "<div class='panel'>"
        "<h3>Base USDC Pool Entry & Payout Calculator</h3>"
        "<div id='pulse-selected' class='surf' style='margin-bottom:10px'><strong>Select a live event on the left</strong></div>"
        "<div style='display:flex;gap:8px;margin-bottom:10px'>"
        "<button type='button' id='side-yes' class='btn full' onclick='window.__pickSide(\"YES\")'>Pick YES</button>"
        "<button type='button' id='side-no' class='btn sec full' onclick='window.__pickSide(\"NO\")'>Pick NO</button>"
        "</div>"
        "<label class='fld' for='pool-stake'>Your USDC Stake ($)</label>"
        "<input id='pool-stake' type='number' min='5' max='25000' value='50' oninput='window.__recalcPool()'>"
        "<label class='fld' for='pool-total'>Pool Liquidity Depth ($ USDC)</label>"
        "<input id='pool-total' type='number' min='500' max='1000000' value='10000' oninput='window.__recalcPool()'>"
        "<label class='fld' for='pool-belief'>Your True Probability Estimate (<span id='belief-lbl'>55</span>%)</label>"
        "<input id='pool-belief' type='range' min='5' max='95' value='55' oninput='window.__recalcPool()'>"
        "<div class='kpi-row'>"
        "<div class='kpi'><div class='lbl'>Net Payout</div><div class='val' id='kpi-payout'>$0.00</div></div>"
        "<div class='kpi'><div class='lbl'>Multiplier</div><div class='val' id='kpi-mult'>0.00x</div></div>"
        "<div class='kpi'><div class='lbl'>Pool Rake (2.5%)</div><div class='val' id='kpi-rake'>$0.00</div></div>"
        "<div class='kpi'><div class='lbl'>1/4 Kelly Size</div><div class='val' id='kpi-kelly'>$0.00</div></div>"
        "</div>"
        "<div id='ev-banner' class='surf' style='margin-bottom:10px'></div>"
        "<div style='display:flex;gap:8px;flex-wrap:wrap'>"
        "<a id='pulse-usdc-link' class='btn sm' href='#'>Send Base USDC Stake</a>"
        "<button type='button' class='btn sec sm' onclick='window.__openCheckout(9)'>Daily Arena Pass ($9)</button>"
        "<button type='button' id='pulse-export-btn' class='btn sec sm' onclick='window.__exportPulseFeed()'>Export Live Odds JSON (Pro)</button>"
        "</div>"
        "<div id='parlay-pro' class='lock-box'>"
        "<strong>Pro Syndicate Parlay & Divergence Feed:</strong> "
        "<span class='mut'>Unlock 3-leg live parlay EV calculator + real-time Polymarket odds snapshot export ($9 Daily / $19 Weekly / $49 Syndicate).</span>"
        "</div>"
        "</div>"
        "</div>"
    )

    app_script = (
        "(function(){"
        f"let EVENTS={json.dumps(events[:16])};"
        f"const PAY_TO={json.dumps(BASE_PAY_TO)};"
        f"const USDC_ADDR={json.dumps(BASE_USDC_CONTRACT)};"
        "let activeIdx=0;let side='YES';let unlocked=false;"
        "function fmtUsd(v){return '$'+Number(v||0).toLocaleString(undefined,{maximumFractionDigits:2});}"
        "window.__renderMarkets=function(){"
        "const q=(document.getElementById('pulse-search').value||'').toLowerCase();"
        "const box=document.getElementById('pulse-markets');if(!box)return;"
        "const list=EVENTS.map((e,i)=>Object.assign({_i:i},e)).filter(e=>!q||(e.question||'').toLowerCase().includes(q));"
        "if(!list.length){box.innerHTML='<p class=\"mut\">No live Polymarket events loaded yet. Click Refresh Live.</p>';return;}"
        "box.innerHTML=list.map(e=>{"
        "const yp=e.yes_prob_pct!=null?e.yes_prob_pct.toFixed(1)+'%':'--';"
        "const np=e.no_prob_pct!=null?e.no_prob_pct.toFixed(1)+'%':'--';"
        "const sel=e._i===activeIdx?'border-color:var(--acc);background:#F4FBF7;':'';"
        "return '<div class=\"surf\" style=\"margin-bottom:8px;cursor:pointer;'+sel+'\" onclick=\"window.__selectMarket('+e._i+')\">'"
        "+'<div style=\"font-weight:700;font-size:13px;margin-bottom:4px\">'+e.question+'</div>'"
        "+'<div class=\"mut\">YES '+yp+' · NO '+np+' · 24h Vol '+fmtUsd(e.volume_24h_usd)+'</div></div>';"
        "}).join('');};"
        "window.__selectMarket=function(idx){activeIdx=idx;const e=EVENTS[idx];if(!e)return;"
        "const yp=e.yes_prob_pct!=null?Math.round(e.yes_prob_pct):50;"
        "document.getElementById('pool-belief').value=Math.max(5,Math.min(95,yp));"
        "document.getElementById('pulse-selected').innerHTML='<strong>'+e.question+'</strong><div class=\"mut\">Market YES: '+(e.yes_prob_pct??'--')+'% · 24h Vol: '+fmtUsd(e.volume_24h_usd)+' · <a href=\"'+e.polymarket_url+'\" target=\"_blank\" rel=\"noopener\">Polymarket</a></div>';"
        "window.__renderMarkets();window.__recalcPool();};"
        "window.__pickSide=function(s){side=s;"
        "document.getElementById('side-yes').className=s==='YES'?'btn full':'btn sec full';"
        "document.getElementById('side-no').className=s==='NO'?'btn full':'btn sec full';"
        "window.__recalcPool();};"
        "window.__recalcPool=function(){"
        "const e=EVENTS[activeIdx]||{yes_prob_pct:50,no_prob_pct:50,question:'Daily Crypto Pool'};"
        "const mktProb=Math.max(0.02,Math.min(0.98,((side==='YES'?(e.yes_prob_pct??50):(e.no_prob_pct??50))/100)));"
        "const stake=Math.max(1,Number(document.getElementById('pool-stake').value)||50);"
        "const pool=Math.max(100,Number(document.getElementById('pool-total').value)||10000);"
        "const belief=Number(document.getElementById('pool-belief').value)/100;"
        "document.getElementById('belief-lbl').textContent=Math.round(belief*100);"
        "const sidePool=pool*mktProb+stake;const totalPool=pool+stake;"
        "const rake=totalPool*0.025;const netPool=totalPool-rake;"
        "const share=stake/sidePool;const payout=netPool*share;const mult=payout/stake;"
        "const bNet=Math.max(0.01,mult-1);const kellyFull=(belief*bNet-(1-belief))/bNet;"
        "const qKelly=Math.max(0,kellyFull*0.25)*stake*10;"
        "const ev=(belief*payout)-stake;"
        "document.getElementById('kpi-payout').textContent=fmtUsd(payout);"
        "document.getElementById('kpi-mult').textContent=mult.toFixed(2)+'x';"
        "document.getElementById('kpi-rake').textContent=fmtUsd(stake*0.025);"
        "document.getElementById('kpi-kelly').textContent=fmtUsd(qKelly);"
        "document.getElementById('ev-banner').innerHTML='<strong>Expected Value:</strong> '+(ev>=0?'+':'')+fmtUsd(ev)+' per entry (Breakeven: '+(100/mult).toFixed(1)+'% vs your '+Math.round(belief*100)+'% estimate).';"
        "const micros=Math.round(stake*1000000);"
        "document.getElementById('pulse-usdc-link').href='ethereum:'+USDC_ADDR+'@8453/transfer?address='+PAY_TO+'&uint256='+micros;};"
        "window.__refreshPulseLive=async function(){try{const r=await fetch('/api/species/live-data/pulse-arena-pool');const d=await r.json();"
        "if(d.events&&d.events.length){EVENTS=d.events;window.__selectMarket(0);}}catch(_){}};"
        "window.__exportPulseFeed=function(){if(!unlocked){window.__openCheckout(9);return;}"
        "const blob=new Blob([JSON.stringify({exported_at:new Date().toISOString(),events:EVENTS},null,2)],{type:'application/json'});"
        "const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='pulse-arena-live-odds.json';a.click();};"
        "window.__onSpeciesUnlocked=function(){unlocked=true;const p=document.getElementById('parlay-pro');"
        "if(p){const top3=EVENTS.slice(0,3);const comb=top3.reduce((acc,e)=>acc*((e.yes_prob_pct||50)/100),1);"
        "const parlayMult=comb>0?((0.975)/comb):0;"
        "p.innerHTML='<strong>Pro Parlay & Feed UNLOCKED</strong><div class=\"mut\">3-Leg Top-Volume Combo Multiplier: <strong>'+parlayMult.toFixed(2)+'x</strong> across '+top3.map(e=>e.question.slice(0,32)).join(' + ')+'</div>';}};"
        "if(EVENTS.length){window.__selectMarket(0);}else{window.__renderMarkets();window.__recalcPool();}"
        "})();"
    )

    return render_app_shell(
        slug="pulse-arena-pool",
        title="Pulse Arena — Live Polymarket Odds Pulse & Base USDC Pool",
        badge="Live Consumer Prediction Pool · 2.5% Base USDC Rake",
        headline="Live Polymarket Odds & Instant Base USDC Pool Payouts",
        lead="Track real-time highest-volume Polymarket events alongside Hyperliquid perp prices. Dial your stake, calculate exact pari-mutuel payouts + 1/4 Kelly sizing, and enter via Base Mainnet USDC or 1-tap Creem Pass.",
        body_html=body_html,
        tiers=(
            (9, "Daily Arena Pass", "24h Pro Parlay + Feed"),
            (19, "Weekly Edge Pass", "7d Live Divergence"),
            (49, "Syndicate Pass", "30d Full Odds API"),
        ),
        app_script=app_script,
        lang=lang,
    )
