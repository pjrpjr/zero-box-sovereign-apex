#!/usr/bin/env python3
"""Engine 3 HTTP Router (`species_router.py`) — Mounts all 6 Live Interactive Pure C-End Apps, Real AI APIs, Creatives & Telegram Mini App.

Router signature & return contract:
    `handle_species_request(method, path, body=None, headers=None, *, state_dir=None, live_bundle=None)`
    -> `Optional[Tuple[int, str, bytes | str | dict]]`
       Returns `(status_code, content_type, body)` for matched routes, or `None` if unmatched.

Mounted Routes (STRICT 0% B2B):
  - `GET  /app` | `/app/`                         -> Live directory of all 6 C-end interactive apps
  - `GET  /app/sitemap.xml` | `/sitemap-species.xml` -> 307-URL 50-language XML sitemap
  - `GET  /app/tg-miniapp`                        -> Telegram WebApp SDK Mini App (Whale Alerts + 6 Apps)
  - `GET  /app/creatives`                         -> Live gallery of 9:16 AI Ad Posters & 15s TikTok scripts
  - `GET  /app/creatives/<file>`                  -> Static PNG/JSON AI creative assets
  - `GET  /app/<slug>` | `/app/<slug>/`           -> Live interactive pure C-end web/mobile app
  - `GET  /app/<slug>/<lang>`                     -> Localized SEO/GEO landing (all 50 global languages)
  - `POST /telegram/webhook`                      -> Live Telegram Bot API Update handler
  - `GET  /api/species/catalog`                   -> 6-species catalog (0% B2B verified)
  - `GET  /api/species/capabilities`              -> Safe AI/Email/Telegram capability readiness booleans
  - `GET  /api/species/creatives`                 -> Real AI creative pack manifest JSON
  - `GET  /api/species/telegram/status`           -> Telegram Bot binding status & 1-step BotFather guide
  - `GET  /api/species/hooks`                     -> Live viral hooks decompiler bundle
  - `GET  /api/species/live-data/<slug>`          -> Live market/whale/odds/yield JSON for app hydration
  - `GET  /api/species/roas`                      -> Live ROAS + 48h kill-switch + Gate G-41 triggers
  - `GET  /api/species/roas/darwinian-cull`       -> 48h Darwinian ROAS cull audit report
  - `GET  /api/species/order-status?order_id=...` -> Checkout settlement status + paid unlock token
  - `POST /api/species/checkout`                  -> Live Creem checkout session ($9/$19/$49) + Base USDC info
  - `POST /api/species/verify-unlock`             -> Live Base Mainnet USDC tx receipt verification & unlock
  - `POST /api/species/webhook/creem`             -> Creem HMAC-SHA256 webhook -> ROAS + Gate G-41 trigger
  - `POST /api/species/click`                     -> Affiliate / CTA click attribution into SQLite WAL (skips `X-ZeroBox-Internal: 1`)
  - `POST /api/species/event`                     -> Public telemetry (`click` / `pageview` / `hook_complete` / `checkout_start`; 403 on `verified_revenue`/`ad_spend`)
  - `POST /api/species/ai-glow/remix`             -> REAL server-side Generative AI photo style transform (watermarked free preview)
  - `POST /api/species/ai-glow/download`          -> Paid watermark-free HD portrait delivery from preview cache
  - `POST /api/species/sub-bleed/letters`         -> Paid statutory FTC/CFPB/CA-ARL/EU refund demand letters
  - `POST /api/species/sub-bleed/send-letter`     -> Paid LIVE Resend/AgentMail dispatch + formal PDF/EML generator
  - `POST /api/species/twist-drama/chapters`      -> Paid Chapters 4 & 5 server-side story delivery
  - `POST /api/species/twist-drama/generate-ending` -> Paid LIVE AI custom story finale
  - `POST /api/species/whales/pro-feed`           -> Paid full 25-whale unmasked live feed + RFC-4180 CSV export
  - `POST /api/species/whales/alert-subscribe`    -> Paid Hyperliquid whale alert subscription persistence
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import time
from typing import Any, Dict, Mapping, Optional, Tuple
from urllib.parse import parse_qs, urlsplit

CARD_ROOT = Path(__file__).resolve().parents[2]
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from roas_compounder_50lang import record_attribution_event

from .ai_provider_client import inspect_ai_and_mail_capabilities
from .apps import (
    SPECIES_BY_SLUG,
    SPECIES_CATALOG,
    execute_ai_glow_remix_request,
    execute_sub_bleed_send_letter,
    generate_paid_drama_ending,
    generate_statutory_refund_letters,
    get_ai_glow_hd_download,
    get_ai_glow_remix_job,
    get_paid_drama_chapters,
    get_pro_whale_feed,
    redact_whales_for_public_preview,
    render_species_app,
    render_species_index,
    start_ai_glow_remix_job,
)
from .creative_pack_generator import (
    STATIC_CREATIVES_DIR,
    load_creative_pack_manifest,
    render_creatives_gallery_html,
    resolve_static_creative_file,
)
from .creem_usdc_rail import (
    PUBLIC_BASE_URL,
    check_order_status,
    dispatch_paid_whale_alerts,
    register_whale_alert_subscription,
    verify_base_usdc_tx_and_unlock,
    verify_unlock_token,
)
from .deploy_50lang_matrix import (
    LOCALES_BY_CODE,
    build_50lang_sitemap_xml,
    evaluate_48h_darwinian_cull,
    evaluate_all_species_roas_with_gate_g41,
    handle_checkout_request,
    handle_creem_webhook,
    render_localized_species_page,
)
from .telegram_bot_webhook import (
    get_telegram_binding_status,
    handle_telegram_webhook,
    render_telegram_miniapp_html,
)
from .viral_hook_decompiler import (
    DEFAULT_LIVE_FEED_CACHE,
    mine_viral_hooks_bundle,
)

HTML_CT = "text/html; charset=utf-8"
JSON_CT = "application/json; charset=utf-8"
XML_CT = "application/xml; charset=utf-8"

ALLOWED_PUBLIC_EVENT_TYPES = frozenset({"click", "pageview", "hook_complete", "checkout_start"})
_INTERNAL_PLUMBING_KEYS = frozenset({"b2b_flag", "bazaar_ad_signal", "treg_org", "zero_b2b_verified"})

_MEM_FEED_CACHE: Dict[str, Any] = {"loaded_at": 0.0, "bundle": None}


def _strip_internal_plumbing_keys(obj: Any) -> Any:
    """Recursively strip internal plumbing keys from public `/api/species/live-data/*` payloads."""
    if isinstance(obj, Mapping):
        return {
            k: _strip_internal_plumbing_keys(v)
            for k, v in obj.items()
            if str(k) not in _INTERNAL_PLUMBING_KEYS
        }
    if isinstance(obj, list):
        return [_strip_internal_plumbing_keys(item) for item in obj]
    return obj


def _is_internal_probe(headers: Optional[Mapping[str, str]]) -> bool:
    for k, v in (headers or {}).items():
        if str(k).lower() == "x-zerobox-internal":
            return str(v or "").strip().lower() in ("1", "true", "yes")
    return False


def _header_unlock_token(headers: Optional[Mapping[str, str]]) -> str:
    for k, v in (headers or {}).items():
        if str(k).lower() == "x-unlock-token":
            return str(v or "").strip()
    return ""


def _to_raw_bytes(body: Any) -> bytes:
    if body is None:
        return b""
    if isinstance(body, bytes):
        return body
    if isinstance(body, bytearray):
        return bytes(body)
    if isinstance(body, str):
        return body.encode("utf-8")
    return json.dumps(body, ensure_ascii=False).encode("utf-8")


def _parse_json_body(body: Any) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    if body is None or body == b"" or body == "":
        return {}, None
    if isinstance(body, dict):
        return body, None
    try:
        raw = _to_raw_bytes(body).decode("utf-8")
        obj = json.loads(raw) if raw.strip() else {}
        if not isinstance(obj, dict):
            return None, "json_body_must_be_object"
        return obj, None
    except Exception as exc:
        return None, f"invalid_json:{exc}"


def _session_key_from_headers(headers: Optional[Mapping[str, str]]) -> str:
    norm = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    ip = (
        norm.get("cf-connecting-ip")
        or norm.get("x-forwarded-for", "").split(",")[0].strip()
        or norm.get("x-real-ip")
        or "anon"
    )
    return ip[:64] or "anon"


def _hydrate_bundle_from_disk(state_dir: Path) -> Dict[str, Any]:
    """Load fast cached live feeds from Engine 3 cache or daemon apex_snapshot.json (<5ms)."""
    now = time.time()
    cached = _MEM_FEED_CACHE.get("bundle")
    if isinstance(cached, dict) and (now - float(_MEM_FEED_CACHE.get("loaded_at") or 0.0)) < 120.0:
        return cached

    for e3_cache in (
        state_dir / "engine3_live_feeds_cache.json",
        Path(__file__).resolve().parent / "state" / "engine3_live_feeds_cache.json",
    ):
        if e3_cache.is_file():
            try:
                data = json.loads(e3_cache.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data.get("ok"):
                    _MEM_FEED_CACHE["bundle"] = data
                    _MEM_FEED_CACHE["loaded_at"] = now
                    return data
            except (OSError, ValueError):
                pass

    snap_path = state_dir / "apex_snapshot.json"
    if snap_path.is_file():
        try:
            snap = json.loads(snap_path.read_text(encoding="utf-8"))
            c_end = snap.get("c_end_species") or {}
            bank = snap.get("agent_capital_bank") or {}
            precog = snap.get("precog") or {}
            whales = c_end.get("whales_top") or []
            species_list = c_end.get("species") or []
            poly_events = []
            for sp in species_list:
                if sp.get("slug") == "pulse-arena-pool" and sp.get("live_feed_preview"):
                    poly_events = sp["live_feed_preview"]
            hl_signals = [
                {
                    "coin": s.get("target_id"),
                    "mark_px": s.get("mark_px"),
                    "funding_1h_pct": s.get("funding_1h_pct"),
                    "funding_apr_pct": s.get("funding_apr_pct"),
                    "open_interest_usd": s.get("open_interest_usd"),
                }
                for s in (precog.get("top_signals") or [])
                if s.get("domain") == "hyperliquid_funding_dislocation"
            ]
            synth = {
                "ok": True,
                "served_from_snapshot": True,
                "whales_feed": {"ok": bool(whales), "whales": whales},
                "polymarket_feed": {"ok": bool(poly_events), "events": poly_events},
                "funding_feed": {"ok": bool(hl_signals), "majors": [], "top_funding": hl_signals},
                "aave_feed": bank.get("aave_v3_base_float") or {},
                "apple_feed": {"ok": False, "apps": []},
                "hook_blueprints": [],
            }
            _MEM_FEED_CACHE["bundle"] = synth
            _MEM_FEED_CACHE["loaded_at"] = now
            return synth
        except (OSError, ValueError):
            pass

    return {
        "ok": False,
        "whales_feed": {"ok": False, "whales": []},
        "polymarket_feed": {"ok": False, "events": []},
        "funding_feed": {"ok": False, "majors": [], "top_funding": []},
        "aave_feed": {},
        "apple_feed": {"ok": False, "apps": []},
        "hook_blueprints": [],
    }


def refresh_engine3_live_cache(
    *,
    state_dir: Path = CARD_ROOT / "state",
    include_bazaar_live: bool = False,
) -> Dict[str, Any]:
    """Actively refresh Engine 3 live feeds, persist cache, and dispatch paid whale alerts."""
    cache_path = state_dir / "engine3_live_feeds_cache.json"
    bundle = mine_viral_hooks_bundle(
        include_bazaar_live=include_bazaar_live,
        include_whale_positions_top=25,
        cache_path=cache_path,
        cache_ttl_sec=0,
    )
    _MEM_FEED_CACHE["bundle"] = bundle
    _MEM_FEED_CACHE["loaded_at"] = time.time()
    roas_db = state_dir / "species_roas.sqlite3"
    if bundle.get("ok") and roas_db.is_file():
        try:
            dispatch_paid_whale_alerts(bundle, db_path=roas_db)
        except Exception:
            pass
    return bundle


def handle_species_request(
    method: str,
    path: str,
    body: Any = None,
    headers: Optional[Mapping[str, str]] = None,
    *,
    state_dir: Optional[Path] = None,
    live_bundle: Optional[Mapping[str, Any]] = None,
    public_base_url: str = PUBLIC_BASE_URL,
    creem_webhook_secret: Optional[str] = None,
    creatives_dir: Path = STATIC_CREATIVES_DIR,
) -> Optional[Tuple[int, str, Any]]:
    """Unified HTTP dispatcher for all Engine 3 `/app/*`, `/telegram/webhook`, and `/api/species/*` routes.

    Returns `(status_code: int, content_type: str, body: bytes | str | dict)` or `None` if unmatched.
    """
    meth = str(method or "GET").strip().upper()
    parsed_url = urlsplit(str(path or "/"))
    clean_path = parsed_url.path.rstrip("/") or "/"
    query = parse_qs(parsed_url.query, keep_blank_values=False)

    sdir = Path(state_dir) if state_dir is not None else (CARD_ROOT / "state")
    roas_db = sdir / "species_roas.sqlite3"

    def _get_bundle() -> Mapping[str, Any]:
        if live_bundle is not None:
            return live_bundle
        return _hydrate_bundle_from_disk(sdir)

    # 0. CORS Preflight on any Engine 3 route
    if meth == "OPTIONS" and (
        clean_path == "/app"
        or clean_path.startswith("/app/")
        or clean_path == "/sitemap-species.xml"
        or clean_path == "/telegram/webhook"
        or clean_path.startswith("/api/species")
        or clean_path == "/webhooks/creem/species"
    ):
        return (204, "text/plain; charset=utf-8", b"")

    # 1. XML Sitemap (50 languages × 6 species)
    if meth == "GET" and clean_path in ("/app/sitemap.xml", "/sitemap-species.xml"):
        return (200, XML_CT, build_50lang_sitemap_xml(public_base_url=public_base_url))

    # 2. Telegram Bot Webhook (`POST /telegram/webhook`) & Telegram Mini App (`GET /app/tg-miniapp`)
    if meth == "POST" and clean_path == "/telegram/webhook":
        payload, err = _parse_json_body(body)
        if err or payload is None:
            return (400, JSON_CT, {"ok": False, "error": err or "invalid_json"})
        res = handle_telegram_webhook(
            payload,
            headers=headers,
            db_path=roas_db,
            live_bundle=_get_bundle(),
            public_base_url=public_base_url,
        )
        return (int(res.get("http_status") or 200), JSON_CT, res)

    if meth == "GET" and clean_path == "/app/tg-miniapp":
        return (200, HTML_CT, render_telegram_miniapp_html(_get_bundle(), public_base_url=public_base_url))

    # 3. AI Visual Ad Creatives Gallery & Static PNG Assets (`/app/creatives` & `/app/creatives/<file>`)
    if meth == "GET" and clean_path == "/app/creatives":
        return (200, HTML_CT, render_creatives_gallery_html(out_dir=creatives_dir, public_base_url=public_base_url))

    if meth == "GET" and clean_path.startswith("/app/creatives/"):
        fname = clean_path[len("/app/creatives/") :]
        resolved = resolve_static_creative_file(fname, out_dir=creatives_dir)
        if resolved is None:
            return (404, JSON_CT, {"ok": False, "error": f"creative_asset_not_found:{fname}"})
        return (200, resolved[0], resolved[1])

    # 4. `/app` Legal Pages, Directory, `/app/<slug>` & `/app/<slug>/<lang>`
    if meth == "GET" and clean_path in ("/app/privacy", "/app/terms", "/app/refund"):
        kind = clean_path.rsplit("/", 1)[-1]
        from .apps.shared_ui import SHARED_CSS
        titles = {
            "privacy": "Privacy Policy — Zero-Box Apps",
            "terms": "Terms of Service — Zero-Box Apps",
            "refund": "Refund Policy — Zero-Box Apps",
        }
        bodies = {
            "privacy": (
                "<h1>Privacy Policy</h1>"
                "<p class='lead'>Zero-Box Apps builds privacy-first consumer utilities. No account signup is required to preview any app.</p>"
                "<div class='panel'>"
                "<h3>1. Local-First Processing</h3>"
                "<p>Bank CSV files scanned in Sub-Bleed Killer are parsed 100% inside your browser and are never uploaded to our servers. "
                "Uploaded portrait previews in AI Glow Studio are temporarily cached solely to deliver your paid watermark-free HD download and automatically purged on rolling retention.</p>"
                "<h3>2. Payments &amp; Receipts</h3>"
                "<p>Card and Apple Pay purchases are processed securely by our Merchant of Record. We never see or store full card numbers. "
                "We retain only order IDs, unlock tokens, and optional alert destinations you explicitly provide.</p>"
                "<h3>3. Contact &amp; Deletion Requests</h3>"
                "<p>Email <a href='mailto:support@fastmesh.dev'>support@fastmesh.dev</a> anytime to request deletion of any alert subscription or order record.</p>"
                "</div>"
            ),
            "terms": (
                "<h1>Terms of Service</h1>"
                "<p class='lead'>Clear, plain-English terms for all six Zero-Box Apps consumer web utilities.</p>"
                "<div class='panel'>"
                "<h3>1. One-Time Purchases (No Hidden Subscriptions)</h3>"
                "<p>All passes ($9, $19, and $49) are strictly one-time, tax-inclusive payments with zero auto-renewal or recurring billing.</p>"
                "<h3>2. Informational &amp; Creative Tools</h3>"
                "<p>AI Glow Studio and TwistFate are consumer creative and entertainment apps. Sub-Bleed Killer provides consumer cancellation letter templates and is not a law firm. "
                "Hyperliquid Whale Radar, Pulse Arena, and Yield &amp; Card Arb display live public market data for informational use only and are not financial or investment advice.</p>"
                "<h3>3. Support</h3>"
                "<p>Questions or unlock-key recovery: <a href='mailto:support@fastmesh.dev'>support@fastmesh.dev</a>.</p>"
                "</div>"
            ),
            "refund": (
                "<h1>Refund Policy</h1>"
                "<p class='lead'>Every paid pass on Zero-Box Apps is a single one-time payment — zero recurring charges.</p>"
                "<div class='panel'>"
                "<h3>14-Day Fair Refund Guarantee</h3>"
                "<p>If your paid unlock did not activate cleanly, a generated asset failed to deliver, or you were charged in error, "
                "email <a href='mailto:support@fastmesh.dev'>support@fastmesh.dev</a> within 14 days with your order ID or payment receipt for a prompt full refund or instant unlock restoration.</p>"
                "<h3>No Auto-Renewal</h3>"
                "<p>Because all $9, $19, and $49 passes are one-time purchases, you never need to cancel a subscription to prevent future charges.</p>"
                "</div>"
            ),
        }
        legal_html = (
            "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{titles[kind]}</title><style>{SHARED_CSS}</style></head><body><div class='wrap'>"
            "<nav class='top'><a class='brand' href='/app'>Zero-Box Apps</a>"
            "<div class='nav-links'><a href='/app'>All Apps</a></div></nav>"
            f"<div class='hero'><span class='pill'>Consumer Policy</span>{bodies[kind]}</div>"
            "<footer class='zb-footer'><a href='/app/privacy'>Privacy</a><span>·</span>"
            "<a href='/app/terms'>Terms</a><span>·</span><a href='/app/refund'>Refund Policy</a><span>·</span>"
            "<a href='mailto:support@fastmesh.dev'>Support</a></footer></div></body></html>\n"
        )
        return (200, HTML_CT, legal_html)

    if meth == "GET" and clean_path == "/app":
        return (200, HTML_CT, render_species_index(_get_bundle()))

    if meth == "GET" and clean_path.startswith("/app/"):
        parts = [p for p in clean_path.split("/") if p]
        if len(parts) == 2:
            slug = parts[1]
            if slug in SPECIES_BY_SLUG:
                lang_param = (query.get("lang") or ["en"])[0].strip().lower()
                if lang_param not in LOCALES_BY_CODE:
                    lang_param = "en"
                return (200, HTML_CT, render_species_app(slug, _get_bundle(), lang=lang_param))
            return (404, JSON_CT, {"ok": False, "error": f"unknown_species_app:{slug}"})
        if len(parts) == 3:
            slug, lang_code = parts[1], parts[2].lower()
            if slug in SPECIES_BY_SLUG and lang_code in LOCALES_BY_CODE:
                return (
                    200,
                    HTML_CT,
                    render_localized_species_page(slug, lang_code, public_base_url=public_base_url),
                )
            return (404, JSON_CT, {"ok": False, "error": f"unknown_species_or_locale:{slug}/{lang_code}"})
        return (404, JSON_CT, {"ok": False, "error": "not_found"})

    # 5. `/api/species/*` & `/webhooks/creem/species`
    is_species_api = clean_path.startswith("/api/species") or clean_path == "/webhooks/creem/species"
    if not is_species_api:
        return None

    if meth == "GET" and clean_path == "/api/species/catalog":
        return (
            200,
            JSON_CT,
            {
                "ok": True,
                "zero_b2b_verified": True,
                "species_count": len(SPECIES_CATALOG),
                "locales_supported": len(LOCALES_BY_CODE),
                "telegram_miniapp_url": f"{public_base_url.rstrip('/')}/app/tg-miniapp",
                "creatives_gallery_url": f"{public_base_url.rstrip('/')}/app/creatives",
                "species": list(SPECIES_CATALOG),
            },
        )

    if meth == "GET" and clean_path == "/api/species/capabilities":
        return (200, JSON_CT, {"ok": True, "zero_b2b_verified": True, **inspect_ai_and_mail_capabilities()})

    if meth == "GET" and clean_path == "/api/species/creatives":
        return (200, JSON_CT, load_creative_pack_manifest(out_dir=creatives_dir))

    if meth == "GET" and clean_path == "/api/species/telegram/status":
        return (200, JSON_CT, get_telegram_binding_status(db_path=roas_db, public_base_url=public_base_url))

    if meth == "GET" and clean_path == "/api/species/hooks":
        bundle = _get_bundle()
        return (
            200,
            JSON_CT,
            {
                "ok": True,
                "zero_b2b_verified": True,
                "hook_blueprints": bundle.get("hook_blueprints") or [],
                "bazaar_hooks": bundle.get("bazaar_hooks") or {},
                "apple_top_free": (bundle.get("apple_feed") or {}).get("apps") or [],
            },
        )

    if meth == "GET" and clean_path == "/api/species/roas":
        return (200, JSON_CT, evaluate_all_species_roas_with_gate_g41(db_path=roas_db))

    if meth == "GET" and clean_path == "/api/species/roas/darwinian-cull":
        return (200, JSON_CT, evaluate_48h_darwinian_cull(db_path=roas_db))

    if meth == "GET" and clean_path == "/api/species/order-status":
        tok_param = (query.get("unlock_token") or [""])[0].strip()
        slug_param = (query.get("slug") or [""])[0].strip()
        if tok_param and slug_param:
            ver = verify_unlock_token(tok_param, slug=slug_param, db_path=roas_db)
            if ver.get("valid"):
                return (
                    200,
                    JSON_CT,
                    {
                        "ok": True,
                        "status": "PAID",
                        "unlock_token": tok_param,
                        "order_id": ver["order_id"],
                        "slug": ver["slug"],
                        "tier_usd": ver["tier_usd"],
                        "rail": ver["rail"],
                        "settled_at_utc": ver["settled_at_utc"],
                    },
                )
            return (404, JSON_CT, {"ok": False, "error": str(ver.get("reason") or "invalid_unlock_token")})
        oid = (query.get("order_id") or [""])[0]
        res = check_order_status(order_id=oid, db_path=roas_db, reconcile_live=True)
        return (200 if res.get("ok") else 404, JSON_CT, res)

    if meth == "GET" and clean_path.startswith("/api/species/live-data/"):
        slug = clean_path.rsplit("/", 1)[-1]
        if slug not in SPECIES_BY_SLUG:
            return (404, JSON_CT, {"ok": False, "error": f"unknown_species_slug:{slug}"})
        force_live = (query.get("refresh") or ["0"])[0] == "1"
        bundle = refresh_engine3_live_cache(state_dir=sdir, include_bazaar_live=False) if force_live else _get_bundle()
        if slug == "whale-copy-radar":
            whales_feed = bundle.get("whales_feed") or {}
            raw_whales = whales_feed.get("whales") or []
            tok = _header_unlock_token(headers) or (query.get("unlock_token") or [""])[0].strip()
            ver = verify_unlock_token(tok, slug="whale-copy-radar", db_path=roas_db) if tok else {"valid": False}
            if ver.get("valid"):
                whales_out = list(raw_whales)[:25]
                pro_unlocked = True
            else:
                whales_out = redact_whales_for_public_preview(raw_whales)
                pro_unlocked = False
            return (
                200,
                JSON_CT,
                _strip_internal_plumbing_keys({
                    "ok": True,
                    "slug": slug,
                    "pro_unlocked": pro_unlocked,
                    "fetched_at_utc": str(whales_feed.get("fetched_at_utc") or bundle.get("mined_at_utc") or ""),
                    "whales": whales_out,
                }),
            )
        if slug == "pulse-arena-pool":
            return (
                200,
                JSON_CT,
                _strip_internal_plumbing_keys({
                    "ok": True,
                    "slug": slug,
                    "events": (bundle.get("polymarket_feed") or {}).get("events") or [],
                    "majors": (bundle.get("funding_feed") or {}).get("majors") or [],
                }),
            )
        if slug == "yield-card-arb":
            return (
                200,
                JSON_CT,
                _strip_internal_plumbing_keys({
                    "ok": True,
                    "slug": slug,
                    "aave_v3_base": bundle.get("aave_feed") or {},
                    "hyperliquid_funding": (bundle.get("funding_feed") or {}).get("top_funding") or [],
                }),
            )
        return (
            200,
            JSON_CT,
            _strip_internal_plumbing_keys({
                "ok": True,
                "slug": slug,
                "apple_top_free": (bundle.get("apple_feed") or {}).get("apps") or [],
                "hook_blueprints": bundle.get("hook_blueprints") or [],
            }),
        )

    if meth == "POST" and clean_path == "/api/species/checkout":
        payload, err = _parse_json_body(body)
        if err or payload is None:
            return (400, JSON_CT, {"ok": False, "error": err or "invalid_json"})
        res = handle_checkout_request(payload, db_path=roas_db, public_base_url=public_base_url)
        return (200 if res.get("ok") else 400, JSON_CT, res)

    if meth == "POST" and clean_path == "/api/species/verify-unlock":
        payload, err = _parse_json_body(body)
        if err or payload is None:
            return (400, JSON_CT, {"ok": False, "error": err or "invalid_json"})
        slug = str(payload.get("slug") or "").strip()
        if slug not in SPECIES_BY_SLUG:
            return (400, JSON_CT, {"ok": False, "error": f"unknown_species_slug:{slug}"})
        tx_hash = str(payload.get("tx_hash") or "").strip()
        tier_usd = int(payload.get("tier_usd") or SPECIES_BY_SLUG[slug]["primary_tier_usd"])
        order_id = str(payload.get("order_id") or "").strip()
        res = verify_base_usdc_tx_and_unlock(
            tx_hash=tx_hash,
            slug=slug,
            tier_usd=tier_usd,
            order_id=order_id,
            db_path=roas_db,
        )
        return (200 if res.get("ok") else 402, JSON_CT, res)

    if meth == "POST" and clean_path in ("/api/species/webhook/creem", "/webhooks/creem/species"):
        raw = _to_raw_bytes(body)
        res = handle_creem_webhook(
            raw,
            headers or {},
            db_path=roas_db,
            secret_override=creem_webhook_secret,
        )
        code = int(res.get("http_status") or (200 if res.get("ok") else 400))
        return (code, JSON_CT, res)

    if meth == "POST" and clean_path == "/api/species/event":
        payload, err = _parse_json_body(body)
        if err or payload is None:
            return (400, JSON_CT, {"ok": False, "error": err or "invalid_json"})
        ev_type = str(payload.get("event_type") or "").strip().lower()
        if ev_type not in ALLOWED_PUBLIC_EVENT_TYPES:
            return (
                403,
                JSON_CT,
                {
                    "ok": False,
                    "error": f"forbidden_public_event_type:{ev_type or 'missing'}",
                    "allowed_event_types": sorted(ALLOWED_PUBLIC_EVENT_TYPES),
                },
            )
        if _is_internal_probe(headers):
            return (200, JSON_CT, {"ok": True, "skipped": "internal_probe"})
        slug = str(payload.get("slug") or "").strip()
        if slug not in SPECIES_BY_SLUG:
            return (400, JSON_CT, {"ok": False, "error": f"unknown_species_slug:{slug}"})
        try:
            out = record_attribution_event(
                slug=slug,
                event_type=ev_type,
                amount_micros=0,
                source_channel=str(payload.get("source_channel") or "organic")[:64],
                external_ref=str(payload.get("external_ref") or "")[:180],
                db_path=roas_db,
            )
            return (200, JSON_CT, out)
        except Exception as exc:
            return (400, JSON_CT, {"ok": False, "error": str(exc)})

    if meth == "POST" and clean_path == "/api/species/click":
        if _is_internal_probe(headers):
            return (200, JSON_CT, {"ok": True, "skipped": "internal_probe"})
        payload, err = _parse_json_body(body)
        if err or payload is None:
            return (400, JSON_CT, {"ok": False, "error": err or "invalid_json"})
        slug = str(payload.get("slug") or "").strip()
        if slug not in SPECIES_BY_SLUG:
            return (400, JSON_CT, {"ok": False, "error": f"unknown_species_slug:{slug}"})
        out = record_attribution_event(
            slug=slug,
            event_type="click",
            amount_micros=0,
            source_channel=str(payload.get("source_channel") or "ui_cta")[:64],
            external_ref=str(payload.get("external_ref") or "")[:120],
            db_path=roas_db,
        )
        return (200, JSON_CT, {"ok": True, "roas": out})

    if meth == "POST" and clean_path == "/api/species/ai-glow/remix":
        payload, err = _parse_json_body(body)
        if err or payload is None:
            return (400, JSON_CT, {"ok": False, "error": err or "invalid_json"})
        if payload.get("async_mode"):
            res = start_ai_glow_remix_job(
                payload,
                db_path=roas_db,
                session_key=_session_key_from_headers(headers),
            )
            return (int(res.get("http_status") or 202), JSON_CT, res)
        res = execute_ai_glow_remix_request(
            payload,
            db_path=roas_db,
            session_key=_session_key_from_headers(headers),
        )
        return (int(res.get("http_status") or (200 if res.get("ok") else 503)), JSON_CT, res)

    if meth == "GET" and clean_path == "/api/species/ai-glow/job":
        job_id = str((query.get("job_id") or [""])[0]).strip()
        res = get_ai_glow_remix_job(job_id, session_key=_session_key_from_headers(headers))
        return (int(res.get("http_status") or (200 if res.get("ok") else 404)), JSON_CT, res)

    if meth == "POST" and clean_path == "/api/species/ai-glow/download":
        payload, err = _parse_json_body(body)
        if err or payload is None:
            return (400, JSON_CT, {"ok": False, "error": err or "invalid_json"})
        preview_id = str(payload.get("preview_id") or "").strip()
        tok = str(payload.get("unlock_token") or "").strip() or _header_unlock_token(headers)
        res = get_ai_glow_hd_download(preview_id, tok, db_path=roas_db)
        return (int(res.get("http_status") or (200 if res.get("ok") else 400)), JSON_CT, res)

    if meth == "POST" and clean_path == "/api/species/sub-bleed/letters":
        payload, err = _parse_json_body(body)
        if err or payload is None:
            return (400, JSON_CT, {"ok": False, "error": err or "invalid_json"})
        tok = str(payload.get("unlock_token") or "").strip() or _header_unlock_token(headers)
        ver = verify_unlock_token(tok, slug="sub-bleed-killer", db_path=roas_db)
        if not ver.get("valid"):
            return (
                402,
                JSON_CT,
                {
                    "ok": False,
                    "error": f"payment_required:{ver.get('reason')}",
                    "checkout_endpoint": "/api/species/checkout",
                    "price_usd": 9,
                },
            )
        subs = payload.get("subscriptions") or []
        if not isinstance(subs, list) or not subs:
            return (400, JSON_CT, {"ok": False, "error": "subscriptions_list_required"})
        letters = generate_statutory_refund_letters(
            consumer_name=str(payload.get("consumer_name") or "Cardholder"),
            consumer_email=str(payload.get("consumer_email") or ""),
            jurisdiction=str(payload.get("jurisdiction") or "US_FEDERAL"),
            subscriptions=subs[:30],
        )
        return (200, JSON_CT, {"ok": True, "order_id": ver["order_id"], "letters_count": len(letters), "letters": letters})

    if meth == "POST" and clean_path == "/api/species/sub-bleed/send-letter":
        payload, err = _parse_json_body(body)
        if err or payload is None:
            return (400, JSON_CT, {"ok": False, "error": err or "invalid_json"})
        res = execute_sub_bleed_send_letter(payload, db_path=roas_db)
        return (int(res.get("http_status") or (200 if res.get("ok") else 400)), JSON_CT, res)

    if meth == "POST" and clean_path == "/api/species/twist-drama/chapters":
        payload, err = _parse_json_body(body)
        if err or payload is None:
            return (400, JSON_CT, {"ok": False, "error": err or "invalid_json"})
        tok = str(payload.get("unlock_token") or "").strip() or _header_unlock_token(headers)
        res = get_paid_drama_chapters(tok, db_path=roas_db)
        return (int(res.get("http_status") or (200 if res.get("ok") else 402)), JSON_CT, res)

    if meth == "POST" and clean_path == "/api/species/twist-drama/generate-ending":
        payload, err = _parse_json_body(body)
        if err or payload is None:
            return (400, JSON_CT, {"ok": False, "error": err or "invalid_json"})
        res = generate_paid_drama_ending(payload, db_path=roas_db)
        return (int(res.get("http_status") or (200 if res.get("ok") else 400)), JSON_CT, res)

    if meth == "POST" and clean_path == "/api/species/whales/pro-feed":
        payload, err = _parse_json_body(body)
        if err or payload is None:
            return (400, JSON_CT, {"ok": False, "error": err or "invalid_json"})
        tok = str(payload.get("unlock_token") or "").strip() or _header_unlock_token(headers)
        res = get_pro_whale_feed(tok, _get_bundle(), db_path=roas_db)
        return (int(res.get("http_status") or (200 if res.get("ok") else 402)), JSON_CT, res)

    if meth == "POST" and clean_path == "/api/species/whales/alert-subscribe":
        payload, err = _parse_json_body(body)
        if err or payload is None:
            return (400, JSON_CT, {"ok": False, "error": err or "invalid_json"})
        res = register_whale_alert_subscription(
            unlock_token=str(payload.get("unlock_token") or "") or _header_unlock_token(headers),
            wallet_filter=str(payload.get("wallet_filter") or "TOP_25_HYPERLIQUID"),
            min_position_usd=float(payload.get("min_position_usd") or 100_000.0),
            destination_channel=str(payload.get("destination_channel") or "email"),
            destination_target=str(payload.get("destination_target") or ""),
            db_path=roas_db,
        )
        code = 200 if res.get("ok") else (402 if "unlock_required" in str(res.get("error")) else 400)
        return (code, JSON_CT, res)

    return (404, JSON_CT, {"ok": False, "error": f"species_route_not_found:{meth} {clean_path}"})


__all__ = [
    "handle_species_request",
    "refresh_engine3_live_cache",
]
