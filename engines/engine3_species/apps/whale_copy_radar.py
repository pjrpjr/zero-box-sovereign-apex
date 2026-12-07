#!/usr/bin/env python3
"""Species #6: Hyperliquid Whale Radar (`whale-copy-radar`) — Live Searchable/Sortable Whale Positions & Alert Rail.

Pure retail trading signal utility (0% B2B):
  - Hydrated with LIVE Hyperliquid Mainnet leaderboard whales (`stats-data.hyperliquid.xyz/Mainnet/leaderboard`)
    + LIVE open perp positions from `POST https://api.hyperliquid.xyz/info` (`clearinghouseState`)
  - Instant searchable & sortable browser table (sort by 7d PnL, 24h PnL, All-Time PnL, Account Value, 24h ROI%)
  - Click any whale to inspect live open perp positions + interactive Mirror Position Sizer
    + direct Hyperliquid referral / trading rail (`https://app.hyperliquid.xyz/`)
  - Free preview shows top 5 whales cleanly; paid unlock ($19/mo Live Whale Alerts / $9 7-Day Pass / $49 Pro Feed)
    reveals all 25 whale addresses, enables CSV export, and activates persistent SQLite alert registration
    via `POST /api/species/whales/alert-subscribe`.
"""
from __future__ import annotations

import json
from typing import Any, Mapping

from .shared_ui import render_app_shell


def render_whale_copy_radar(live_bundle: Mapping[str, Any] | None = None, *, lang: str = "en") -> str:
    whales_feed = (live_bundle or {}).get("whales_feed") or {}
    whales = whales_feed.get("whales") or []
    lead = whales[0] if whales else {}
    lead_week = f"${float(lead.get('week_pnl_usd') or 0):,.0f}" if lead else "Live Feed"
    lead_acct = f"${float(lead.get('account_value_usd') or 0):,.0f}" if lead else "Mainnet"

    body_html = (
        "<div class='kpi-row'>"
        f"<div class='kpi'><div class='lbl'>Tracked Live Whales</div><div class='val'>{len(whales)}</div><div class='mut'>Hyperliquid Mainnet</div></div>"
        f"<div class='kpi'><div class='lbl'>#1 Whale 7d PnL</div><div class='val' style='color:var(--acc)'>{lead_week}</div><div class='mut'>{lead.get('display_name', 'Top Trader')}</div></div>"
        f"<div class='kpi'><div class='lbl'>#1 Account Value</div><div class='val'>{lead_acct}</div><div class='mut'>Verified on-chain</div></div>"
        "</div>"
        "<div class='panel'>"
        "<div style='display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:10px'>"
        "<input id='w-search' placeholder='Search whale alias, wallet 0x..., or coin (BTC/ETH/SOL)...' style='flex:1;min-width:220px' oninput='window.__renderWhales()'>"
        "<select id='w-sort' style='width:auto;min-width:170px' onchange='window.__renderWhales()'>"
        "<option value='week_pnl_usd'>Sort: 7d PnL (High -> Low)</option>"
        "<option value='day_pnl_usd'>Sort: 24h PnL (High -> Low)</option>"
        "<option value='all_time_pnl_usd'>Sort: All-Time PnL</option>"
        "<option value='account_value_usd'>Sort: Account Value</option>"
        "<option value='day_roi_pct'>Sort: 24h ROI %</option>"
        "</select>"
        "<button type='button' class='btn sec sm' onclick='window.__refreshWhalesLive()'>Refresh Live</button>"
        "<button type='button' class='btn sec sm' onclick='window.__exportWhalesCsv()'>Export CSV (Pro)</button>"
        "<a class='btn sm' href='https://app.hyperliquid.xyz/' target='_blank' rel='noopener' onclick='window.__trackClick(\"hyperliquid_referral\")'>Trade on Hyperliquid</a>"
        "</div>"
        "<div style='overflow:auto'><table><thead><tr>"
        "<th onclick='window.__setSort(\"week_pnl_usd\")'>Whale</th>"
        "<th onclick='window.__setSort(\"account_value_usd\")'>Account Value</th>"
        "<th onclick='window.__setSort(\"day_pnl_usd\")'>24h PnL</th>"
        "<th onclick='window.__setSort(\"week_pnl_usd\")'>7d PnL</th>"
        "<th onclick='window.__setSort(\"all_time_pnl_usd\")'>All-Time PnL</th>"
        "<th>Live Open Positions</th>"
        "</tr></thead><tbody id='whale-tbody'></tbody></table></div>"
        "</div>"
        "<div class='grid2' style='margin-top:16px'>"
        "<div class='panel'>"
        "<h3>Mirror Position Sizer (Click Any Whale Above)</h3>"
        "<div id='whale-detail' class='surf' style='margin-bottom:10px'>Click any whale row to inspect live open perp positions and compute proportional copy size.</div>"
        "<div style='display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px'>"
        "<button type='button' class='btn sec sm' id='whale-share-x' onclick='window.__shareWhale(\"x\")'>Share Whale on X</button>"
        "<button type='button' class='btn sec sm' id='whale-share-tg' onclick='window.__shareWhale(\"tg\")'>Share on Telegram</button>"
        "<button type='button' class='btn sec sm' id='whale-share-copy' onclick='window.__shareWhale(\"copy\")'>Copy Whale Link</button>"
        "</div>"
        "<div id='whale-share-status' class='mut' style='margin-bottom:8px'></div>"
        "<label class='fld' for='mirror-equity'>Your Trading Account Size ($ USDC)</label>"
        "<input id='mirror-equity' type='number' min='50' max='5000000' value='2500' oninput='window.__renderSelectedWhale()'>"
        "<div id='mirror-table' style='margin-top:10px'></div>"
        "</div>"
        "<div class='panel'>"
        "<h3>Real-Time Whale Alert Subscription ($19/mo)</h3>"
        "<p class='mut'>Get instant notifications whenever top Hyperliquid whales open, flip, or close leveraged positions.</p>"
        "<label class='fld' for='al-filter'>Whale Wallet or Tier Filter</label>"
        "<input id='al-filter' value='TOP_25_HYPERLIQUID'>"
        "<label class='fld' for='al-min'>Minimum Position Size Alert ($ USD)</label>"
        "<input id='al-min' type='number' min='1000' value='100000'>"
        "<label class='fld' for='al-chan'>Alert Destination Channel</label>"
        "<select id='al-chan'><option value='telegram'>Telegram Handle / Chat</option><option value='discord'>Discord Webhook URL</option><option value='webhook'>Custom HTTPS Webhook</option><option value='email'>Email</option></select>"
        "<label class='fld' for='al-target'>Destination (Handle / URL / Email)</label>"
        "<input id='al-target' placeholder='@yourhandle or https://...'>"
        "<div style='display:flex;gap:8px;flex-wrap:wrap;margin-top:12px'>"
        "<button type='button' id='al-submit-btn' class='btn full' onclick='window.__activateWhaleAlerts()'>Activate Live Whale Alerts ($19/mo)</button>"
        "</div>"
        "<div id='al-status' class='mut' style='margin-top:8px'></div>"
        "</div>"
        "</div>"
    )

    app_script = (
        "(function(){"
        f"let WHALES={json.dumps(whales[:25])};"
        "let selectedIdx=0;let unlocked=false;"
        "function fmtUsd(v){const n=Number(v||0);return (n<0?'-$':'$')+Math.abs(n).toLocaleString(undefined,{maximumFractionDigits:0});}"
        "function maskAddr(a,idx){if(unlocked||idx<5)return a;return String(a||'').slice(0,6)+'••••(PRO)';}"
        "window.__setSort=function(col){document.getElementById('w-sort').value=col;window.__renderWhales();};"
        "window.__renderWhales=function(){"
        "const q=(document.getElementById('w-search').value||'').toLowerCase();"
        "const sortKey=document.getElementById('w-sort').value||'week_pnl_usd';"
        "const rows=WHALES.map((w,i)=>Object.assign({_i:i},w)).filter(w=>{"
        "if(!q)return true;const coins=(w.open_positions||[]).map(p=>p.coin).join(' ').toLowerCase();"
        "return (w.display_name||'').toLowerCase().includes(q)||(w.trader||'').toLowerCase().includes(q)||coins.includes(q);"
        "}).sort((a,b)=>Number(b[sortKey]||0)-Number(a[sortKey]||0));"
        "const tb=document.getElementById('whale-tbody');if(!tb)return;"
        "if(!rows.length){tb.innerHTML='<tr><td colspan=\"6\" class=\"mut\">No matching whales found.</td></tr>';return;}"
        "tb.innerHTML=rows.map((w,rank)=>{"
        "const lockedRow=!unlocked&&rank>=5;"
        "const posHtml=(w.open_positions||[]).slice(0,3).map(p=>'<span class=\"pill\" style=\"margin:2px;background:'+(p.side==='LONG'?'#E7F6EE;color:#0B613C':'#FEE2E2;color:#991B1B')+'\">'+p.side+' '+p.coin+' '+(p.leverage_x?p.leverage_x+'x':'')+'</span>').join('')||'<span class=\"mut\">Click / Pro</span>';"
        "return '<tr style=\"cursor:pointer;'+(lockedRow?'opacity:.72':'')+'\" onclick=\"window.__selectWhale('+w._i+','+rank+')\">'"
        "+'<td><strong>'+(lockedRow?'Pro Whale #'+(rank+1):w.display_name)+'</strong><div class=\"mut\"><code>'+maskAddr(w.trader,rank)+'</code></div></td>'"
        "+'<td>'+fmtUsd(w.account_value_usd)+'</td>'"
        "+'<td style=\"color:'+(w.day_pnl_usd>=0?'var(--acc)':'var(--danger)')+'\">'+fmtUsd(w.day_pnl_usd)+'</td>'"
        "+'<td style=\"font-weight:700;color:'+(w.week_pnl_usd>=0?'var(--acc)':'var(--danger)')+'\">'+fmtUsd(w.week_pnl_usd)+'</td>'"
        "+'<td>'+fmtUsd(w.all_time_pnl_usd)+'</td><td>'+posHtml+'</td></tr>';"
        "}).join('');};"
        "window.__selectWhale=function(origIdx,rank){if(!unlocked&&rank>=5){window.__openCheckout(19);return;}selectedIdx=origIdx;window.__renderSelectedWhale();};"
        "window.__renderSelectedWhale=function(){const w=WHALES[selectedIdx];const det=document.getElementById('whale-detail');const mt=document.getElementById('mirror-table');"
        "if(!w){return;}const myEq=Math.max(50,Number(document.getElementById('mirror-equity').value)||2500);"
        "const ratio=w.account_value_usd>0?(myEq/w.account_value_usd):0;"
        "det.innerHTML='<strong>'+w.display_name+'</strong> (<code>'+w.trader+'</code>)<div class=\"mut\">Account: '+fmtUsd(w.account_value_usd)+' · 7d PnL: '+fmtUsd(w.week_pnl_usd)+' · Mirror Ratio: '+(ratio*100).toFixed(4)+'%</div>';"
        "const pos=w.open_positions||[];"
        "if(!pos.length){mt.innerHTML='<p class=\"mut\">No active perp positions cached on this snapshot (or flat in USDC). Click Refresh Live.</p>';return;}"
        "mt.innerHTML='<table><thead><tr><th>Coin</th><th>Side</th><th>Whale Notional</th><th>Your Mirror Size</th><th>Entry / uPnL</th></tr></thead><tbody>'"
        "+pos.map(p=>'<tr><td><strong>'+p.coin+'</strong></td><td>'+p.side+' '+(p.leverage_x?p.leverage_x+'x':'')+'</td><td>'+fmtUsd(p.position_value_usd)+'</td>'"
        "+'<td><strong>'+fmtUsd((p.position_value_usd||0)*ratio)+'</strong></td><td>$'+Number(p.entry_px||0).toFixed(2)+' / '+fmtUsd(p.unrealized_pnl_usd)+'</td></tr>').join('')+'</tbody></table>';};"
        "window.__refreshWhalesLive=async function(){try{const r=await fetch('/api/species/live-data/whale-copy-radar');const d=await r.json();"
        "if(d.whales&&d.whales.length){WHALES=d.whales;window.__renderWhales();window.__renderSelectedWhale();}}catch(_){}};"
        "window.__exportWhalesCsv=function(){if(!unlocked){window.__openCheckout(19);return;}"
        "const hdr='display_name,wallet,account_value_usd,day_pnl_usd,week_pnl_usd,all_time_pnl_usd';"
        "const body=WHALES.map(w=>[JSON.stringify(w.display_name),w.trader,w.account_value_usd,w.day_pnl_usd,w.week_pnl_usd,w.all_time_pnl_usd].join(','));"
        "const blob=new Blob([[hdr].concat(body).join('\\n')+'\\n'],{type:'text/csv'});const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='hyperliquid-whales-live.csv';a.click();};"
        "window.__activateWhaleAlerts=async function(){const u=window.__getSpeciesUnlock();if(!u||!u.unlock_token){window.__openCheckout(19);return;}"
        "const st=document.getElementById('al-status');st.textContent='Saving live alert subscription...';"
        "try{const r=await fetch('/api/species/whales/alert-subscribe',{method:'POST',headers:{'Content-Type':'application/json'},"
        "body:JSON.stringify({unlock_token:u.unlock_token,wallet_filter:document.getElementById('al-filter').value,"
        "min_position_usd:Number(document.getElementById('al-min').value)||100000,"
        "destination_channel:document.getElementById('al-chan').value,destination_target:document.getElementById('al-target').value})});"
        "const d=await r.json();st.textContent=d.ok?('Alert #'+d.subscription_id+' ACTIVE on '+d.destination_channel+'!'):('Error: '+(d.error||'failed'));}catch(e){st.textContent='Error: '+e;}};"
        "window.__onSpeciesUnlocked=function(){unlocked=true;const b=document.getElementById('al-submit-btn');if(b)b.textContent='Save Live Whale Alert Rule';window.__renderWhales();window.__renderSelectedWhale();};"
        "window.__shareWhale=function(channel){const w=WHALES[selectedIdx]||WHALES[0];"
        "const nm=w?w.display_name:'Top Hyperliquid Whale';"
        "const pnl=w?fmtUsd(w.week_pnl_usd):'live 7d PnL';"
        "const pos=(w&&w.open_positions&&w.open_positions.length)?(' · Active: '+w.open_positions.slice(0,3).map(p=>p.side+' '+p.coin).join(', ')):'';"
        "const msg='Live Hyperliquid Whale \"'+nm+'\" printed '+pnl+' in 7d PnL'+pos+'. Track live whale positions & alerts:';"
        "window.__shareViral(channel,msg,'whale-share-status');};"
        "window.__renderWhales();if(WHALES.length)window.__renderSelectedWhale();"
        "})();"
    )

    return render_app_shell(
        slug="whale-copy-radar",
        title="Hyperliquid Whale Radar — Live Mainnet Top-PnL Positions & Alerts",
        badge="Live Retail Trading Signal · Hyperliquid Mainnet",
        headline="Track Hyperliquid's Top-PnL Mainnet Whales & Live Open Positions",
        lead="Search and sort live Hyperliquid whales by 24h/7d/All-Time PnL, inspect open leveraged perp positions, compute proportional mirror sizing, and activate real-time position alerts.",
        body_html=body_html,
        tiers=(
            (19, "Live Alerts / mo", "All 25 Whales + Alerts"),
            (9, "7-Day Radar Pass", "Full Table + CSV"),
            (49, "Pro Feed + API", "Webhook + JSON Feed"),
        ),
        app_script=app_script,
        lang=lang,
    )
