#!/usr/bin/env python3
"""Registry of all 6 Live Interactive Pure C-End Micro-Species Apps (`engines/engine3_species/apps`).

STRICT 0% B2B INVARIANT: All 6 apps serve pure consumer impulse, personal finance,
entertainment, or retail trading utilities.
"""
from __future__ import annotations

import html as html_lib
from typing import Any, Callable, Dict, Mapping, Tuple

from .ai_glow_remix import (
    execute_ai_glow_remix_request,
    get_ai_glow_hd_download,
    get_ai_glow_remix_job,
    render_ai_glow_remix,
    start_ai_glow_remix_job,
)
from .pulse_arena_pool import render_pulse_arena_pool
from .shared_ui import SHARED_CSS, SPECIES_BRAND_LABELS
from .sub_bleed_killer import (
    execute_sub_bleed_send_letter,
    generate_statutory_refund_letters,
    render_sub_bleed_killer,
)
from .twist_drama_unlock import (
    generate_paid_drama_ending,
    get_paid_drama_chapters,
    render_twist_drama_unlock,
)
from .whale_copy_radar import (
    get_pro_whale_feed,
    redact_whales_for_public_preview,
    render_whale_copy_radar,
)
from .yield_card_arb import render_yield_card_arb

# Distinct per-species consumer metadata (0% B2B; no uniform synthetic economic columns)
SPECIES_CATALOG: Tuple[Dict[str, Any], ...] = (
    {
        "slug": "ai-glow-remix",
        "name": "Glow Studio — Cinema Portrait Lighting & 3D LUTs",
        "short_name": "Glow Studio",
        "category": "consumer_photo_studio",
        "b2b_flag": False,
        "hook": "Upload any portrait for live AI cinema lighting previews, interactive Before/After wipe comparison, and free CapCut/Premiere .CUBE 3D LUTs.",
        "primary_tier_usd": 4,
        "tiers_usd": [4, 9, 19, 49],
        "cta_label": "Try Glow Studio Free ($4 Unlock)",
    },
    {
        "slug": "pulse-arena-pool",
        "name": "Pulse Arena — Live Polymarket Odds, 1/4 Kelly & Parlay Builder",
        "short_name": "Pulse Arena",
        "category": "consumer_prediction_pool",
        "b2b_flag": False,
        "hook": "Analyze live Polymarket odds with clean binary payouts, exact EV & 1/4 Kelly sizing, and a 2-to-5 leg independent Parlay Builder.",
        "primary_tier_usd": 9,
        "tiers_usd": [9, 19, 49],
        "cta_label": "Open Pulse Arena ($9 Pass)",
    },
    {
        "slug": "yield-card-arb",
        "name": "Yield & Card Arb — Live Savings Yield, Cashback Card & Fee Switcher",
        "short_name": "Yield & Card Arb",
        "category": "consumer_fintech_optimizer",
        "b2b_flag": False,
        "hook": "Compare live Base Aave V3 USDC yield, Hyperliquid funding rates, and cashback cards to see how much cash you leave on the table each year.",
        "primary_tier_usd": 9,
        "tiers_usd": [9, 19, 49],
        "cta_label": "Calculate Annual Yield Edge",
    },
    {
        "slug": "sub-bleed-killer",
        "name": "Sub-Bleed Killer — Private Subscription Scanner & Refund Letters",
        "short_name": "Sub-Bleed Killer",
        "category": "consumer_refund_utility",
        "b2b_flag": False,
        "hook": "Tap your apps or drop any bank CSV locally in your browser (zero upload) to expose silent price hikes and send formal statutory refund notices.",
        "primary_tier_usd": 4,
        "tiers_usd": [4, 9, 19, 49],
        "cta_label": "Scan Subscriptions Free ($4 Kit)",
    },
    {
        "slug": "twist-drama-unlock",
        "name": "TwistFate — Interactive Neo-Noir Micro-Drama & Custom Ending Studio",
        "short_name": "TwistFate",
        "category": "consumer_entertainment",
        "b2b_flag": False,
        "hook": "Play Chapters 1-3 free with branching choices that reshape every scene, then unlock Chapters 4-5 and personalized custom finales.",
        "primary_tier_usd": 9,
        "tiers_usd": [9, 19, 49],
        "cta_label": "Play Chapters 1-3 Free ($9 Season)",
    },
    {
        "slug": "whale-copy-radar",
        "name": "Whale Radar — Live Hyperliquid Top-PnL Positions & Alerts",
        "short_name": "Whale Radar",
        "category": "retail_trading_signal",
        "b2b_flag": False,
        "hook": "Search and sort live Hyperliquid top whales and open perp positions, size mirror trades, and enable instant email or Discord alerts.",
        "primary_tier_usd": 4,
        "tiers_usd": [4, 9, 19, 49],
        "cta_label": "Inspect Live Whales ($4 Pass)",
    },
)

SPECIES_BY_SLUG: Dict[str, Dict[str, Any]] = {sp["slug"]: sp for sp in SPECIES_CATALOG}

SPECIES_RENDERERS: Dict[str, Callable[..., str]] = {
    "ai-glow-remix": render_ai_glow_remix,
    "pulse-arena-pool": render_pulse_arena_pool,
    "yield-card-arb": render_yield_card_arb,
    "sub-bleed-killer": render_sub_bleed_killer,
    "twist-drama-unlock": render_twist_drama_unlock,
    "whale-copy-radar": render_whale_copy_radar,
}


def render_species_app(
    slug: str,
    live_bundle: Mapping[str, Any] | None = None,
    *,
    lang: str = "en",
) -> str:
    renderer = SPECIES_RENDERERS.get(slug)
    if renderer is None:
        raise KeyError(f"Unknown species slug: {slug}")
    return renderer(live_bundle, lang=lang)


FEATURED_GEN2_SLUGS: Tuple[str, ...] = (
    "ai-glow-remix",
    "sub-bleed-killer",
    "whale-copy-radar",
)


def render_species_index(live_bundle: Mapping[str, Any] | None = None) -> str:
    """Render `/app` clean consumer directory spotlighting the 3 Gen-2 Survivors + archived Gen-1 labs."""
    featured_cards = []
    archived_cards = []
    ordered_catalog = sorted(
        SPECIES_CATALOG,
        key=lambda sp: (
            0 if sp["slug"] in FEATURED_GEN2_SLUGS else 1,
            FEATURED_GEN2_SLUGS.index(sp["slug"]) if sp["slug"] in FEATURED_GEN2_SLUGS else 99,
        ),
    )
    for sp in ordered_catalog:
        slug = sp["slug"]
        cat_lbl = sp["category"].replace("consumer_", "").replace("retail_", "").replace("_", " ").title()
        card = (
            "<div class='panel'>"
            f"<span class='pill'>{html_lib.escape(cat_lbl)}</span>"
            f"<h2 style='margin:10px 0 6px;font-size:18px'>{html_lib.escape(sp['short_name'])}</h2>"
            f"<p class='mut' style='margin:0 0 12px'>{html_lib.escape(sp['hook'])}</p>"
            "<div style='display:flex;gap:8px;flex-wrap:wrap;align-items:center'>"
            f"<a class='btn sm' href='/app/{html_lib.escape(slug)}'>{html_lib.escape(sp['cta_label'])}</a>"
            f"<a class='btn sec sm' href='/app/{html_lib.escape(slug)}/zh'>中文</a>"
            f"<a class='btn sec sm' href='/app/{html_lib.escape(slug)}/es'>ES</a>"
            f"<a class='btn sec sm' href='/app/{html_lib.escape(slug)}/ja'>日本語</a>"
            "</div></div>"
        )
        if slug in FEATURED_GEN2_SLUGS:
            featured_cards.append(card)
        else:
            archived_cards.append(card)
    whales_cnt = len(((live_bundle or {}).get("whales_feed") or {}).get("whales") or [])
    poly_cnt = len(((live_bundle or {}).get("polymarket_feed") or {}).get("events") or [])
    aave_apy = ((live_bundle or {}).get("aave_feed") or {}).get("supply_apy_pct")
    aave_str = f"{aave_apy:.2f}%" if isinstance(aave_apy, (int, float)) else "Live"

    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Free Browser Apps — AI Photo Studio, Subscription Scanner &amp; Whale Radar</title>"
        f"<style>{SHARED_CSS}</style></head><body><div class='wrap'>"
        "<nav class='top'><a class='brand' href='/app'>Interactive Apps</a>"
        "<div class='nav-links'><a href='/app' class='active'>Featured Apps</a>"
        "<a href='/app/tg-miniapp'>Telegram Mini App</a><a href='/app/creatives'>Gallery</a></div></nav>"
        "<div class='hero'><span class='pill'>Try Free in Your Browser · No Account Required</span>"
        "<h1>Three Free Interactive Consumer Apps</h1>"
        "<p class='lead'>Try every app free right in your browser with zero signup. "
        "Instant one-time unlocks from <strong>$4</strong> with Card, Apple Pay, Google Pay, or USDC — never auto-renewed.</p></div>"
        "<div class='kpi-row'>"
        "<div class='kpi'><div class='lbl'>Featured Apps</div><div class='val'>3 Live</div></div>"
        f"<div class='kpi'><div class='lbl'>Tracked Whales</div><div class='val'>{whales_cnt}</div></div>"
        f"<div class='kpi'><div class='lbl'>Live Markets</div><div class='val'>{poly_cnt}</div></div>"
        f"<div class='kpi'><div class='lbl'>Base USDC Yield</div><div class='val'>{html_lib.escape(aave_str)}</div></div>"
        "</div>"
        f"<div class='grid2'>{''.join(featured_cards)}</div>"
        "<details class='zb-opt' style='margin-top:20px'>"
        "<summary>More Interactive Labs (3 Archived Tools)</summary>"
        f"<div class='grid2' style='margin-top:12px'>{''.join(archived_cards)}</div>"
        "</details>"
        "<footer class='zb-footer' style='margin-top:28px;padding-top:14px;border-top:1px solid var(--bd)'>"
        "<a href='/app/privacy'>Privacy</a><span>·</span>"
        "<a href='/app/terms'>Terms</a><span>·</span>"
        "<a href='/app/refund'>Refund Policy</a><span>·</span>"
        "<a href='mailto:support@fastmesh.dev'>Support</a>"
        "</footer>"
        "</div></body></html>\n"
    )


__all__ = [
    "SPECIES_BRAND_LABELS",
    "SPECIES_CATALOG",
    "SPECIES_BY_SLUG",
    "SPECIES_RENDERERS",
    "execute_ai_glow_remix_request",
    "execute_sub_bleed_send_letter",
    "generate_paid_drama_ending",
    "generate_statutory_refund_letters",
    "get_ai_glow_hd_download",
    "get_paid_drama_chapters",
    "get_pro_whale_feed",
    "redact_whales_for_public_preview",
    "render_species_app",
    "render_species_index",
]
