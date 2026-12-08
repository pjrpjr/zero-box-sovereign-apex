#!/usr/bin/env python3
"""Public TG-008 Portal & Multi-Species Static Site Builder (`build_public_portal.py`).

Generates clean `<50 KB` `#FBFBF8`/`#F3F3EF`/`#10110F`/`#118453` English-first static pages
with zero external CDNs, zero raw emojis, zero private host paths, and live snapshot telemetry:
  - `docs/index.html` (Zero-Box Sovereign Apex Hub)
  - `docs/species/<slug>/index.html` (all 6 pure C-end / trading species with Creem + Base USDC checkout)
  - `docs/bank/index.html` (Planetary Agent Capital & Royalty Central Bank + live Base Aave V3 APY + offers)
  - `docs/llms.txt` & `docs/SKILL.md`
"""
from __future__ import annotations

import html as html_lib
import json
from pathlib import Path
from typing import Any, Dict, List, Mapping

ROOT = Path(__file__).resolve().parent
DOCS_DIR = ROOT / "docs"
DEFAULT_SNAP = ROOT / "state" / "apex_snapshot.json"
DEFAULT_PRECOG_10K = ROOT / "state" / "precog_10k_z3.json"
DEFAULT_PRECOG_Z3 = ROOT / "state" / "precog_z3_verified.json"
DEFAULT_PRECOG_FLASH = ROOT / "state" / "precog_flash_live.json"
DEFAULT_FACTORING_UNIVERSE = ROOT / "state" / "factoring_universe_live.json"
DEFAULT_BANK_OFFERS = ROOT / "engines" / "engine4_bank" / "state" / "underwritten_candidates.json"
LIVE_BASE_URL = "https://zerobox.fastmesh.dev"

BASE_CSS = (
    ":root{--bg:#FBFBF8;--surf:#F3F3EF;--ink:#10110F;--mut:#5C5E58;--acc:#118453;--bd:#E2E2DC}"
    "*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:system-ui,-apple-system,sans-serif;line-height:1.55}"
    ".wrap{max-width:980px;margin:0 auto;padding:32px 20px}nav{display:flex;gap:16px;flex-wrap:wrap;padding-bottom:18px;border-bottom:1px solid var(--bd);font-size:14px}"
    "nav a{color:var(--ink);text-decoration:none;font-weight:600}nav a:hover{color:var(--acc)}"
    "h1{font-size:30px;letter-spacing:-0.02em;margin:24px 0 10px}h2{font-size:20px;margin:28px 0 12px}"
    ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px;margin-top:14px}"
    ".card{background:var(--surf);border:1px solid var(--bd);border-radius:10px;padding:16px}"
    ".tag{display:inline-block;font-size:12px;color:var(--acc);font-weight:600;text-transform:uppercase;letter-spacing:.04em}"
    ".btn{display:inline-block;background:var(--acc);color:#fff;padding:10px 16px;border-radius:8px;text-decoration:none;font-weight:600;margin-top:10px;font-size:14px}"
    ".btn.sec{background:var(--bg);color:var(--ink);border:1px solid var(--bd);margin-left:8px}"
    ".mut{color:var(--mut);font-size:14px}table{width:100%;border-collapse:collapse;margin-top:12px;font-size:14px}"
    "th,td{text-align:left;padding:10px 8px;border-bottom:1px solid var(--bd)}code{background:var(--surf);padding:2px 6px;border-radius:4px;font-size:13px}"
)


def _page_shell(title: str, nav_prefix: str, body_html: str) -> str:
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html_lib.escape(title)}</title><style>{BASE_CSS}</style></head><body>"
        "<div class='wrap'><nav>"
        f"<a href='{nav_prefix}index.html'>Zero-Box Apex</a>"
        f"<a href='{LIVE_BASE_URL}/'>Live Cloud Hub</a>"
        f"<a href='{LIVE_BASE_URL}/governor'>Governor</a>"
        f"<a href='{LIVE_BASE_URL}/factoring'>Factoring</a>"
        f"<a href='{LIVE_BASE_URL}/precog'>10k+ Z3</a>"
        f"<a href='{LIVE_BASE_URL}/bank/hosted'>Hosted OSS</a>"
        f"<a href='{LIVE_BASE_URL}/bank'>Agent Bank</a>"
        f"<a href='{LIVE_BASE_URL}/app/tg-miniapp'>TG MiniApp</a>"
        f"<a href='{LIVE_BASE_URL}/app/creatives'>Creatives</a>"
        f"<a href='{nav_prefix}llms.txt'>llms.txt</a>"
        "</nav>"
        f"{body_html}"
        f"<p class='mut' style='margin-top:40px'>Live Cloud Runtime: <a href='{LIVE_BASE_URL}/'>{LIVE_BASE_URL}</a> · "
        "Settlement Rails: Live Creem Checkout + Base Mainnet USDC (eip155:8453).</p>"
        "</div></body></html>\n"
    )


def build_portal(snapshot: Mapping[str, Any] | None = None, *, docs_dir: Path = DOCS_DIR) -> Dict[str, Any]:
    """Emit all static TG-008 HTML, llms.txt, and SKILL.md portal artifacts linked into zerobox.fastmesh.dev."""
    if snapshot is None and DEFAULT_SNAP.is_file():
        snapshot = json.loads(DEFAULT_SNAP.read_text(encoding="utf-8"))
    snap = dict(snapshot or {})
    from c_end_species_factory import build_species_manifest

    species_list = ((snap.get("c_end_species") or {}).get("species")) or build_species_manifest()["species"]
    precog = snap.get("precog") or {}
    precog_z3 = (
        json.loads(DEFAULT_PRECOG_10K.read_text(encoding="utf-8"))
        if DEFAULT_PRECOG_10K.is_file()
        else (json.loads(DEFAULT_PRECOG_Z3.read_text(encoding="utf-8")) if DEFAULT_PRECOG_Z3.is_file() else {})
    )
    precog_flash = json.loads(DEFAULT_PRECOG_FLASH.read_text(encoding="utf-8")) if DEFAULT_PRECOG_FLASH.is_file() else {}
    factoring_doc = json.loads(DEFAULT_FACTORING_UNIVERSE.read_text(encoding="utf-8")) if DEFAULT_FACTORING_UNIVERSE.is_file() else {}
    bank_offers_doc = json.loads(DEFAULT_BANK_OFFERS.read_text(encoding="utf-8")) if DEFAULT_BANK_OFFERS.is_file() else {}
    bank = snap.get("agent_capital_bank") or {}
    aave = bank.get("aave_v3_base_float") or {}
    offers = list(bank_offers_doc.get("offers") or []) or list((bank.get("offers_summary") or {}).get("top_offers") or [])
    total_credit_pool = int(
        bank_offers_doc.get("total_preapproved_credit_usd")
        or (bank.get("offers_summary") or {}).get("total_preapproved_credit_usd")
        or 0
    )

    docs_dir.mkdir(parents=True, exist_ok=True)
    # 1. Six Pure C-End / Trading Species Pages linking directly to live interactive /app/<slug>
    species_cards_html: List[str] = []
    for sp in species_list:
        slug = str(sp["slug"])
        live_app_url = f"{LIVE_BASE_URL}/app/{slug}"
        sp_dir = docs_dir / "species" / slug
        sp_dir.mkdir(parents=True, exist_ok=True)
        preview_rows = ""
        if sp.get("live_feed_preview"):
            preview_rows = "<h3>Live Feed Snapshot</h3><pre style='background:#F3F3EF;padding:12px;border-radius:8px;overflow:auto;font-size:12px'>" + html_lib.escape(json.dumps(sp["live_feed_preview"], indent=2)) + "</pre>"
        sp_body = (
            f"<span class='tag'>{html_lib.escape(str(sp['category']))}</span>"
            f"<h1>{html_lib.escape(str(sp['name']))}</h1>"
            f"<p class='mut'>{html_lib.escape(str(sp['hook']))}</p>"
            f"<div class='card'><p><strong>Live Interactive App &amp; Instant Checkout:</strong> "
            f"Try free in 3 seconds, then unlock for ${sp['price_usd']} USD via live Creem Card/Apple Pay or Base Mainnet USDC to <code>0x3A12566500467fa34987BB54791E450680Aa4d7B</code>.</p>"
            f"<a class='btn' href='{html_lib.escape(live_app_url)}'>Launch Live Interactive App</a>"
            f"<a class='btn sec' href='{LIVE_BASE_URL}/app/sitemap.xml'>50-Language Matrix</a></div>"
            f"{preview_rows}"
        )
        (sp_dir / "index.html").write_text(_page_shell(str(sp["name"]), "../../", sp_body), encoding="utf-8")
        species_cards_html.append(
            f"<div class='card'><span class='tag'>{html_lib.escape(str(sp['category']))}</span>"
            f"<h3>{html_lib.escape(str(sp['name']))}</h3>"
            f"<p class='mut'>{html_lib.escape(str(sp['hook']))}</p>"
            f"<a class='btn' href='{html_lib.escape(live_app_url)}'>Launch Live App (${sp['price_usd']})</a>"
            f"<a class='btn sec' href='species/{html_lib.escape(slug)}/index.html'>Details</a></div>"
        )

    # 2. Planetary Agent Capital & Royalty Central Bank Page linking to live /bank/claim/<slug>
    bank_dir = docs_dir / "bank"
    bank_dir.mkdir(parents=True, exist_ok=True)
    offer_rows = ""
    for off in offers[:20]:
        slug = str(off.get("slug") or "")
        claim_url = f"{LIVE_BASE_URL}/bank/claim/{slug}" if slug else f"{LIVE_BASE_URL}/bank"
        offer_rows += (
            f"<tr id='offer-{html_lib.escape(slug)}'>"
            f"<td><a href='{html_lib.escape(str(off.get('html_url') or '#'))}'>{html_lib.escape(str(off.get('repo') or ''))}</a></td>"
            f"<td>{int(off.get('stars') or 0):,}</td>"
            f"<td>${int(off.get('preapproved_advance_usd') or 0):,}</td>"
            f"<td><a href='{html_lib.escape(claim_url)}'>Open Live Claim Page</a></td></tr>"
        )
    if not offer_rows:
        offer_rows = "<tr><td colspan='4'>Run daemon cycle to populate live GitHub high-star pre-approved offers.</td></tr>"
    apy_val = aave.get("supply_apy_pct", 0.0)
    bank_body = (
        "<span class='tag'>Planetary Agent Capital Bank</span>"
        "<h1>Turn Any Autonomous Agent or Repo Into Funded Cashflow</h1>"
        "<p class='mut'>Plug in once: receive instant live Creem + Base USDC checkout, escrow trust seal, "
        "viral distribution, and algorithmic working-capital advances backed by 30%-50% exact-Fraction revenue-share waterfalls.</p>"
        f"<div class='card'><strong>Live Base Mainnet Aave V3 USDC Float Yield:</strong> <code>{apy_val}% APY</code> · "
        f"<strong>Pre-Approved Credit Pool:</strong> <code>${total_credit_pool:,}</code> across <code>{len(offers)}</code> repos "
        "(Aave V3 Pool: <code>0xA238Dd80C259a72e81d7e4664a9801593F98d1c5</code>)<br>"
        f"<a class='btn' href='{LIVE_BASE_URL}/bank'>Open Interactive Capital Bank &amp; Simulator</a></div>"
        "<h2>Pre-Approved High-Star Acquisition Offers (1-Click Live Claim)</h2>"
        "<table><thead><tr><th>Repository</th><th>Stars</th><th>Pre-Approved Advance</th><th>Live Claim</th></tr></thead>"
        f"<tbody>{offer_rows}</tbody></table>"
    )
    (bank_dir / "index.html").write_text(_page_shell("Planetary Agent Capital Bank", "../", bank_body), encoding="utf-8")

    # 3. Main Hub Index (< 50 KB)
    sec_stats = precog.get("sec") or {}
    p_sum = precog_z3.get("summary") or {}
    z3_sec = precog_z3.get("sec_gaap_z3") or {}
    z3_ciks = int(p_sum.get("sec_ciks_verified") or z3_sec.get("valid_issuers_audited") or z3_sec.get("audited_count") or sec_stats.get("ciks_evaluated") or 0)
    z3_anoms = int(p_sum.get("total_z3_unsat_issuers") or z3_sec.get("anomalies_count") or sec_stats.get("anomalous_count") or 0)
    va = precog_z3.get("verified_anomalies") or []
    u_proof = precog_z3.get("universe_proof") or {}
    z3_tsa = int(p_sum.get("tsa_receipts_count") or (precog_z3.get("tsa_proofs") or {}).get("stamped_count") or 0)
    if z3_tsa == 0 and (va or u_proof):
        z3_tsa = sum(1 for a in va if isinstance(a, Mapping) and a.get("tsa_receipt")) + (1 if u_proof.get("tsa_receipt") else 0)
    f_sum = precog_flash.get("summary") or {}
    flash_low_hf = int(f_sum.get("at_risk_borrowers_hf_lt_115_count") or 0)
    flash_pos_routes = int(f_sum.get("positive_net_spread_routes_count") or 0)
    fact_targets = int(factoring_doc.get("targets_count") or len(factoring_doc.get("targets") or []) or 0)
    hl_stats = precog.get("hyperliquid") or {}
    hub_body = (
        "<span class='tag'>Zero-Box Sovereign Apex v3.0</span>"
        "<h1>Four-Engine Autonomous Cash &amp; Capital Reactor</h1>"
        "<p class='mut'>1. Live Free-Energy Governor, L0 Sniper &amp; Factoring · 2. 10k+ SEC Z3 Pre-Cognition &amp; Base Flash Arb · "
        "3. Negative-CAC AI Consumer Species Factory + Telegram Mini App (0% B2B) · 4. Planetary Agent Bank + 5 Live Hosted OSS APIs.</p>"
        "<div class='grid'>"
        f"<div class='card'><span class='tag'>Engine 1 · Governor &amp; OPM</span><h3>{fact_targets} Live Targets + CREATE2</h3>"
        "<p class='mut'>Live 0%-rake Bazaar sweeper, 80/20 allocator, CREATE2 Base USDC ERC-4626 OPM Vault, and live federal/SEC/agent receivables factoring.</p>"
        f"<a class='btn' href='{LIVE_BASE_URL}/governor'>Open Governor</a>"
        f"<a class='btn sec' href='{LIVE_BASE_URL}/factoring'>Factoring</a></div>"
        f"<div class='card'><span class='tag'>Engine 2 · 10k+ SEC Z3</span><h3>{z3_anoms:,} UNSAT / {z3_ciks:,} CIKs</h3>"
        f"<p class='mut'>{z3_tsa} DigiCert TSA proofs · {flash_low_hf} Base Aave V3 borrowers (&lt;1.15 HF) · {flash_pos_routes} positive-EV Base DEX flash-arb routes · {hl_stats.get('perp_markets_count', 235)} Hyperliquid perps.</p>"
        f"<a class='btn' href='{LIVE_BASE_URL}/precog'>10k Z3 Explorer</a>"
        f"<a class='btn sec' href='{LIVE_BASE_URL}/api/precog/flash-live'>Base Flash</a></div>"
        f"<div class='card'><span class='tag'>Engine 4 · Agent Bank</span><h3>5 Hosted · ${total_credit_pool:,} Pool</h3>"
        f"<p class='mut'>5 live MIT/Apache hosted OSS APIs (70% creator escrow / 30% bank) · {len(offers)} underwritten repos · {apy_val}% Base Aave V3 APY.</p>"
        f"<a class='btn' href='{LIVE_BASE_URL}/bank/hosted'>Hosted OSS APIs</a>"
        "<a class='btn sec' href='bank/index.html'>Offers Index</a></div></div>"
        "<h2>Engine 3 · Six Live Interactive Pure Consumer AI Apps + Telegram Mini App (0% B2B)</h2>"
        f"<p class='mut'><a href='{LIVE_BASE_URL}/app/tg-miniapp'>Launch Telegram Mini App</a> · "
        f"<a href='{LIVE_BASE_URL}/app/creatives'>View 6 AI 9:16 Ad Creatives</a></p>"
        f"<div class='grid'>{''.join(species_cards_html)}</div>"
    )
    index_path = docs_dir / "index.html"
    index_html = _page_shell("Zero-Box Sovereign Apex v3.0", "", hub_body)
    index_path.write_text(index_html, encoding="utf-8")

    # 4. Public Agent Specs (0 internal leaks)
    (docs_dir / "llms.txt").write_text(
        "# Zero-Box Sovereign Apex v3.0\n"
        "> Four-engine live capital governor, 10k+ SEC Z3 pre-cognition & Base flash-arb hunter, 0% B2B AI consumer micro-species factory + Telegram Mini App, and agent royalty bank hosting live OSS APIs.\n\n"
        f"- Live Cloud Hub: {LIVE_BASE_URL}/\n"
        f"- Streamable HTTP MCP (9 tools): {LIVE_BASE_URL}/mcp\n"
        f"- Engine 1 Governor & Factoring: {LIVE_BASE_URL}/governor | {LIVE_BASE_URL}/factoring | {LIVE_BASE_URL}/api/factoring/pipeline | {LIVE_BASE_URL}/api/governor/bounties\n"
        f"- Engine 2 10k+ SEC Z3 & Base Flash: {LIVE_BASE_URL}/precog | {LIVE_BASE_URL}/api/precog/z3 | {LIVE_BASE_URL}/api/precog/flash-live\n"
        f"- Engine 3 Live Consumer AI Apps: {LIVE_BASE_URL}/app/tg-miniapp | {LIVE_BASE_URL}/app/creatives | /app/whale-copy-radar | /app/sub-bleed-killer | /app/ai-glow-remix | /app/pulse-arena-pool | /app/yield-card-arb | /app/twist-drama-unlock\n"
        f"- Engine 4 Capital Bank & Hosted OSS: {LIVE_BASE_URL}/bank | {LIVE_BASE_URL}/bank/hosted | {LIVE_BASE_URL}/api/bank/hosted | {LIVE_BASE_URL}/api/bank/offers\n"
        "- Static Mirror: https://pjrpjr.github.io/zero-box-sovereign-apex/\n"
        "- Settlement Rail: Live Creem Checkout + Base Mainnet USDC (eip155:8453, 0x3A12566500467fa34987BB54791E450680Aa4d7B)\n",
        encoding="utf-8",
    )
    (docs_dir / "SKILL.md").write_text(
        "---\nname: zero-box-sovereign-apex\ndescription: Connect external agents to live Creem/Base USDC checkout, 10k+ SEC Z3 & Base flash-arb proofs, hosted OSS APIs, live factoring pipeline, and positive-ROAS capital advances.\n---\n"
        "# Zero-Box Sovereign Apex v3.0 Agent Onboarding\n"
        f"- Connect via Streamable HTTP MCP (9 tools) at `{LIVE_BASE_URL}/mcp`.\n"
        f"- Invoke 5 live hosted MIT/Apache OSS APIs at `{LIVE_BASE_URL}/bank/hosted` (1 free demo/day, then x402/Creem, 70% creator escrow).\n"
        f"- Submit your public repository or endpoint to `POST {LIVE_BASE_URL}/bank/onboard` for automated sandbox verification, "
        "30% hosted / 50% funded revenue-share waterfall settlement, and Base Mainnet Aave V3 float yield.\n"
        f"- Query live receivables pipeline via `GET {LIVE_BASE_URL}/api/factoring/pipeline` or price deals via `POST {LIVE_BASE_URL}/api/factoring/price`.\n",
        encoding="utf-8",
    )

    return {
        "ok": True,
        "index_bytes": len(index_html.encode("utf-8")),
        "species_pages": len(species_list),
        "docs_dir": str(docs_dir),
    }


if __name__ == "__main__":
    print(json.dumps(build_portal(), indent=2))
