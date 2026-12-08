#!/usr/bin/env python3
"""Registry of all 6 Live Interactive Pure C-End Micro-Species Apps (`engines/engine3_species/apps`).

STRICT 0% B2B INVARIANT: All 6 apps serve pure consumer impulse, personal finance,
entertainment, or retail trading utilities.
"""
from __future__ import annotations

import html as html_lib
from typing import Any, Callable, Dict, Mapping, Tuple

from .ai_glow_remix import execute_ai_glow_remix_request, render_ai_glow_remix
from .pulse_arena_pool import render_pulse_arena_pool
from .shared_ui import BASE_PAY_TO, SHARED_CSS
from .sub_bleed_killer import (
    execute_sub_bleed_send_letter,
    generate_statutory_refund_letters,
    render_sub_bleed_killer,
)
from .twist_drama_unlock import generate_paid_drama_ending, render_twist_drama_unlock
from .whale_copy_radar import render_whale_copy_radar
from .yield_card_arb import render_yield_card_arb

# Distinct per-species consumer metadata (0% B2B; no uniform synthetic economic columns)
SPECIES_CATALOG: Tuple[Dict[str, Any], ...] = (
    {
        "slug": "ai-glow-remix",
        "name": "AI Glow Studio — 3-Second Photo Glow & Cinematic LUT Remix",
        "short_name": "AI Glow Studio",
        "category": "consumer_photo_studio",
        "b2b_flag": False,
        "hook": "Upload any photo for real Generative AI cinema style transformation + CapCut/Premiere .CUBE 3D LUTs.",
        "primary_tier_usd": 9,
        "tiers_usd": [9, 19, 49],
        "cta_label": "Launch Photo Studio ($9 4K Pack)",
    },
    {
        "slug": "pulse-arena-pool",
        "name": "Pulse Arena — Live Polymarket Odds & Base USDC Pool Calculator",
        "short_name": "Pulse Arena Pool",
        "category": "consumer_prediction_pool",
        "b2b_flag": False,
        "hook": "Inspect live Polymarket 24h volume events, dial Base USDC pool payouts (2.5% rake), and size with 1/4 Kelly.",
        "primary_tier_usd": 9,
        "tiers_usd": [9, 19, 49],
        "pool_rake_bps": 250,
        "cta_label": "Open Live Odds Arena ($9 Pass)",
    },
    {
        "slug": "yield-card-arb",
        "name": "Yield & Card Arb — Live Base Aave V3, Hyperliquid & Cashback Switcher",
        "short_name": "Yield & Card Arb",
        "category": "consumer_fintech_optimizer",
        "b2b_flag": False,
        "hook": "Compare real Base Mainnet Aave V3 USDC APY, live Hyperliquid funding/fees, and cashback cards in 5 seconds.",
        "primary_tier_usd": 9,
        "tiers_usd": [9, 19, 49],
        "cta_label": "Calculate Annual Yield Edge",
    },
    {
        "slug": "sub-bleed-killer",
        "name": "Sub-Bleed Killer — Client-Side Subscription Scanner & Refund Letters",
        "short_name": "Sub-Bleed Killer",
        "category": "consumer_refund_utility",
        "b2b_flag": False,
        "hook": "Drop any bank CSV locally in your browser to expose annual waste -> fire FTC/CFPB/EU refund notices via live AgentMail, PDF & EML.",
        "primary_tier_usd": 9,
        "tiers_usd": [9, 19, 49],
        "cta_label": "Scan Subscriptions Free ($9 Kit)",
    },
    {
        "slug": "twist-drama-unlock",
        "name": "TwistFate — Interactive 3-Choice Micro-Drama & Custom Ending Studio",
        "short_name": "TwistFate Drama",
        "category": "consumer_entertainment",
        "b2b_flag": False,
        "hook": "Play Chapters 1-3 free with branching consequences -> unlock Chapters 4-5 & live Gemini 2.5 Flash AI custom endings.",
        "primary_tier_usd": 9,
        "tiers_usd": [9, 19, 49],
        "cta_label": "Play Chapters 1-3 Free ($9 Season)",
    },
    {
        "slug": "whale-copy-radar",
        "name": "Hyperliquid Whale Radar — Live Mainnet Top-PnL Positions & Alerts",
        "short_name": "Whale Copy Radar",
        "category": "retail_trading_signal",
        "b2b_flag": False,
        "hook": "Search and sort live Hyperliquid top whales & open perp positions -> $19/mo real-time whale alerts.",
        "primary_tier_usd": 19,
        "tiers_usd": [19, 9, 49],
        "cta_label": "Inspect Live Whales ($19/mo)",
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


def render_species_index(live_bundle: Mapping[str, Any] | None = None) -> str:
    """Render `/app` live directory of all 6 pure C-end interactive web apps."""
    cards = []
    for sp in SPECIES_CATALOG:
        slug = sp["slug"]
        cards.append(
            "<div class='panel'>"
            f"<span class='pill'>{html_lib.escape(sp['category'].replace('_', ' '))}</span>"
            f"<h2 style='margin:10px 0 6px;font-size:18px'>{html_lib.escape(sp['short_name'])}</h2>"
            f"<p class='mut' style='margin:0 0 12px'>{html_lib.escape(sp['hook'])}</p>"
            "<div style='display:flex;gap:8px;flex-wrap:wrap;align-items:center'>"
            f"<a class='btn sm' href='/app/{html_lib.escape(slug)}'>{html_lib.escape(sp['cta_label'])}</a>"
            f"<a class='btn sec sm' href='/app/{html_lib.escape(slug)}/zh'>中文</a>"
            f"<a class='btn sec sm' href='/app/{html_lib.escape(slug)}/es'>ES</a>"
            f"<a class='btn sec sm' href='/app/{html_lib.escape(slug)}/ja'>日本語</a>"
            "</div></div>"
        )
    whales_cnt = len(((live_bundle or {}).get("whales_feed") or {}).get("whales") or [])
    poly_cnt = len(((live_bundle or {}).get("polymarket_feed") or {}).get("events") or [])
    aave_apy = ((live_bundle or {}).get("aave_feed") or {}).get("supply_apy_pct")
    aave_str = f"{aave_apy:.4f}%" if isinstance(aave_apy, (int, float)) else "Live Base RPC"

    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Zero-Box Consumer App Factory — 6 Live Interactive C-End Apps</title>"
        f"<style>{SHARED_CSS}</style></head><body><div class='wrap'>"
        "<nav class='top'><a class='brand' href='/app'>Zero-Box C-End Lab</a>"
        "<div class='nav-links'><a href='/'>Hub</a><a href='/app' class='active'>6 Live Apps</a>"
        "<a href='/app/tg-miniapp'>Telegram Mini App</a><a href='/app/creatives'>Ad Creatives</a>"
        "<a href='/app/sitemap.xml'>50-Lang Sitemap</a><a href='/api/species/roas'>Live ROAS</a></div></nav>"
        "<div class='hero'><span class='pill'>Pure Consumer & Retail Trading Apps</span>"
        "<h1>Six Live Interactive Consumer Apps (3-Second Free Try -> 1-Tap Unlock)</h1>"
        "<p class='lead'>Every app below runs live right in your browser with real market data, "
        "1-tap Creem Card/Apple Pay checkout ($9/$19/$49), and instant Base Mainnet USDC verification.</p></div>"
        "<div class='kpi-row'>"
        "<div class='kpi'><div class='lbl'>Live Interactive Apps</div><div class='val'>6 / 6</div></div>"
        f"<div class='kpi'><div class='lbl'>Hyperliquid Whales</div><div class='val'>{whales_cnt}</div></div>"
        f"<div class='kpi'><div class='lbl'>Polymarket Events</div><div class='val'>{poly_cnt}</div></div>"
        f"<div class='kpi'><div class='lbl'>Base Aave V3 USDC</div><div class='val'>{html_lib.escape(aave_str)}</div></div>"
        "</div>"
        f"<div class='grid2'>{''.join(cards)}</div>"
        f"<p class='mut' style='margin-top:28px'>Settlement: Creem Live + Base Mainnet USDC (<code>{BASE_PAY_TO}</code>). "
        "50-language localized matrix live at <code>/app/&lt;slug&gt;/&lt;lang&gt;</code>.</p>"
        "</div></body></html>\n"
    )


__all__ = [
    "SPECIES_CATALOG",
    "SPECIES_BY_SLUG",
    "SPECIES_RENDERERS",
    "execute_ai_glow_remix_request",
    "execute_sub_bleed_send_letter",
    "generate_paid_drama_ending",
    "generate_statutory_refund_letters",
    "render_species_app",
    "render_species_index",
]
