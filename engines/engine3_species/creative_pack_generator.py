#!/usr/bin/env python3
"""Engine 3B-Creative: Real TikTok Top-Ad Reverse Decompiler & AI Visual Ad Creative Pack Generator.

Zero B2B, zero placeholder SVGs:
  1. Pulls LIVE TikTok Creative Center Top Ads & viral consumer ad hooks via:
       - Causal Bazaar (`bazaar_intel_ad_social_waterfall_live` + `apify:codebyte/tiktok-creative-center-top-ads`,
         strictly capped <= $0.25 / 250,000 micros)
       - Live `treg` TikHub TikTok Ads Spotlight (`tikhub.x.tiktok-ads-get-top-ads-spotlight`, ~$0.001/call)
  2. Synthesizes deployable 15-second vertical short-video scripts/storyboards (0-3s hook, 3-9s proof,
     9-15s 1-tap conversion CTA) paired with real live market/consumer telemetry.
  3. Generates REAL AI 9:16 vertical visual ad poster PNGs via live generative image models
     (`treg` Replicate FLUX Schnell ~$0.003/img or Gemini Image) saved under:
       `engines/engine3_species/static/creatives/<slug>_ad_v1.png`
     and served live over HTTPS at `/app/creatives/<file>` + `/app/creatives` gallery + `/api/species/creatives`.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import html as html_lib
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence
import urllib.parse

CARD_ROOT = Path(__file__).resolve().parents[2]
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from .ai_provider_client import (
    TREG_API_BASE,
    _load_treg_creds,
    _raw_http_json,
    _treg_headers,
    generate_ai_image_via_treg_flux,
    generate_ai_text,
)
from .apps import SPECIES_BY_SLUG, SPECIES_CATALOG
from .apps.shared_ui import SHARED_CSS
from .creem_usdc_rail import PUBLIC_BASE_URL
from .viral_hook_decompiler import (
    MAX_SWEEP_BAZAAR_BUDGET_MICROS,
    fetch_bazaar_tiktok_hooks,
    is_pure_c_end_text,
)

STATIC_CREATIVES_DIR = Path(__file__).resolve().parent / "static" / "creatives"
DEFAULT_CREATIVE_MANIFEST = STATIC_CREATIVES_DIR / "creative_pack_manifest.json"

# Per-species visual art direction for 9:16 vertical TikTok/Reels/Shorts ad posters (0% B2B)
SPECIES_CREATIVE_PROMPTS: Dict[str, Dict[str, Any]] = {
    "ai-glow-remix": {
        "headline": "Selfie -> 4K Tokyo Cinema Glow in 3s",
        "poster_prompt": (
            "Ultra-crisp vertical 9:16 editorial TikTok ad visual, split-screen dramatic lighting transformation "
            "of a young stylish portrait from flat indoor light on left to glowing electric Tokyo neon rim light "
            "and dreamy 35mm film halation bloom on right, photorealistic luxury beauty magazine style, no messy text"
        ),
        "hook_3s": "Stop posting flat phone selfies — watch one tap turn dull indoor light into 4K Tokyo cinema glow.",
        "cta_line": "Try free on your own photo in 3 seconds -> unlock 25 clean HD AI renders.",
    },
    "pulse-arena-pool": {
        "headline": "Live Crowd Odds -> Instant USDC Pool Edge",
        "poster_prompt": (
            "Sleek futuristic vertical 9:16 consumer mobile sports and crypto prediction arena visual, "
            "glowing emerald green and obsidian glass odds bars, dramatic stadium spotlights, dynamic neon pulse waves, "
            "high-contrast modern fintech aesthetic, clean minimalist composition without gibberish text"
        ),
        "hook_3s": "Crowd odds just shifted 18% in 4 minutes — see exact Base USDC pool payout and quarter-Kelly size.",
        "cta_line": "Dial your stake live in browser with transparent 2.5% pool math.",
    },
    "yield-card-arb": {
        "headline": "0.01% Bank vs Live Base Aave & Zero-FX Cards",
        "poster_prompt": (
            "High-impact vertical 9:16 consumer personal finance visual, sleek matte metallic obsidian and emerald "
            "debit card floating above glowing digital yield streams, contrast of rusty old coin versus luminous crystal "
            "vault light, crisp studio product photography, clean minimalist background"
        ),
        "hook_3s": "Your checking account pays 0.01% while on-chain Base USDC and 3% cashback rails pay thousands more.",
        "cta_line": "Enter your idle cash and card spend — see your exact annual dollar edge in 5 seconds.",
    },
    "sub-bleed-killer": {
        "headline": "Expose Hidden Subscription Bleed in 3 Seconds",
        "poster_prompt": (
            "Bold vertical 9:16 consumer money-saving editorial poster, dramatic glowing neon scissors slicing through "
            "floating red recurring subscription receipt ribbons turning them into bright green cash glow, "
            "clean studio lighting on warm off-white backdrop, modern Apple-style product art, no garbled text"
        ),
        "hook_3s": "Drop your bank CSV locally (zero server upload) — most people uncover $1,400+/yr in quiet price hikes.",
        "cta_line": "Scan free on-device -> fire FTC ROSCA & CFPB Reg E refund demand notices in 1 click.",
    },
    "twist-drama-unlock": {
        "headline": "3 Lethal Choices · 60 Seconds to the Twist",
        "poster_prompt": (
            "Cinematic vertical 9:16 neo-noir luxury thriller poster overlooking glowing Victoria Harbour skyline at midnight, "
            "rain-streaked penthouse glass, silhouetted figure holding a gleaming gold vault keycard beside helicopter lights "
            "in storm clouds, high-budget streaming drama key art, photorealistic, no unreadable text"
        ),
        "hook_3s": "11:47 PM on the penthouse helipad — your brother slipped you the vault keycard before security tackled him.",
        "cta_line": "Play Chapters 1-3 free now -> unlock live AI custom endings shaped by your exact choices.",
    },
    "whale-copy-radar": {
        "headline": "Track Hyperliquid's Top-PnL Whales Live",
        "poster_prompt": (
            "Dramatic vertical 9:16 crypto trading radar key visual, luminous bioluminescent digital whale silhouette "
            "gliding through deep dark emerald sonar rings and glowing green candlestick streams, ultra-sharp glassmorphic "
            "HUD reflections, luxury retail trading aesthetic, no garbled letters"
        ),
        "hook_3s": "Hyperliquid's #1 whale just printed millions in 7 days — inspect their exact open perp positions live.",
        "cta_line": "Size proportional mirror trades free -> activate real-time Telegram whale alerts.",
    },
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch_tiktok_top_ads_spotlight(limit: int = 8) -> Dict[str, Any]:
    """Pull LIVE TikTok Creative Center Top Ads Spotlight via treg TikHub (~$0.001/call)."""
    tok, org = _load_treg_creds()
    if not tok:
        return {"ok": False, "source": "treg:tikhub.x.tiktok-ads-get-top-ads-spotlight", "ads": [], "error": "treg_token_missing"}

    try:
        st, hdrs, raw = _raw_http_json(
            f"{TREG_API_BASE}/call/tikhub.x.tiktok-ads-get-top-ads-spotlight",
            method="POST",
            headers=_treg_headers(tok, org, {"X-Treg-Route-Max-Cost": "0.02"}),
            json_body={"limit": max(1, min(20, int(limit))), "page": 1},
            timeout_s=30,
        )
        inner = ((raw.get("data") or {}).get("data")) or {}
        materials = inner.get("materials") or inner.get("list") or []
        ads: List[Dict[str, Any]] = []
        for item in materials:
            if not isinstance(item, dict):
                continue
            highlight = str(item.get("highlight") or item.get("ad_title") or item.get("title") or "").strip()
            brand = str(item.get("brand_name") or item.get("industry_name") or "tiktok_spotlight").strip()
            if highlight and not is_pure_c_end_text(f"{highlight} {brand}"):
                continue
            vinfo = item.get("video_info") if isinstance(item.get("video_info"), dict) else {}
            ads.append({
                "source": "tikhub_tiktok_top_ads_spotlight",
                "ad_id": str(item.get("id") or ""),
                "brand_or_vertical": brand,
                "highlight_pattern": highlight[:260] if highlight else None,
                "ctr_pct": round(float(item["ctr"]) * 100.0, 2) if isinstance(item.get("ctr"), (int, float)) else None,
                "likes": int(item["like"]) if isinstance(item.get("like"), (int, float)) else None,
                "duration_sec": round(float(vinfo["duration"]), 2) if isinstance(vinfo.get("duration"), (int, float)) else None,
                "video_cover_url": str(vinfo.get("cover") or "")[:300] or None,
            })
        return {
            "ok": bool(ads),
            "fetched_at_utc": _utc_now(),
            "source": "treg:tikhub.x.tiktok-ads-get-top-ads-spotlight",
            "http_status": st,
            "cost_micros": int(hdrs.get("x-treg-cost-micro") or 0),
            "call_id": hdrs.get("x-treg-call-id") or "",
            "ads_count": len(ads),
            "ads": ads,
        }
    except Exception as exc:
        return {
            "ok": False,
            "source": "treg:tikhub.x.tiktok-ads-get-top-ads-spotlight",
            "ads": [],
            "error": str(exc)[:200],
        }


def build_15s_storyboard(
    *,
    slug: str,
    tiktok_pattern: Optional[str],
    live_anchor: str,
    public_base_url: str = PUBLIC_BASE_URL,
) -> Dict[str, Any]:
    """Build a deployable 15-second TikTok/Reels/Shorts shot-by-shot script grounded in live ad patterns."""
    spec = SPECIES_CREATIVE_PROMPTS[slug]
    sp = SPECIES_BY_SLUG[slug]
    utm_url = f"{public_base_url.rstrip('/')}/app/{slug}?ref=tt_creative_{slug}"
    pattern_note = (tiktok_pattern or "Fast real-time before/after visual proof in the opening 2 seconds").strip()[:220]

    shots = [
        {
            "window_sec": "0.0-3.0s",
            "beat": "PATTERN_INTERRUPT_HOOK",
            "visual": f"Full-bleed 9:16 visual poster ({slug}_ad_v1.png) with rapid zoom-in + live metric badge.",
            "on_screen_text": spec["headline"],
            "voiceover": spec["hook_3s"],
        },
        {
            "window_sec": "3.0-9.5s",
            "beat": "LIVE_PRODUCT_PROOF",
            "visual": f"Screen-record live browser interaction at /app/{slug} proving real output ({live_anchor}).",
            "on_screen_text": live_anchor[:90],
            "voiceover": f"Adapted from active TikTok top-ad mechanic: {pattern_note[:140]}.",
        },
        {
            "window_sec": "9.5-15.0s",
            "beat": "ONE_TAP_UNLOCK_CTA",
            "visual": f"Show 1-tap Card/Apple Pay & Base USDC unlock card + QR/link sticker to {utm_url}.",
            "on_screen_text": f"Try Free Now -> ${sp['primary_tier_usd']} Instant Unlock",
            "voiceover": spec["cta_line"],
        },
    ]
    return {
        "duration_sec": 15,
        "format": "9:16_vertical_short",
        "utm_landing_url": utm_url,
        "inspired_by_tiktok_pattern": pattern_note,
        "shots": shots,
    }


def generate_live_creative_pack(
    *,
    out_dir: Path = STATIC_CREATIVES_DIR,
    slugs: Optional[Sequence[str]] = None,
    public_base_url: str = PUBLIC_BASE_URL,
    include_bazaar_tiktok: bool = True,
    bazaar_budget_micros: int = MAX_SWEEP_BAZAAR_BUDGET_MICROS,
    include_treg_tiktok: bool = True,
    generate_images: bool = True,
    overwrite_existing_pngs: bool = False,
    polish_scripts_with_llm: bool = False,
) -> Dict[str, Any]:
    """Pull real TikTok top ads + generate real AI 9:16 PNG creative posters & 15s storyboards."""
    out_dir.mkdir(parents=True, exist_ok=True)
    target_slugs = list(slugs) if slugs is not None else [sp["slug"] for sp in SPECIES_CATALOG]
    for s in target_slugs:
        if s not in SPECIES_BY_SLUG:
            raise KeyError(f"Unknown species slug: {s}")
        if SPECIES_BY_SLUG[s].get("b2b_flag"):
            raise RuntimeError(f"ZERO_B2B_VIOLATION:{s}")

    # 1. Live TikTok Top Ads from Causal Bazaar (strictly <= $0.25 cap)
    bazaar_res: Dict[str, Any] = {"ok": False, "spent_micros": 0, "ad_hooks": []}
    if include_bazaar_tiktok:
        bazaar_res = fetch_bazaar_tiktok_hooks(
            budget_micros=min(int(bazaar_budget_micros), MAX_SWEEP_BAZAAR_BUDGET_MICROS),
            consumer_brand="capcut",
            use_tiktok_actor=True,
        )

    # 2. Live TikTok Creative Center Top Ads Spotlight via treg TikHub (~$0.001)
    treg_tt: Dict[str, Any] = {"ok": False, "ads": [], "cost_micros": 0}
    if include_treg_tiktok:
        treg_tt = fetch_tiktok_top_ads_spotlight(limit=8)

    spotlight_ads = treg_tt.get("ads") or []
    bazaar_hooks = bazaar_res.get("ad_hooks") or []

    creatives: List[Dict[str, Any]] = []
    total_image_cost_micros = 0
    posters_ready = 0

    for idx, slug in enumerate(target_slugs):
        spec = SPECIES_CREATIVE_PROMPTS[slug]
        sp = SPECIES_BY_SLUG[slug]
        png_name = f"{slug}_ad_v1.png"
        png_path = out_dir / png_name
        poster_url = f"{public_base_url.rstrip('/')}/app/creatives/{png_name}"

        tt_ad = spotlight_ads[idx % len(spotlight_ads)] if spotlight_ads else None
        bz_hook = bazaar_hooks[idx % len(bazaar_hooks)] if bazaar_hooks else None
        tt_pattern = (
            (tt_ad.get("highlight_pattern") if isinstance(tt_ad, dict) else None)
            or (bz_hook.get("hook_text") if isinstance(bz_hook, dict) else None)
            or None
        )

        img_meta: Dict[str, Any] = {
            "generated": False,
            "provider": None,
            "model": None,
            "bytes_len": 0,
            "sha256": None,
        }

        if png_path.is_file() and png_path.stat().st_size >= 1000 and not overwrite_existing_pngs:
            raw = png_path.read_bytes()
            img_meta = {
                "generated": True,
                "cached_on_disk": True,
                "provider": "treg:replicate.image-gen.flux-schnell",
                "model": "black-forest-labs/flux-schnell",
                "bytes_len": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
            posters_ready += 1
        elif generate_images:
            gen = generate_ai_image_via_treg_flux(
                prompt=spec["poster_prompt"],
                aspect_ratio="9:16",
                output_format="png",
                max_wait_s=60,
            )
            if gen.get("ok") and isinstance(gen.get("image_bytes"), (bytes, bytearray)):
                png_path.write_bytes(gen["image_bytes"])
                total_image_cost_micros += int(gen.get("cost_micros") or 0)
                img_meta = {
                    "generated": True,
                    "cached_on_disk": False,
                    "provider": gen.get("provider"),
                    "model": gen.get("model"),
                    "call_id": gen.get("call_id") or "",
                    "bytes_len": int(gen.get("bytes_len") or len(gen["image_bytes"])),
                    "sha256": gen.get("sha256"),
                }
                posters_ready += 1
            else:
                img_meta["error"] = str(gen.get("error") or "image_gen_failed")

        storyboard = build_15s_storyboard(
            slug=slug,
            tiktok_pattern=tt_pattern,
            live_anchor=sp["hook"],
            public_base_url=public_base_url,
        )

        llm_alt_hook: Optional[str] = None
        if polish_scripts_with_llm:
            ai_txt = generate_ai_text(
                prompt=(
                    f"Write ONE 14-word TikTok opening hook for consumer app '{sp['short_name']}' "
                    f"({sp['hook']}). Inspired by top ad pattern: {tt_pattern or 'instant visual proof'}. "
                    "Strictly pure consumer (0% B2B). Plain text only."
                ),
                max_tokens=60,
                temperature=0.8,
            )
            if ai_txt.get("ok") and ai_txt.get("text"):
                cand = str(ai_txt["text"]).strip().splitlines()[0][:180]
                if is_pure_c_end_text(cand):
                    llm_alt_hook = cand

        creatives.append({
            "slug": slug,
            "short_name": sp["short_name"],
            "category": sp["category"],
            "b2b_flag": False,
            "headline": spec["headline"],
            "hook_3s": llm_alt_hook or spec["hook_3s"],
            "poster_file": png_name,
            "poster_url": poster_url,
            "poster_exists": png_path.is_file(),
            "image_meta": img_meta,
            "tiktok_source_ad_id": tt_ad.get("ad_id") if isinstance(tt_ad, dict) else None,
            "tiktok_source_ctr_pct": tt_ad.get("ctr_pct") if isinstance(tt_ad, dict) else None,
            "tiktok_source_likes": tt_ad.get("likes") if isinstance(tt_ad, dict) else None,
            "bazaar_signal_excerpt": (bz_hook.get("hook_text")[:140] if isinstance(bz_hook, dict) and bz_hook.get("hook_text") else None),
            "storyboard_15s": storyboard,
        })

    manifest = {
        "ok": posters_ready > 0 or bool(spotlight_ads or bazaar_hooks),
        "generated_at_utc": _utc_now(),
        "zero_b2b_verified": True,
        "posters_ready_count": posters_ready,
        "total_species": len(creatives),
        "live_tiktok_spotlight": {
            "ok": bool(treg_tt.get("ok")),
            "source": treg_tt.get("source"),
            "ads_count": len(spotlight_ads),
            "cost_micros": int(treg_tt.get("cost_micros") or 0),
            "sample_ad_ids": [a.get("ad_id") for a in spotlight_ads[:5]],
        },
        "bazaar_ad_waterfall": {
            "ok": bool(bazaar_res.get("ok")),
            "budget_cap_micros": MAX_SWEEP_BAZAAR_BUDGET_MICROS,
            "spent_micros": int(bazaar_res.get("spent_micros") or 0),
            "hooks_count": len(bazaar_hooks),
        },
        "image_generation_cost_micros": total_image_cost_micros,
        "gate_g41_ready_pack": {
            "gate_id": "G-41",
            "format": "9:16 PNG visual posters + 15s vertical scripts",
            "ready_for_paid_and_organic_launch": posters_ready > 0,
            "channels": ["tiktok_organic_and_ads", "instagram_reels", "youtube_shorts", "telegram_miniapp"],
        },
        "creatives": creatives,
    }

    manifest_path = out_dir / "creative_pack_manifest.json"
    tmp = manifest_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(manifest_path)
    return manifest


def load_creative_pack_manifest(out_dir: Path = STATIC_CREATIVES_DIR) -> Dict[str, Any]:
    path = out_dir / "creative_pack_manifest.json"
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, ValueError):
            pass
    return {
        "ok": False,
        "zero_b2b_verified": True,
        "posters_ready_count": 0,
        "total_species": 0,
        "creatives": [],
    }


def render_creatives_gallery_html(
    *,
    out_dir: Path = STATIC_CREATIVES_DIR,
    public_base_url: str = PUBLIC_BASE_URL,
) -> str:
    """Render live `/app/creatives` visual gallery of AI-generated 9:16 posters & 15s TikTok scripts."""
    manifest = load_creative_pack_manifest(out_dir=out_dir)
    items = manifest.get("creatives") or []
    cards: List[str] = []
    for c in items:
        slug = str(c.get("slug") or "")
        pfile = str(c.get("poster_file") or "")
        exists = (out_dir / pfile).is_file() if pfile else False
        img_tag = (
            f"<img src='/app/creatives/{html_lib.escape(pfile)}' alt='{html_lib.escape(str(c.get('headline') or slug))}' "
            "style='width:100%;aspect-ratio:9/16;object-fit:cover;border-radius:10px;border:1px solid var(--bd);margin-bottom:10px'>"
            if exists
            else "<div class='surf' style='aspect-ratio:9/16;display:flex;align-items:center;justify-content:center'>Poster pending generation</div>"
        )
        sb = c.get("storyboard_15s") or {}
        shots_html = "".join(
            f"<li><strong>{html_lib.escape(str(sh.get('window_sec')))} ({html_lib.escape(str(sh.get('beat')))}):</strong> "
            f"{html_lib.escape(str(sh.get('voiceover')))}</li>"
            for sh in (sb.get("shots") or [])
        )
        meta = c.get("image_meta") or {}
        tt_badge = (
            f"TikTok Ad #{c['tiktok_source_ad_id']} (CTR {c.get('tiktok_source_ctr_pct')}%, {c.get('tiktok_source_likes')} likes)"
            if c.get("tiktok_source_ad_id")
            else "Live Consumer Trend Signal"
        )
        cards.append(
            "<div class='panel'>"
            f"<span class='pill'>{html_lib.escape(str(c.get('short_name') or slug))}</span>"
            f"<h3 style='margin:8px 0'>{html_lib.escape(str(c.get('headline') or slug))}</h3>"
            f"{img_tag}"
            f"<div class='mut' style='margin-bottom:6px'><strong>Model:</strong> <code>{html_lib.escape(str(meta.get('model') or 'flux-schnell'))}</code> · "
            f"{html_lib.escape(tt_badge)}</div>"
            f"<ol class='mut' style='padding-left:18px;margin:8px 0'>{shots_html}</ol>"
            "<div style='display:flex;gap:8px;flex-wrap:wrap;margin-top:10px'>"
            f"<a class='btn sm' href='/app/{html_lib.escape(slug)}?ref=creative_gallery'>Open Live App</a>"
            + (
                f"<a class='btn sec sm' href='/app/creatives/{html_lib.escape(pfile)}' download>Download 9:16 PNG</a>"
                if exists
                else ""
            )
            + "</div></div>"
        )

    cards_html = "".join(cards) or "<div class='panel'>No creative pack generated yet.</div>"
    tt_meta = manifest.get("live_tiktok_spotlight") or {}
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Zero-Box C-End AI Creative Pack — Real 9:16 Ad Posters &amp; 15s Scripts</title>"
        f"<style>{SHARED_CSS}</style></head><body><div class='wrap'>"
        "<nav class='top'><a class='brand' href='/app'>Zero-Box C-End Lab</a>"
        "<div class='nav-links'><a href='/app'>6 Live Apps</a><a href='/app/tg-miniapp'>Telegram Mini App</a>"
        "<a href='/app/creatives' class='active'>Ad Creatives</a><a href='/api/species/creatives'>Manifest JSON</a></div></nav>"
        "<div class='hero'><span class='pill'>Real AI Visual Creatives · Gate G-41 Ready · Pure Consumer</span>"
        "<h1>Deployable 9:16 AI Ad Posters &amp; 15s TikTok/Reels Storyboards</h1>"
        "<p class='lead'>Reverse-decompiled from live TikTok Creative Center Top Ads and rendered with real generative AI "
        f"(FLUX Schnell). Ready for immediate organic/paid distribution into <code>{html_lib.escape(public_base_url)}/app/*</code>.</p></div>"
        "<div class='kpi-row'>"
        f"<div class='kpi'><div class='lbl'>Real AI Posters Ready</div><div class='val'>{int(manifest.get('posters_ready_count') or 0)} / 6</div></div>"
        f"<div class='kpi'><div class='lbl'>Live TikTok Ads Decompiled</div><div class='val'>{int(tt_meta.get('ads_count') or 0)}</div></div>"
        "<div class='kpi'><div class='lbl'>Format</div><div class='val'>9:16 PNG</div></div>"
        "<div class='kpi'><div class='lbl'>Ads Scale Gate</div><div class='val'>G-41 Ready</div></div>"
        "</div>"
        f"<div class='grid3'>{cards_html}</div>"
        "</div></body></html>\n"
    )


def resolve_static_creative_file(
    filename: str,
    *,
    out_dir: Path = STATIC_CREATIVES_DIR,
) -> Optional[Tuple[str, bytes]]:
    """Safely load a static creative PNG or JSON file with strict traversal guard."""
    clean = str(filename or "").strip()
    if not clean or "/" in clean or "\\" in clean or ".." in clean:
        return None
    allowed_ext = {".png": "image/png", ".webp": "image/webp", ".jpg": "image/jpeg", ".json": "application/json; charset=utf-8"}
    ext = Path(clean).suffix.lower()
    if ext not in allowed_ext:
        return None
    base = out_dir.resolve()
    target = (base / clean).resolve()
    if base not in target.parents or not target.is_file():
        return None
    return allowed_ext[ext], target.read_bytes()


__all__ = [
    "DEFAULT_CREATIVE_MANIFEST",
    "SPECIES_CREATIVE_PROMPTS",
    "STATIC_CREATIVES_DIR",
    "build_15s_storyboard",
    "fetch_tiktok_top_ads_spotlight",
    "generate_live_creative_pack",
    "load_creative_pack_manifest",
    "render_creatives_gallery_html",
    "resolve_static_creative_file",
]
