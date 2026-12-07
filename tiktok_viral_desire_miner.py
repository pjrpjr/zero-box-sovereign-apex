#!/usr/bin/env python3
"""Engine 3A: Live C-End Viral Desire & Whale Trend Miner (`tiktok_viral_desire_miner.py`).

0% B2B: pulls real live consumer & speculative impulse feeds via US-direct pipe:
  1. Hyperliquid Mainnet Top Traders Leaderboard (`stats-data.hyperliquid.xyz/Mainnet/leaderboard`)
  2. Apple US App Store Top Free & Paid Consumer Apps (`rss.applemarketingtools.com`)
  3. Polymarket Top 24h Volume Consumer/News Events (`gamma-api.polymarket.com`)
  4. Optional TikTok Creative Center Top Ads via Causal Bazaar (`apify:codebyte/tiktok-creative-center-top-ads`)
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from net_pipe import decode_json_array_prefix, fetch_json_with_receipt, fetch_url_with_receipt

HL_LEADERBOARD_URL = "https://stats-data.hyperliquid.xyz/Mainnet/leaderboard"
APPLE_TOP_FREE_URL = "https://rss.applemarketingtools.com/api/v2/us/apps/top-free/20/apps.json"
POLY_VOL_URL = "https://gamma-api.polymarket.com/markets?active=true&closed=false&order=volume24hr&ascending=false&limit=20"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch_hyperliquid_top_whales(limit: int = 10) -> Dict[str, Any]:
    """Pull real top PnL / ROI wallets on Hyperliquid Mainnet from sorted prefix (`<1 MB` RAM)."""
    try:
        rec = fetch_url_with_receipt(HL_LEADERBOARD_URL, timeout_s=20, max_bytes=750_000)
        rows = decode_json_array_prefix(rec["raw_bytes"], start_marker='"leaderboardRows": [')
        if not rows:
            rows = decode_json_array_prefix(rec["raw_bytes"], start_marker="[")
    except Exception as exc:
        return {"ok": False, "error": str(exc), "total_rows": 0, "top_whales": []}
    parsed: List[Dict[str, Any]] = []
    for r in rows:
        acct_val = float(r.get("accountValue") or 0.0)
        if acct_val < 50_000.0:
            continue
        perfs = dict(r.get("windowPerformances") or {})
        day_perf = perfs.get("day") or {}
        week_perf = perfs.get("week") or {}
        all_perf = perfs.get("allTime") or {}
        parsed.append({
            "trader": str(r.get("ethAddress") or ""),
            "display_name": str(r.get("displayName") or "") or f"{str(r.get('ethAddress') or '')[:8]}...",
            "account_value_usd": round(acct_val, 2),
            "day_pnl_usd": round(float(day_perf.get("pnl") or 0.0), 2),
            "week_pnl_usd": round(float(week_perf.get("pnl") or 0.0), 2),
            "all_time_pnl_usd": round(float(all_perf.get("pnl") or 0.0), 2),
            "day_roi_pct": round(float(day_perf.get("roi") or 0.0) * 100.0, 2),
        })
    parsed.sort(key=lambda x: x["week_pnl_usd"], reverse=True)
    return {
        "ok": bool(parsed),
        "total_rows": len(rows),
        "top_whales": parsed[:limit],
        "source_sha256": rec["raw_http_sha256"],
    }


def fetch_consumer_impulse_radar() -> Dict[str, Any]:
    """Pull real Apple US Top Free consumer charts + Polymarket top-volume hooks."""
    apps: List[Dict[str, Any]] = []
    events: List[Dict[str, Any]] = []
    receipts: List[str] = []

    try:
        app_rec = fetch_json_with_receipt(APPLE_TOP_FREE_URL, timeout_s=20)
        receipts.append(app_rec["raw_http_sha256"])
        feed = (app_rec["json"] or {}).get("feed") or {}
        for item in (feed.get("results") or [])[:15]:
            genres = [str(g.get("name") or "") for g in (item.get("genres") or [])]
            apps.append({
                "name": str(item.get("name") or ""),
                "artist": str(item.get("artistName") or ""),
                "genres": genres,
                "url": str(item.get("url") or ""),
            })
    except Exception:
        pass

    try:
        pm_rec = fetch_json_with_receipt(POLY_VOL_URL, timeout_s=20)
        receipts.append(pm_rec["raw_http_sha256"])
        for m in (pm_rec["json"] if isinstance(pm_rec["json"], list) else [])[:12]:
            events.append({
                "slug": str(m.get("slug") or ""),
                "question": str(m.get("question") or "")[:140],
                "volume_24h_usd": round(float(m.get("volume24hr") or 0.0), 2),
                "liquidity_usd": round(float(m.get("liquidityNum") or 0.0), 2),
            })
    except Exception:
        pass

    return {
        "ok": bool(apps or events),
        "app_store_hits": len(apps),
        "top_consumer_apps": apps[:10],
        "polymarket_hot_events": events[:8],
        "source_receipts": receipts,
    }


def mine_viral_desire_pack() -> Dict[str, Any]:
    """Combine live whale leaderboard + consumer impulse charts into actionable C-end hooks."""
    whales = fetch_hyperliquid_top_whales(limit=10)
    radar = fetch_consumer_impulse_radar()
    return {
        "ok": bool(whales.get("ok") or radar.get("ok")),
        "mined_at_utc": _utc_now(),
        "whales": whales,
        "consumer_radar": radar,
        "bazaar_wholesale_hook_bridge": {
            "card_id": "apify:codebyte/tiktok-creative-center-top-ads",
            "estimated_cost_micros": 2500,
            "mode": "tiktok_creative_center_hooks",
        },
    }
