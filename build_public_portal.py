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

BASE_CSS = (
    ":root{--bg:#FBFBF8;--surf:#F3F3EF;--ink:#10110F;--mut:#5C5E58;--acc:#118453;--bd:#E2E2DC}"
    "*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:system-ui,-apple-system,sans-serif;line-height:1.55}"
    ".wrap{max-width:960px;margin:0 auto;padding:32px 20px}nav{display:flex;gap:18px;flex-wrap:wrap;padding-bottom:18px;border-bottom:1px solid var(--bd);font-size:14px}"
    "nav a{color:var(--ink);text-decoration:none;font-weight:600}nav a:hover{color:var(--acc)}"
    "h1{font-size:30px;letter-spacing:-0.02em;margin:24px 0 10px}h2{font-size:20px;margin:28px 0 12px}"
    ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px;margin-top:14px}"
    ".card{background:var(--surf);border:1px solid var(--bd);border-radius:10px;padding:16px}"
    ".tag{display:inline-block;font-size:12px;color:var(--acc);font-weight:600;text-transform:uppercase;letter-spacing:.04em}"
    ".btn{display:inline-block;background:var(--acc);color:#fff;padding:10px 16px;border-radius:8px;text-decoration:none;font-weight:600;margin-top:10px;font-size:14px}"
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
        f"<a href='{nav_prefix}bank/index.html'>Agent Capital Bank</a>"
        f"<a href='{nav_prefix}species/whale-copy-radar/index.html'>Whale Radar</a>"
        f"<a href='{nav_prefix}species/pulse-arena-pool/index.html'>Pulse Arena</a>"
        f"<a href='{nav_prefix}llms.txt'>llms.txt</a>"
        "</nav>"
        f"{body_html}"
        "<p class='mut' style='margin-top:40px'>Settlement Rails: Creem Live Checkout + Base Mainnet USDC (eip155:8453).</p>"
        "</div></body></html>\n"
    )


def build_portal(snapshot: Mapping[str, Any] | None = None, *, docs_dir: Path = DOCS_DIR) -> Dict[str, Any]:
    """Emit all static TG-008 HTML, llms.txt, and SKILL.md portal artifacts."""
    if snapshot is None and DEFAULT_SNAP.is_file():
        snapshot = json.loads(DEFAULT_SNAP.read_text(encoding="utf-8"))
    snap = dict(snapshot or {})
    from c_end_species_factory import C_END_SPECIES_CATALOG, build_species_manifest

    species_list = ((snap.get("c_end_species") or {}).get("species")) or build_species_manifest()["species"]
    precog = snap.get("precog") or {}
    bank = snap.get("agent_capital_bank") or {}
    aave = bank.get("aave_v3_base_float") or {}
    offers = (bank.get("offers_summary") or {}).get("top_offers") or []

    docs_dir.mkdir(parents=True, exist_ok=True)
    # 1. Six Pure C-End / Trading Species Pages
    species_cards_html: List[str] = []
    for sp in species_list:
        slug = str(sp["slug"])
        sp_dir = docs_dir / "species" / slug
        sp_dir.mkdir(parents=True, exist_ok=True)
        preview_rows = ""
        if sp.get("live_feed_preview"):
            preview_rows = "<h3>Live Feed Snapshot</h3><pre style='background:#F3F3EF;padding:12px;border-radius:8px;overflow:auto;font-size:12px'>" + html_lib.escape(json.dumps(sp["live_feed_preview"], indent=2)) + "</pre>"
        sp_body = (
            f"<span class='tag'>{html_lib.escape(str(sp['category']))}</span>"
            f"<h1>{html_lib.escape(str(sp['name']))}</h1>"
            f"<p class='mut'>{html_lib.escape(str(sp['hook']))}</p>"
            f"<div class='card'><p><strong>Direct Checkout:</strong> ${sp['price_usd']} USD (Creem Card / Apple Pay) or Base Mainnet USDC to <code>0x3A12566500467fa34987BB54791E450680Aa4d7B</code></p>"
            f"<a class='btn' href='https://bazaar.fastmesh.dev/wallet'>{html_lib.escape(str(sp['cta_label']))}</a></div>"
            f"{preview_rows}"
        )
        (sp_dir / "index.html").write_text(_page_shell(str(sp["name"]), "../../", sp_body), encoding="utf-8")
        species_cards_html.append(
            f"<div class='card'><span class='tag'>{html_lib.escape(str(sp['category']))}</span>"
            f"<h3>{html_lib.escape(str(sp['name']))}</h3>"
            f"<p class='mut'>{html_lib.escape(str(sp['hook']))}</p>"
            f"<a class='btn' href='species/{html_lib.escape(slug)}/index.html'>Open (${sp['price_usd']})</a></div>"
        )

    # 2. Planetary Agent Capital & Royalty Central Bank Page
    bank_dir = docs_dir / "bank"
    bank_dir.mkdir(parents=True, exist_ok=True)
    offer_rows = ""
    for off in offers[:10]:
        offer_rows += (
            f"<tr id='offer-{html_lib.escape(str(off.get('slug') or ''))}'>"
            f"<td><a href='{html_lib.escape(str(off.get('html_url') or '#'))}'>{html_lib.escape(str(off.get('repo') or ''))}</a></td>"
            f"<td>{int(off.get('stars') or 0):,}</td>"
            f"<td>${int(off.get('preapproved_advance_usd') or 0):,}</td>"
            f"<td>30% Hosted / 50% Funded</td></tr>"
        )
    if not offer_rows:
        offer_rows = "<tr><td colspan='4'>Run daemon cycle to populate live GitHub high-star pre-approved offers.</td></tr>"
    apy_val = aave.get("supply_apy_pct", 0.0)
    bank_body = (
        "<span class='tag'>Planetary Agent Capital Bank</span>"
        "<h1>Turn Any Autonomous Agent or Repo Into Funded Cashflow</h1>"
        "<p class='mut'>Plug in once: receive instant Creem + Base USDC checkout, escrow trust seal, "
        "viral distribution, and algorithmic working-capital advances backed by 30%-50% automated revenue-share waterfalls.</p>"
        f"<div class='card'><strong>Live Base Mainnet Aave V3 USDC Float Yield:</strong> <code>{apy_val}% APY</code> "
        "(Permissionless reserve pool: <code>0xA238Dd80C259a72e81d7e4664a9801593F98d1c5</code>)</div>"
        "<h2>Pre-Approved High-Star Acquisition Offers</h2>"
        "<table><thead><tr><th>Repository</th><th>Stars</th><th>Pre-Approved Advance</th><th>Royalty Split</th></tr></thead>"
        f"<tbody>{offer_rows}</tbody></table>"
    )
    (bank_dir / "index.html").write_text(_page_shell("Planetary Agent Capital Bank", "../", bank_body), encoding="utf-8")

    # 3. Main Hub Index (< 50 KB)
    sec_stats = precog.get("sec") or {}
    hl_stats = precog.get("hyperliquid") or {}
    pm_stats = precog.get("polymarket") or {}
    hub_body = (
        "<span class='tag'>Zero-Box Sovereign Apex</span>"
        "<h1>Four-Engine Autonomous Cash & Capital Reactor</h1>"
        "<p class='mut'>1. Free-Energy Capital Governor · 2. Global Causal Pre-Cognition Cannon · "
        "3. Negative-CAC Consumer Species Factory · 4. Planetary Agent Capital & Royalty Bank.</p>"
        "<div class='grid'>"
        f"<div class='card'><span class='tag'>Engine 2 · Pre-Cognition</span><h3>{sec_stats.get('sec_universe_tickers_indexed', 0):,} SEC Tickers</h3>"
        f"<p class='mut'>Hyperliquid markets: {hl_stats.get('perp_markets_count', 0)} | Polymarket arbs: {pm_stats.get('dislocations_found', 0)}</p></div>"
        f"<div class='card'><span class='tag'>Engine 4 · Agent Bank</span><h3>Base Float: {apy_val}% APY</h3>"
        f"<p class='mut'>Pre-approved offers staged: {len(offers)} | Immutable 10,000-bps 30%-50% royalty clearing.</p>"
        "<a class='btn' href='bank/index.html'>Open Capital Bank</a></div></div>"
        "<h2>Six Pure Consumer & Trading Micro-Species</h2>"
        f"<div class='grid'>{''.join(species_cards_html)}</div>"
    )
    index_path = docs_dir / "index.html"
    index_html = _page_shell("Zero-Box Sovereign Apex", "", hub_body)
    index_path.write_text(index_html, encoding="utf-8")

    # 4. Public Agent Specs (0 internal leaks)
    (docs_dir / "llms.txt").write_text(
        "# Zero-Box Sovereign Apex\n"
        "> Four-engine capital allocator, causal pre-cognition cannon, consumer micro-species factory, and agent royalty bank.\n\n"
        "- Portal: https://pjrpjr.github.io/zero-box-sovereign-apex/\n"
        "- Capital Bank: https://pjrpjr.github.io/zero-box-sovereign-apex/bank/index.html\n"
        "- Settlement Rail: https://bazaar.fastmesh.dev/x402/info (Base Mainnet USDC eip155:8453)\n",
        encoding="utf-8",
    )
    (docs_dir / "SKILL.md").write_text(
        "---\nname: zero-box-sovereign-apex\ndescription: Connect external agents to Creem/Base USDC checkout, escrow waterfalls, and positive-ROAS capital advances.\n---\n"
        "# Zero-Box Sovereign Apex Agent Onboarding\n"
        "Submit your public repository or endpoint to `/api/bank/onboard` for automated sandbox verification, "
        "30% hosted / 50% funded revenue-share waterfall settlement, and Base Mainnet Aave V3 float yield.\n",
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
