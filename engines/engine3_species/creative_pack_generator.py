#!/usr/bin/env python3
"""Engine 3B-Creative: Consumer Launch Posters & 15-Second Short-Form Video Scripts Generator.

Pure consumer launch asset pipeline (zero placeholder SVGs, honest source attribution):
  1. Generates real 9:16 vertical launch poster PNGs via live generative image models
     (`treg` Replicate FLUX Schnell ~$0.003/img) saved under:
       `engines/engine3_species/static/creatives/<slug>_ad_v1.png`
     and served live over HTTPS at `/app/creatives/<file>` + `/app/creatives` gallery + `/api/species/creatives`.
  2. Synthesizes deployable, product-grounded 15-second vertical short-form video scripts
     (0-3s hook, 3-9.5s live product proof, 9.5-15s 1-tap conversion CTA) for TikTok,
     Instagram Reels, and YouTube Shorts.
  3. Optionally enriches with verified TikTok Creative Center Spotlight ads when available
     (never mislabeling Hacker News or unrelated news/community titles as TikTok top ads).
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import html as html_lib
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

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

_NON_TIKTOK_TITLE_RE = re.compile(
    r"(?:^\s*(?:show|ask|tell|launch)\s+hn\s*:|"
    r"\bstudio\s+thread\s*:|"
    r"\bopencut\b|"
    r"\bfinal\s+cut\s+pro\b|"
    r"\bapple\s+creator\s+studio\b|"
    r"\bwhere\s+did\s+all\s+the\s+wealth\s+go\b|"
    r"^\s*adapted\s+from\s+active\s+tiktok\s+top-ad\s+mechanic\s*:)",
    re.IGNORECASE,
)

# Per-species visual art direction & product-grounded 15s short-form scripts (pure consumer)
SPECIES_CREATIVE_PROMPTS: Dict[str, Dict[str, Any]] = {
    "ai-glow-remix": {
        "headline": "Selfie -> 4K Tokyo Cinema Glow in 3s",
        "poster_prompt": (
            "Ultra-crisp vertical 9:16 editorial TikTok ad visual, split-screen dramatic lighting transformation "
            "of a young stylish portrait from flat indoor light on left to glowing electric Tokyo neon rim light "
            "and dreamy 35mm film halation bloom on right, photorealistic luxury beauty magazine style, no messy text"
        ),
        "hook_3s": "Stop posting flat phone selfies — watch one tap turn dull indoor light into 4K Tokyo cinema glow.",
        "proof_vo": "Upload any portrait right in your browser, watch generative AI restyle the lighting in seconds, and drag the live before/after slider.",
        "cta_line": "Try free on your own photo in 3 seconds -> unlock 25 clean HD AI renders & .CUBE LUTs.",
    },
    "pulse-arena-pool": {
        "headline": "Live Polymarket Odds -> Instant Edge & 1/4 Kelly Sizing",
        "poster_prompt": (
            "Sleek futuristic vertical 9:16 consumer mobile sports and crypto prediction arena visual, "
            "glowing emerald green and obsidian glass odds bars, dramatic stadium spotlights, dynamic neon pulse waves, "
            "high-contrast modern fintech aesthetic, clean minimalist composition without gibberish text"
        ),
        "hook_3s": "Live Polymarket odds just moved fast — calculate your exact binary payout, Expected Value, and 1/4 Kelly size in 3 seconds.",
        "proof_vo": "Tap any live top-volume Polymarket market, dial your probability estimate against market odds, and build independent 2-to-5 leg parlays.",
        "cta_line": "Run the edge calculator free and trade directly on Polymarket -> unlock Pro Edge Scanner & Parlay Builder ($9).",
    },
    "yield-card-arb": {
        "headline": "0.01% Bank vs Live Base Aave & Zero-FX Cards",
        "poster_prompt": (
            "High-impact vertical 9:16 consumer personal finance visual, sleek matte metallic obsidian and emerald "
            "debit card floating above glowing digital yield streams, contrast of rusty old coin versus luminous crystal "
            "vault light, crisp studio product photography, clean minimalist background"
        ),
        "hook_3s": "Your checking account pays 0.01% while on-chain Base USDC and 3% cashback rails pay thousands more.",
        "proof_vo": "Enter your idle cash, monthly card spend, and trading volume to see live Base Aave V3 APY, 0.035% perp fees, and card cashback side by side.",
        "cta_line": "See your exact annual dollar edge in 5 seconds -> export your personal switch plan.",
    },
    "sub-bleed-killer": {
        "headline": "Expose Hidden Subscription Bleed in 3 Seconds",
        "poster_prompt": (
            "Bold vertical 9:16 consumer money-saving editorial poster, dramatic glowing neon scissors slicing through "
            "floating red recurring subscription receipt ribbons turning them into bright green cash glow, "
            "clean studio lighting on warm off-white backdrop, modern Apple-style product art, no garbled text"
        ),
        "hook_3s": "Drop your bank CSV locally (zero server upload) — most people uncover $1,400+/yr in quiet price hikes.",
        "proof_vo": "Every line scans 100% locally in your browser to flag duplicate charges, quiet price jumps, and annual recurring bleed.",
        "cta_line": "Scan free on-device -> generate and send FTC ROSCA & CFPB Reg E refund demand notices in 1 click.",
    },
    "twist-drama-unlock": {
        "headline": "3 Lethal Choices · 60 Seconds to the Twist",
        "poster_prompt": (
            "Cinematic vertical 9:16 neo-noir luxury thriller poster overlooking glowing Victoria Harbour skyline at midnight, "
            "rain-streaked penthouse glass, silhouetted figure holding a gleaming gold vault keycard beside helicopter lights "
            "in storm clouds, high-budget streaming drama key art, photorealistic, no unreadable text"
        ),
        "hook_3s": "11:47 PM on the penthouse helipad — your brother slipped you the vault keycard before security tackled him.",
        "proof_vo": "Play Chapters 1-3 free in your browser as every split-second choice shifts tension, trust, and rival alliances live.",
        "cta_line": "Play Chapters 1-3 free now -> unlock Chapters 4-5 & live AI custom endings shaped by your choices.",
    },
    "whale-copy-radar": {
        "headline": "Track Hyperliquid's Top-PnL Whales Live",
        "poster_prompt": (
            "Dramatic vertical 9:16 crypto trading radar key visual, luminous bioluminescent digital whale silhouette "
            "gliding through deep dark emerald sonar rings and glowing green candlestick streams, ultra-sharp glassmorphic "
            "HUD reflections, luxury retail trading aesthetic, no garbled letters"
        ),
        "hook_3s": "Hyperliquid's #1 whale just printed millions in 7 days — inspect their exact open perp positions live.",
        "proof_vo": "Search and sort Hyperliquid Mainnet leaderboard traders by 24h or 7d PnL, inspect open leverage, and size proportional mirror trades.",
        "cta_line": "Size mirror positions free -> activate real-time whale alerts.",
    },
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _is_non_tiktok_editorial_title(text: Optional[str]) -> bool:
    """Return True if text looks like an unrelated HN/editorial/forum title rather than a verified TikTok ad."""
    s = str(text or "").strip()
    if not s:
        return True
    return bool(_NON_TIKTOK_TITLE_RE.search(s))


def _sanitize_creative_record(item: Mapping[str, Any]) -> Dict[str, Any]:
    """Ensure loaded creative cards have honest source metadata and zero HN-as-TikTok mislabeling."""
    c = dict(item)
    slug = str(c.get("slug") or "").strip()
    spec = SPECIES_CREATIVE_PROMPTS.get(slug) or {}
    has_verified_tiktok = bool(c.get("tiktok_source_ad_id"))

    # Refresh stale Pulse Arena pool copy if reading older on-disk manifest
    if slug == "pulse-arena-pool":
        cur_headline = str(c.get("headline") or "")
        cur_hook = str(c.get("hook_3s") or "")
        if "usdc pool" in cur_headline.lower() or "base usdc" in cur_hook.lower() or "2.5%" in cur_hook.lower():
            c["headline"] = spec.get("headline", cur_headline)
            c["hook_3s"] = spec.get("hook_3s", cur_hook)

    # Never expose Hacker News titles as TikTok ad excerpts
    if not has_verified_tiktok and _is_non_tiktok_editorial_title(c.get("bazaar_signal_excerpt")):
        c["bazaar_signal_excerpt"] = None

    sb_raw = c.get("storyboard_15s")
    if isinstance(sb_raw, Mapping):
        sb = dict(sb_raw)
        if not has_verified_tiktok:
            if _is_non_tiktok_editorial_title(sb.get("inspired_by_tiktok_pattern")):
                sb["inspired_by_tiktok_pattern"] = None
            sb["creative_source"] = "Original FLUX Schnell 9:16 Poster + Product-Grounded 15s Script"
        else:
            sb["creative_source"] = f"Verified TikTok Spotlight Ad #{c['tiktok_source_ad_id']}"

        clean_shots: List[Dict[str, Any]] = []
        for idx, sh_raw in enumerate(sb.get("shots") or []):
            if not isinstance(sh_raw, Mapping):
                continue
            sh = dict(sh_raw)
            vo = str(sh.get("voiceover") or "")
            beat = str(sh.get("beat") or "")
            if (not has_verified_tiktok) and (
                vo.lower().startswith("adapted from active tiktok top-ad mechanic")
                or _is_non_tiktok_editorial_title(vo)
            ):
                sh["voiceover"] = spec.get("proof_vo") or "Screen-record the live consumer app proving instant in-browser value."
            if slug == "pulse-arena-pool":
                if idx == 0 and ("usdc pool" in vo.lower() or "base usdc" in vo.lower()):
                    sh["on_screen_text"] = spec.get("headline", sh.get("on_screen_text", ""))
                    sh["voiceover"] = spec.get("hook_3s", vo)
                elif beat == "LIVE_PRODUCT_PROOF" and (
                    "2.5% rake" in str(sh.get("on_screen_text") or "").lower()
                    or "2.5% rake" in str(sh.get("visual") or "").lower()
                    or "base usdc" in vo.lower()
                    or "base usdc" in str(sh.get("visual") or "").lower()
                ):
                    sh["visual"] = "Screen-record live browser interaction at /app/pulse-arena-pool proving live Polymarket edge, 1/4 Kelly sizing, and independent multi-leg parlays."
                    sh["on_screen_text"] = "Live Polymarket Odds · 0%-Fee Binary Edge & 1/4 Kelly"
                    sh["voiceover"] = spec.get("proof_vo", vo)
                elif beat == "ONE_TAP_UNLOCK_CTA" and "2.5% pool math" in vo.lower():
                    sh["voiceover"] = spec.get("cta_line", vo)
            clean_shots.append(sh)
        sb["shots"] = clean_shots
        c["storyboard_15s"] = sb
    return c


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
    verified_tiktok_ad: bool = False,
) -> Dict[str, Any]:
    """Build a deployable 15-second TikTok/Reels/Shorts script grounded in real product proof."""
    spec = SPECIES_CREATIVE_PROMPTS[slug]
    sp = SPECIES_BY_SLUG[slug]
    utm_url = f"{public_base_url.rstrip('/')}/app/{slug}?ref=creative_{slug}"

    raw_pattern = str(tiktok_pattern or "").strip()[:220]
    usable_pattern = raw_pattern if (raw_pattern and not _is_non_tiktok_editorial_title(raw_pattern)) else ""
    is_verified_tt = bool(verified_tiktok_ad and usable_pattern)

    if is_verified_tt:
        proof_voiceover = f"{spec['proof_vo']} Visual pacing inspired by verified TikTok Spotlight hook: {usable_pattern[:110]}."
        source_basis = "Verified TikTok Creative Center Spotlight + Product Proof"
    elif usable_pattern:
        proof_voiceover = f"Live proof ({usable_pattern[:90]}): {spec['proof_vo']}"
        source_basis = "Product-Grounded 15s Short-Form Script"
    else:
        proof_voiceover = spec["proof_vo"]
        source_basis = "Product-Grounded 15s Short-Form Script"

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
            "voiceover": proof_voiceover,
        },
        {
            "window_sec": "9.5-15.0s",
            "beat": "ONE_TAP_UNLOCK_CTA",
            "visual": f"Show live free result + 1-tap Card/Apple Pay or Base USDC Pro unlock linking to {utm_url}.",
            "on_screen_text": f"Try Free Now -> ${sp['primary_tier_usd']} Pro Unlock",
            "voiceover": spec["cta_line"],
        },
    ]
    return {
        "duration_sec": 15,
        "format": "9:16_vertical_short",
        "utm_landing_url": utm_url,
        "creative_source": source_basis,
        "inspired_by_tiktok_pattern": usable_pattern if is_verified_tt else None,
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
    """Generate real AI 9:16 PNG launch posters & product-grounded 15s short-form video scripts."""
    out_dir.mkdir(parents=True, exist_ok=True)
    target_slugs = list(slugs) if slugs is not None else [sp["slug"] for sp in SPECIES_CATALOG]
    for s in target_slugs:
        if s not in SPECIES_BY_SLUG:
            raise KeyError(f"Unknown species slug: {s}")
        if SPECIES_BY_SLUG[s].get("b2b_flag"):
            raise RuntimeError(f"ZERO_B2B_VIOLATION:{s}")

    # 1. Optional consumer social trend sweep (never mislabeled as TikTok top ads)
    bazaar_res: Dict[str, Any] = {"ok": False, "spent_micros": 0, "ad_hooks": []}
    if include_bazaar_tiktok:
        bazaar_res = fetch_bazaar_tiktok_hooks(
            budget_micros=min(int(bazaar_budget_micros), MAX_SWEEP_BAZAAR_BUDGET_MICROS),
            consumer_brand="capcut",
            use_tiktok_actor=True,
        )

    # 2. Optional LIVE TikTok Creative Center Top Ads Spotlight via treg TikHub (~$0.001)
    treg_tt: Dict[str, Any] = {"ok": False, "ads": [], "cost_micros": 0}
    if include_treg_tiktok:
        treg_tt = fetch_tiktok_top_ads_spotlight(limit=8)

    spotlight_ads = [
        a for a in (treg_tt.get("ads") or [])
        if isinstance(a, dict) and str(a.get("ad_id") or "").strip()
    ]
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
        raw_tt_pattern = tt_ad.get("highlight_pattern") if isinstance(tt_ad, dict) else None
        verified_tt = bool(
            isinstance(tt_ad, dict)
            and tt_ad.get("ad_id")
            and raw_tt_pattern
            and not _is_non_tiktok_editorial_title(raw_tt_pattern)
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
            tiktok_pattern=raw_tt_pattern if verified_tt else None,
            live_anchor=sp["hook"],
            public_base_url=public_base_url,
            verified_tiktok_ad=verified_tt,
        )

        llm_alt_hook: Optional[str] = None
        if polish_scripts_with_llm:
            angle_hint = f"Verified TikTok Spotlight hook: {raw_tt_pattern}" if verified_tt else "Direct instant in-browser consumer proof"
            ai_txt = generate_ai_text(
                prompt=(
                    f"Write ONE 14-word short-form video opening hook for consumer app '{sp['short_name']}' "
                    f"({sp['hook']}). Angle: {angle_hint}. "
                    "Strictly pure consumer. Plain text only."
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
            "source_description": (
                f"Verified TikTok Spotlight Ad #{tt_ad['ad_id']} + FLUX Schnell 9:16 Poster"
                if verified_tt and isinstance(tt_ad, dict)
                else "Original FLUX Schnell 9:16 AI Poster + Product-Grounded 15s Script"
            ),
            "tiktok_source_ad_id": tt_ad.get("ad_id") if verified_tt and isinstance(tt_ad, dict) else None,
            "tiktok_source_ctr_pct": tt_ad.get("ctr_pct") if verified_tt and isinstance(tt_ad, dict) else None,
            "tiktok_source_likes": tt_ad.get("likes") if verified_tt and isinstance(tt_ad, dict) else None,
            "bazaar_signal_excerpt": None,
            "storyboard_15s": storyboard,
        })

    manifest = {
        "ok": posters_ready > 0 or bool(spotlight_ads or bazaar_hooks),
        "generated_at_utc": _utc_now(),
        "zero_b2b_verified": True,
        "posters_ready_count": posters_ready,
        "total_species": len(creatives),
        "live_tiktok_spotlight": {
            "ok": bool(spotlight_ads),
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
            "format": "9:16 PNG launch posters + 15s vertical scripts",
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
                raw_creatives = data.get("creatives")
                if isinstance(raw_creatives, list):
                    data = dict(data)
                    data["creatives"] = [
                        _sanitize_creative_record(c) if isinstance(c, Mapping) else c
                        for c in raw_creatives
                    ]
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
    """Render live `/app/creatives` gallery of Consumer Launch Posters & 15-Second Short-Form Video Scripts."""
    manifest = load_creative_pack_manifest(out_dir=out_dir)
    items = manifest.get("creatives") or []
    cards: List[str] = []
    ready_posters_count = 0

    for raw_c in items:
        if not isinstance(raw_c, Mapping):
            continue
        c = _sanitize_creative_record(raw_c)
        slug = str(c.get("slug") or "")
        pfile = str(c.get("poster_file") or "")
        exists = (out_dir / pfile).is_file() if pfile else False
        if exists:
            ready_posters_count += 1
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
            if isinstance(sh, Mapping)
        )
        meta = c.get("image_meta") or {}
        if c.get("tiktok_source_ad_id"):
            source_badge = (
                f"Verified TikTok Spotlight Ad #{c['tiktok_source_ad_id']} "
                f"(CTR {c.get('tiktok_source_ctr_pct')}%, {c.get('tiktok_source_likes')} likes)"
            )
        else:
            source_badge = "Original AI Launch Poster · Product-Grounded 15s Script"

        cards.append(
            "<div class='panel'>"
            f"<span class='pill'>{html_lib.escape(str(c.get('short_name') or slug))}</span>"
            f"<h3 style='margin:8px 0'>{html_lib.escape(str(c.get('headline') or slug))}</h3>"
            f"{img_tag}"
            f"<div class='mut' style='margin-bottom:6px'><strong>Poster Model:</strong> <code>{html_lib.escape(str(meta.get('model') or 'black-forest-labs/flux-schnell'))}</code> · "
            f"{html_lib.escape(source_badge)}</div>"
            f"<ol class='mut' style='padding-left:18px;margin:8px 0'>{shots_html}</ol>"
            "<div style='display:flex;gap:8px;flex-wrap:wrap;margin-top:10px'>"
            f"<a class='btn sm' href='/app/{html_lib.escape(slug)}?ref=creative_gallery'>Open Live App -&gt;</a>"
            + (
                f"<a class='btn sec sm' href='/app/creatives/{html_lib.escape(pfile)}' download>Download 9:16 PNG</a>"
                if exists
                else ""
            )
            + "</div></div>"
        )

    cards_html = "".join(cards) or "<div class='panel'>No launch posters generated yet.</div>"
    posters_display = max(ready_posters_count, int(manifest.get("posters_ready_count") or 0))
    total_apps = len(SPECIES_CATALOG)

    direct_app_links = "".join(
        f"<a class='btn sec sm' href='/app/{html_lib.escape(sp['slug'])}?ref=creative_gallery'>"
        f"{html_lib.escape(sp['short_name'])} -&gt;</a>"
        for sp in SPECIES_CATALOG
    )

    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Consumer Launch Posters &amp; 15-Second Short-Form Video Scripts — Zero-Box C-End Lab</title>"
        f"<style>{SHARED_CSS}</style></head><body><div class='wrap'>"
        "<nav class='top'><a class='brand' href='/app'>Zero-Box C-End Lab</a>"
        "<div class='nav-links'><a href='/app'>6 Live Apps</a><a href='/app/tg-miniapp'>Telegram Mini App</a>"
        "<a href='/app/creatives' class='active'>Launch Posters</a><a href='/api/species/creatives'>Manifest JSON</a></div></nav>"
        "<div class='hero'><span class='pill'>Pure Consumer Launch Kit · 9:16 AI Posters &amp; 15s Scripts</span>"
        "<h1>Consumer Launch Posters &amp; 15-Second Short-Form Video Scripts</h1>"
        "<p class='lead'>Original 9:16 vertical launch posters generated with FLUX Schnell (Replicate) and "
        "product-grounded 15-second video scripts built for TikTok, Instagram Reels, and YouTube Shorts — "
        f"linking directly to all {total_apps} live consumer apps at <code>{html_lib.escape(public_base_url)}/app/*</code>.</p></div>"
        "<div class='kpi-row'>"
        f"<div class='kpi'><div class='lbl'>9:16 AI Posters Ready</div><div class='val'>{posters_display} / {total_apps}</div><div class='mut'>Rendered via FLUX Schnell</div></div>"
        f"<div class='kpi'><div class='lbl'>Live Consumer Apps</div><div class='val'>{total_apps} / {total_apps}</div><div class='mut'>Direct in-browser tools</div></div>"
        "<div class='kpi'><div class='lbl'>Script Format</div><div class='val'>15s Vertical</div><div class='mut'>Hook · Live Proof · CTA</div></div>"
        "<div class='kpi'><div class='lbl'>Channels Ready</div><div class='val'>Reels · Shorts · TikTok</div><div class='mut'>Organic &amp; paid launch kit</div></div>"
        "</div>"
        "<div class='panel' style='margin-bottom:16px'>"
        "<div style='display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px'>"
        f"<strong>Direct Links to All {total_apps} Pure Consumer Apps</strong>"
        "<span class='mut'>Every poster &amp; script below routes directly to its live interactive app</span>"
        "</div>"
        f"<div style='display:flex;gap:8px;flex-wrap:wrap'>{direct_app_links}</div>"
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
