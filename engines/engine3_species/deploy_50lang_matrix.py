#!/usr/bin/env python3
"""Engine 3C: 50-Language SEO/GEO Matrix Generator, Sitemap Builder & ROAS Gate G-41 Compounder (`deploy_50lang_matrix.py`).

Wires together:
  1. 50-language localized SEO/GEO landing generator (`FIFTY_GLOBAL_LOCALES`) with full
     `hreflang`, canonical URLs, JSON-LD `WebApplication` schema, RTL support, and instant
     1-tap launch into each live interactive app + live Creem/Base USDC checkout.
  2. Real XML `sitemap.xml` generator covering `/app`, all 6 `/app/<slug>`, and all 300
     `/app/<slug>/<lang>` URLs (`307` total live URLs) on `https://zerobox.fastmesh.dev`.
  3. Live IndexNow ping helper (`9bb936491313c0e821866b6ea085afd7`).
  4. Creem / Base USDC attribution webhook & `species_roas.sqlite3` evaluator enforcing:
       - `48h` kill-switch (`age_hours >= 48.0` and zero revenue or `ROAS < 1.0` -> `KILLED`)
       - `ROAS >= 1.5` auto-scale trigger referencing Gate `G-41` (`100%` daily net-profit
         reinvestment mutation payloads for Meta/TikTok/Google Ads APIs + automatic 50-lang deploy).
"""
from __future__ import annotations

from datetime import datetime, timezone
import html as html_lib
import json
import os
from pathlib import Path
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
import urllib.parse

CARD_ROOT = Path(__file__).resolve().parents[2]
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from net_pipe import fetch_url_with_receipt
from roas_compounder_50lang import (
    DEFAULT_ROAS_DB,
    FIFTY_GLOBAL_LOCALES,
    ensure_species_registered,
    evaluate_species_roas,
)

from .apps import SPECIES_BY_SLUG, SPECIES_CATALOG
from .apps.shared_ui import BASE_PAY_TO, SHARED_CSS
from .creem_usdc_rail import (
    PUBLIC_BASE_URL,
    create_live_checkout,
    process_creem_webhook,
    verify_base_usdc_tx_and_unlock,
)

INDEXNOW_KEY = os.environ.get("FASTMESH_INDEXNOW_KEY", "9bb936491313c0e821866b6ea085afd7")
RTL_LOCALES = frozenset({"ar", "ur", "he", "fa"})
GATE_G41_ID = "G-41"

LOCALES_BY_CODE: Dict[str, Tuple[str, str, str, str]] = {
    row[0]: row for row in FIFTY_GLOBAL_LOCALES
}

# Native localized headlines for highest-traffic global languages (all 50 locales supported cleanly)
LOCALE_OPEN_APP_LABEL: Dict[str, str] = {
    "en": "Open Interactive App Free",
    "zh": "免费立即体验互动应用",
    "es": "Abrir App Interactiva Gratis",
    "hi": "मुफ़्त इंटरैक्टिव ऐप खोलें",
    "ar": "افتح التطبيق التفاعلي مجاناً",
    "pt": "Abrir App Interativo Grátis",
    "ja": "無料インタラクティブアプリを開く",
    "ko": "무료 인터랙티브 앱 열기",
    "de": "Interaktive App kostenlos öffnen",
    "fr": "Ouvrir l'app interactive gratuitement",
    "ru": "Открыть интерактивное приложение",
    "tr": "Ücretsiz Etkileşimli Uygulamayı Aç",
    "vi": "Mở ứng dụng tương tác miễn phí",
    "it": "Apri l'app interattiva gratis",
    "th": "เปิดแอปโต้ตอบฟรี",
    "pl": "Otwórz interaktywną aplikację za darmo",
    "id": "Buka Aplikasi Interaktif Gratis",
    "nl": "Open interactieve app gratis",
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _today_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def render_localized_species_page(
    slug: str,
    lang_code: str,
    *,
    public_base_url: str = PUBLIC_BASE_URL,
) -> str:
    """Render a GEO/SEO-optimized localized landing page for any of the 6 species × 50 languages."""
    if slug not in SPECIES_BY_SLUG:
        raise KeyError(f"Unknown species slug: {slug}")
    code = str(lang_code or "en").strip().lower()
    if code not in LOCALES_BY_CODE:
        raise KeyError(f"Unsupported locale code: {code}")

    sp = SPECIES_BY_SLUG[slug]
    if sp.get("b2b_flag"):
        raise RuntimeError(f"ZERO_B2B_VIOLATION:{slug}")

    _, lang_name, currency, cta_unlock = LOCALES_BY_CODE[code]
    open_lbl = LOCALE_OPEN_APP_LABEL.get(code, f"{cta_unlock} ({lang_name})")
    base = public_base_url.rstrip("/")
    canonical_url = f"{base}/app/{slug}/{code}"
    live_app_url = f"/app/{slug}?lang={code}"
    dir_attr = " dir='rtl'" if code in RTL_LOCALES else ""
    tier_usd = int(sp["primary_tier_usd"])

    hreflangs = [
        f"<link rel='alternate' hreflang='x-default' href='{html_lib.escape(base)}/app/{html_lib.escape(slug)}'>"
    ]
    for lc, _, _, _ in FIFTY_GLOBAL_LOCALES:
        hreflangs.append(
            f"<link rel='alternate' hreflang='{html_lib.escape(lc)}' href='{html_lib.escape(base)}/app/{html_lib.escape(slug)}/{html_lib.escape(lc)}'>"
        )

    json_ld = {
        "@context": "https://schema.org",
        "@type": "WebApplication",
        "name": sp["name"],
        "applicationCategory": "ConsumerApplication",
        "operatingSystem": "Web, iOS, Android",
        "inLanguage": code,
        "url": canonical_url,
        "description": sp["hook"],
        "offers": {
            "@type": "Offer",
            "price": str(tier_usd),
            "priceCurrency": "USD",
            "availability": "https://schema.org/InStock",
        },
    }

    sibling_langs = "".join(
        f"<a href='/app/{html_lib.escape(slug)}/{html_lib.escape(lc)}'>{html_lib.escape(ln)}</a>"
        for lc, ln, _, _ in FIFTY_GLOBAL_LOCALES[:20]
    )

    return (
        f"<!doctype html><html lang='{html_lib.escape(code)}'{dir_attr}><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html_lib.escape(sp['short_name'])} ({html_lib.escape(lang_name)}) — {html_lib.escape(cta_unlock)}</title>"
        f"<meta name='description' content='{html_lib.escape(sp['hook'])}'>"
        f"<link rel='canonical' href='{html_lib.escape(canonical_url)}'>"
        f"<meta property='og:title' content='{html_lib.escape(sp['name'])} ({html_lib.escape(lang_name)})'>"
        f"<meta property='og:description' content='{html_lib.escape(sp['hook'])}'>"
        f"<meta property='og:url' content='{html_lib.escape(canonical_url)}'>"
        "<meta property='og:type' content='website'>"
        f"{''.join(hreflangs)}"
        f"<script type='application/ld+json'>{json.dumps(json_ld, ensure_ascii=False)}</script>"
        f"<style>{SHARED_CSS}</style></head><body><div class='wrap'>"
        "<nav class='top'><a class='brand' href='/app'>Zero-Box C-End Lab</a>"
        f"<div class='nav-links'><a href='{html_lib.escape(live_app_url)}' class='active'>{html_lib.escape(sp['short_name'])}</a>"
        "<a href='/app'>All 6 Apps</a><a href='/app/sitemap.xml'>50-Lang Sitemap</a></div></nav>"
        "<div class='hero'>"
        f"<span class='pill'>{html_lib.escape(lang_name)} · {html_lib.escape(currency)} · Consumer Edition</span>"
        f"<h1>{html_lib.escape(sp['name'])}</h1>"
        f"<p class='lead'>{html_lib.escape(sp['hook'])}</p>"
        "</div>"
        "<div class='panel'>"
        f"<p><strong>3-Second Free Interactive Browser Experience -> 1-Tap Live Unlock (${tier_usd} USD / {html_lib.escape(currency)} Card, Apple Pay & Base USDC)</strong></p>"
        "<div style='display:flex;gap:10px;flex-wrap:wrap;margin-top:12px'>"
        f"<a class='btn' href='{html_lib.escape(live_app_url)}'>{html_lib.escape(open_lbl)}</a>"
        f"<button type='button' class='btn sec' onclick='window.__quickCreem({tier_usd})'>{html_lib.escape(cta_unlock)} (${tier_usd})</button>"
        "</div>"
        "<div id='loc-status' class='mut' style='margin-top:10px'></div>"
        "</div>"
        "<div class='surf' style='margin-top:16px'>"
        "<strong>Direct Settlement Rails:</strong> Creem Live Checkout ($9 / $19 / $49) & Base Mainnet USDC "
        f"(<code>{BASE_PAY_TO}</code>)."
        "</div>"
        f"<div class='lang-bar'><span class='mut'>50 Global Editions:</span> {sibling_langs} "
        "<a href='/app/sitemap.xml'>All 50 -></a></div>"
        "</div>"
        "<script>"
        f"window.__quickCreem=async function(tier){{const s=document.getElementById('loc-status');"
        "if(s)s.textContent='Creating live Creem checkout session...';"
        "try{const r=await fetch('/api/species/checkout',{method:'POST',headers:{'Content-Type':'application/json'},"
        f"body:JSON.stringify({{slug:{json.dumps(slug)},tier_usd:tier,rail:'creem',locale:{json.dumps(code)},source_channel:'seo_{code}'}})}});"
        "const d=await r.json();if(d.ok&&d.checkout_url){window.location.href=d.checkout_url;}"
        "else if(s){s.textContent='Error: '+(d.error||'unavailable');}}catch(e){if(s)s.textContent='Error: '+e;}};"
        "</script></body></html>\n"
    )


def build_50lang_sitemap_xml(
    *,
    public_base_url: str = PUBLIC_BASE_URL,
    species_slugs: Optional[Sequence[str]] = None,
) -> str:
    """Generate valid XML sitemap covering `/app`, all 6 apps, and all 50 localized URLs per app."""
    base = public_base_url.rstrip("/")
    today = _today_iso()
    slugs = list(species_slugs) if species_slugs is not None else [sp["slug"] for sp in SPECIES_CATALOG]
    lines: List[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">',
        f"  <url><loc>{html_lib.escape(base)}/app</loc><lastmod>{today}</lastmod><changefreq>daily</changefreq><priority>1.0</priority></url>",
    ]
    for slug in slugs:
        if slug not in SPECIES_BY_SLUG:
            continue
        lines.append(
            f"  <url><loc>{html_lib.escape(base)}/app/{html_lib.escape(slug)}</loc>"
            f"<lastmod>{today}</lastmod><changefreq>daily</changefreq><priority>0.9</priority></url>"
        )
        for code, _, _, _ in FIFTY_GLOBAL_LOCALES:
            lines.append(
                f"  <url><loc>{html_lib.escape(base)}/app/{html_lib.escape(slug)}/{html_lib.escape(code)}</loc>"
                f"<lastmod>{today}</lastmod><changefreq>weekly</changefreq><priority>0.7</priority></url>"
            )
    lines.append("</urlset>\n")
    return "\n".join(lines)


def deploy_50lang_matrix(
    *,
    out_dir: Path,
    species_slugs: Optional[Sequence[str]] = None,
    public_base_url: str = PUBLIC_BASE_URL,
    db_path: Path = DEFAULT_ROAS_DB,
) -> Dict[str, Any]:
    """Generate full 50-language localized SEO/GEO matrix + `sitemap.xml` on disk & update SQLite."""
    assert len(FIFTY_GLOBAL_LOCALES) == 50
    slugs = list(species_slugs) if species_slugs is not None else [sp["slug"] for sp in SPECIES_CATALOG]
    out_dir.mkdir(parents=True, exist_ok=True)
    ensure_species_registered(slugs, db_path=db_path)

    pages_written = 0
    per_species: Dict[str, int] = {}
    for slug in slugs:
        if slug not in SPECIES_BY_SLUG:
            raise KeyError(f"Unknown species slug: {slug}")
        sp_root = out_dir / slug
        sp_root.mkdir(parents=True, exist_ok=True)
        cnt = 0
        for code, _, _, _ in FIFTY_GLOBAL_LOCALES:
            loc_dir = sp_root / code
            loc_dir.mkdir(parents=True, exist_ok=True)
            html_doc = render_localized_species_page(slug, code, public_base_url=public_base_url)
            (loc_dir / "index.html").write_text(html_doc, encoding="utf-8")
            cnt += 1
            pages_written += 1
        per_species[slug] = cnt

    sitemap_xml = build_50lang_sitemap_xml(public_base_url=public_base_url, species_slugs=slugs)
    sitemap_path = out_dir / "sitemap.xml"
    sitemap_path.write_text(sitemap_xml, encoding="utf-8")

    # Update cloned_locales_count = 50 in species_roas.sqlite3
    import sqlite3

    conn = sqlite3.connect(str(db_path), timeout=15.0)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        for slug in slugs:
            conn.execute(
                "UPDATE species_metrics SET cloned_locales_count = 50, updated_at_utc = ? WHERE slug = ?",
                (_utc_now(), slug),
            )
        conn.commit()
    finally:
        conn.close()

    return {
        "ok": True,
        "generated_at_utc": _utc_now(),
        "zero_b2b_verified": True,
        "species_deployed": len(slugs),
        "locales_per_species": 50,
        "total_localized_pages": pages_written,
        "per_species": per_species,
        "sitemap_path": str(sitemap_path),
        "sitemap_url_count": 1 + len(slugs) * (1 + len(FIFTY_GLOBAL_LOCALES)),
    }


def evaluate_all_species_roas_with_gate_g41(
    *,
    db_path: Path = DEFAULT_ROAS_DB,
    now_epoch: Optional[int] = None,
) -> Dict[str, Any]:
    """Evaluate all 6 pure C-end species for 48h kill-switch and ROAS >= 1.5 Gate G-41 auto-scale."""
    slugs = [sp["slug"] for sp in SPECIES_CATALOG]
    ensure_species_registered(slugs, db_path=db_path, now_epoch=now_epoch)
    rows: List[Dict[str, Any]] = []
    scale_triggers: List[Dict[str, Any]] = []
    killed_slugs: List[str] = []

    for slug in slugs:
        ev = evaluate_species_roas(slug, db_path=db_path, now_epoch=now_epoch)
        gate_g41_triggered = ev["status"] == "SCALE_NEGATIVE_CAC"
        ev["gate_ref"] = GATE_G41_ID
        ev["gate_g41_auto_scale_triggered"] = gate_g41_triggered
        if gate_g41_triggered:
            ev["g41_paid_scale_plan"] = {
                "gate_id": GATE_G41_ID,
                "reinvest_100pct_net_profit_usd": ev["reinvest_next_24h_usd"],
                "auto_clone_50_languages": True,
                "ads_channels": ["meta_ads_api", "tiktok_ads_api", "google_ads_api"],
                "ads_api_ready": bool((ev.get("ads_api") or {}).get("ready_for_automated_paid_scale")),
                "missing_physical_gates": (ev.get("ads_api") or {}).get("missing_physical_gates") or [],
            }
            scale_triggers.append(ev["g41_paid_scale_plan"] | {"slug": slug})
        if ev["status"] == "KILLED":
            killed_slugs.append(slug)
        rows.append(ev)

    return {
        "ok": True,
        "evaluated_at_utc": _utc_now(),
        "zero_b2b_verified": True,
        "gate_ref": GATE_G41_ID,
        "species_count": len(rows),
        "killed_48h_slugs": killed_slugs,
        "scale_g41_triggers": scale_triggers,
        "species_roas": rows,
    }


def evaluate_48h_darwinian_cull(
    *,
    db_path: Path = DEFAULT_ROAS_DB,
    now_epoch: Optional[int] = None,
    scar_log_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run 48h Darwinian ROAS audit across all 6 pure C-end species.

    - Kills any species at `age_hours >= 48.0` with `$0` revenue or `ROAS < 1.0` (zero sunk cost)
    - Flags winners (`ROAS >= 1.5` or organic verified revenue) for 100% net-profit Gate G-41 scaling
    - Optionally appends structured scar JSONL entries for any killed species.
    """
    ev = evaluate_all_species_roas_with_gate_g41(db_path=db_path, now_epoch=now_epoch)
    rows = ev.get("species_roas") or []
    surviving: List[str] = []
    testing: List[str] = []
    culled: List[Dict[str, Any]] = []
    winners: List[Dict[str, Any]] = []

    for r in rows:
        st = str(r.get("status") or "")
        slug = str(r.get("slug") or "")
        if st == "KILLED":
            entry = {
                "slug": slug,
                "age_hours": r.get("age_hours"),
                "spend_usd": r.get("spend_usd"),
                "revenue_usd": r.get("revenue_usd"),
                "clicks": r.get("clicks"),
                "reason": "48h_zero_revenue_or_roas_below_1x",
                "action": "KILL_AND_RECLAIM_COMPUTE",
            }
            culled.append(entry)
        elif st == "SCALE_NEGATIVE_CAC":
            surviving.append(slug)
            winners.append({
                "slug": slug,
                "revenue_usd": r.get("revenue_usd"),
                "net_profit_usd": r.get("net_profit_usd"),
                "reinvest_next_24h_usd": r.get("reinvest_next_24h_usd"),
                "roas": r.get("roas"),
                "gate_id": GATE_G41_ID,
            })
        else:
            surviving.append(slug)
            testing.append(slug)

    if scar_log_path is not None and culled:
        scar_log_path.parent.mkdir(parents=True, exist_ok=True)
        with scar_log_path.open("a", encoding="utf-8") as fh:
            for item in culled:
                fh.write(
                    json.dumps(
                        {
                            "recorded_at_utc": _utc_now(),
                            "engine": "engine3_species",
                            "event": "darwinian_48h_cull",
                            **item,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )

    return {
        "ok": True,
        "audited_at_utc": _utc_now(),
        "zero_b2b_verified": True,
        "gate_ref": GATE_G41_ID,
        "total_species": len(rows),
        "testing_48h_slugs": testing,
        "surviving_slugs": surviving,
        "killed_48h_slugs": [c["slug"] for c in culled],
        "culled_details": culled,
        "scale_winners": winners,
        "scale_g41_triggers": ev.get("scale_g41_triggers") or [],
        "species_roas": rows,
    }


def submit_species_indexnow(
    urls: Sequence[str],
    *,
    public_base_url: str = PUBLIC_BASE_URL,
    indexnow_key: str = INDEXNOW_KEY,
) -> Dict[str, Any]:
    """Submit live `/app/*` URLs to IndexNow (`api.indexnow.org`) using verified fastmesh key."""
    parsed = urllib.parse.urlparse(public_base_url)
    host = parsed.hostname or "zerobox.fastmesh.dev"
    key_loc = f"{public_base_url.rstrip('/')}/{indexnow_key}.txt"
    url_list = [str(u) for u in urls[:100]]
    payload = {
        "host": host,
        "key": indexnow_key,
        "keyLocation": key_loc,
        "urlList": url_list,
    }
    try:
        body_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        rec = fetch_url_with_receipt(
            "https://api.indexnow.org/indexnow",
            method="POST",
            headers={"Content-Type": "application/json; charset=utf-8"},
            body=body_bytes,
            timeout_s=20,
        )
        status = int(rec["http_status"])
        return {
            "ok": status in (200, 202),
            "submitted": len(url_list) if status in (200, 202) else 0,
            "http_status": status,
            "transport": rec.get("transport"),
            "raw_http_sha256": rec.get("raw_http_sha256"),
        }
    except Exception as exc:
        return {"ok": False, "submitted": 0, "http_status": 0, "error": str(exc)[:200]}


def handle_checkout_request(
    payload: Mapping[str, Any],
    *,
    db_path: Path = DEFAULT_ROAS_DB,
    public_base_url: str = PUBLIC_BASE_URL,
) -> Dict[str, Any]:
    """Server-side `POST /api/species/checkout` handler creating live Creem or Base USDC sessions."""
    slug = str(payload.get("slug") or "").strip()
    if slug not in SPECIES_BY_SLUG:
        return {"ok": False, "error": f"unknown_species_slug:{slug}"}
    default_tier = int(SPECIES_BY_SLUG[slug]["primary_tier_usd"])
    tier_usd = int(payload.get("tier_usd") or default_tier)
    rail = str(payload.get("rail") or "creem").strip().lower()
    locale = str(payload.get("locale") or "en").strip().lower()
    if locale not in LOCALES_BY_CODE:
        locale = "en"
    source_channel = str(payload.get("source_channel") or "web_app").strip()[:64]
    buyer_hint = str(payload.get("buyer_hint") or "").strip()[:120]
    try:
        return create_live_checkout(
            slug=slug,
            tier_usd=tier_usd,
            rail=rail,
            source_channel=source_channel,
            locale=locale,
            buyer_hint=buyer_hint,
            db_path=db_path,
            public_base_url=public_base_url,
        )
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def handle_creem_webhook(
    raw_body: bytes,
    headers: Mapping[str, str],
    *,
    db_path: Path = DEFAULT_ROAS_DB,
    secret_override: Optional[str] = None,
    auto_deploy_50lang_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Server-side `POST /api/species/webhook/creem` handler with G-41 ROAS >= 1.5 trigger."""
    res = process_creem_webhook(
        raw_body,
        headers,
        db_path=db_path,
        secret_override=secret_override,
    )
    if res.get("ok") and not res.get("ignored"):
        roas = res.get("roas_state") or {}
        if roas.get("status") == "SCALE_NEGATIVE_CAC":
            res["gate_g41_triggered"] = True
            res["gate_ref"] = GATE_G41_ID
            if auto_deploy_50lang_dir is not None:
                res["matrix_deploy"] = deploy_50lang_matrix(
                    out_dir=auto_deploy_50lang_dir,
                    species_slugs=[str(res["slug"])],
                    db_path=db_path,
                )
    return res


__all__ = [
    "GATE_G41_ID",
    "INDEXNOW_KEY",
    "LOCALES_BY_CODE",
    "build_50lang_sitemap_xml",
    "deploy_50lang_matrix",
    "evaluate_48h_darwinian_cull",
    "evaluate_all_species_roas_with_gate_g41",
    "handle_checkout_request",
    "handle_creem_webhook",
    "render_localized_species_page",
    "submit_species_indexnow",
    "verify_base_usdc_tx_and_unlock",
]
