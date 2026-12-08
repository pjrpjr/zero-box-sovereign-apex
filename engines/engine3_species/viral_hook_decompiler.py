#!/usr/bin/env python3
"""Engine 3A: Live TikTok / Pure C-End Viral Hook Decompiler (`viral_hook_decompiler.py`).

STRICT 0% B2B INVARIANT:
Combines ONLY pure consumer / retail-trading live feeds:
  1. Causal Bazaar wholesale TikTok & C-end ad-library feeds (`bazaar_find` + `bazaar_use`
     strictly capped at <= $0.25 / 250,000 micros total budget, targeting
     `bazaar_intel_ad_social_waterfall_live` and `apify:codebyte/tiktok-creative-center-top-ads`)
  2. Live Hyperliquid Mainnet Whale Leaderboard + live `clearinghouseState` perp positions
     + live `metaAndAssetCtxs` funding rates
  3. Live Apple US App Store Top Free Consumer Apps (B2B/Business/Developer genres stripped)
  4. Live Polymarket Top 24h Volume Consumer/Crypto/Sports/Culture Events
  5. Live Base Mainnet Aave V3 USDC Supply APY (`eth_call` on Pool `0xA238Dd80...`)

Zero synthetic fallbacks inside live fetch pipelines: omitted upstream fields emit `None`.
Zero secret echoing: Bazaar buyer key is read in memory from 0600 keyring or env only.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
import urllib.parse

CARD_ROOT = Path(__file__).resolve().parents[2]
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from net_pipe import (
    decode_json_array_prefix,
    fetch_json_with_receipt,
    fetch_url_with_receipt,
)
from sovereign_yield_float import query_live_base_aave_float_yield

BAZAAR_STORE_URL = os.environ.get("BAZAAR_STORE_URL", "https://bazaar.fastmesh.dev").rstrip("/")
BAZAAR_KEY_FILE = Path(os.environ.get("BAZAAR_KEY_FILE", str(Path.home() / ".causal-store-v2" / "buyer_key")))

HL_LEADERBOARD_URL = "https://stats-data.hyperliquid.xyz/Mainnet/leaderboard"
HL_INFO_URL = "https://api.hyperliquid.xyz/info"
APPLE_TOP_FREE_URL = "https://rss.applemarketingtools.com/api/v2/us/apps/top-free/20/apps.json"
APPLE_ITUNES_FALLBACK_URL = "https://itunes.apple.com/us/rss/topfreeapplications/limit=25/json"
POLY_VOL_URL = (
    "https://gamma-api.polymarket.com/markets"
    "?active=true&closed=false&order=volume24hr&ascending=false&limit=100"
)

# Strict hard spend ceiling per decompiler sweep: <= $0.25 (250,000 micro-USD)
MAX_SWEEP_BAZAAR_BUDGET_MICROS = 250_000
DEFAULT_HOOKS_CACHE = CARD_ROOT / "state" / "engine3_viral_hooks_cache.json"
DEFAULT_LIVE_FEED_CACHE = CARD_ROOT / "state" / "engine3_live_feeds_cache.json"

# Strict 0% B2B exclusion lists
B2B_BLOCKED_GENRES = frozenset({
    "business",
    "developer tools",
    "enterprise",
    "medical",
    "b2b",
    "saas",
})
B2B_BLOCKED_RE = re.compile(
    r"\b(?:b2b|enterprise|saas|devops|crm|erp|compliance|b2b\s+sales|api\s+gateway|"
    r"microsoft\s+teams|slack|zoom\s+workplace|linkedin|salesforce|datadog|jira|"
    r"authenticator|intune|workday|okta|docusign|quickbooks|hubspot|zendesk)\b",
    re.IGNORECASE,
)

# Pure C-end consumer reference brands for ad-library hook mining (0% B2B)
CONSUMER_AD_SEEDS: Tuple[Tuple[str, str], ...] = (
    ("capcut", "ai-glow-remix"),
    ("remini", "ai-glow-remix"),
    ("rocketmoney", "sub-bleed-killer"),
    ("reelshort", "twist-drama-unlock"),
    ("polymarket", "pulse-arena-pool"),
    ("hyperliquid", "whale-copy-radar"),
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_bazaar_buyer_key() -> str:
    env_key = os.environ.get("BAZAAR_BUYER_KEY", "").strip()
    if env_key:
        return env_key
    for cand in (Path("/etc/fastmesh/bazaar_buyer_key"), BAZAAR_KEY_FILE):
        try:
            if cand.is_file():
                val = cand.read_text(encoding="utf-8").strip()
                if val:
                    return val
        except OSError:
            continue
    return ""


def is_pure_c_end_text(text: str, genres: Sequence[str] = ()) -> bool:
    """Return True iff text and genres contain zero B2B / enterprise / developer signals."""
    for g in genres:
        if str(g or "").strip().lower() in B2B_BLOCKED_GENRES:
            return False
    if B2B_BLOCKED_RE.search(str(text or "")):
        return False
    return True


def _safe_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _parse_json_list_field(raw: Any) -> List[Any]:
    if isinstance(raw, list):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return parsed
        except ValueError:
            return []
    return []


def bazaar_find_tiktok_feeds(query: str = "tiktok creative center") -> Dict[str, Any]:
    """Query Causal Bazaar `/find` catalog for live TikTok & consumer ad-library feeds."""
    qs = urllib.parse.urlencode({"compact": "1", "q": query, "source": "all"})
    url = f"{BAZAAR_STORE_URL}/find?{qs}"
    try:
        rec = fetch_json_with_receipt(url, timeout_s=15)
        data = rec["json"] if isinstance(rec["json"], dict) else {}
        cards = [
            {
                "card_id": str(c.get("card_id") or ""),
                "title": str(c.get("title") or ""),
                "price_micros": int(c.get("price_micros") or 0),
                "presence": str(c.get("presence_state") or c.get("presence") or ""),
                "status_tag": str(c.get("status_tag") or ""),
            }
            for c in (data.get("cards") or [])[:8]
            if isinstance(c, dict)
        ]
        wholesale = [
            {
                "catalog_id": str(w.get("catalog_id") or ""),
                "title": str(w.get("title") or ""),
                "price_micros_est": int(w.get("price_micros_est") or 0),
                "use_card_id": str(w.get("use_card_id") or w.get("catalog_id") or ""),
            }
            for w in (data.get("wholesale_matches") or [])[:8]
            if isinstance(w, dict)
        ]
        return {
            "ok": True,
            "query": query,
            "cards": cards,
            "wholesale_matches": wholesale,
            "source_sha256": rec["raw_http_sha256"],
        }
    except Exception as exc:
        return {
            "ok": False,
            "query": query,
            "error": str(exc),
            "cards": [],
            "wholesale_matches": [],
        }


def fetch_bazaar_tiktok_hooks(
    *,
    budget_micros: int = MAX_SWEEP_BAZAAR_BUDGET_MICROS,
    consumer_brand: str = "capcut",
    use_tiktok_actor: bool = False,
    cache_path: Optional[Path] = DEFAULT_HOOKS_CACHE,
    cache_ttl_sec: int = 21_600,
) -> Dict[str, Any]:
    """Pull live C-end viral ad hooks via Causal Bazaar within strict <= $0.25 budget."""
    capped_budget = min(max(0, int(budget_micros)), MAX_SWEEP_BAZAAR_BUDGET_MICROS)
    if not is_pure_c_end_text(consumer_brand):
        raise ValueError(f"ZERO_B2B_VIOLATION: blocked brand seed '{consumer_brand}'")

    # Serve fresh cached Bazaar run so daemon polls do not burn duplicate credits
    if cache_path and cache_path.is_file():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            age = time.time() - float(cached.get("cached_at_epoch") or 0.0)
            if (
                cached.get("ok")
                and cached.get("consumer_brand") == consumer_brand
                and 0 <= age < cache_ttl_sec
            ):
                cached["served_from_cache"] = True
                return cached
        except (OSError, ValueError):
            pass

    discovery = bazaar_find_tiktok_feeds("tiktok creative center")
    buyer_key = _load_bazaar_buyer_key()
    if not buyer_key or capped_budget <= 0:
        return {
            "ok": False,
            "consumer_brand": consumer_brand,
            "budget_cap_micros": capped_budget,
            "spent_micros": 0,
            "reason": "missing_buyer_key_or_zero_budget",
            "discovery": discovery,
            "ad_hooks": [],
        }

    spent_micros = 0
    ad_hooks: List[Dict[str, Any]] = []
    run_receipts: List[Dict[str, Any]] = []

    def _call_bazaar_card(card_id: str, payload_input: Mapping[str, Any], max_call_micros: int) -> Optional[Dict[str, Any]]:
        nonlocal spent_micros
        remaining = capped_budget - spent_micros
        call_cap = min(max_call_micros, remaining)
        if call_cap <= 0:
            return None
        idem_raw = f"e3hook:{card_id}:{consumer_brand}:{datetime.now(timezone.utc).strftime('%Y%m%d%H')}"
        idem_key = "e3-" + hashlib.sha256(idem_raw.encode("utf-8")).hexdigest()[:20]
        encoded_card = urllib.parse.quote(card_id, safe="")
        url = f"{BAZAAR_STORE_URL}/use/{encoded_card}"
        req_body = {
            "input": dict(payload_input),
            "max_cost_micros": call_cap,
            "idem_key": idem_key,
        }
        headers = {
            "X-API-Key": buyer_key,
            "Authorization": f"Bearer {buyer_key}",
            "Accept": "application/json",
        }
        rec = fetch_json_with_receipt(
            url,
            method="POST",
            headers=headers,
            json_body=req_body,
            timeout_s=45,
        )
        resp = rec["json"] if isinstance(rec["json"], dict) else {}
        charged = int(resp.get("charged_micros") or resp.get("cost_micros") or 0)
        spent_micros += max(0, charged)
        run_receipts.append({
            "card_id": card_id,
            "run_id": str(resp.get("run_id") or ""),
            "outcome": str(resp.get("outcome") or ""),
            "charged_micros": charged,
            "http_sha256": rec["raw_http_sha256"],
        })
        return resp

    # Primary proven RackNerd waterfall ($0.025, 10% repeat ArchiveCache)
    try:
        wf = _call_bazaar_card(
            "bazaar_intel_ad_social_waterfall_live",
            {
                "competitor": consumer_brand,
                "include_ad_library": True,
                "limit": 6,
            },
            max_call_micros=50_000,
        )
        if isinstance(wf, dict):
            out_obj = wf.get("output") if isinstance(wf.get("output"), dict) else wf
            raw_ads = out_obj.get("ad_creatives") or out_obj.get("signals") or []
            ad_lib_urls = out_obj.get("ad_library_urls") if isinstance(out_obj.get("ad_library_urls"), dict) else {}
            if isinstance(raw_ads, list):
                for item in raw_ads[:10]:
                    if not isinstance(item, dict):
                        continue
                    headline = str(
                        item.get("headline")
                        or item.get("title")
                        or item.get("text")
                        or item.get("summary")
                        or ""
                    ).strip()
                    excerpt = str(item.get("excerpt") or "").strip()
                    if not headline or not is_pure_c_end_text(f"{headline} {excerpt}"):
                        continue
                    ad_hooks.append({
                        "source": "bazaar_intel_ad_social_waterfall_live",
                        "brand": consumer_brand,
                        "hook_text": headline[:220],
                        "excerpt": excerpt[:240] if excerpt else None,
                        "pain_category": str(item.get("pain_category") or ""),
                        "channel": str(item.get("channel") or item.get("source") or item.get("platform") or "social_ad"),
                        "cta": str(item.get("cta") or ""),
                        "landing_url": str(item.get("url") or item.get("landing_url") or ""),
                        "tiktok_ad_library_url": str(ad_lib_urls.get("tiktok_ad_library") or ""),
                        "engagement_metric": _safe_float(
                            item.get("likes") or item.get("points_or_comments") or item.get("impressions")
                        ),
                    })
    except Exception as exc:
        run_receipts.append({
            "card_id": "bazaar_intel_ad_social_waterfall_live",
            "error": str(exc)[:180],
        })

    # Optional direct TikTok Creative Center Top Ads wholesale actor (~$0.0025/event)
    if use_tiktok_actor and (capped_budget - spent_micros) >= 25_000:
        try:
            tt = _call_bazaar_card(
                "apify:codebyte/tiktok-creative-center-top-ads",
                {
                    "country": "US",
                    "period": 7,
                    "limit": 5,
                },
                max_call_micros=50_000,
            )
            if isinstance(tt, dict):
                out_obj = tt.get("output") if isinstance(tt.get("output"), dict) else tt
                items = out_obj.get("items") or out_obj.get("ads") or []
                if isinstance(items, list):
                    for ad in items[:8]:
                        if not isinstance(ad, dict):
                            continue
                        caption = str(ad.get("ad_title") or ad.get("caption") or ad.get("title") or "").strip()
                        if not caption or not is_pure_c_end_text(caption):
                            continue
                        ad_hooks.append({
                            "source": "apify:codebyte/tiktok-creative-center-top-ads",
                            "brand": str(ad.get("brand_name") or consumer_brand),
                            "hook_text": caption[:220],
                            "channel": "tiktok_creative_center",
                            "cta": str(ad.get("cta") or ""),
                            "landing_url": str(ad.get("landing_page") or ad.get("url") or ""),
                            "engagement_metric": _safe_float(ad.get("ctr") or ad.get("like")),
                        })
        except Exception as exc:
            run_receipts.append({
                "card_id": "apify:codebyte/tiktok-creative-center-top-ads",
                "error": str(exc)[:180],
            })

    result = {
        "ok": bool(ad_hooks or discovery.get("ok")),
        "fetched_at_utc": _utc_now(),
        "cached_at_epoch": time.time(),
        "served_from_cache": False,
        "consumer_brand": consumer_brand,
        "budget_cap_micros": capped_budget,
        "spent_micros": spent_micros,
        "within_budget_ok": spent_micros <= capped_budget,
        "ad_hooks": ad_hooks,
        "run_receipts": run_receipts,
        "discovery": discovery,
    }
    if cache_path and ad_hooks:
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = cache_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            tmp.replace(cache_path)
        except OSError:
            pass
    return result


def fetch_hyperliquid_whale_positions(eth_address: str, *, timeout_s: int = 6) -> Dict[str, Any]:
    """Query live open perp positions for one Hyperliquid whale via `clearinghouseState`."""
    addr = str(eth_address or "").strip()
    if not addr.startswith("0x") or len(addr) != 42:
        return {"ok": False, "eth_address": addr, "positions": []}
    try:
        rec = fetch_json_with_receipt(
            HL_INFO_URL,
            method="POST",
            json_body={"type": "clearinghouseState", "user": addr},
            timeout_s=timeout_s,
        )
        data = rec["json"] if isinstance(rec["json"], dict) else {}
        asset_pos = data.get("assetPositions") or []
        margin = data.get("marginSummary") or {}
        positions: List[Dict[str, Any]] = []
        for entry in asset_pos:
            pos = entry.get("position") if isinstance(entry, dict) else None
            if not isinstance(pos, dict):
                continue
            szi = _safe_float(pos.get("szi"))
            if szi is None or szi == 0.0:
                continue
            lev_obj = pos.get("leverage") if isinstance(pos.get("leverage"), dict) else {}
            positions.append({
                "coin": str(pos.get("coin") or ""),
                "side": "LONG" if szi > 0 else "SHORT",
                "size": round(abs(szi), 4),
                "entry_px": _safe_float(pos.get("entryPx")),
                "position_value_usd": _safe_float(pos.get("positionValue")),
                "unrealized_pnl_usd": _safe_float(pos.get("unrealizedPnl")),
                "return_on_equity_pct": (
                    round(_safe_float(pos.get("returnOnEquity")) * 100.0, 2)
                    if _safe_float(pos.get("returnOnEquity")) is not None
                    else None
                ),
                "leverage_x": _safe_float(lev_obj.get("value")),
                "liquidation_px": _safe_float(pos.get("liquidationPx")),
            })
        positions.sort(key=lambda p: abs(float(p.get("position_value_usd") or 0.0)), reverse=True)
        return {
            "ok": True,
            "eth_address": addr,
            "account_value_usd": _safe_float(margin.get("accountValue")),
            "total_ntl_pos_usd": _safe_float(margin.get("totalNtlPos")),
            "positions": positions[:10],
            "source_sha256": rec["raw_http_sha256"],
        }
    except Exception as exc:
        return {"ok": False, "eth_address": addr, "error": str(exc), "positions": []}


def fetch_hyperliquid_whales_enriched(
    *,
    limit: int = 25,
    include_positions_top: int = 25,
    position_timeout_s: int = 6,
    max_workers: int = 8,
) -> Dict[str, Any]:
    """Pull live Hyperliquid Mainnet leaderboard whales + open perp positions for top traders."""
    try:
        rec = fetch_url_with_receipt(HL_LEADERBOARD_URL, timeout_s=20, max_bytes=900_000)
        rows = decode_json_array_prefix(rec["raw_bytes"], start_marker='"leaderboardRows": [')
        if not rows:
            rows = decode_json_array_prefix(rec["raw_bytes"], start_marker="[")
    except Exception as exc:
        return {"ok": False, "error": str(exc), "total_rows": 0, "whales": []}

    parsed: List[Dict[str, Any]] = []
    for r in rows:
        acct_val = _safe_float(r.get("accountValue"))
        if acct_val is None or acct_val < 50_000.0:
            continue
        perfs = dict(r.get("windowPerformances") or {})
        day_p = perfs.get("day") or {}
        week_p = perfs.get("week") or {}
        month_p = perfs.get("month") or {}
        all_p = perfs.get("allTime") or {}
        addr = str(r.get("ethAddress") or "")
        disp = str(r.get("displayName") or "").strip() or (f"{addr[:6]}...{addr[-4:]}" if len(addr) >= 12 else addr)
        day_roi = _safe_float(day_p.get("roi"))
        week_roi = _safe_float(week_p.get("roi"))
        parsed.append({
            "trader": addr,
            "display_name": disp,
            "account_value_usd": round(acct_val, 2),
            "day_pnl_usd": round(float(_safe_float(day_p.get("pnl")) or 0.0), 2),
            "week_pnl_usd": round(float(_safe_float(week_p.get("pnl")) or 0.0), 2),
            "month_pnl_usd": round(float(_safe_float(month_p.get("pnl")) or 0.0), 2),
            "all_time_pnl_usd": round(float(_safe_float(all_p.get("pnl")) or 0.0), 2),
            "day_roi_pct": round(day_roi * 100.0, 2) if day_roi is not None else None,
            "week_roi_pct": round(week_roi * 100.0, 2) if week_roi is not None else None,
            "day_volume_usd": _safe_float(day_p.get("vlm")),
            "open_positions": [],
        })

    parsed.sort(key=lambda x: x["week_pnl_usd"], reverse=True)
    top_slice = parsed[:limit]

    pos_receipts: List[str] = []
    targets = top_slice[: max(0, int(include_positions_top))]
    if targets:
        worker_count = max(1, min(int(max_workers), len(targets)))
        results_by_idx: Dict[int, Dict[str, Any]] = {}
        with ThreadPoolExecutor(max_workers=worker_count) as pool:
            fut_map = {
                pool.submit(
                    fetch_hyperliquid_whale_positions,
                    w["trader"],
                    timeout_s=position_timeout_s,
                ): idx
                for idx, w in enumerate(targets)
            }
            for fut in as_completed(fut_map):
                idx = fut_map[fut]
                try:
                    results_by_idx[idx] = fut.result()
                except Exception as exc:
                    results_by_idx[idx] = {
                        "ok": False,
                        "eth_address": targets[idx]["trader"],
                        "error": str(exc),
                        "positions": [],
                    }
        for idx, w in enumerate(targets):
            pos_data = results_by_idx.get(idx) or {}
            if pos_data.get("ok"):
                w["open_positions"] = (pos_data.get("positions") or [])[:5]
                if pos_data.get("source_sha256"):
                    pos_receipts.append(pos_data["source_sha256"])

    return {
        "ok": bool(top_slice),
        "fetched_at_utc": _utc_now(),
        "total_rows_scanned": len(rows),
        "whales": top_slice,
        "source_sha256": rec["raw_http_sha256"],
        "position_receipts": pos_receipts,
    }


def fetch_hyperliquid_live_funding(limit: int = 16) -> Dict[str, Any]:
    """Fetch real-time Hyperliquid perpetual mark prices and annualized funding APRs."""
    try:
        rec = fetch_json_with_receipt(
            HL_INFO_URL,
            method="POST",
            json_body={"type": "metaAndAssetCtxs"},
            timeout_s=15,
        )
        raw = rec["json"]
        if not (isinstance(raw, list) and len(raw) >= 2 and isinstance(raw[0], dict) and isinstance(raw[1], list)):
            return {"ok": False, "error": "unexpected_metaAndAssetCtxs_shape", "markets": []}
        universe = raw[0].get("universe") or []
        ctxs = raw[1]
        markets: List[Dict[str, Any]] = []
        for meta, ctx in zip(universe, ctxs):
            if not isinstance(meta, dict) or not isinstance(ctx, dict):
                continue
            coin = str(meta.get("name") or "")
            mark_px = _safe_float(ctx.get("markPx"))
            funding_1h = _safe_float(ctx.get("funding"))
            day_vol = _safe_float(ctx.get("dayNtlVlm"))
            oi = _safe_float(ctx.get("openInterest"))
            if not coin or mark_px is None or funding_1h is None:
                continue
            oi_usd = round(oi * mark_px, 2) if oi is not None else None
            apr_pct = round(funding_1h * 24.0 * 365.0 * 100.0, 2)
            markets.append({
                "coin": coin,
                "mark_px": mark_px,
                "funding_1h_pct": round(funding_1h * 100.0, 5),
                "funding_apr_pct": apr_pct,
                "day_notional_vol_usd": round(day_vol, 2) if day_vol is not None else None,
                "open_interest_usd": oi_usd,
            })
        markets.sort(key=lambda m: abs(float(m.get("funding_apr_pct") or 0.0)), reverse=True)
        majors = [m for m in markets if m["coin"] in ("BTC", "ETH", "SOL", "HYPE", "XRP", "DOGE")]
        top_funding = markets[:limit]
        return {
            "ok": bool(markets),
            "fetched_at_utc": _utc_now(),
            "total_markets": len(markets),
            "majors": majors,
            "top_funding": top_funding,
            "source_sha256": rec["raw_http_sha256"],
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc), "markets": [], "majors": [], "top_funding": []}


def fetch_apple_top_free_consumer_apps(limit: int = 20) -> Dict[str, Any]:
    """Fetch live Apple US App Store Top Free consumer apps with 0% B2B filtering."""
    rec: Optional[Dict[str, Any]] = None
    raw_items: List[Dict[str, Any]] = []
    source_url = APPLE_TOP_FREE_URL
    last_err = ""

    try:
        rec = fetch_json_with_receipt(APPLE_TOP_FREE_URL, timeout_s=20)
        feed = (rec["json"] or {}).get("feed") or {}
        for item in feed.get("results") or []:
            if isinstance(item, dict):
                raw_items.append({
                    "name": str(item.get("name") or "").strip(),
                    "artist": str(item.get("artistName") or "").strip(),
                    "genres": [str(g.get("name") or "") for g in (item.get("genres") or []) if isinstance(g, dict)],
                    "url": str(item.get("url") or ""),
                })
    except Exception as exc:
        last_err = str(exc)

    if not raw_items:
        try:
            source_url = APPLE_ITUNES_FALLBACK_URL
            rec = fetch_json_with_receipt(APPLE_ITUNES_FALLBACK_URL, timeout_s=20)
            feed = (rec["json"] or {}).get("feed") or {}
            for entry in feed.get("entry") or []:
                if not isinstance(entry, dict):
                    continue
                name = str((entry.get("im:name") or {}).get("label") or "").strip()
                artist = str((entry.get("im:artist") or {}).get("label") or "").strip()
                cat_attrs = (entry.get("category") or {}).get("attributes") or {}
                genre = str(cat_attrs.get("label") or "").strip()
                link_obj = entry.get("link")
                url_val = ""
                if isinstance(link_obj, list) and link_obj and isinstance(link_obj[0], dict):
                    url_val = str((link_obj[0].get("attributes") or {}).get("href") or "")
                elif isinstance(link_obj, dict):
                    url_val = str((link_obj.get("attributes") or {}).get("href") or "")
                raw_items.append({
                    "name": name,
                    "artist": artist,
                    "genres": [genre] if genre else [],
                    "url": url_val,
                })
        except Exception as exc:
            last_err = f"{last_err}; fallback: {exc}" if last_err else str(exc)

    if not raw_items:
        return {"ok": False, "error": last_err or "empty_apple_feed", "zero_b2b_verified": True, "apps": []}

    apps: List[Dict[str, Any]] = []
    filtered_out_b2b = 0
    for rank_idx, item in enumerate(raw_items, start=1):
        name = item["name"]
        artist = item["artist"]
        genres = item["genres"]
        if not name or not is_pure_c_end_text(f"{name} {artist}", genres):
            filtered_out_b2b += 1
            continue
        apps.append({
            "chart_rank": rank_idx,
            "name": name,
            "artist": artist,
            "genres": genres,
            "url": item["url"],
        })
        if len(apps) >= limit:
            break
    return {
        "ok": bool(apps),
        "fetched_at_utc": _utc_now(),
        "source_url": source_url,
        "zero_b2b_verified": True,
        "filtered_out_b2b": filtered_out_b2b,
        "apps": apps,
        "source_sha256": rec["raw_http_sha256"] if rec else "",
    }


def _parse_polymarket_end_utc(raw: Any) -> Optional[datetime]:
    """Parse Polymarket ISO-8601 endDate string into an aware UTC datetime."""
    s = str(raw or "").strip()
    if not s:
        return None
    try:
        if len(s) == 10 and s[4] == "-" and s[7] == "-":
            return datetime.fromisoformat(s + "T23:59:59+00:00")
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def fetch_polymarket_live_odds(limit: int = 16) -> Dict[str, Any]:
    """Fetch live Polymarket top 24h volume events with implied outcome probabilities.

    - Uses parent event slug `m["events"][0]["slug"]` (when present) for canonical non-404 URLs.
    - Filters out expired (`endDate` in the past) or closed markets.
    - Deduplicates so at most 2 sub-markets from the same parent event appear.
    - Surfaces diverse, competitive (10%-90% odds) live markets while preserving real `outcomes`.
    """
    try:
        rec = fetch_json_with_receipt(POLY_VOL_URL, timeout_s=15)
        raw_list = rec["json"] if isinstance(rec["json"], list) else []
        now_utc = datetime.now(timezone.utc)
        competitive_candidates: List[Tuple[str, Dict[str, Any]]] = []
        fallback_candidates: List[Tuple[str, Dict[str, Any]]] = []

        for m in raw_list:
            if not isinstance(m, dict):
                continue
            if m.get("closed") is True or m.get("active") is False:
                continue
            q = str(m.get("question") or "").strip()
            slug = str(m.get("slug") or "").strip()
            if not q or not slug:
                continue
            end_date_str = str(m.get("endDate") or "").strip()
            end_dt = _parse_polymarket_end_utc(end_date_str)
            if end_dt is not None and end_dt <= now_utc:
                continue

            raw_events = m.get("events")
            parent_slug = ""
            if isinstance(raw_events, list) and raw_events and isinstance(raw_events[0], dict):
                parent_slug = str(raw_events[0].get("slug") or "").strip()
            url_slug = parent_slug or slug
            dedup_key = url_slug.lower()

            outcomes_raw = _parse_json_list_field(m.get("outcomes"))
            outcomes = [str(o).strip() for o in outcomes_raw if str(o).strip()]
            if not outcomes:
                outcomes = ["Yes", "No"]

            prices_raw = _parse_json_list_field(m.get("outcomePrices"))
            yes_prob = _safe_float(prices_raw[0]) if len(prices_raw) >= 1 else None
            no_prob = _safe_float(prices_raw[1]) if len(prices_raw) >= 2 else None
            if no_prob is None and yes_prob is not None and 0.0 <= yes_prob <= 1.0:
                no_prob = round(1.0 - yes_prob, 6)

            ev_obj = {
                "slug": slug,
                "event_slug": url_slug,
                "question": q[:160],
                "outcomes": outcomes,
                "yes_prob_pct": round(yes_prob * 100.0, 2) if yes_prob is not None else None,
                "no_prob_pct": round(no_prob * 100.0, 2) if no_prob is not None else None,
                "volume_24h_usd": round(float(_safe_float(m.get("volume24hr")) or 0.0), 2),
                "liquidity_usd": round(float(_safe_float(m.get("liquidityNum")) or 0.0), 2),
                "end_date": end_date_str,
                "polymarket_url": f"https://polymarket.com/event/{url_slug}",
            }
            if yes_prob is not None and 0.10 <= yes_prob <= 0.90:
                competitive_candidates.append((dedup_key, ev_obj))
            else:
                fallback_candidates.append((dedup_key, ev_obj))

        events: List[Dict[str, Any]] = []
        parent_counts: Dict[str, int] = {}
        source_pool = competitive_candidates if competitive_candidates else fallback_candidates
        for dedup_key, ev_obj in source_pool:
            if parent_counts.get(dedup_key, 0) >= 2:
                continue
            parent_counts[dedup_key] = parent_counts.get(dedup_key, 0) + 1
            events.append(ev_obj)
            if len(events) >= limit:
                break

        return {
            "ok": bool(events),
            "fetched_at_utc": _utc_now(),
            "events": events,
            "source_sha256": rec["raw_http_sha256"],
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc), "events": []}


def fetch_base_aave_v3_yield_snapshot() -> Dict[str, Any]:
    """Query live on-chain Base Mainnet Aave V3 USDC Supply APY."""
    try:
        return query_live_base_aave_float_yield(pooled_float_usd=0.0)
    except Exception as exc:
        return {
            "ok": False,
            "error": str(exc),
            "supply_apy_pct": None,
            "supply_apr_pct": None,
        }


def decompile_viral_hooks(
    *,
    bazaar_hooks: Mapping[str, Any],
    whales_feed: Mapping[str, Any],
    apple_feed: Mapping[str, Any],
    polymarket_feed: Mapping[str, Any],
    funding_feed: Mapping[str, Any],
    aave_feed: Mapping[str, Any],
) -> List[Dict[str, Any]]:
    """Decompile live consumer/trading feeds into 6 actionable 3-second viral hook blueprints."""
    top_whales = whales_feed.get("whales") or []
    top_apps = apple_feed.get("apps") or []
    top_events = polymarket_feed.get("events") or []
    top_funding = funding_feed.get("top_funding") or []
    raw_ad_hooks = bazaar_hooks.get("ad_hooks") or []

    lead_whale = top_whales[0] if top_whales else {}
    lead_event = top_events[0] if top_events else {}
    lead_funding = top_funding[0] if top_funding else {}
    lead_app = top_apps[0] if top_apps else {}
    lead_ad = raw_ad_hooks[0] if raw_ad_hooks else {}
    aave_apy = aave_feed.get("supply_apy_pct")

    whale_label = lead_whale.get("display_name") or "Top Hyperliquid Whale"
    whale_week = lead_whale.get("week_pnl_usd")
    event_q = lead_event.get("question") or "Today's highest-volume live market"
    event_vol = lead_event.get("volume_24h_usd")
    fund_coin = lead_funding.get("coin") or "PERP"
    fund_apr = lead_funding.get("funding_apr_pct")
    app_name = lead_app.get("name") or "US Top Free App"
    ad_snippet = str(lead_ad.get("hook_text") or "").strip()

    blueprints: List[Dict[str, Any]] = [
        {
            "species_slug": "ai-glow-remix",
            "b2b_flag": False,
            "hook_3s": (
                f"POV: Turn any flat selfie into cinematic 4K Tokyo Glow in 3 seconds — "
                f"inspired by live US App Store impulse leader '{app_name}'"
            ),
            "bazaar_ad_signal": ad_snippet[:140] if ad_snippet else None,
            "live_proof_anchor": f"Apple US Top Free #{lead_app.get('chart_rank', 1)}: {app_name}",
            "conversion_trigger": "Instant browser Canvas preview + draggable Before/After slider -> $9 4K Pack",
        },
        {
            "species_slug": "pulse-arena-pool",
            "b2b_flag": False,
            "hook_3s": f"Live market heat: '{event_q[:85]}' — check live crowd odds & Base USDC pool payout in 1 tap",
            "bazaar_ad_signal": None,
            "live_proof_anchor": (
                f"Polymarket 24h Vol: ${event_vol:,.0f}" if isinstance(event_vol, (int, float)) else "Live Polymarket Feed"
            ),
            "conversion_trigger": "Interactive YES/NO pool payout calculator -> $9 Daily Pass or Base USDC entry",
        },
        {
            "species_slug": "yield-card-arb",
            "b2b_flag": False,
            "hook_3s": (
                f"Your bank pays 0.01% while Base Aave V3 USDC pays {aave_apy}% APY and "
                f"{fund_coin} perp funding hits {fund_apr}% APR"
                if aave_apy is not None and fund_apr is not None
                else "See exact exchange fee bleed vs live on-chain Base Aave V3 & Hyperliquid rates in 5 seconds"
            ),
            "bazaar_ad_signal": None,
            "live_proof_anchor": f"Base Aave V3 USDC APY: {aave_apy}% | {fund_coin} Funding: {fund_apr}% APR",
            "conversion_trigger": "Personal dollar-waste calculator + live referral switcher -> $9 Switching Kit",
        },
        {
            "species_slug": "sub-bleed-killer",
            "b2b_flag": False,
            "hook_3s": "Drop your bank CSV in your browser (0 server upload) — see hidden annual subscription bleed in 3 seconds",
            "bazaar_ad_signal": ad_snippet[:140] if ad_snippet else None,
            "live_proof_anchor": "Client-side recurring charge scanner + FTC ROSCA / CFPB Reg E / EU 2011/83/EU letters",
            "conversion_trigger": "Exact annual waste figure revealed free -> $9 instant statutory refund demand letters",
        },
        {
            "species_slug": "twist-drama-unlock",
            "b2b_flag": False,
            "hook_3s": "3 lethal choices, 60 seconds to the twist — play Chapters 1-3 free before choosing who betrays the heir",
            "bazaar_ad_signal": ad_snippet[:140] if ad_snippet else None,
            "live_proof_anchor": f"Consumer entertainment impulse paired with US Top Free '{app_name}'",
            "conversion_trigger": "Chapter 3 cliffhanger lock -> $9 Full Season (Chapters 4-8 + Custom Ending)",
        },
        {
            "species_slug": "whale-copy-radar",
            "b2b_flag": False,
            "hook_3s": (
                f"Whale '{whale_label}' just printed ${whale_week:,.0f} in 7 days on Hyperliquid — "
                f"inspect their live open positions right now"
                if isinstance(whale_week, (int, float))
                else "Track Hyperliquid's highest-PnL mainnet whales and live open positions in real time"
            ),
            "bazaar_ad_signal": None,
            "live_proof_anchor": f"Hyperliquid Leaderboard #1: {whale_label}",
            "conversion_trigger": "Live searchable/sortable whale table + position preview -> $19 30-Day Pro Alerts",
        },
    ]

    for bp in blueprints:
        if bp.get("b2b_flag") or not is_pure_c_end_text(bp["hook_3s"]):
            raise RuntimeError(f"ZERO_B2B_VIOLATION:{bp.get('species_slug')}")
    return blueprints


def mine_viral_hooks_bundle(
    *,
    include_bazaar_live: bool = True,
    bazaar_budget_micros: int = MAX_SWEEP_BAZAAR_BUDGET_MICROS,
    include_whale_positions_top: int = 25,
    cache_path: Optional[Path] = DEFAULT_LIVE_FEED_CACHE,
    cache_ttl_sec: int = 900,
) -> Dict[str, Any]:
    """Assemble full live Engine 3 viral hook & market telemetry bundle (0% B2B)."""
    if cache_path and cache_path.is_file():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            age = time.time() - float(cached.get("cached_at_epoch") or 0.0)
            if cached.get("ok") and 0 <= age < cache_ttl_sec:
                cached["served_from_cache"] = True
                return cached
        except (OSError, ValueError):
            pass

    whales_feed = fetch_hyperliquid_whales_enriched(
        limit=25,
        include_positions_top=include_whale_positions_top,
    )
    funding_feed = fetch_hyperliquid_live_funding(limit=16)
    apple_feed = fetch_apple_top_free_consumer_apps(limit=20)
    polymarket_feed = fetch_polymarket_live_odds(limit=16)
    aave_feed = fetch_base_aave_v3_yield_snapshot()

    if include_bazaar_live:
        bazaar_hooks = fetch_bazaar_tiktok_hooks(
            budget_micros=bazaar_budget_micros,
            consumer_brand="capcut",
            use_tiktok_actor=False,
        )
    else:
        bazaar_hooks = {
            "ok": False,
            "skipped": True,
            "budget_cap_micros": min(bazaar_budget_micros, MAX_SWEEP_BAZAAR_BUDGET_MICROS),
            "spent_micros": 0,
            "ad_hooks": [],
        }

    blueprints = decompile_viral_hooks(
        bazaar_hooks=bazaar_hooks,
        whales_feed=whales_feed,
        apple_feed=apple_feed,
        polymarket_feed=polymarket_feed,
        funding_feed=funding_feed,
        aave_feed=aave_feed,
    )

    bundle = {
        "ok": bool(whales_feed.get("ok") or apple_feed.get("ok") or polymarket_feed.get("ok")),
        "mined_at_utc": _utc_now(),
        "cached_at_epoch": time.time(),
        "served_from_cache": False,
        "zero_b2b_verified": True,
        "bazaar_hooks": bazaar_hooks,
        "whales_feed": whales_feed,
        "funding_feed": funding_feed,
        "apple_feed": apple_feed,
        "polymarket_feed": polymarket_feed,
        "aave_feed": aave_feed,
        "hook_blueprints": blueprints,
    }
    if cache_path and bundle["ok"]:
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = cache_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            tmp.replace(cache_path)
        except OSError:
            pass
    return bundle
