#!/usr/bin/env python3
"""Species #6: Hyperliquid Whale Radar (`whale-copy-radar`) — Live Searchable/Sortable Whale Positions & Alert Rail.

Pure retail trading signal utility (0% B2B):
  - Hydrated with LIVE Hyperliquid Mainnet leaderboard whales (`stats-data.hyperliquid.xyz/Mainnet/leaderboard`)
    + LIVE open perp positions from `POST https://api.hyperliquid.xyz/info` (`clearinghouseState`)
  - Instant searchable & sortable browser table with asc/desc column toggle
    (sort by Whale, Account Value, 24h PnL, 7d PnL, All-Time PnL, Live Open Positions)
  - Strict paywall integrity: public HTML exposes ONLY Whales #1-#5 unmasked; Whales #6-#25 are redacted
    preview objects (NO full 0x addresses, NO real display names, NO open position details)
  - Paid unlock (`$19` 30-Day Pro Alerts / `$9` 7-Day Full Pass / `$49` 90-Day Pro + CSV, one-time)
    verifies via `get_pro_whale_feed()` (`POST /api/species/whales/pro-feed`) to hydrate all 25 full
    wallets + open positions, enables CSV export, and activates persistent SQLite Email/Discord/Webhook
    alerts via `POST /api/species/whales/alert-subscribe`.
"""
from __future__ import annotations

import csv
import html as html_lib
import io
import json
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence

from ..creem_usdc_rail import DEFAULT_ROAS_DB, verify_unlock_token
from .shared_ui import render_app_shell

FREE_PREVIEW_WHALE_COUNT = 5
MAX_TRACKED_WHALES = 25


def _safe_json_for_script(obj: Any) -> str:
    """Serialize JSON safe for embedding inside an HTML `<script>` tag."""
    return (
        json.dumps(obj, ensure_ascii=False)
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _normalize_unmasked_whale(whale: Mapping[str, Any], rank: int) -> Dict[str, Any]:
    """Return a clean full whale object for unlocked tiers or free Top-5 preview."""
    raw_positions = whale.get("open_positions")
    positions: List[Dict[str, Any]] = (
        [dict(p) for p in raw_positions if isinstance(p, Mapping)]
        if isinstance(raw_positions, list)
        else []
    )
    addr = str(whale.get("trader") or "").strip()
    disp = str(whale.get("display_name") or "").strip() or (
        f"{addr[:6]}...{addr[-4:]}" if len(addr) >= 12 else (addr or f"Whale #{rank}")
    )
    return {
        "rank": rank,
        "trader": addr,
        "display_name": disp,
        "account_value_usd": whale.get("account_value_usd"),
        "day_pnl_usd": whale.get("day_pnl_usd"),
        "week_pnl_usd": whale.get("week_pnl_usd"),
        "month_pnl_usd": whale.get("month_pnl_usd"),
        "all_time_pnl_usd": whale.get("all_time_pnl_usd"),
        "day_roi_pct": whale.get("day_roi_pct"),
        "week_roi_pct": whale.get("week_roi_pct"),
        "day_volume_usd": whale.get("day_volume_usd"),
        "open_positions": positions,
        "open_positions_count": len(positions),
        "locked": False,
    }


def _redact_whale_preview(whale: Mapping[str, Any], rank: int) -> Dict[str, Any]:
    """Return a redacted preview object for Whales #6-#25 (ZERO full address or position leaks)."""
    addr = str(whale.get("trader") or "").strip()
    masked_addr = f"{addr[:6]}••••(PRO)" if len(addr) >= 6 else "0x••••(PRO)"
    raw_positions = whale.get("open_positions")
    if isinstance(raw_positions, list):
        pos_count = len(raw_positions)
    else:
        try:
            pos_count = max(0, int(whale.get("open_positions_count") or 0))
        except (TypeError, ValueError):
            pos_count = 0
    return {
        "rank": rank,
        "masked_address": masked_addr,
        "display_name_masked": f"Pro Whale #{rank}",
        "account_value_usd": whale.get("account_value_usd"),
        "day_pnl_usd": whale.get("day_pnl_usd"),
        "week_pnl_usd": whale.get("week_pnl_usd"),
        "all_time_pnl_usd": whale.get("all_time_pnl_usd"),
        "day_roi_pct": whale.get("day_roi_pct"),
        "open_positions_count": pos_count,
        "locked": True,
    }


def redact_whales_for_public_preview(
    whales: Sequence[Mapping[str, Any]],
    *,
    free_limit: int = FREE_PREVIEW_WHALE_COUNT,
    max_total: int = MAX_TRACKED_WHALES,
) -> List[Dict[str, Any]]:
    """Keep only Whales #1-#5 unmasked; strictly redact Whales #6-#25 for public HTML."""
    out: List[Dict[str, Any]] = []
    cap = max(0, int(free_limit))
    for idx, raw in enumerate(list(whales)[:max_total]):
        if not isinstance(raw, Mapping):
            continue
        rank = idx + 1
        if idx < cap:
            out.append(_normalize_unmasked_whale(raw, rank))
        else:
            out.append(_redact_whale_preview(raw, rank))
    return out


def build_whales_csv(whales: Sequence[Mapping[str, Any]]) -> str:
    """Serialize full unmasked whale records + live open positions to RFC-4180 CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([
        "rank",
        "display_name",
        "wallet",
        "account_value_usd",
        "day_pnl_usd",
        "week_pnl_usd",
        "all_time_pnl_usd",
        "day_roi_pct",
        "open_positions_count",
        "open_positions_summary",
    ])
    for idx, w in enumerate(whales, start=1):
        if not isinstance(w, Mapping):
            continue
        positions = w.get("open_positions") or []
        pos_parts: List[str] = []
        if isinstance(positions, list):
            for p in positions:
                if not isinstance(p, Mapping):
                    continue
                coin = str(p.get("coin") or "").strip()
                side = str(p.get("side") or "").strip()
                lev = p.get("leverage_x")
                val = p.get("position_value_usd")
                lev_s = f" {lev:g}x" if isinstance(lev, (int, float)) else ""
                val_s = f" (${float(val):,.0f})" if isinstance(val, (int, float)) else ""
                if coin or side:
                    pos_parts.append(f"{side} {coin}{lev_s}{val_s}".strip())
        writer.writerow([
            w.get("rank") or idx,
            str(w.get("display_name") or ""),
            str(w.get("trader") or ""),
            w.get("account_value_usd") if w.get("account_value_usd") is not None else "",
            w.get("day_pnl_usd") if w.get("day_pnl_usd") is not None else "",
            w.get("week_pnl_usd") if w.get("week_pnl_usd") is not None else "",
            w.get("all_time_pnl_usd") if w.get("all_time_pnl_usd") is not None else "",
            w.get("day_roi_pct") if w.get("day_roi_pct") is not None else "",
            len(positions) if isinstance(positions, list) else int(w.get("open_positions_count") or 0),
            " | ".join(pos_parts),
        ])
    return buf.getvalue()


def get_pro_whale_feed(
    unlock_token: str,
    live_bundle: Mapping[str, Any] | None,
    *,
    db_path: Path = DEFAULT_ROAS_DB,
) -> Dict[str, Any]:
    """Validate paid unlock token and return all 25 unmasked whales, live positions & CSV export."""
    tok = str(unlock_token or "").strip()
    ver = verify_unlock_token(tok, slug="whale-copy-radar", db_path=Path(db_path))
    if not ver.get("valid"):
        return {
            "ok": False,
            "http_status": 402,
            "error": "payment_required",
            "reason": str(ver.get("reason") or "invalid_unlock_token"),
            "checkout_endpoint": "/api/species/checkout",
            "price_usd": 19,
        }

    bundle = live_bundle if isinstance(live_bundle, Mapping) else {}
    whales_feed = bundle.get("whales_feed")
    if not isinstance(whales_feed, Mapping):
        whales_feed = bundle if "whales" in bundle else {}
    raw_whales = whales_feed.get("whales") or []
    full_whales = [
        _normalize_unmasked_whale(w, idx + 1)
        for idx, w in enumerate(list(raw_whales)[:MAX_TRACKED_WHALES])
        if isinstance(w, Mapping)
    ]
    csv_content = build_whales_csv(full_whales)
    fetched_at = str(whales_feed.get("fetched_at_utc") or bundle.get("mined_at_utc") or "")
    return {
        "ok": True,
        "http_status": 200,
        "slug": "whale-copy-radar",
        "order_id": ver.get("order_id"),
        "tier_usd": ver.get("tier_usd"),
        "fetched_at_utc": fetched_at,
        "whales_count": len(full_whales),
        "whales": full_whales,
        "csv_filename": "hyperliquid-whales-live-pro.csv",
        "csv_content": csv_content,
    }


_APP_SCRIPT_TEMPLATE = r"""(function(){
let WHALES=__WHALES_JSON__;
let lastUpdatedUtc=__INITIAL_UPDATED_JSON__;
let proCsvContent='';
let selectedIdx=0;
let unlocked=false;
let sortCol='week_pnl_usd';
let sortDir='desc';
let searchTimer=null;
let equityTimer=null;
const emittedHooks=new Set();

function escHtml(s){
  return String(s==null?'':s)
    .replace(/&/g,'&amp;')
    .replace(/</g,'&lt;')
    .replace(/>/g,'&gt;')
    .replace(/"/g,'&quot;')
    .replace(/'/g,'&#39;');
}

function fmtUsd(v){
  if(v===null||v===undefined||v===''){return '--';}
  const n=Number(v);
  if(!Number.isFinite(n)){return '--';}
  return (n<0?'-$':'$')+Math.abs(n).toLocaleString(undefined,{maximumFractionDigits:0});
}

function fmtPrice(v){
  if(v===null||v===undefined||v===''){return '--';}
  const n=Number(v);
  if(!Number.isFinite(n)){return '--';}
  if(n===0){return '$0.00';}
  const abs=Math.abs(n);
  const sign=n<0?'-':'';
  if(abs>=1000){return sign+'$'+abs.toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2});}
  if(abs>=1){return sign+'$'+abs.toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:4});}
  if(abs>=0.1){return sign+'$'+abs.toFixed(4);}
  if(abs>=0.01){return sign+'$'+abs.toFixed(5);}
  if(abs>=0.001){return sign+'$'+abs.toFixed(6);}
  const dec=Math.min(10,Math.max(6,Math.ceil(-Math.log10(abs))+4));
  return sign+'$'+abs.toFixed(dec);
}

function fmtUpdated(iso){
  if(!iso){return 'Live Hyperliquid Mainnet snapshot';}
  try{
    const d=new Date(iso);
    if(!Number.isNaN(d.getTime())){
      return 'Last updated: '+d.toLocaleTimeString([],{hour:'2-digit',minute:'2-digit',second:'2-digit'})+' ('+d.toISOString().replace('T',' ').slice(0,19)+' UTC)';
    }
  }catch(_){}
  return 'Last updated: '+String(iso);
}

function setFeedStatus(msg){
  const el=document.getElementById('whale-feed-status');
  if(el){el.textContent=msg;}
}

function emitHook(action,detail,allowRepeat){
  if(typeof window.__postSpeciesEvent!=='function'){return;}
  const key=action+':'+String(detail||'');
  if(!allowRepeat&&emittedHooks.has(key)){return;}
  emittedHooks.add(key);
  window.__postSpeciesEvent('hook_complete',action,String(detail||''));
}

function isRowLocked(w,origIdx){
  if(unlocked){return false;}
  if(!w){return true;}
  if(w.locked===true){return true;}
  if(typeof origIdx==='number'&&origIdx>=5){return true;}
  return false;
}

function enforceClientRedaction(list){
  return (Array.isArray(list)?list:[]).slice(0,25).map(function(w,i){
    const rank=Number(w&&w.rank)||i+1;
    if(!unlocked&&i>=5){
      const rawAddr=String((w&&(w.masked_address||w.trader))||'');
      const maskedAddr=rawAddr.includes('••••')?rawAddr:(rawAddr.length>=6?(rawAddr.slice(0,6)+'••••(PRO)'):'0x••••(PRO)');
      const posCnt=Array.isArray(w&&w.open_positions)?w.open_positions.length:Number((w&&w.open_positions_count)||0);
      return {
        rank:rank,
        masked_address:maskedAddr,
        display_name_masked:(w&&w.display_name_masked)||('Pro Whale #'+rank),
        account_value_usd:w?w.account_value_usd:null,
        day_pnl_usd:w?w.day_pnl_usd:null,
        week_pnl_usd:w?w.week_pnl_usd:null,
        all_time_pnl_usd:w?w.all_time_pnl_usd:null,
        day_roi_pct:w?w.day_roi_pct:null,
        open_positions_count:posCnt,
        locked:true
      };
    }
    const pos=Array.isArray(w&&w.open_positions)?w.open_positions:[];
    return Object.assign({},w,{
      rank:rank,
      open_positions:pos,
      open_positions_count:pos.length,
      locked:false
    });
  });
}

function pickBestInitialWhaleIdx(){
  for(let i=0;i<WHALES.length;i++){
    const w=WHALES[i];
    if(w&&!isRowLocked(w,i)&&Array.isArray(w.open_positions)&&w.open_positions.length>0){
      return i;
    }
  }
  for(let i=0;i<WHALES.length;i++){
    if(WHALES[i]&&!isRowLocked(WHALES[i],i)){return i;}
  }
  return 0;
}

function updateSortHeaders(){
  document.querySelectorAll('#whale-table thead th[data-sort]').forEach(function(th){
    const col=th.getAttribute('data-sort');
    const base=th.getAttribute('data-label')||th.textContent.replace(/\s*[▲▼]$/,'');
    if(col===sortCol){
      th.textContent=base+(sortDir==='asc'?' ▲':' ▼');
      th.setAttribute('aria-sort',sortDir==='asc'?'ascending':'descending');
    }else{
      th.textContent=base;
      th.setAttribute('aria-sort','none');
    }
  });
}

window.__setSort=function(col){
  if(col===sortCol){
    sortDir=(sortDir==='desc'?'asc':'desc');
  }else{
    sortCol=col;
    sortDir=(col==='display_name'?'asc':'desc');
  }
  const sel=document.getElementById('w-sort');
  if(sel&&Array.from(sel.options).some(function(o){return o.value===col;})){
    sel.value=col;
  }
  updateSortHeaders();
  window.__renderWhales();
  emitHook('whale_table_sort',sortCol+'_'+sortDir,true);
};

window.__onSortSelect=function(){
  const sel=document.getElementById('w-sort');
  sortCol=(sel&&sel.value)||'week_pnl_usd';
  sortDir='desc';
  updateSortHeaders();
  window.__renderWhales();
  emitHook('whale_table_sort',sortCol+'_'+sortDir,true);
};

window.__onSearchInput=function(){
  window.__renderWhales();
  if(searchTimer){clearTimeout(searchTimer);}
  searchTimer=setTimeout(function(){
    const q=(document.getElementById('w-search')||{}).value||'';
    if(q.trim()){emitHook('whale_table_search',q.trim().slice(0,40),false);}
  },500);
};

window.__renderWhales=function(){
  const q=((document.getElementById('w-search')||{}).value||'').trim().toLowerCase();
  const rows=WHALES.map(function(w,i){return Object.assign({_i:i},w);}).filter(function(w){
    if(!q){return true;}
    const locked=isRowLocked(w,w._i);
    if(locked){
      const mn=(w.display_name_masked||('Pro Whale #'+(w.rank||(w._i+1)))).toLowerCase();
      const ma=(w.masked_address||'').toLowerCase();
      return mn.includes(q)||ma.includes(q);
    }
    const coins=(Array.isArray(w.open_positions)?w.open_positions:[]).map(function(p){return p.coin||'';}).join(' ').toLowerCase();
    return String(w.display_name||'').toLowerCase().includes(q)||String(w.trader||'').toLowerCase().includes(q)||coins.includes(q);
  }).sort(function(a,b){
    const dir=sortDir==='asc'?1:-1;
    if(sortCol==='display_name'){
      const an=String(isRowLocked(a,a._i)?(a.display_name_masked||''):(a.display_name||'')).toLowerCase();
      const bn=String(isRowLocked(b,b._i)?(b.display_name_masked||''):(b.display_name||'')).toLowerCase();
      if(an<bn){return -1*dir;}
      if(an>bn){return 1*dir;}
      return (a._i-b._i);
    }
    if(sortCol==='open_positions_count'){
      const ac=Array.isArray(a.open_positions)?a.open_positions.length:Number(a.open_positions_count||0);
      const bc=Array.isArray(b.open_positions)?b.open_positions.length:Number(b.open_positions_count||0);
      return (ac-bc)*dir;
    }
    const av=Number(a[sortCol]);
    const bv=Number(b[sortCol]);
    const na=Number.isFinite(av)?av:-Infinity;
    const nb=Number.isFinite(bv)?bv:-Infinity;
    return (na-nb)*dir;
  });

  const tb=document.getElementById('whale-tbody');
  if(!tb){return;}
  if(!rows.length){
    tb.innerHTML='<tr><td colspan="6" class="mut">No matching whales found.</td></tr>';
    return;
  }

  tb.innerHTML=rows.map(function(w){
    const lockedRow=isRowLocked(w,w._i);
    const isSel=(!lockedRow&&w._i===selectedIdx);
    const rankNum=Number(w.rank)||(w._i+1);
    const label=lockedRow?(w.display_name_masked||('Pro Whale #'+rankNum)):(w.display_name||('Whale #'+rankNum));
    const addrText=lockedRow?(w.masked_address||'0x••••(PRO)'):(w.trader||'');
    let posHtml='';
    if(lockedRow){
      const cnt=Number(w.open_positions_count||0);
      posHtml='<span class="pill" style="background:#FEF3C7;color:#92400E">'+(cnt>0?(cnt+' Live Positions · Pro'):'Unlock Wallet · Pro')+'</span>';
    }else{
      const posList=Array.isArray(w.open_positions)?w.open_positions:[];
      if(posList.length){
        posHtml=posList.slice(0,3).map(function(p){
          const isLong=String(p.side||'').toUpperCase()==='LONG';
          const bg=isLong?'#E7F6EE;color:#0B613C':'#FEE2E2;color:#991B1B';
          const lev=(p.leverage_x!==null&&p.leverage_x!==undefined&&p.leverage_x!=='')?(' '+escHtml(p.leverage_x)+'x'):'';
          return '<span class="pill" style="margin:2px;background:'+bg+'">'+escHtml(p.side)+' '+escHtml(p.coin)+lev+'</span>';
        }).join('');
        if(posList.length>3){
          posHtml+=' <span class="mut">+'+(posList.length-3)+' more</span>';
        }
      }else{
        posHtml='<span class="mut">Flat (USDC)</span>';
      }
    }
    const rowStyle='cursor:pointer;'+(lockedRow?'opacity:.74;':'')+(isSel?'background:#F4FBF7;':'');
    const dayColor=Number(w.day_pnl_usd||0)>=0?'var(--acc)':'var(--danger)';
    const wkColor=Number(w.week_pnl_usd||0)>=0?'var(--acc)':'var(--danger)';
    return '<tr style="'+rowStyle+'" onclick="window.__selectWhale('+w._i+')">'
      +'<td><strong>'+escHtml(label)+'</strong>'+(isSel?' <span class="pill" style="font-size:10px;padding:2px 6px">Active</span>':'')
      +'<div class="mut"><code>'+escHtml(addrText)+'</code></div></td>'
      +'<td>'+escHtml(fmtUsd(w.account_value_usd))+'</td>'
      +'<td style="color:'+dayColor+'">'+escHtml(fmtUsd(w.day_pnl_usd))+'</td>'
      +'<td style="font-weight:700;color:'+wkColor+'">'+escHtml(fmtUsd(w.week_pnl_usd))+'</td>'
      +'<td>'+escHtml(fmtUsd(w.all_time_pnl_usd))+'</td>'
      +'<td>'+posHtml+'</td></tr>';
  }).join('');
};

window.__selectWhale=function(origIdx){
  const w=WHALES[origIdx];
  if(!w||isRowLocked(w,origIdx)){
    emitHook('locked_whale_checkout','rank_'+((w&&w.rank)||(origIdx+1)),true);
    window.__openCheckout(19);
    return;
  }
  selectedIdx=origIdx;
  window.__renderWhales();
  window.__renderSelectedWhale();
  emitHook('select_whale',String(w.display_name||('whale_'+origIdx)).slice(0,48),true);
};

window.__onMirrorEquityInput=function(){
  window.__renderSelectedWhale();
  if(equityTimer){clearTimeout(equityTimer);}
  equityTimer=setTimeout(function(){
    const eq=Math.max(50,Number((document.getElementById('mirror-equity')||{}).value)||2500);
    emitHook('mirror_sizer_calc','equity_'+Math.round(eq),false);
  },500);
};

window.__renderSelectedWhale=function(){
  let w=WHALES[selectedIdx];
  if(!w||isRowLocked(w,selectedIdx)){
    selectedIdx=pickBestInitialWhaleIdx();
    w=WHALES[selectedIdx];
  }
  const det=document.getElementById('whale-detail');
  const mt=document.getElementById('mirror-table');
  if(!det||!mt){return;}
  if(!w||isRowLocked(w,selectedIdx)){
    det.innerHTML='<span class="mut">Click any unlocked whale row above to inspect live open perp positions.</span>';
    mt.innerHTML='';
    return;
  }
  const myEq=Math.max(50,Number((document.getElementById('mirror-equity')||{}).value)||2500);
  const acctVal=Number(w.account_value_usd||0);
  const ratio=acctVal>0?(myEq/acctVal):0;
  det.innerHTML='<strong>'+escHtml(w.display_name||'Top Trader')+'</strong> (<code>'+escHtml(w.trader||'')+'</code>)'
    +'<div class="mut">Account: '+escHtml(fmtUsd(w.account_value_usd))+' · 7d PnL: '+escHtml(fmtUsd(w.week_pnl_usd))
    +' · Mirror Ratio: '+(ratio*100).toFixed(4)+'%</div>';
  const pos=Array.isArray(w.open_positions)?w.open_positions:[];
  if(!pos.length){
    mt.innerHTML='<p class="mut">This whale is currently flat in USDC with 0 open perp positions. Pick another active whale or click Refresh Live.</p>';
    return;
  }
  mt.innerHTML='<table style="min-width:520px"><thead><tr>'
    +'<th>Coin</th><th>Side</th><th>Whale Notional</th><th>Your Mirror Size</th><th>Entry / uPnL</th>'
    +'</tr></thead><tbody>'
    +pos.map(function(p){
      const isLong=String(p.side||'').toUpperCase()==='LONG';
      const sideColor=isLong?'var(--acc)':'var(--danger)';
      const upnlColor=Number(p.unrealized_pnl_usd||0)>=0?'var(--acc)':'var(--danger)';
      const lev=(p.leverage_x!==null&&p.leverage_x!==undefined&&p.leverage_x!=='')?(' '+escHtml(p.leverage_x)+'x'):'';
      return '<tr>'
        +'<td><strong>'+escHtml(p.coin)+'</strong></td>'
        +'<td style="font-weight:700;color:'+sideColor+'">'+escHtml(p.side)+lev+'</td>'
        +'<td>'+escHtml(fmtUsd(p.position_value_usd))+'</td>'
        +'<td><strong>'+escHtml(fmtUsd((Number(p.position_value_usd)||0)*ratio))+'</strong></td>'
        +'<td>'+escHtml(fmtPrice(p.entry_px))+' / <span style="color:'+upnlColor+'">'+escHtml(fmtUsd(p.unrealized_pnl_usd))+'</span></td>'
        +'</tr>';
    }).join('')
    +'</tbody></table>';
};

async function hydrateProWhaleFeed(unlockToken){
  if(!unlockToken){return false;}
  setFeedStatus('Unlocking all 25 whale wallets & live perp positions...');
  try{
    const r=await fetch('/api/species/whales/pro-feed',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({unlock_token:unlockToken})
    });
    const d=await r.json();
    if(r.ok&&d&&d.ok&&Array.isArray(d.whales)&&d.whales.length){
      WHALES=d.whales;
      proCsvContent=typeof d.csv_content==='string'?d.csv_content:'';
      lastUpdatedUtc=d.fetched_at_utc||new Date().toISOString();
      const csvBtn=document.getElementById('w-csv-btn');
      if(csvBtn){csvBtn.textContent='Export CSV ('+WHALES.length+' Whales)';}
      if(!WHALES[selectedIdx]||!(WHALES[selectedIdx].open_positions||[]).length){
        selectedIdx=pickBestInitialWhaleIdx();
      }
      setFeedStatus('Pro unlocked · All '+WHALES.length+' whales hydrated · '+fmtUpdated(lastUpdatedUtc));
      window.__renderWhales();
      window.__renderSelectedWhale();
      emitHook('pro_feed_hydrated','whales_'+WHALES.length,false);
      return true;
    }
    if(r.status===402){
      unlocked=false;
      setFeedStatus('Pro pass verification required · '+fmtUpdated(lastUpdatedUtc));
      window.__renderWhales();
      window.__renderSelectedWhale();
      return false;
    }
  }catch(_){
    setFeedStatus('Unlocked · '+fmtUpdated(lastUpdatedUtc));
  }
  return false;
}

window.__refreshWhalesLive=async function(){
  const btn=document.getElementById('w-refresh-btn');
  if(btn){btn.disabled=true;btn.textContent='Refreshing...';}
  setFeedStatus('Refreshing live Hyperliquid positions...');
  try{
    const r=await fetch('/api/species/live-data/whale-copy-radar?refresh=1');
    const d=await r.json();
    if(unlocked){
      const u=(window.__getSpeciesUnlock&&window.__getSpeciesUnlock())||null;
      const hydrated=u&&u.unlock_token?await hydrateProWhaleFeed(u.unlock_token):false;
      if(!hydrated&&d&&Array.isArray(d.whales)&&d.whales.length){
        WHALES=d.whales;
        lastUpdatedUtc=d.fetched_at_utc||new Date().toISOString();
        setFeedStatus('Live Hyperliquid positions updated · '+fmtUpdated(lastUpdatedUtc));
        window.__renderWhales();
        window.__renderSelectedWhale();
      }
    }else if(d&&Array.isArray(d.whales)&&d.whales.length){
      WHALES=enforceClientRedaction(d.whales);
      lastUpdatedUtc=d.fetched_at_utc||new Date().toISOString();
      const cur=WHALES[selectedIdx];
      if(!cur||isRowLocked(cur,selectedIdx)||!(cur.open_positions||[]).length){
        selectedIdx=pickBestInitialWhaleIdx();
      }
      setFeedStatus('Live Hyperliquid positions updated · '+fmtUpdated(lastUpdatedUtc));
      window.__renderWhales();
      window.__renderSelectedWhale();
    }else{
      setFeedStatus('Live refresh returned no new rows · '+fmtUpdated(lastUpdatedUtc));
    }
    emitHook('refresh_live_whales','count_'+WHALES.length,true);
  }catch(_){
    setFeedStatus('Live refresh failed — showing latest snapshot · '+fmtUpdated(lastUpdatedUtc));
  }finally{
    if(btn){btn.disabled=false;btn.textContent='Refresh Live';}
  }
};

function csvEscapeCell(val){
  const s=String(val==null?'':val);
  if(/[",\n\r]/.test(s)){return '"'+s.replace(/"/g,'""')+'"';}
  return s;
}

window.__exportWhalesCsv=function(){
  if(!unlocked){window.__openCheckout(19);return;}
  let csvText=proCsvContent;
  if(!csvText){
    const hdr='rank,display_name,wallet,account_value_usd,day_pnl_usd,week_pnl_usd,all_time_pnl_usd,open_positions_count';
    const body=WHALES.map(function(w,i){
      const cnt=Array.isArray(w.open_positions)?w.open_positions.length:Number(w.open_positions_count||0);
      return [
        w.rank||(i+1),
        csvEscapeCell(w.display_name||w.display_name_masked||''),
        csvEscapeCell(w.trader||w.masked_address||''),
        w.account_value_usd??'',
        w.day_pnl_usd??'',
        w.week_pnl_usd??'',
        w.all_time_pnl_usd??'',
        cnt
      ].join(',');
    });
    csvText=[hdr].concat(body).join('\n')+'\n';
  }
  const blob=new Blob([csvText],{type:'text/csv;charset=utf-8'});
  const url=URL.createObjectURL(blob);
  const a=document.createElement('a');
  a.href=url;
  a.download='hyperliquid-whales-live.csv';
  a.click();
  setTimeout(function(){URL.revokeObjectURL(url);},1500);
  emitHook('export_whales_csv','rows_'+WHALES.length,true);
};

window.__updateAlertTargetPlaceholder=function(){
  const chan=(document.getElementById('al-chan')||{}).value||'email';
  const inp=document.getElementById('al-target');
  const lbl=document.getElementById('al-target-lbl');
  if(!inp){return;}
  if(chan==='email'){
    if(lbl){lbl.textContent='Alert Email Address (Verified Resend DKIM)';}
    inp.type='email';
    inp.placeholder='you@example.com';
  }else if(chan==='discord'){
    if(lbl){lbl.textContent='Discord Webhook URL';}
    inp.type='url';
    inp.placeholder='https://discord.com/api/webhooks/...';
  }else{
    if(lbl){lbl.textContent='Custom HTTPS Alert URL';}
    inp.type='url';
    inp.placeholder='https://your-endpoint.example/alerts';
  }
};

window.__activateWhaleAlerts=async function(){
  const u=(window.__getSpeciesUnlock&&window.__getSpeciesUnlock())||null;
  if(!u||!u.unlock_token){window.__openCheckout(19);return;}
  const st=document.getElementById('al-status');
  const chan=((document.getElementById('al-chan')||{}).value||'email').trim().toLowerCase();
  const target=((document.getElementById('al-target')||{}).value||'').trim();
  const filterVal=((document.getElementById('al-filter')||{}).value||'Top 25 Hyperliquid Whales').trim();
  const minPos=Math.max(1000,Number((document.getElementById('al-min')||{}).value)||100000);
  if(chan==='telegram'){
    if(st){st.textContent='Telegram Bot alerts are coming soon. Please choose Email Alerts or Discord / Webhook.';}
    return;
  }
  if(chan==='email'&&!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(target)){
    if(st){st.textContent='Please enter a valid email address for live whale alerts.';}
    return;
  }
  if((chan==='discord'||chan==='webhook')&&!/^https:\/\/.+/.test(target)){
    if(st){st.textContent='Please enter a valid https:// webhook URL.';}
    return;
  }
  if(st){st.textContent='Saving live alert rule...';}
  try{
    const r=await fetch('/api/species/whales/alert-subscribe',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({
        unlock_token:u.unlock_token,
        wallet_filter:filterVal,
        min_position_usd:minPos,
        destination_channel:chan,
        destination_target:target
      })
    });
    const d=await r.json();
    if(d&&d.ok){
      if(st){st.textContent='Alert #'+d.subscription_id+' ACTIVE via '+d.destination_channel+'!';}
      emitHook('whale_alert_subscribed',d.destination_channel,true);
    }else{
      if(st){st.textContent='Error: '+((d&&d.error)||'failed');}
    }
  }catch(e){
    if(st){st.textContent='Network error: '+e;}
  }
};

window.__onSpeciesUnlocked=async function(rec){
  unlocked=true;
  const b=document.getElementById('al-submit-btn');
  if(b){b.textContent='Save Live Whale Alert Rule';}
  const csvBtn=document.getElementById('w-csv-btn');
  if(csvBtn){csvBtn.textContent='Export CSV (Unlocked)';}
  const tok=(rec&&rec.unlock_token)||((window.__getSpeciesUnlock&&window.__getSpeciesUnlock())||{}).unlock_token||'';
  if(tok){
    await hydrateProWhaleFeed(tok);
  }else{
    window.__renderWhales();
    window.__renderSelectedWhale();
  }
};

window.__shareWhale=function(channel){
  let idx=selectedIdx;
  let w=WHALES[idx];
  if(!w||isRowLocked(w,idx)){
    idx=pickBestInitialWhaleIdx();
    w=WHALES[idx];
  }
  const locked=isRowLocked(w,idx);
  const nm=(w&&!locked&&w.display_name)?String(w.display_name):'Top Hyperliquid Whale';
  const pnl=w?fmtUsd(w.week_pnl_usd):'live 7d PnL';
  const posList=(w&&!locked&&Array.isArray(w.open_positions))?w.open_positions:[];
  const pos=posList.length?(' · Active: '+posList.slice(0,3).map(function(p){return p.side+' '+p.coin;}).join(', ')):'';
  const msg='Live Hyperliquid Whale "'+nm+'" printed '+pnl+' in 7d PnL'+pos+'. Track live whale positions & alerts:';
  emitHook('share_whale_'+channel,nm.slice(0,48),true);
  window.__shareViral(channel,msg,'whale-share-status');
};

selectedIdx=pickBestInitialWhaleIdx();
updateSortHeaders();
window.__updateAlertTargetPlaceholder();
setFeedStatus('Showing Top 5 free preview (Whales #6-#25 locked) · '+fmtUpdated(lastUpdatedUtc));
window.__renderWhales();
if(WHALES.length){window.__renderSelectedWhale();}
})();
"""


def render_whale_copy_radar(live_bundle: Mapping[str, Any] | None = None, *, lang: str = "en") -> str:
    whales_feed = (live_bundle or {}).get("whales_feed") or {}
    raw_whales = list((whales_feed.get("whales") or [])[:MAX_TRACKED_WHALES])
    public_whales = redact_whales_for_public_preview(
        raw_whales,
        free_limit=FREE_PREVIEW_WHALE_COUNT,
        max_total=MAX_TRACKED_WHALES,
    )
    fetched_at_utc = str(whales_feed.get("fetched_at_utc") or (live_bundle or {}).get("mined_at_utc") or "")

    lead = public_whales[0] if public_whales else {}
    lead_week = f"${float(lead.get('week_pnl_usd') or 0):,.0f}" if lead else "Live Feed"
    lead_acct = f"${float(lead.get('account_value_usd') or 0):,.0f}" if lead else "Mainnet"
    lead_name_safe = html_lib.escape(str(lead.get("display_name") or "Top Trader"))

    body_html = (
        "<div class='kpi-row'>"
        f"<div class='kpi'><div class='lbl'>Tracked Live Whales</div><div class='val'>{len(public_whales)}</div><div class='mut'>Hyperliquid Mainnet</div></div>"
        f"<div class='kpi'><div class='lbl'>#1 Whale 7d PnL</div><div class='val' style='color:var(--acc)'>{html_lib.escape(lead_week)}</div><div class='mut'>{lead_name_safe}</div></div>"
        f"<div class='kpi'><div class='lbl'>#1 Account Value</div><div class='val'>{html_lib.escape(lead_acct)}</div><div class='mut'>Verified on-chain</div></div>"
        "</div>"
        "<div class='panel'>"
        "<div style='display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:8px'>"
        "<input id='w-search' placeholder='Search whale alias, wallet 0x..., or coin (BTC/ETH/SOL)...' style='flex:1 1 200px;min-width:0' oninput='window.__onSearchInput()'>"
        "<select id='w-sort' style='width:auto;min-width:170px' onchange='window.__onSortSelect()'>"
        "<option value='week_pnl_usd'>Sort: 7d PnL (High -> Low)</option>"
        "<option value='day_pnl_usd'>Sort: 24h PnL (High -> Low)</option>"
        "<option value='all_time_pnl_usd'>Sort: All-Time PnL</option>"
        "<option value='account_value_usd'>Sort: Account Value</option>"
        "<option value='day_roi_pct'>Sort: 24h ROI %</option>"
        "<option value='open_positions_count'>Sort: Open Positions</option>"
        "</select>"
        "<button type='button' id='w-refresh-btn' class='btn sec sm' onclick='window.__refreshWhalesLive()'>Refresh Live</button>"
        "<button type='button' id='w-csv-btn' class='btn sec sm' onclick='window.__exportWhalesCsv()'>Export CSV (Pro)</button>"
        "<a class='btn sm' href='https://app.hyperliquid.xyz/' target='_blank' rel='noopener' onclick='window.__trackClick(\"hyperliquid_referral\");if(window.__postSpeciesEvent){window.__postSpeciesEvent(\"hook_complete\",\"hyperliquid_referral\",\"cta\");}'>Trade on Hyperliquid</a>"
        "</div>"
        "<div id='whale-feed-status' class='mut' style='margin-bottom:8px'></div>"
        "<div style='overflow-x:auto'><table id='whale-table' style='min-width:620px'><thead><tr>"
        "<th data-sort='display_name' data-label='Whale' onclick='window.__setSort(\"display_name\")'>Whale</th>"
        "<th data-sort='account_value_usd' data-label='Account Value' onclick='window.__setSort(\"account_value_usd\")'>Account Value</th>"
        "<th data-sort='day_pnl_usd' data-label='24h PnL' onclick='window.__setSort(\"day_pnl_usd\")'>24h PnL</th>"
        "<th data-sort='week_pnl_usd' data-label='7d PnL' onclick='window.__setSort(\"week_pnl_usd\")'>7d PnL</th>"
        "<th data-sort='all_time_pnl_usd' data-label='All-Time PnL' onclick='window.__setSort(\"all_time_pnl_usd\")'>All-Time PnL</th>"
        "<th data-sort='open_positions_count' data-label='Live Open Positions' onclick='window.__setSort(\"open_positions_count\")'>Live Open Positions</th>"
        "</tr></thead><tbody id='whale-tbody'></tbody></table></div>"
        "</div>"
        "<div class='grid2' style='margin-top:16px'>"
        "<div class='panel'>"
        "<h3>Mirror Position Sizer (Click Any Whale Above)</h3>"
        "<div id='whale-detail' class='surf' style='margin-bottom:10px'>Loading top active whale with live open perp positions...</div>"
        "<div style='display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px'>"
        "<button type='button' class='btn sec sm' id='whale-share-x' onclick='window.__shareWhale(\"x\")'>Share Whale on X</button>"
        "<button type='button' class='btn sec sm' id='whale-share-tg' onclick='window.__shareWhale(\"tg\")'>Share on Telegram</button>"
        "<button type='button' class='btn sec sm' id='whale-share-copy' onclick='window.__shareWhale(\"copy\")'>Copy Whale Link</button>"
        "</div>"
        "<div id='whale-share-status' class='mut' style='margin-bottom:8px'></div>"
        "<label class='fld' for='mirror-equity'>Your Trading Account Size ($ USDC)</label>"
        "<input id='mirror-equity' type='number' min='50' max='5000000' value='2500' oninput='window.__onMirrorEquityInput()'>"
        "<div style='overflow-x:auto'><div id='mirror-table' style='margin-top:10px'></div></div>"
        "</div>"
        "<div class='panel'>"
        "<h3>Real-Time Whale Alerts ($19 · 30-Day One-Time Pass)</h3>"
        "<p class='mut'>Get instant email (verified Resend DKIM) or Discord alerts whenever top Hyperliquid whales open, flip, or close leveraged positions.</p>"
        "<label class='fld' for='al-filter'>Tracked Whale Group or Wallet</label>"
        "<input id='al-filter' value='Top 25 Hyperliquid Whales' placeholder='Top 25 Hyperliquid Whales or 0x...'>"
        "<label class='fld' for='al-min'>Minimum Position Size Alert ($ USD)</label>"
        "<input id='al-min' type='number' min='1000' value='100000'>"
        "<label class='fld' for='al-chan'>Alert Destination Channel</label>"
        "<select id='al-chan' onchange='window.__updateAlertTargetPlaceholder()'>"
        "<option value='email' selected>Email Alerts (Verified Resend DKIM)</option>"
        "<option value='discord'>Discord Webhook</option>"
        "<option value='webhook'>Custom HTTPS Alert URL</option>"
        "<option value='telegram' disabled>Telegram Bot (Coming Soon)</option>"
        "</select>"
        "<label class='fld' id='al-target-lbl' for='al-target'>Alert Email Address (Verified Resend DKIM)</label>"
        "<input id='al-target' type='email' placeholder='you@example.com'>"
        "<div style='display:flex;gap:8px;flex-wrap:wrap;margin-top:12px'>"
        "<button type='button' id='al-submit-btn' class='btn full' onclick='window.__activateWhaleAlerts()'>Unlock 30-Day Pro Alerts ($19 One-Time)</button>"
        "</div>"
        "<div id='al-status' class='mut' style='margin-top:8px'></div>"
        "</div>"
        "</div>"
    )

    app_script = _APP_SCRIPT_TEMPLATE.replace(
        "__WHALES_JSON__", _safe_json_for_script(public_whales)
    ).replace(
        "__INITIAL_UPDATED_JSON__", _safe_json_for_script(fetched_at_utc)
    )

    return render_app_shell(
        slug="whale-copy-radar",
        title="Hyperliquid Whale Radar — Live Mainnet Top-PnL Positions & Alerts",
        badge="Live Retail Trading Signal · Hyperliquid Mainnet",
        headline="Track Hyperliquid's Top-PnL Mainnet Whales & Live Open Positions",
        lead="Search and sort live Hyperliquid whales by 24h/7d/All-Time PnL, inspect open leveraged perp positions, compute proportional mirror sizing, and activate instant email or Discord alerts.",
        body_html=body_html,
        tiers=(
            (19, "30-Day Pro Alerts", "All 25 whales + live email/Discord alerts (one-time)"),
            (9, "7-Day Full Pass", "Unlock all 25 whale wallets & live perp positions"),
            (49, "90-Day Pro + CSV", "90-day alerts + full position snapshots (one-time)"),
        ),
        app_script=app_script,
        lang=lang,
    )


__all__ = [
    "FREE_PREVIEW_WHALE_COUNT",
    "MAX_TRACKED_WHALES",
    "build_whales_csv",
    "get_pro_whale_feed",
    "redact_whales_for_public_preview",
    "render_whale_copy_radar",
]
