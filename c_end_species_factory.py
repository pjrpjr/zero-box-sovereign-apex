#!/usr/bin/env python3
"""Engine 3B: Pure C-End & Trading Micro-Species Factory (`c_end_species_factory.py`).

STRICT ZERO-B2B RULE: Every species here targets high-velocity consumer impulse,
retail trading/prediction pools, consumer subscription refunds, or high-payout
affiliate arbitrage — ZERO enterprise/developer/B2B tools.

Wires real Creem Live (`https://bazaar.fastmesh.dev/api/wallet/creem/checkout`
supporting $9/$19/$49/$79/$199/$249) + Base Mainnet USDC (`0x3A12566500467fa34987BB54791E450680Aa4d7B`).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Tuple

BASE_PAY_TO = "0x3A12566500467fa34987BB54791E450680Aa4d7B"
CREEM_CHECKOUT_API = "https://bazaar.fastmesh.dev/api/wallet/creem/checkout"
WALLET_FALLBACK_URL = "https://bazaar.fastmesh.dev/wallet"

# Exact 6 Named Pure C-End / Trading Micro-Species (0% B2B)
C_END_SPECIES_CATALOG: Tuple[Dict[str, Any], ...] = (
    {
        "slug": "ai-glow-remix",
        "name": "AI Glow Studio — 3-Second Viral Look & Portrait Remix",
        "category": "consumer_impulse",
        "b2b_flag": False,
        "hook": "Upload 1 selfie, preview free low-res style in 3s, unlock 4K pack instantly.",
        "price_usd": 9,
        "usdc_micros": 9_000_000,
        "payout_model": "1_click_creem_or_base_usdc",
        "creem_tier_usd": 9,
        "cta_label": "Unlock 4K Pack ($9)",
        "target_day1_roas": "1.8",
    },
    {
        "slug": "pulse-arena-pool",
        "name": "Pulse Arena — Daily Viral Crypto & Event Pool",
        "category": "consumer_prediction_pool",
        "b2b_flag": False,
        "hook": "Pick today's live macro/crypto/viral outcome; automated 2.5% Base USDC pool take-rate.",
        "price_usd": 9,
        "usdc_micros": 9_000_000,
        "pool_rake_bps": 250,
        "payout_model": "onchain_pool_rake_plus_pass",
        "creem_tier_usd": 9,
        "cta_label": "Enter Daily Pool ($9 Pass / Base USDC)",
        "target_day1_roas": "2.1",
    },
    {
        "slug": "yield-card-arb",
        "name": "Yield & Exchange Bonus Arb — Instant Rebate Switcher",
        "category": "consumer_fintech_cpa",
        "b2b_flag": False,
        "hook": "Compare real card cashback, FX fees, and verified exchange signup bonuses ($100-$1,500 payouts).",
        "price_usd": 9,
        "usdc_micros": 9_000_000,
        "payout_model": "high_ticket_affiliate_cpa_plus_pro",
        "creem_tier_usd": 9,
        "estimated_cpa_usd_range": [100, 1500],
        "cta_label": "Claim Verified Bonus Route",
        "target_day1_roas": "2.4",
    },
    {
        "slug": "sub-bleed-killer",
        "name": "Sub-Bleed Killer — Hidden Subscription & Bank Fee Refund Kit",
        "category": "consumer_utility",
        "b2b_flag": False,
        "hook": "Spot unused recurring charges in 30s and generate ready-to-send statutory refund notices.",
        "price_usd": 9,
        "usdc_micros": 9_000_000,
        "payout_model": "1_click_creem_refund_kit",
        "creem_tier_usd": 9,
        "cta_label": "Stop Billing & Claim Refund ($9)",
        "target_day1_roas": "1.9",
    },
    {
        "slug": "twist-drama-unlock",
        "name": "TwistFate — Interactive AI Short-Drama Episode Unlocker",
        "category": "consumer_entertainment",
        "b2b_flag": False,
        "hook": "Play first 3 gripping twists free; unlock full branching season & custom ending in 1 tap.",
        "price_usd": 9,
        "usdc_micros": 9_000_000,
        "payout_model": "episodic_impulse_unlock",
        "creem_tier_usd": 9,
        "cta_label": "Unlock Full Season ($9)",
        "target_day1_roas": "1.7",
    },
    {
        "slug": "whale-copy-radar",
        "name": "Hyperliquid Whale Radar — Live Top-PnL Wallet Alerts",
        "category": "retail_trading_signal",
        "b2b_flag": False,
        "hook": "Live Hyperliquid mainnet leaderboard whales tracked second-by-second with instant trade alerts.",
        "price_usd": 19,
        "usdc_micros": 19_000_000,
        "payout_model": "creem_subscription_plus_exchange_revshare",
        "creem_tier_usd": 19,
        "cta_label": "Activate Live Whale Alerts ($19/mo)",
        "target_day1_roas": "2.0",
    },
)


def build_species_manifest(viral_pack: Mapping[str, Any] | None = None) -> Dict[str, Any]:
    """Assemble live 6-species catalog hydrated with fresh Hyperliquid/Polymarket hooks."""
    whales = ((viral_pack or {}).get("whales") or {}).get("top_whales") or []
    events = ((viral_pack or {}).get("consumer_radar") or {}).get("polymarket_hot_events") or []

    enriched: List[Dict[str, Any]] = []
    for sp in C_END_SPECIES_CATALOG:
        if sp.get("b2b_flag"):
            raise RuntimeError(f"ZERO_B2B_VIOLATION:{sp.get('slug')}")
        item = dict(sp)
        item["creem_checkout_endpoint"] = CREEM_CHECKOUT_API
        item["creem_fallback_url"] = WALLET_FALLBACK_URL
        item["base_usdc_pay_to"] = BASE_PAY_TO
        if item["slug"] == "whale-copy-radar" and whales:
            item["live_feed_preview"] = whales[:5]
        elif item["slug"] == "pulse-arena-pool" and events:
            item["live_feed_preview"] = events[:5]
        enriched.append(item)

    return {
        "ok": True,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "zero_b2b_verified": True,
        "species_count": len(enriched),
        "species": enriched,
    }
