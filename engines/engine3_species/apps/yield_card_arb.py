#!/usr/bin/env python3
"""Species #3: Yield & Card Arb (`yield-card-arb`) — Live Savings Yield, Cashback Card & Exchange Fee Comparator.

Pure C-end consumer personal-finance & retail-trading optimizer:
  - Hydrated with LIVE Base Aave V3 USDC savings yield and LIVE Hyperliquid funding rates
  - Interactive personal calculator: enter idle cash, monthly card spend, monthly trading volume,
    and current exchange fee -> computes exact annual & monthly cash left on the table
  - Persists calculator inputs in localStorage (`zb_yield_arb_state_v1`) across checkout redirects
  - Honest one-time unlock tiers ($9 Personal Switch Kit RFC-4180 CSV + guide,
    $19 Full Rates Pack unlocking all 16+ live Hyperliquid funding markets + CSV,
    $49 Complete Printable Multi-Scenario Yield Workbook)
"""
from __future__ import annotations

import html as html_lib
import json
import math
from typing import Any, Dict, List, Mapping, Tuple

from .shared_ui import render_app_shell

# Verified public consumer savings, card cashback, and exchange rails (real public URLs)
PUBLIC_CONSUMER_RAILS: Tuple[Dict[str, Any], ...] = (
    {
        "id": "aave-base-usdc",
        "venue": "Aave V3 (Base USDC)",
        "category": "defi_yield",
        "fee_pct": 0.0,
        "cashback_pct": 0.0,
        "payout_rail": "Self-Custody USDC Savings Yield",
        "public_url": "https://app.aave.com/?marketName=proto_base_v3",
        "cta": "Open Aave Base",
    },
    {
        "id": "hyperliquid-perp",
        "venue": "Hyperliquid Exchange",
        "category": "exchange_rebate",
        "fee_pct": 0.035,
        "cashback_pct": 0.0,
        "payout_rail": "0.01% Maker / 0.035% Taker + Hourly Funding",
        "public_url": "https://app.hyperliquid.xyz/",
        "cta": "Trade on Hyperliquid",
    },
    {
        "id": "coinbase-one-card",
        "venue": "Coinbase Card / USDC Rewards",
        "category": "crypto_card",
        "fee_pct": 0.45,
        "cashback_pct": 2.0,
        "payout_rail": "Up to 2% Cashback · Free Base USDC Offramp",
        "public_url": "https://www.coinbase.com/card",
        "cta": "Compare Card",
    },
    {
        "id": "kraken-pro",
        "venue": "Kraken Pro",
        "category": "exchange_rebate",
        "fee_pct": 0.25,
        "cashback_pct": 0.0,
        "payout_rail": "0.25% Maker / 0.40% Taker",
        "public_url": "https://pro.kraken.com/",
        "cta": "View Kraken Pro",
    },
    {
        "id": "gnosis-pay-card",
        "venue": "Gnosis Pay Self-Custody Visa",
        "category": "crypto_card",
        "fee_pct": 0.0,
        "cashback_pct": 3.0,
        "payout_rail": "0% Foreign FX Fee · Up to 4% Cashback",
        "public_url": "https://gnosispay.com/",
        "cta": "Explore Gnosis Pay",
    },
    {
        "id": "us-big-bank-baseline",
        "venue": "Traditional Big-Bank Checking",
        "category": "bank_baseline",
        "fee_pct": 3.0,
        "cashback_pct": 1.0,
        "payout_rail": "0.01% APY · 3% Foreign Card Fee (Baseline)",
        "public_url": "https://www.fdic.gov/resources/bankers/national-rates/",
        "cta": "FDIC Rate Baseline",
    },
)

PRIORITY_MAJORS: Tuple[str, ...] = ("BTC", "ETH", "SOL")


def _safe_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _safe_json_for_script(payload: Any) -> str:
    return json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")


def _clean_funding_row(raw: Mapping[str, Any]) -> Dict[str, Any] | None:
    coin = str(raw.get("coin") or "").strip()
    if not coin:
        return None
    mark_px = _safe_float(raw.get("mark_px"))
    funding_1h = _safe_float(raw.get("funding_1h_pct"))
    funding_apr = _safe_float(raw.get("funding_apr_pct"))
    return {
        "coin": coin,
        "mark_px": mark_px if mark_px is not None else 0.0,
        "funding_1h_pct": funding_1h if funding_1h is not None else 0.0,
        "funding_apr_pct": funding_apr if funding_apr is not None else 0.0,
    }


def _merge_funding_markets(funding_feed: Mapping[str, Any]) -> List[Dict[str, Any]]:
    """Merge Hyperliquid majors + all 16+ top funding markets cleanly without duplicates."""
    majors_raw = funding_feed.get("majors") or []
    top_raw = funding_feed.get("top_funding") or []

    by_coin: Dict[str, Dict[str, Any]] = {}
    ordered_top: List[str] = []
    ordered_majors: List[str] = []

    for item in majors_raw:
        if isinstance(item, Mapping):
            cleaned = _clean_funding_row(item)
            if cleaned:
                key = cleaned["coin"].upper()
                by_coin[key] = cleaned
                if key not in ordered_majors:
                    ordered_majors.append(key)

    for item in top_raw:
        if isinstance(item, Mapping):
            cleaned = _clean_funding_row(item)
            if cleaned:
                key = cleaned["coin"].upper()
                by_coin[key] = cleaned
                if key not in ordered_top:
                    ordered_top.append(key)

    merged: List[Dict[str, Any]] = []
    seen: set[str] = set()

    # Show familiar BTC/ETH/SOL majors first when live, followed by all top funding movers
    for key in PRIORITY_MAJORS:
        if key in by_coin and key not in seen:
            merged.append(by_coin[key])
            seen.add(key)

    for key in ordered_top:
        if key in by_coin and key not in seen:
            merged.append(by_coin[key])
            seen.add(key)

    for key in ordered_majors:
        if key in by_coin and key not in seen:
            merged.append(by_coin[key])
            seen.add(key)

    return merged


def _pick_hero_funding_market(markets: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Select a sensible major market (BTC/ETH/SOL) or positive-yield leader for the Hero KPI."""
    if not markets:
        return {}

    majors = [m for m in markets if m["coin"].upper() in PRIORITY_MAJORS]
    if majors:
        positive_majors = [m for m in majors if float(m.get("funding_apr_pct") or 0.0) > 0.0]
        if positive_majors:
            return max(positive_majors, key=lambda m: float(m.get("funding_apr_pct") or 0.0))
        return majors[0]

    moderate_positive = [
        m for m in markets if 0.0 < float(m.get("funding_apr_pct") or 0.0) <= 250.0
    ]
    if moderate_positive:
        return max(moderate_positive, key=lambda m: float(m.get("funding_apr_pct") or 0.0))

    any_positive = [m for m in markets if float(m.get("funding_apr_pct") or 0.0) > 0.0]
    if any_positive:
        return max(any_positive, key=lambda m: float(m.get("funding_apr_pct") or 0.0))

    return markets[0]


def _format_funding_apr_consumer(apr: float | None) -> Tuple[str, str]:
    """Format funding APR transparently with Long vs Short earn direction (never raw negative APY)."""
    if apr is None or not math.isfinite(apr):
        return ("Live Rates", "Hourly perpetual funding rate")
    if abs(apr) < 0.05:
        return ("0.0% APR (Neutral)", "Balanced rate · Floats hourly")
    if apr > 0:
        return (
            f"+{abs(apr):,.1f}% APR (Short Earn)",
            "Paid hourly to shorts (longs pay shorts)",
        )
    return (
        f"+{abs(apr):,.1f}% APR (Long Earn)",
        "Paid hourly to longs (shorts pay longs)",
    )


EXTRA_HEAD_CSS = (
    "<style>"
    "table th{cursor:default}"
    "table th.sortable{cursor:pointer}"
    "table th.sortable:hover{color:var(--ink)}"
    ".sort-ind{margin-left:4px;font-size:10px;opacity:.75}"
    ".earn-pill{display:inline-block;padding:2px 8px;border-radius:999px;font-size:12px;font-weight:700;white-space:nowrap}"
    ".earn-short{background:#E7F6EE;color:#0B613C}"
    ".earn-long{background:#E0F2FE;color:#075985}"
    ".earn-flat{background:var(--surf);color:var(--mut)}"
    ".preset-bar{display:flex;gap:6px;flex-wrap:wrap;margin:4px 0 8px}"
    ".preset-chip{border:1px solid var(--bd);background:var(--surf);color:var(--ink);border-radius:999px;padding:4px 10px;font-size:12px;font-weight:600;cursor:pointer}"
    ".preset-chip:hover{border-color:var(--acc);color:var(--acc2);background:#E7F6EE}"
    ".locked-row td{color:var(--mut);opacity:.72}"
    ".blur-val{filter:blur(4px);user-select:none;display:inline-block}"
    ".guide-step{padding:8px 10px;border-left:3px solid var(--acc);background:#fff;border-radius:6px;margin-top:8px;font-size:13px}"
    ".explain-box{background:var(--surf);border:1px solid var(--bd);border-radius:8px;padding:9px 11px;font-size:12px;color:var(--mut);margin-bottom:10px}"
    "@media print{nav.top,.lang-bar,.no-print,#zb-checkout-modal{display:none!important}body{background:#fff}.panel{box-shadow:none;break-inside:avoid}}"
    "</style>"
)


APP_SCRIPT_TEMPLATE = r"""(function(){
const RAILS=__RAILS_JSON__;
let FUNDING=__FUNDING_JSON__;
let LIVE_AAVE_APY=__LIVE_AAVE_APY__;
let HERO_FUND=__HERO_FUND_JSON__;
const STATE_KEY='zb_yield_arb_state_v1';
const FREE_FUNDING_LIMIT=4;
const PRIORITY_MAJORS=['BTC','ETH','SOL'];
let unlockedTier=0;
let hookSent=false;
let lastPlan={};
let railsSort={col:null,dir:'desc'};
let fundSort={col:null,dir:'desc'};

function escHtml(v){
  return String(v==null?'':v)
    .replace(/&/g,'&amp;')
    .replace(/</g,'&lt;')
    .replace(/>/g,'&gt;')
    .replace(/"/g,'&quot;')
    .replace(/'/g,'&#39;');
}

function fmtUsd(v){
  const n=Math.round(Number(v||0));
  return (n<0?'-$':'$')+Math.abs(n).toLocaleString();
}

function fmtUsd2(v){
  const n=Number(v||0);
  if(!Number.isFinite(n))return '$0.00';
  return (n<0?'-$':'$')+Math.abs(n).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2});
}

function fmtFeePct(v){
  const n=Number(v);
  if(!Number.isFinite(n)||n<=0)return '0%';
  if(n<0.1)return n.toFixed(3)+'%';
  return n.toFixed(2)+'%';
}

function fmtUserFeePct(v){
  const n=Number(v);
  if(!Number.isFinite(n)||n<=0)return '0.00%';
  if(n<0.1)return n.toFixed(3)+'%';
  return n.toFixed(2)+'%';
}

function fmtPrice(px){
  const n=Number(px);
  if(!Number.isFinite(n)||n<=0)return '--';
  if(n>=100)return '$'+n.toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2});
  if(n>=1)return '$'+n.toLocaleString(undefined,{minimumFractionDigits:3,maximumFractionDigits:3});
  return '$'+n.toFixed(4);
}

function fmtFundingApr(apr){
  const n=Number(apr);
  if(!Number.isFinite(n))return 'Live Rate';
  if(Math.abs(n)<0.05)return '0.0% APR (Neutral)';
  const side=n>0?'Short Earn':'Long Earn';
  return '+'+Math.abs(n).toLocaleString(undefined,{minimumFractionDigits:1,maximumFractionDigits:1})+'% APR ('+side+')';
}

function fundingEarnSide(apr){
  const n=Number(apr);
  if(!Number.isFinite(n)||Math.abs(n)<0.05)return 'Neutral';
  return n>0?'Short Earn':'Long Earn';
}

function fundingEarnClass(apr){
  const n=Number(apr);
  if(!Number.isFinite(n)||Math.abs(n)<0.05)return 'earn-flat';
  return n>0?'earn-short':'earn-long';
}

function fmtFunding1h(r1h){
  const n=Number(r1h);
  if(!Number.isFinite(n))return '--';
  return Math.abs(n).toFixed(4)+'%/hr';
}

function parseNonNeg(id,fallback){
  const el=document.getElementById(id);
  if(!el)return fallback;
  const raw=String(el.value==null?'':el.value).trim();
  if(raw==='')return 0;
  const n=Number(raw);
  return Number.isFinite(n)?Math.max(0,n):fallback;
}

function csvCell(v){
  const s=String(v==null?'':v);
  return /[",\r\n]/.test(s)?'"'+s.replace(/"/g,'""')+'"':s;
}

function toCsv(rows){
  return rows.map(function(r){return r.map(csvCell).join(',');}).join('\r\n')+'\r\n';
}

function triggerCsvDownload(filename,rows){
  const csv=toCsv(rows);
  const blob=new Blob([csv],{type:'text/csv;charset=utf-8;'});
  const url=URL.createObjectURL(blob);
  const a=document.createElement('a');
  a.href=url;
  a.download=filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(function(){URL.revokeObjectURL(url);},1500);
}

function saveState(){
  try{
    const st={
      cash:(document.getElementById('in-cash')||{}).value||'',
      card:(document.getElementById('in-card')||{}).value||'',
      vol:(document.getElementById('in-vol')||{}).value||'',
      cur_fee:(document.getElementById('in-cur-fee')||{}).value||''
    };
    localStorage.setItem(STATE_KEY,JSON.stringify(st));
  }catch(_){}
}

function restoreState(){
  try{
    const raw=localStorage.getItem(STATE_KEY);
    if(!raw)return;
    const st=JSON.parse(raw);
    if(!st||typeof st!=='object')return;
    if(st.cash!==undefined&&st.cash!=='')document.getElementById('in-cash').value=st.cash;
    if(st.card!==undefined&&st.card!=='')document.getElementById('in-card').value=st.card;
    if(st.vol!==undefined&&st.vol!=='')document.getElementById('in-vol').value=st.vol;
    if(st.cur_fee!==undefined&&st.cur_fee!=='')document.getElementById('in-cur-fee').value=st.cur_fee;
  }catch(_){}
}

function fireHookComplete(source,detail){
  if(hookSent)return;
  hookSent=true;
  try{
    if(typeof window.__postSpeciesEvent==='function'){
      const refCh=(typeof window.__getRefChannel==='function'&&window.__getRefChannel())||'';
      window.__postSpeciesEvent('hook_complete',refCh||source||'calculator_input',String(detail||''));
    }
  }catch(_){}
}

function pickHeroFunding(list){
  if(!list||!list.length)return {};
  const majors=list.filter(function(m){return PRIORITY_MAJORS.indexOf(String(m.coin||'').toUpperCase())!==-1;});
  if(majors.length){
    const posMaj=majors.filter(function(m){return Number(m.funding_apr_pct||0)>0;});
    if(posMaj.length){
      return posMaj.slice().sort(function(a,b){return Number(b.funding_apr_pct||0)-Number(a.funding_apr_pct||0);})[0];
    }
    return majors[0];
  }
  const modPos=list.filter(function(m){const a=Number(m.funding_apr_pct||0);return a>0&&a<=250;});
  if(modPos.length){
    return modPos.slice().sort(function(a,b){return Number(b.funding_apr_pct||0)-Number(a.funding_apr_pct||0);})[0];
  }
  const anyPos=list.filter(function(m){return Number(m.funding_apr_pct||0)>0;});
  if(anyPos.length){
    return anyPos.slice().sort(function(a,b){return Number(b.funding_apr_pct||0)-Number(a.funding_apr_pct||0);})[0];
  }
  return list[0];
}

function updateHeroKpis(){
  const aaveEl=document.getElementById('kpi-aave-val');
  if(aaveEl&&typeof LIVE_AAVE_APY==='number'&&Number.isFinite(LIVE_AAVE_APY)){
    aaveEl.textContent=LIVE_AAVE_APY.toFixed(4)+'%';
  }
  const lblEl=document.getElementById('kpi-hl-lbl');
  const valEl=document.getElementById('kpi-hl-val');
  const subEl=document.getElementById('kpi-hl-sub');
  if(HERO_FUND&&HERO_FUND.coin){
    const apr=Number(HERO_FUND.funding_apr_pct||0);
    if(lblEl)lblEl.textContent='Hyperliquid '+HERO_FUND.coin+' Funding';
    if(valEl)valEl.textContent=fmtFundingApr(apr);
    if(subEl)subEl.textContent=apr>0?'Paid hourly to shorts (longs pay shorts)':(apr<0?'Paid hourly to longs (shorts pay longs)':'Balanced rate · Floats hourly');
  }
}

function buildScenarioMatrix(plan){
  const cash=plan.idle_cash_usd||0;
  const card=plan.monthly_card_usd||0;
  const vol=plan.monthly_vol_usd||0;
  const aaveRate=plan.live_base_aave_apy_pct||3.2;
  const curFee=plan.current_fee_pct||0;
  const feeSpread=Math.max(0,(curFee-0.035)/100);

  const specs=[
    {name:'Conservative (50% Cash · 2% Card · 50% Vol)',cashShare:0.50,cardLift:0.01,volShare:0.50},
    {name:'Balanced (80% Cash · 3% Card · 80% Vol)',cashShare:0.80,cardLift:0.02,volShare:0.80},
    {name:'Full Switch (100% Cash · 3% Card · 100% Vol)',cashShare:1.00,cardLift:0.02,volShare:1.00}
  ];
  return specs.map(function(sp){
    const movedCash=cash*sp.cashShare;
    const yrYield=Math.max(0,movedCash*((aaveRate-0.01)/100));
    const yrCard=Math.max(0,card*12*sp.cardLift);
    const yrFee=Math.max(0,vol*sp.volShare*12*feeSpread);
    const yr1=yrYield+yrCard+yrFee;
    const yr3Yield=Math.max(0,movedCash*(Math.pow(1+aaveRate/100,3)-Math.pow(1+0.0001,3)));
    const yr5Yield=Math.max(0,movedCash*(Math.pow(1+aaveRate/100,5)-Math.pow(1+0.0001,5)));
    return {
      name:sp.name,
      monthly:yr1/12,
      year1:yr1,
      year3:yr3Yield+(yrCard+yrFee)*3,
      year5:yr5Yield+(yrCard+yrFee)*5
    };
  });
}

function renderSavingsLine(val,inputAmt,optimalNote){
  if(inputAmt<=0)return '+$0/yr';
  if(val<=0)return '+$0/yr <span class="mut">('+(optimalNote||'Already Optimal')+')</span>';
  return '<strong>+'+fmtUsd(val)+'/yr</strong> <span class="mut">(+'+fmtUsd(val/12)+'/mo)</span>';
}

window.__applyPreset=function(cash,card,vol,fee){
  document.getElementById('in-cash').value=String(cash);
  document.getElementById('in-card').value=String(card);
  document.getElementById('in-vol').value=String(vol);
  document.getElementById('in-cur-fee').value=String(fee);
  window.__calcYieldArb(true);
};

window.__calcYieldArb=function(fromUser){
  if(fromUser)saveState();
  const cash=parseNonNeg('in-cash',12000);
  const card=parseNonNeg('in-card',2800);
  const vol=parseNonNeg('in-vol',25000);
  const curFeePct=parseNonNeg('in-cur-fee',0.60);
  const aaveRate=(typeof LIVE_AAVE_APY==='number'&&Number.isFinite(LIVE_AAVE_APY)&&LIVE_AAVE_APY>0)?LIVE_AAVE_APY:3.2;

  const rawYieldGain=cash*((aaveRate-0.01)/100);
  const yieldGain=Math.max(0,rawYieldGain);
  const cardGain=Math.max(0,card*12*(0.03-0.01));
  const rawFeeGain=vol*12*((curFeePct-0.035)/100);
  const feeGain=Math.max(0,rawFeeGain);
  const total=yieldGain+cardGain+feeGain;
  const yield5yr=Math.max(0,cash*(Math.pow(1+aaveRate/100,5)-Math.pow(1+0.0001,5)));
  const total5yr=yield5yr+cardGain*5+feeGain*5;

  lastPlan={
    idle_cash_usd:cash,
    monthly_card_usd:card,
    monthly_vol_usd:vol,
    current_fee_pct:curFeePct,
    live_base_aave_apy_pct:aaveRate,
    annual_yield_gain_usd:yieldGain,
    annual_card_cashback_gain_usd:cardGain,
    annual_exchange_fee_saved_usd:feeGain,
    raw_fee_diff_usd:rawFeeGain,
    total_annual_edge_usd:total,
    monthly_total_edge_usd:total/12,
    five_year_yield_gain_usd:yield5yr,
    five_year_total_edge_usd:total5yr
  };

  const edgeEl=document.getElementById('arb-total-edge');
  if(edgeEl)edgeEl.textContent=fmtUsd(total)+'/yr';
  const moEl=document.getElementById('arb-monthly-edge');
  if(moEl)moEl.textContent=fmtUsd(total/12)+'/mo extra in your pocket';

  const bd=document.getElementById('arb-breakdown');
  if(bd){
    bd.innerHTML=
      '<div><strong>Idle Cash Yield Upgrade (Base Aave V3 '+aaveRate.toFixed(2)+'% vs 0.01% Bank):</strong> '+renderSavingsLine(rawYieldGain,cash,'Already Optimal')+'</div>'
      +'<div style="margin-top:4px"><strong>Card Cashback Upgrade (3% Self-Custody vs 1% Bank Card):</strong> '+renderSavingsLine(cardGain,card,'Already Optimal')+'</div>'
      +'<div style="margin-top:4px"><strong>Trading Fee Savings (Hyperliquid 0.035% vs '+fmtUserFeePct(curFeePct)+'):</strong> '+renderSavingsLine(rawFeeGain,vol,'Already Optimal')+'</div>'
      +'<div class="mut" style="margin-top:8px;padding-top:8px;border-top:1px solid var(--bd)"><strong>5-Year Compounded Impact:</strong> '+fmtUsd(total5yr)+' total ('+fmtUsd(total/12)+'/mo starting run-rate)</div>';
  }

  if(unlockedTier>=9)renderUnlockedPanel();
  if(fromUser)fireHookComplete('calculator_input','edge_usd='+Math.round(total));
};

function railRateSortVal(r){
  if(r.id==='aave-base-usdc')return typeof LIVE_AAVE_APY==='number'?LIVE_AAVE_APY:3.2;
  if(r.id==='hyperliquid-perp')return HERO_FUND&&HERO_FUND.funding_apr_pct!=null?Math.abs(Number(HERO_FUND.funding_apr_pct)):0;
  if(r.live_apy_pct!=null)return Number(r.live_apy_pct);
  return Number(r.cashback_pct||0);
}

function railRateDisplay(r){
  if(r.id==='aave-base-usdc'){
    return (typeof LIVE_AAVE_APY==='number'&&Number.isFinite(LIVE_AAVE_APY))?(LIVE_AAVE_APY.toFixed(2)+'% APY'):'Live Rate';
  }
  if(r.id==='hyperliquid-perp'){
    if(HERO_FUND&&HERO_FUND.coin){
      return '<strong>'+escHtml(HERO_FUND.coin)+'</strong> '+escHtml(fmtFundingApr(HERO_FUND.funding_apr_pct));
    }
    return 'Live Funding';
  }
  if(r.id==='us-big-bank-baseline')return '0.01% APY';
  if(r.cashback_pct>0)return 'Up to '+Number(r.cashback_pct).toFixed(0)+'% Back';
  return 'Spot / Margin';
}

function updateSortIndicators(prefix,state){
  document.querySelectorAll('[data-sort-ind^="'+prefix+':"]').forEach(function(el){
    const col=el.getAttribute('data-sort-ind').split(':')[1];
    if(state.col===col){
      el.textContent=state.dir==='asc'?'▲':'▼';
    }else{
      el.textContent='⇅';
    }
  });
}

function renderRailsTable(){
  const tb=document.getElementById('arb-table');
  if(!tb)return;
  const rows=RAILS.slice();
  if(railsSort.col){
    const mult=railsSort.dir==='asc'?1:-1;
    rows.sort(function(a,b){
      if(railsSort.col==='venue')return a.venue.localeCompare(b.venue)*mult;
      if(railsSort.col==='rate')return (railRateSortVal(a)-railRateSortVal(b))*mult;
      if(railsSort.col==='fee')return (Number(a.fee_pct||0)-Number(b.fee_pct||0))*mult;
      if(railsSort.col==='cashback')return (Number(a.cashback_pct||0)-Number(b.cashback_pct||0))*mult;
      return 0;
    });
  }
  updateSortIndicators('rails',railsSort);
  tb.innerHTML=rows.map(function(r){
    const cbTxt=Number(r.cashback_pct||0)>0?(Number(r.cashback_pct).toFixed(0)+'%'):'—';
    return '<tr>'
      +'<td><strong>'+escHtml(r.venue)+'</strong><div class="mut">'+escHtml(r.payout_rail)+'</div></td>'
      +'<td>'+railRateDisplay(r)+'</td>'
      +'<td>'+escHtml(fmtFeePct(r.fee_pct))+'</td>'
      +'<td>'+escHtml(cbTxt)+'</td>'
      +'<td><a class="btn sec sm" href="'+escHtml(r.public_url)+'" target="_blank" rel="noopener" onclick="window.__trackClick(\''+escHtml(r.id)+'\')">'+escHtml(r.cta)+'</a></td>'
      +'</tr>';
  }).join('');
}

function renderFundingTable(){
  const fb=document.getElementById('fund-table');
  const lockBanner=document.getElementById('fund-lock-banner');
  const countBadge=document.getElementById('fund-count-lbl');
  if(!fb)return;

  if(countBadge){
    countBadge.textContent=FUNDING.length?(FUNDING.length+' live markets'):'Live feed';
  }

  if(!FUNDING.length){
    fb.innerHTML='<tr><td colspan="4" class="mut">Live Hyperliquid funding rates refresh automatically. Click Refresh Live Rates to fetch now.</td></tr>';
    if(lockBanner)lockBanner.style.display='none';
    return;
  }

  const fullUnlocked=unlockedTier>=19;
  const visibleSlice=fullUnlocked?FUNDING.slice():FUNDING.slice(0,FREE_FUNDING_LIMIT);
  const lockedCount=Math.max(0,FUNDING.length-visibleSlice.length);

  if(fundSort.col){
    const mult=fundSort.dir==='asc'?1:-1;
    visibleSlice.sort(function(a,b){
      if(fundSort.col==='coin')return String(a.coin||'').localeCompare(String(b.coin||''))*mult;
      if(fundSort.col==='mark_px')return (Number(a.mark_px||0)-Number(b.mark_px||0))*mult;
      if(fundSort.col==='funding_1h_pct')return (Math.abs(Number(a.funding_1h_pct||0))-Math.abs(Number(b.funding_1h_pct||0)))*mult;
      if(fundSort.col==='funding_apr_pct')return (Math.abs(Number(a.funding_apr_pct||0))-Math.abs(Number(b.funding_apr_pct||0)))*mult;
      return 0;
    });
  }
  updateSortIndicators('fund',fundSort);

  let html=visibleSlice.map(function(f){
    const cls=fundingEarnClass(f.funding_apr_pct);
    return '<tr>'
      +'<td><strong>'+escHtml(f.coin)+'</strong></td>'
      +'<td>'+escHtml(fmtPrice(f.mark_px))+'</td>'
      +'<td>'+escHtml(fmtFunding1h(f.funding_1h_pct))+'</td>'
      +'<td><span class="earn-pill '+cls+'">'+escHtml(fmtFundingApr(f.funding_apr_pct))+'</span></td>'
      +'</tr>';
  }).join('');

  if(!fullUnlocked&&lockedCount>0){
    const previewRows=Math.min(3,lockedCount);
    for(let i=0;i<previewRows;i++){
      const rankNum=FREE_FUNDING_LIMIT+i+1;
      html+='<tr class="locked-row" style="cursor:pointer" onclick="window.__openCheckout(19)">'
        +'<td><strong>Market #'+rankNum+' (Pro)</strong></td>'
        +'<td><span class="blur-val">$14.82</span></td>'
        +'<td><span class="blur-val">0.0420%/hr</span></td>'
        +'<td><span class="pill" style="background:var(--surf);color:var(--mut)">Unlock Full Rates ($19)</span></td>'
        +'</tr>';
    }
  }
  fb.innerHTML=html;

  if(lockBanner){
    if(fullUnlocked){
      lockBanner.style.display='block';
      lockBanner.innerHTML='<span class="ok-badge">Full Rates Pack Unlocked</span> '
        +'<span class="mut">Showing all '+FUNDING.length+' live Hyperliquid funding markets. Sort any column or export to CSV.</span>';
    }else if(lockedCount>0){
      lockBanner.style.display='block';
      lockBanner.innerHTML='<div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">'
        +'<div class="mut">Showing Top '+visibleSlice.length+' free. <strong>'+lockedCount+' more live markets (#'+(visibleSlice.length+1)+'–#'+FUNDING.length+')</strong> are unlocked in the Full Rates Pack.</div>'
        +'<button type="button" class="btn sm no-print" onclick="window.__openCheckout(19)">Unlock All '+FUNDING.length+' Live Markets ($19)</button>'
        +'</div>';
    }else{
      lockBanner.style.display='block';
      lockBanner.innerHTML='<div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">'
        +'<div class="mut">Want all 16+ live Hyperliquid funding markets + spreadsheet CSV export?</div>'
        +'<button type="button" class="btn sec sm no-print" onclick="window.__openCheckout(19)">Full Rates Pack ($19)</button>'
        +'</div>';
    }
  }
}

window.__sortRails=function(col){
  if(railsSort.col===col){
    railsSort.dir=railsSort.dir==='desc'?'asc':'desc';
  }else{
    railsSort.col=col;
    railsSort.dir=col==='venue'||col==='fee'?'asc':'desc';
  }
  renderRailsTable();
  fireHookComplete('table_sort','rails:'+col);
};

window.__sortFunding=function(col){
  if(fundSort.col===col){
    fundSort.dir=fundSort.dir==='desc'?'asc':'desc';
  }else{
    fundSort.col=col;
    fundSort.dir=col==='coin'?'asc':'desc';
  }
  renderFundingTable();
  fireHookComplete('table_sort','funding:'+col);
};

window.__refreshLiveRates=async function(){
  const st=document.getElementById('fund-refresh-status');
  if(st)st.textContent='Refreshing live Aave V3 and Hyperliquid rates...';
  try{
    const r=await fetch('/api/species/live-data/yield-card-arb');
    const d=await r.json();
    if(d&&d.ok){
      const apy=d.aave_v3_base&&Number(d.aave_v3_base.supply_apy_pct);
      if(Number.isFinite(apy)&&apy>0)LIVE_AAVE_APY=apy;
      const incoming=Array.isArray(d.hyperliquid_funding)?d.hyperliquid_funding:[];
      if(incoming.length){
        const byCoin={};
        FUNDING.forEach(function(m){if(m&&m.coin)byCoin[String(m.coin).toUpperCase()]=m;});
        const nextList=[];
        const seen={};
        incoming.forEach(function(m){
          if(!m||!m.coin)return;
          const k=String(m.coin).toUpperCase();
          byCoin[k]={
            coin:String(m.coin),
            mark_px:Number(m.mark_px||0),
            funding_1h_pct:Number(m.funding_1h_pct||0),
            funding_apr_pct:Number(m.funding_apr_pct||0)
          };
        });
        PRIORITY_MAJORS.forEach(function(k){if(byCoin[k]&&!seen[k]){nextList.push(byCoin[k]);seen[k]=true;}});
        incoming.forEach(function(m){
          const k=String(m.coin||'').toUpperCase();
          if(k&&byCoin[k]&&!seen[k]){nextList.push(byCoin[k]);seen[k]=true;}
        });
        Object.keys(byCoin).forEach(function(k){if(!seen[k]){nextList.push(byCoin[k]);seen[k]=true;}});
        FUNDING=nextList;
        HERO_FUND=pickHeroFunding(FUNDING);
      }
      updateHeroKpis();
      renderRailsTable();
      renderFundingTable();
      window.__calcYieldArb(false);
      if(st)st.textContent='Updated live rates at '+new Date().toLocaleTimeString()+'.';
    }else if(st){
      st.textContent='Live feed temporarily unavailable — showing latest cached snapshot.';
    }
  }catch(_){
    if(st)st.textContent='Network busy — showing latest cached snapshot.';
  }
  fireHookComplete('refresh_rates','live_refresh');
};

function buildPersonalSwitchCsvRows(){
  const p=lastPlan;
  const aaveRate=Number(p.live_base_aave_apy_pct||3.2);
  const feeOptimal=Number(p.raw_fee_diff_usd||0)<=0;
  const feeStep=feeOptimal
    ?'Your current '+fmtUserFeePct(p.current_fee_pct)+' fee is already at or below 0.035% — keep your existing venue'
    :'Route active trading volume to Hyperliquid directly via official app.hyperliquid.xyz; use Post-Only maker orders for 0.01% fees';
  return [
    ['Section','Item','Your_Input_USD','Current_Rate','Target_Venue','Target_Rate','Monthly_Gain_USD','Annual_Gain_USD','Five_Year_Gain_USD','Action_Step','Official_URL'],
    ['Summary','Idle Cash Yield Upgrade',Number(p.idle_cash_usd||0).toFixed(2),'0.01% Bank APY','Aave V3 (Base USDC)',aaveRate.toFixed(2)+'% Live APY',(p.annual_yield_gain_usd/12).toFixed(2),p.annual_yield_gain_usd.toFixed(2),p.five_year_yield_gain_usd.toFixed(2),'Keep 1-2 months of bills in checking; deposit idle USDC directly from your own wallet on official app.aave.com','https://app.aave.com/?marketName=proto_base_v3'],
    ['Summary','Card & Travel Cashback Upgrade',Number(p.monthly_card_usd||0).toFixed(2),'1.00% Bank Card','Gnosis Pay / Coinbase Card','3.00% Cashback (0% FX)',(p.annual_card_cashback_gain_usd/12).toFixed(2),p.annual_card_cashback_gain_usd.toFixed(2),(p.annual_card_cashback_gain_usd*5).toFixed(2),'Switch recurring monthly & international card spend to a zero-FX 2%-3% cashback card','https://gnosispay.com/'],
    ['Summary','Exchange Trading Fee Savings',Number(p.monthly_vol_usd||0).toFixed(2),fmtUserFeePct(p.current_fee_pct)+' Taker Fee','Hyperliquid Exchange','0.035% Taker (0.01% Maker)',(p.annual_exchange_fee_saved_usd/12).toFixed(2),p.annual_exchange_fee_saved_usd.toFixed(2),(p.annual_exchange_fee_saved_usd*5).toFixed(2),feeStep,'https://app.hyperliquid.xyz/'],
    ['Total','Combined Personal Savings Edge','','Current Setup','Optimized 3-Rail Setup','Combined',(p.total_annual_edge_usd/12).toFixed(2),p.total_annual_edge_usd.toFixed(2),p.five_year_total_edge_usd.toFixed(2),'Complete Steps 1-5 below; always test with a small transfer first and stay in self-custody',''],
    ['Checklist','Step 1: Separate Emergency Buffer',Number(p.idle_cash_usd||0).toFixed(2),'0.01%','Your Current Bank','Keep 1-2 mo bills','0.00','0.00','0.00','Confirm how much cash sits idle beyond 60 days of expenses before moving anything','https://www.fdic.gov/resources/bankers/national-rates/'],
    ['Checklist','Step 2: Move Idle Cash to Base Aave V3',Number(p.idle_cash_usd||0).toFixed(2),'0.01%','Aave V3 (Base USDC)',aaveRate.toFixed(2)+'% APY',(p.annual_yield_gain_usd/12).toFixed(2),p.annual_yield_gain_usd.toFixed(2),p.five_year_yield_gain_usd.toFixed(2),'Open official app.aave.com, select Base market, deposit USDC from your own wallet, start with a $20 test deposit','https://app.aave.com/?marketName=proto_base_v3'],
    ['Checklist','Step 3: Upgrade Everyday & Travel Card',Number(p.monthly_card_usd||0).toFixed(2),'1.00%','Gnosis Pay / Coinbase Card','2.00%-3.00% Cashback',(p.annual_card_cashback_gain_usd/12).toFixed(2),p.annual_card_cashback_gain_usd.toFixed(2),(p.annual_card_cashback_gain_usd*5).toFixed(2),'Verify country availability, check foreign FX fees, and move your top 3 recurring monthly bills','https://gnosispay.com/'],
    ['Checklist','Step 4: Lower Exchange Trading Fees',Number(p.monthly_vol_usd||0).toFixed(2),fmtUserFeePct(p.current_fee_pct),'Hyperliquid Exchange','0.035% Taker',(p.annual_exchange_fee_saved_usd/12).toFixed(2),p.annual_exchange_fee_saved_usd.toFixed(2),(p.annual_exchange_fee_saved_usd*5).toFixed(2),feeStep,'https://app.hyperliquid.xyz/'],
    ['Checklist','Step 5: Quarterly 5-Minute Rate Check','','','All 3 Rails','Quarterly Review','0.00','0.00','0.00','Re-check Base Aave V3 APY, card cashback caps, and live funding rates once every 90 days','']
  ];
}

function buildLiveRatesCsvRows(){
  const rows=[
    ['Rank','Market','Current_Price_USD','Hourly_Funding_Pct','Annualized_APR_Pct','Earn_Side','Consumer_Explanation']
  ];
  FUNDING.forEach(function(f,idx){
    const apr=Number(f.funding_apr_pct||0);
    const absApr=Math.abs(apr).toFixed(1);
    const side=fundingEarnSide(apr);
    const exp=apr>0
      ?'Shorts earn +'+absApr+'% APR (Longs pay Shorts; rate floats hourly)'
      :(apr<0?'Longs earn +'+absApr+'% APR (Shorts pay Longs; rate floats hourly)':'Balanced funding rate (floats hourly)');
    rows.push([
      String(idx+1),
      String(f.coin||''),
      Number(f.mark_px||0).toFixed(4),
      Math.abs(Number(f.funding_1h_pct||0)).toFixed(4),
      absApr,
      side,
      exp
    ]);
  });
  return rows;
}

window.__downloadSwitchKit=function(){
  if(unlockedTier<9){window.__openCheckout(9);return;}
  triggerCsvDownload('personal-yield-switch-plan.csv',buildPersonalSwitchCsvRows());
  const st=document.getElementById('arb-action-status');
  if(st)st.textContent='Downloaded personal-yield-switch-plan.csv (opens cleanly in Excel, Apple Numbers, or Google Sheets).';
};

window.__downloadRatesCsv=function(){
  if(unlockedTier<19){window.__openCheckout(19);return;}
  triggerCsvDownload('hyperliquid-live-funding-rates.csv',buildLiveRatesCsvRows());
  const st=document.getElementById('arb-action-status');
  if(st)st.textContent='Downloaded hyperliquid-live-funding-rates.csv with all '+FUNDING.length+' live markets.';
};

window.__openPrintableWorkbook=function(){
  if(unlockedTier<49){window.__openCheckout(49);return;}
  const p=lastPlan;
  const scenarios=buildScenarioMatrix(p);
  const feeOptimal=Number(p.raw_fee_diff_usd||0)<=0;
  const scenRows=scenarios.map(function(s){
    return '<tr><td><strong>'+escHtml(s.name)+'</strong></td><td>'+escHtml(fmtUsd(s.monthly))+'/mo</td><td><strong>'+escHtml(fmtUsd(s.year1))+'</strong></td><td>'+escHtml(fmtUsd(s.year3))+'</td><td><strong>'+escHtml(fmtUsd(s.year5))+'</strong></td></tr>';
  }).join('');
  const fundRows=FUNDING.map(function(f,i){
    return '<tr><td>'+(i+1)+'</td><td><strong>'+escHtml(f.coin)+'</strong></td><td>'+escHtml(fmtPrice(f.mark_px))+'</td><td>'+escHtml(fmtFunding1h(f.funding_1h_pct))+'</td><td>'+escHtml(fmtFundingApr(f.funding_apr_pct))+'</td></tr>';
  }).join('');
  const docHtml='<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Personal Yield &amp; Fee Switching Workbook</title>'
    +'<style>body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#10110F;max-width:860px;margin:24px auto;padding:0 18px;line-height:1.5}'
    +'h1{font-size:24px;margin:0 0 6px}h2{font-size:17px;margin:22px 0 8px;border-bottom:1px solid #E2E2DC;padding-bottom:4px}'
    +'.meta{color:#5C5E58;font-size:13px;margin-bottom:16px}.kpis{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:12px 0}'
    +'.kpi{background:#F3F3EF;border:1px solid #E2E2DC;border-radius:8px;padding:10px 12px}.kpi b{display:block;font-size:19px}'
    +'table{width:100%;border-collapse:collapse;font-size:13px;margin-top:8px}th,td{text-align:left;padding:7px 8px;border-bottom:1px solid #E2E2DC}'
    +'th{font-size:11px;text-transform:uppercase;color:#5C5E58}.btn{background:#118453;color:#fff;border:0;padding:8px 14px;border-radius:8px;font-weight:700;cursor:pointer}'
    +'@media print{.no-print{display:none!important}}</style></head><body>'
    +'<div style="display:flex;justify-content:space-between;align-items:center;gap:12px">'
    +'<div><h1>Personal Yield &amp; Fee Switching Workbook</h1><div class="meta">Generated '+escHtml(new Date().toLocaleString())+' · Live Base Aave V3 APY: '+Number(p.live_base_aave_apy_pct||3.2).toFixed(2)+'%</div></div>'
    +'<button class="btn no-print" onclick="window.print()">Print / Save PDF</button></div>'
    +'<div class="kpis">'
    +'<div class="kpi"><span>Idle Cash Input</span><b>'+escHtml(fmtUsd(p.idle_cash_usd))+'</b></div>'
    +'<div class="kpi"><span>Annual Savings Edge</span><b>'+escHtml(fmtUsd(p.total_annual_edge_usd))+'/yr</b></div>'
    +'<div class="kpi"><span>5-Year Compounded Edge</span><b>'+escHtml(fmtUsd(p.five_year_total_edge_usd))+'</b></div>'
    +'</div>'
    +'<h2>1. Multi-Scenario Savings Planner</h2>'
    +'<table><thead><tr><th>Allocation Scenario</th><th>Monthly Gain</th><th>Year 1</th><th>3-Year Total</th><th>5-Year Compounded</th></tr></thead><tbody>'+scenRows+'</tbody></table>'
    +'<h2>2. Safe Self-Custody Switching Checklist</h2>'
    +'<ol>'
    +'<li><strong>Idle Cash ('+escHtml(fmtUsd(p.idle_cash_usd))+'):</strong> Keep 1–2 months of bills in checking. Connect your own wallet directly at <code>app.aave.com</code> (Base USDC) and test with a small deposit first. Projected gain: <strong>'+escHtml(fmtUsd(p.annual_yield_gain_usd))+'/yr</strong>.</li>'
    +'<li><strong>Monthly Card Spend ('+escHtml(fmtUsd(p.monthly_card_usd))+'/mo):</strong> Compare zero-FX 2%–3% cashback cards (Gnosis Pay / Coinbase Card) and move top recurring spend. Projected gain: <strong>'+escHtml(fmtUsd(p.annual_card_cashback_gain_usd))+'/yr</strong>.</li>'
    +'<li><strong>Monthly Trading Volume ('+escHtml(fmtUsd(p.monthly_vol_usd))+'/mo @ '+escHtml(fmtUserFeePct(p.current_fee_pct))+'):</strong> '+(feeOptimal?'Your current fee is already at or below 0.035% — already optimal!':'Move volume to Hyperliquid (0.035% taker / 0.01% maker) directly at <code>app.hyperliquid.xyz</code>. Projected savings: <strong>'+escHtml(fmtUsd(p.annual_exchange_fee_saved_usd))+'/yr</strong>.')+'</li>'
    +'</ol>'
    +'<h2>3. Live Hyperliquid Funding Rate Sheet ('+FUNDING.length+' Markets)</h2>'
    +'<p class="meta">Short Earn = longs pay shorts hourly. Long Earn = shorts pay longs hourly. Funding rates float every hour.</p>'
    +'<table><thead><tr><th>#</th><th>Market</th><th>Current Price</th><th>1h Rate</th><th>Annualized APR &amp; Earn Side</th></tr></thead><tbody>'+fundRows+'</tbody></table>'
    +'<'+'/body><'+'/html>';
  const w=window.open('','_blank');
  if(w&&w.document){
    w.document.open();
    w.document.write(docHtml);
    w.document.close();
  }else{
    const wb=document.getElementById('arb-workbook-panel');
    if(wb)wb.scrollIntoView({behavior:'smooth'});
    window.print();
  }
};

function renderUnlockedPanel(){
  const box=document.getElementById('arb-pro-box');
  const wb=document.getElementById('arb-workbook-panel');
  const p=lastPlan;
  const feeOptimal=Number(p.raw_fee_diff_usd||0)<=0;

  if(box&&unlockedTier>=9){
    const tierLbl=unlockedTier>=49?'Complete Workbook ($49)':(unlockedTier>=19?'Full Rates Pack ($19)':'Personal Switch Kit ($9)');
    box.innerHTML=
      '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">'
      +'<strong>'+escHtml(tierLbl)+' Unlocked</strong>'
      +'<span class="ok-badge">Ready for Instant Download</span>'
      +'</div>'
      +'<div class="guide-step"><strong>Step 1 · Cash Yield (+'+escHtml(fmtUsd(p.annual_yield_gain_usd))+'/yr):</strong> Keep 1–2 months of bills in your bank. Move idle USDC directly on official <a href="https://app.aave.com/?marketName=proto_base_v3" target="_blank" rel="noopener">app.aave.com</a> using your own wallet (test with $20 first).</div>'
      +'<div class="guide-step"><strong>Step 2 · Card Cashback (+'+escHtml(fmtUsd(p.annual_card_cashback_gain_usd))+'/yr):</strong> Shift '+escHtml(fmtUsd(p.monthly_card_usd))+'/mo in everyday &amp; travel spend from a 1% bank card to a 2%–3% zero-FX cashback card.</div>'
      +'<div class="guide-step"><strong>Step 3 · Trading Fees ('+(feeOptimal?'Already Optimal':'+'+escHtml(fmtUsd(p.annual_exchange_fee_saved_usd))+'/yr')+'):</strong> '+(feeOptimal?'Your current '+escHtml(fmtUserFeePct(p.current_fee_pct))+' fee already beats 0.035% — no exchange switch needed.':'Route '+escHtml(fmtUsd(p.monthly_vol_usd))+'/mo volume to official <a href="https://app.hyperliquid.xyz/" target="_blank" rel="noopener">app.hyperliquid.xyz</a> (0.035% taker / 0.01% maker).')+'</div>'
      +'<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px" class="no-print">'
      +'<button type="button" class="btn sm" onclick="window.__downloadSwitchKit()">Download Your CSV Switch Plan</button>'
      +(unlockedTier>=19
        ?'<button type="button" class="btn sec sm" onclick="window.__downloadRatesCsv()">Download Live Rates (.csv)</button>'
        :'<button type="button" class="btn sec sm" onclick="window.__openCheckout(19)">Upgrade: All Live Rates ($19)</button>')
      +(unlockedTier>=49
        ?'<button type="button" class="btn sec sm" onclick="window.__openPrintableWorkbook()">Open Printable Yield Workbook</button>'
        :'<button type="button" class="btn sec sm" onclick="window.__openCheckout(49)">Upgrade: Printable Workbook ($49)</button>')
      +'</div>';
  }

  if(wb){
    if(unlockedTier>=49){
      const scenarios=buildScenarioMatrix(p);
      wb.style.display='block';
      wb.innerHTML=
        '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px">'
        +'<h3 style="margin:0">Complete Personal Yield Workbook — Multi-Scenario Planner</h3>'
        +'<button type="button" class="btn sm no-print" onclick="window.__openPrintableWorkbook()">Print / Save PDF Workbook</button>'
        +'</div>'
        +'<p class="mut" style="margin:0 0 10px">Built from your exact balances ('+escHtml(fmtUsd(p.idle_cash_usd))+' cash · '+escHtml(fmtUsd(p.monthly_card_usd))+'/mo card · '+escHtml(fmtUsd(p.monthly_vol_usd))+'/mo trading) and live Base Aave V3 '+Number(p.live_base_aave_apy_pct||3.2).toFixed(2)+'% APY.</p>'
        +'<div style="overflow:auto"><table><thead><tr>'
        +'<th>Scenario</th><th>Monthly Gain</th><th>Year 1</th><th>3-Year Total</th><th>5-Year Compounded</th>'
        +'</tr></thead><tbody>'
        +scenarios.map(function(s){
          return '<tr><td><strong>'+escHtml(s.name)+'</strong></td><td>'+escHtml(fmtUsd(s.monthly))+'/mo</td><td><strong>'+escHtml(fmtUsd(s.year1))+'</strong></td><td>'+escHtml(fmtUsd(s.year3))+'</td><td><strong>'+escHtml(fmtUsd(s.year5))+'</strong></td></tr>';
        }).join('')
        +'</tbody></table></div>';
    }else{
      wb.style.display='none';
    }
  }
}

function syncTierUi(){
  const btnPlan=document.getElementById('btn-download-plan');
  const btnRates=document.getElementById('btn-rates-pack');
  const btnWb=document.getElementById('btn-workbook');
  if(btnPlan){
    btnPlan.textContent=unlockedTier>=9?'Download Your CSV Switch Plan':'Get Personal CSV Switch Plan ($9)';
  }
  if(btnRates){
    btnRates.textContent=unlockedTier>=19?'Download Live Rates (.csv)':'Unlock All Live Rates ($19)';
  }
  if(btnWb){
    btnWb.textContent=unlockedTier>=49?'Open Printable Yield Workbook':'Complete Yield Workbook ($49)';
  }
  renderFundingTable();
  if(unlockedTier>=9)renderUnlockedPanel();
}

window.__shareYieldArb=function(channel){
  const edge=fmtUsd(lastPlan.total_annual_edge_usd||0);
  const aaveRate=Number(lastPlan.live_base_aave_apy_pct||3.2).toFixed(2);
  const msg='I just calculated '+edge+'/yr I was leaving on the table across bank savings ('+aaveRate+'% live Base USDC), cashback cards & exchange fees:';
  if(typeof window.__shareViral==='function'){
    window.__shareViral(channel,msg,'arb-share-status');
  }
  fireHookComplete('share_'+channel,'edge_usd='+Math.round(lastPlan.total_annual_edge_usd||0));
};

window.__onSpeciesUnlocked=function(rec){
  const tier=Number((rec&&rec.tier_usd)||0)||(rec&&rec.unlock_token?9:0);
  if(tier>unlockedTier)unlockedTier=tier;
  syncTierUi();
};

restoreState();
updateHeroKpis();
renderRailsTable();
renderFundingTable();
window.__calcYieldArb(false);
})();"""


def render_yield_card_arb(live_bundle: Mapping[str, Any] | None = None, *, lang: str = "en") -> str:
    aave = (live_bundle or {}).get("aave_feed") or {}
    funding_feed = (live_bundle or {}).get("funding_feed") or {}

    aave_apy = _safe_float(aave.get("supply_apy_pct"))
    aave_apy_display = f"{aave_apy:.4f}%" if aave_apy is not None else "Live Rate"

    all_funding = _merge_funding_markets(funding_feed)
    hero_fund = _pick_hero_funding_market(all_funding)
    hero_coin = str(hero_fund.get("coin") or "").strip()
    hero_apr = _safe_float(hero_fund.get("funding_apr_pct"))
    hero_fund_display, hero_fund_sub = _format_funding_apr_consumer(hero_apr)
    hero_fund_label = f"Hyperliquid {hero_coin} Funding" if hero_coin else "Live Hyperliquid Funding"

    rails_payload: List[Dict[str, Any]] = []
    for r in PUBLIC_CONSUMER_RAILS:
        item = dict(r)
        if item["id"] == "aave-base-usdc":
            item["live_apy_pct"] = aave_apy
        elif item["id"] == "hyperliquid-perp":
            item["live_apy_pct"] = hero_apr
            item["hero_coin"] = hero_coin
        elif item["id"] == "us-big-bank-baseline":
            item["live_apy_pct"] = 0.01
        else:
            item["live_apy_pct"] = None
        rails_payload.append(item)

    body_html = (
        "<div class='kpi-row'>"
        "<div class='kpi'><div class='lbl'>Live Base Aave V3 USDC</div>"
        f"<div class='val' id='kpi-aave-val'>{html_lib.escape(aave_apy_display)}</div>"
        "<div class='mut'>Live Base USDC savings yield</div></div>"
        f"<div class='kpi'><div class='lbl' id='kpi-hl-lbl'>{html_lib.escape(hero_fund_label)}</div>"
        f"<div class='val' id='kpi-hl-val'>{html_lib.escape(hero_fund_display)}</div>"
        f"<div class='mut' id='kpi-hl-sub'>{html_lib.escape(hero_fund_sub)}</div></div>"
        "<div class='kpi'><div class='lbl'>Annual Yield + Fee Edge</div>"
        "<div class='val' id='arb-total-edge' style='color:var(--acc)'>$0/yr</div>"
        "<div class='mut' id='arb-monthly-edge'>$0/mo extra in your pocket</div></div>"
        "</div>"
        "<div class='grid2'>"
        "<div class='panel'>"
        "<h3>1. Enter Your Personal Cash &amp; Trading Profile</h3>"
        "<div class='preset-bar no-print'>"
        "<span class='mut' style='align-self:center;font-size:12px'>Quick fill:</span>"
        "<button type='button' class='preset-chip' onclick='window.__applyPreset(12000,2800,25000,0.60)'>Balanced ($12k)</button>"
        "<button type='button' class='preset-chip' onclick='window.__applyPreset(50000,3500,5000,0.40)'>Cash Saver ($50k)</button>"
        "<button type='button' class='preset-chip' onclick='window.__applyPreset(25000,4000,100000,0.60)'>Active Trader ($100k/mo)</button>"
        "</div>"
        "<label class='fld' for='in-cash'>Idle Cash / Stablecoins Sitting in Bank ($)</label>"
        "<input id='in-cash' type='number' min='0' max='5000000' value='12000' oninput='window.__calcYieldArb(true)' onchange='window.__calcYieldArb(true)'>"
        "<label class='fld' for='in-card'>Monthly Card &amp; Travel Spend ($)</label>"
        "<input id='in-card' type='number' min='0' max='200000' value='2800' oninput='window.__calcYieldArb(true)' onchange='window.__calcYieldArb(true)'>"
        "<label class='fld' for='in-vol'>Monthly Crypto Trading Volume ($)</label>"
        "<input id='in-vol' type='number' min='0' max='50000000' value='25000' oninput='window.__calcYieldArb(true)' onchange='window.__calcYieldArb(true)'>"
        "<label class='fld' for='in-cur-fee'>Your Current Exchange Taker Fee (%)</label>"
        "<input id='in-cur-fee' type='number' step='0.01' min='0' max='5.0' value='0.60' oninput='window.__calcYieldArb(true)' onchange='window.__calcYieldArb(true)'>"
        "<div class='surf' style='margin-top:12px' id='arb-breakdown'></div>"
        "<div style='display:flex;gap:8px;flex-wrap:wrap;margin-top:12px' class='no-print'>"
        "<button type='button' id='btn-download-plan' class='btn sm' onclick='window.__downloadSwitchKit()'>Get Personal CSV Switch Plan ($9)</button>"
        "<button type='button' id='btn-rates-pack' class='btn sec sm' onclick='window.__downloadRatesCsv()'>Unlock All Live Rates ($19)</button>"
        "<button type='button' id='btn-workbook' class='btn sec sm' onclick='window.__openPrintableWorkbook()'>Complete Yield Workbook ($49)</button>"
        "</div>"
        "<div id='arb-action-status' class='mut' style='margin-top:8px'></div>"
        "<div style='display:flex;gap:6px;flex-wrap:wrap;margin-top:10px;padding-top:10px;border-top:1px solid var(--bd)' class='no-print'>"
        "<button type='button' class='btn sec sm' id='arb-share-x' onclick='window.__shareYieldArb(\"x\")'>Share on X</button>"
        "<button type='button' class='btn sec sm' id='arb-share-tg' onclick='window.__shareYieldArb(\"tg\")'>Share on Telegram</button>"
        "<button type='button' class='btn sec sm' id='arb-share-copy' onclick='window.__shareYieldArb(\"copy\")'>Copy Share Link</button>"
        "</div>"
        "<div id='arb-share-status' class='mut' style='margin-top:6px'></div>"
        "</div>"
        "<div class='panel'>"
        "<h3>2. Live Savings, Exchange &amp; Card Comparator</h3>"
        "<div style='overflow:auto'><table><thead><tr>"
        "<th class='sortable' onclick='window.__sortRails(\"venue\")'>Provider<span class='sort-ind' data-sort-ind='rails:venue'>⇅</span></th>"
        "<th class='sortable' onclick='window.__sortRails(\"rate\")'>Live Rate / Yield<span class='sort-ind' data-sort-ind='rails:rate'>⇅</span></th>"
        "<th class='sortable' onclick='window.__sortRails(\"fee\")'>Fee (%)<span class='sort-ind' data-sort-ind='rails:fee'>⇅</span></th>"
        "<th class='sortable' onclick='window.__sortRails(\"cashback\")'>Cashback<span class='sort-ind' data-sort-ind='rails:cashback'>⇅</span></th>"
        "<th>Action</th>"
        "</tr></thead><tbody id='arb-table'></tbody></table></div>"
        "<div style='display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-top:18px;margin-bottom:8px'>"
        "<h3 style='margin:0'>Live Hyperliquid Funding &amp; Yield Comparator <span class='mut' id='fund-count-lbl' style='font-weight:500'></span></h3>"
        "<button type='button' class='btn sec sm no-print' onclick='window.__refreshLiveRates()'>Refresh Live Rates</button>"
        "</div>"
        "<div class='explain-box'>"
        "<strong>How funding works:</strong> Perpetual markets pay an hourly rate between buyers (Longs) and sellers (Shorts). "
        "<strong>Short Earn</strong> means Shorts collect that annualized rate (Longs pay Shorts); "
        "<strong>Long Earn</strong> means Longs collect it (Shorts pay Longs). Rates float every hour."
        "</div>"
        "<div id='fund-refresh-status' class='mut' style='margin-bottom:6px'></div>"
        "<div style='overflow:auto'><table><thead><tr>"
        "<th class='sortable' onclick='window.__sortFunding(\"coin\")'>Market<span class='sort-ind' data-sort-ind='fund:coin'>⇅</span></th>"
        "<th class='sortable' onclick='window.__sortFunding(\"mark_px\")'>Current Price<span class='sort-ind' data-sort-ind='fund:mark_px'>⇅</span></th>"
        "<th class='sortable' onclick='window.__sortFunding(\"funding_1h_pct\")'>1h Rate<span class='sort-ind' data-sort-ind='fund:funding_1h_pct'>⇅</span></th>"
        "<th class='sortable' onclick='window.__sortFunding(\"funding_apr_pct\")'>Annualized APR &amp; Earn Side<span class='sort-ind' data-sort-ind='fund:funding_apr_pct'>⇅</span></th>"
        "</tr></thead><tbody id='fund-table'></tbody></table></div>"
        "<div id='fund-lock-banner' class='surf' style='margin-top:10px;display:none'></div>"
        "<div id='arb-pro-box' class='lock-box'>"
        "<strong>One-Time Switching Packs (No Subscriptions · Self-Custody Safe):</strong>"
        "<ul style='margin:8px 0 0;padding-left:18px;font-size:13px'>"
        "<li><strong>$9 Personal Switch Kit:</strong> Downloadable spreadsheet (.csv) action plan with your exact balances, monthly dollar gain &amp; step-by-step switch guide.</li>"
        "<li><strong>$19 Full Rates Pack:</strong> Unlocks all 16+ live Hyperliquid funding markets above + full rates &amp; card switcher CSV export.</li>"
        "<li><strong>$49 Complete Workbook:</strong> Multi-scenario savings planner (Conservative / Balanced / Full Switch, 1–5 yrs) + printable PDF-ready workbook + full rate pack (one-time).</li>"
        "</ul>"
        "</div>"
        "</div>"
        "</div>"
        "<div id='arb-workbook-panel' class='panel' style='margin-top:16px;display:none'></div>"
    )

    app_script = (
        APP_SCRIPT_TEMPLATE
        .replace("__RAILS_JSON__", _safe_json_for_script(rails_payload))
        .replace("__FUNDING_JSON__", _safe_json_for_script(all_funding))
        .replace("__LIVE_AAVE_APY__", _safe_json_for_script(aave_apy))
        .replace("__HERO_FUND_JSON__", _safe_json_for_script(hero_fund))
    )

    return render_app_shell(
        slug="yield-card-arb",
        title="Yield & Card Arb — Live Savings Yield, Cashback Card & Exchange Fee Comparator",
        badge="Personal Savings, Card Cashback & Exchange Fee Switcher",
        headline="Stop Losing Thousands to 0.01% Banks & High Exchange Fees",
        lead="Compare live Base Aave V3 USDC savings yield, real-time Hyperliquid funding & 0.035% trading fees, and low-FX cashback cards in 5 seconds.",
        body_html=body_html,
        tiers=(
            (9, "Personal Switch Kit", "Custom CSV action plan + step-by-step switch guide"),
            (19, "Full Rates Pack", "All live Hyperliquid funding rates + card switcher CSV"),
            (49, "Complete Workbook", "Multi-scenario savings planner + full rate pack (one-time)"),
        ),
        app_script=app_script,
        lang=lang,
        extra_head=EXTRA_HEAD_CSS,
    )
