#!/usr/bin/env python3
"""24x7 Cloud Hunting Daemon & Streamable HTTP `/mcp` Server (`apex_sovereign_daemon.py`).

Runs offloaded on US RackNerd -> https://zerobox.fastmesh.dev (`127.0.0.1:18938` upstream, 0 MB local Mac RAM) uniting
all 4 Sovereign Apex engines under one deterministic control & execution loop.
Pure Python 3.12+ stdlib.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import gc
import html as html_lib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import threading
from typing import Any, Dict, List, Mapping, Optional, Tuple
from urllib.parse import urlsplit
import urllib.request

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from asymmetric_derivatives_router import stage_pending_live_orders
from c_end_species_factory import C_END_SPECIES_CATALOG, build_species_manifest
from capital_advance_royalty_bank import (
    DEFAULT_BANK_DB,
    clear_agent_revenue_sweep,
    onboard_external_agent,
    summarize_bank_float,
)
from engines.engine1_governor.factoring_clearing_portal import handle_governor_request
from engines.engine1_governor.live_governor_executor import run_live_governor_cycle
from engines.engine2_precog.detonator_bundle import handle_precog_request
from engines.engine3_species.species_router import (
    handle_species_request,
    refresh_engine3_live_cache,
)
from engines.engine4_bank.bank_portal_router import handle_bank_request
from free_energy_governor import (
    DEFAULT_DISPATCH_PATH,
    DEFAULT_GOV_DB,
    DEFAULT_LOCAL_SCAR_LOG,
    rebalance_compute_and_capital,
    upsert_track_telemetry,
)
from opm_vault_and_factoring import (
    default_factoring_pipeline_snapshot,
    fetch_hyperliquid_vault_benchmarks,
)
from planetary_precog_scanner import DEFAULT_CAPSULES_DB, run_planetary_precog_sweep
from reverse_funded_acquisition import scan_unmonetized_high_star_agents
from roas_compounder_50lang import (
    DEFAULT_ROAS_DB,
    ensure_species_registered,
    evaluate_species_roas,
    record_attribution_event,
)
from sovereign_yield_float import query_live_base_aave_float_yield
from tiktok_viral_desire_miner import mine_viral_desire_pack

DEFAULT_SNAPSHOT_PATH = ROOT / "state" / "apex_snapshot.json"
ENGINE3_CACHE_PATH = ROOT / "engines" / "engine3_species" / "state" / "engine3_live_feeds_cache.json"
ENGINE4_OFFERS_PATH = ROOT / "engines" / "engine4_bank" / "state" / "underwritten_candidates.json"
PUBLIC_GATEWAY_REGISTER_URL = os.environ.get(
    "FASTMESH_ROUTES_REGISTER_URL",
    "http://127.0.0.1:8700/v1/routes/register",
)
PUBLIC_SUBDOMAIN = os.environ.get("APEX_PUBLIC_SUBDOMAIN", "zerobox.fastmesh.dev")
PUBLIC_BASE_URL = f"https://{PUBLIC_SUBDOMAIN}"
GITHUB_REPO_URL = "https://github.com/pjrpjr/zero-box-sovereign-apex"
GITHUB_PAGES_URL = "https://pjrpjr.github.io/zero-box-sovereign-apex/"

HUB_CSS = (
    ":root{--bg:#FBFBF8;--surf:#F3F3EF;--ink:#10110F;--mut:#5C5E58;--acc:#118453;--bd:#E2E2DC}"
    "*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:system-ui,-apple-system,sans-serif;line-height:1.55}"
    ".wrap{max-width:1080px;margin:0 auto;padding:28px 20px}nav{display:flex;gap:14px;flex-wrap:wrap;padding-bottom:16px;border-bottom:1px solid var(--bd);font-size:14px}"
    "nav a{color:var(--ink);text-decoration:none;font-weight:600}nav a:hover{color:var(--acc)}"
    "h1{font-size:32px;letter-spacing:-0.02em;margin:22px 0 8px}h2{font-size:21px;margin:30px 0 12px}h3{margin:6px 0 6px;font-size:17px}"
    ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px;margin-top:14px}"
    ".card{background:var(--surf);border:1px solid var(--bd);border-radius:10px;padding:16px;display:flex;flex-direction:column;justify-content:space-between}"
    ".tag{display:inline-block;font-size:11px;color:var(--acc);font-weight:700;text-transform:uppercase;letter-spacing:.05em}"
    ".btn{display:inline-block;background:var(--acc);color:#fff;padding:9px 14px;border-radius:8px;text-decoration:none;font-weight:600;margin-top:10px;font-size:14px;width:fit-content}"
    ".btn.sec{background:var(--bg);color:var(--ink);border:1px solid var(--bd)}"
    ".mut{color:var(--mut);font-size:14px}table{width:100%;border-collapse:collapse;margin-top:12px;font-size:14px}"
    "th,td{text-align:left;padding:10px 8px;border-bottom:1px solid var(--bd)}code{background:var(--surf);padding:2px 6px;border-radius:4px;font-size:12px}"
    ".kpi{font-size:24px;font-weight:700;margin:4px 0}"
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_single_apex_cycle(
    *,
    state_dir: Path = ROOT / "state",
    sec_limit: int = 5,
    include_stamp_tsa: bool = False,
) -> Dict[str, Any]:
    """Execute one complete 4-engine live data sweep and governor rebalance."""
    state_dir.mkdir(parents=True, exist_ok=True)
    capsules_db = state_dir / "precog_capsules.sqlite3"
    roas_db = state_dir / "species_roas.sqlite3"
    bank_db = state_dir / "agent_capital_bank.sqlite3"
    gov_db = state_dir / "free_energy_governor.sqlite3"
    pending_orders_path = state_dir / "pending_live_orders.json"
    dispatch_path = state_dir / "omega_submit_dispatch.json"
    scar_log_path = state_dir / "scar_ledger.jsonl"

    # Engine 2: Global Pre-Cognition + Asymmetric Order Staging
    precog = run_planetary_precog_sweep(sec_limit=sec_limit, db_path=capsules_db, stamp_top_tsa=include_stamp_tsa)
    staged_orders = stage_pending_live_orders(precog.get("top_signals") or [], out_path=pending_orders_path)
    gc.collect()

    # Engine 3: Pure C-End Viral Miner + 6-Species Registration & ROAS Audit
    viral_pack = mine_viral_desire_pack()
    species_manifest = build_species_manifest(viral_pack)
    slugs = [sp["slug"] for sp in C_END_SPECIES_CATALOG]
    ensure_species_registered(slugs, db_path=roas_db)
    roas_summary = [evaluate_species_roas(s, db_path=roas_db) for s in slugs]
    gc.collect()

    # Engine 4: Reverse Funded Acquisition + Central Bank + Live Base Aave V3 Float
    offers = scan_unmonetized_high_star_agents(per_query=10)
    bank_float = summarize_bank_float(db_path=bank_db)
    pooled_float = bank_float["treasury_royalties_usd"] + bank_float["unclaimed_creator_float_usd"]
    try:
        aave_float = query_live_base_aave_float_yield(pooled_float_usd=pooled_float)
    except Exception as exc:
        aave_float = {"ok": False, "error": str(exc), "supply_apy_pct": 0.0, "onchain_wallet_usdc": 0.0}
    gc.collect()

    # Engine 1: OPM Vault Benchmarks + Receivables Factoring + 80/20 Free-Energy Rebalance
    vaults = fetch_hyperliquid_vault_benchmarks(limit=6)
    factoring = default_factoring_pipeline_snapshot()
    gc.collect()

    treasury_usd = float(aave_float.get("onchain_wallet_usdc") or 0.0) + float(bank_float.get("treasury_royalties_usd") or 0.0)
    species_rev_usd = sum(float(r.get("revenue_usd") or 0.0) for r in roas_summary)
    treasury_usd += species_rev_usd

    upsert_track_telemetry(
        "engine2_precog_cannon",
        "CausalPrecognitionCannon",
        settleable_usd=0,
        p_clear="0.35",
        days_to_cash=30,
        compute_cost_usd="0.50",
        capital_locked_usd=0,
        external_proofs_count=len(precog.get("capsules") or []),
        db_path=gov_db,
    )
    upsert_track_telemetry(
        "engine3_c_end_viral_factory",
        "NegativeCACSpeciesFactory",
        settleable_usd=species_rev_usd,
        p_clear="0.95",
        days_to_cash=1,
        compute_cost_usd="0.25",
        capital_locked_usd=0,
        external_proofs_count=sum(int(r.get("paid_conversions") or 0) for r in roas_summary),
        db_path=gov_db,
    )
    upsert_track_telemetry(
        "engine4_agent_capital_bank",
        "PlanetaryAgentCapitalBank",
        settleable_usd=bank_float["treasury_royalties_usd"],
        p_clear="0.99",
        days_to_cash=1,
        compute_cost_usd="0.25",
        capital_locked_usd=bank_float["outstanding_advances_usd"],
        external_proofs_count=int(offers.get("candidates_count") or 0),
        db_path=gov_db,
    )
    upsert_track_telemetry(
        "engine1_receivables_factoring",
        "OPMReceivablesFactoring",
        settleable_usd=0,
        p_clear="0.88",
        days_to_cash=45,
        compute_cost_usd="0.20",
        capital_locked_usd=0,
        external_proofs_count=0,
        db_path=gov_db,
    )

    dispatch = rebalance_compute_and_capital(
        treasury_available_usd=treasury_usd,
        db_path=gov_db,
        dispatch_path=dispatch_path,
        scar_log_path=scar_log_path,
    )

    snapshot = {
        "ok": True,
        "service": "zero-box-sovereign-apex",
        "cycled_at_utc": _utc_now(),
        "stranger_cash_usd": round(treasury_usd, 4),
        "precog": {
            "sec": precog["sec"],
            "clinical_fda": precog["clinical_fda"],
            "polymarket": precog["polymarket"],
            "hyperliquid": precog["hyperliquid"],
            "capsules_persisted": precog["capsules_persisted"],
            "top_signals": precog["top_signals"][:6],
            "execution_readiness": staged_orders["readiness"],
            "pending_orders_count": staged_orders["pending_orders_count"],
        },
        "c_end_species": {
            "zero_b2b_verified": species_manifest["zero_b2b_verified"],
            "species_count": species_manifest["species_count"],
            "species": species_manifest["species"],
            "roas_metrics": roas_summary,
            "whales_top": ((viral_pack.get("whales") or {}).get("top_whales") or [])[:5],
        },
        "agent_capital_bank": {
            "offers_summary": {
                "candidates_count": offers.get("candidates_count", 0),
                "total_preapproved_credit_usd": offers.get("total_preapproved_credit_usd", 0),
                "top_offers": (offers.get("offers") or [])[:10],
            },
            "bank_float": bank_float,
            "aave_v3_base_float": aave_float,
        },
        "opm_and_governor": {
            "hyperliquid_vaults": vaults,
            "factoring_pipeline": factoring,
            "governor_dispatch": dispatch,
        },
    }
    # Refresh Engine 3 hydrated feed cache & Engine 1 live governor telemetry cleanly
    try:
        refresh_engine3_live_cache(state_dir=state_dir)
    except Exception:
        pass
    try:
        run_live_governor_cycle(state_dir=state_dir, query_network=True, probe_cp=False)
    except Exception:
        pass
    gc.collect()

    snap_path = state_dir / "apex_snapshot.json"
    tmp = snap_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(snap_path)
    return snapshot


def _read_json_file(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _normalize_router_body(body: Any) -> bytes:
    if isinstance(body, bytes):
        return body
    if isinstance(body, str):
        return body.encode("utf-8")
    return json.dumps(body, ensure_ascii=False).encode("utf-8")


def _render_root_hub_html(snap: Mapping[str, Any], state_dir: Path) -> str:
    precog_z3 = _read_json_file(state_dir / "precog_z3_verified.json", None) or _read_json_file(
        ROOT / "state" / "precog_z3_verified.json", {}
    )
    bank_offers_doc = _read_json_file(ENGINE4_OFFERS_PATH, {})
    e3_cache = _read_json_file(ENGINE3_CACHE_PATH, {})

    z3_sec = precog_z3.get("sec_gaap_z3") or {}
    z3_ciks = int(z3_sec.get("audited_count") or (snap.get("precog") or {}).get("sec", {}).get("ciks_evaluated", 0))
    z3_anoms = int(z3_sec.get("anomalies_count") or (snap.get("precog") or {}).get("sec", {}).get("anomalous_count", 0))
    z3_tsa = int((precog_z3.get("tsa_proofs") or {}).get("stamped_count") or 0)
    z3_ptab = int((precog_z3.get("ptab_ipr") or {}).get("count") or 0)

    offers_list: List[Dict[str, Any]] = list(bank_offers_doc.get("offers") or [])
    if not offers_list:
        offers_list = list(((snap.get("agent_capital_bank") or {}).get("offers_summary") or {}).get("top_offers") or [])
    bank_count = int(bank_offers_doc.get("candidates_count") or len(offers_list))
    credit_pool_usd = int(
        bank_offers_doc.get("total_preapproved_credit_usd")
        or ((snap.get("agent_capital_bank") or {}).get("offers_summary") or {}).get("total_preapproved_credit_usd")
        or 0
    )
    aave_apy = (
        (e3_cache.get("base_aave_v3") or {}).get("supply_apy_pct")
        or ((snap.get("agent_capital_bank") or {}).get("aave_v3_base_float") or {}).get("supply_apy_pct")
        or 0.0
    )
    species_cards = []
    for sp in C_END_SPECIES_CATALOG:
        slug = html_lib.escape(str(sp["slug"]))
        species_cards.append(
            "<div class='card'><div>"
            f"<span class='tag'>{html_lib.escape(str(sp['category']))}</span>"
            f"<h3>{html_lib.escape(str(sp['name']))}</h3>"
            f"<p class='mut'>{html_lib.escape(str(sp['hook']))}</p>"
            "</div>"
            f"<a class='btn' href='/app/{slug}'>Launch Live App (${sp['price_usd']})</a>"
            "</div>"
        )

    claim_rows = []
    for off in offers_list[:8]:
        slug = html_lib.escape(str(off.get("slug") or ""))
        repo = html_lib.escape(str(off.get("repo") or ""))
        stars = int(off.get("stars") or 0)
        adv = int(off.get("preapproved_advance_usd") or 0)
        smoke = html_lib.escape(str(off.get("smoke_status") or "UNDERWRITTEN"))
        claim_rows.append(
            f"<tr><td><a href='/bank/claim/{slug}'><strong>{repo}</strong></a></td>"
            f"<td>{stars:,}</td><td>${adv:,}</td><td><code>{smoke}</code></td>"
            f"<td><a href='/bank/claim/{slug}'>Claim Line</a></td></tr>"
        )
    claim_table_body = "".join(claim_rows) or "<tr><td colspan='5'>No live offers staged yet.</td></tr>"
    cycled = html_lib.escape(str(snap.get("cycled_at_utc") or _utc_now()))

    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Zero-Box Sovereign Apex · 4-Engine Live Cloud Reactor</title>"
        f"<style>{HUB_CSS}</style></head><body><div class='wrap'>"
        "<nav>"
        "<a href='/'>Command Hub</a>"
        "<a href='/governor'>Engine 1 · Governor</a>"
        "<a href='/factoring'>Factoring Portal</a>"
        "<a href='/precog'>Engine 2 · Pre-Cog Z3</a>"
        "<a href='/app/whale-copy-radar'>Engine 3 · Apps</a>"
        "<a href='/bank'>Engine 4 · Agent Bank</a>"
        "<a href='/health'>/health</a>"
        "<a href='/llms.txt'>llms.txt</a>"
        "</nav>"
        "<span class='tag'>Zero-Box Sovereign Apex · Live Cloud Production</span>"
        "<h1>Four-Engine Autonomous Cash, Pre-Cognition &amp; Agent Capital Reactor</h1>"
        "<p class='mut'>Live interactive production cluster on <code>zerobox.fastmesh.dev</code>. "
        "Settlement rails: Live Creem Card/Apple Pay + Base Mainnet USDC (<code>eip155:8453</code>). "
        f"Last sweep: <code>{cycled}</code>.</p>"
        "<div class='grid'>"
        "<div class='card'><div><span class='tag'>Engine 1 · Governor &amp; OPM</span>"
        "<div class='kpi'>80/20 + ERC-4626</div>"
        "<p class='mut'>Exact-Fraction cash-velocity allocator, 48h kill switch, Base USDC ERC-4626 OPM Vault (20% HWM), and 40%-60% deterministic receivables factoring clearing.</p>"
        "</div><div style='display:flex;gap:8px;flex-wrap:wrap'><a class='btn' href='/governor'>Open Governor</a>"
        "<a class='btn sec' href='/factoring'>Factoring Portal</a></div></div>"
        "<div class='card'><div><span class='tag'>Engine 2 · Causal Pre-Cognition</span>"
        f"<div class='kpi'>{z3_anoms} Z3 UNSAT / {z3_ciks} CIKs</div>"
        f"<p class='mut'>{z3_tsa} DigiCert RFC-3161 TSA proofs, {z3_ptab} live PTAB/IPR filings, EIP-712 Hyperliquid/Polymarket signers, and Base Aave V3 atomic flash-arb contract.</p>"
        "</div><a class='btn' href='/precog'>Open Z3 Explorer</a></div>"
        "<div class='card'><div><span class='tag'>Engine 3 · Pure C-End Factory (0% B2B)</span>"
        "<div class='kpi'>6 Live Apps × 50 Langs</div>"
        "<p class='mut'>Instant 3-second browser utility -&gt; 1-tap live Creem ($9/$19/$49) &amp; Base USDC checkout, 48h kill switch, and 307-URL 50-language matrix.</p>"
        "</div><div style='display:flex;gap:8px;flex-wrap:wrap'><a class='btn' href='/app/whale-copy-radar'>Whale Radar</a>"
        "<a class='btn sec' href='/app/sitemap.xml'>50-Lang Sitemap</a></div></div>"
        "<div class='card'><div><span class='tag'>Engine 4 · Planetary Agent Bank</span>"
        f"<div class='kpi'>${credit_pool_usd:,} Pool · {aave_apy}% APY</div>"
        f"<p class='mut'>{bank_count} live underwritten open-source repos (&gt;=500 stars), immutable 10,000-bps 30%-50% royalty clearing, and Base Mainnet Aave V3 float yield.</p>"
        "</div><a class='btn' href='/bank'>Open Agent Bank</a></div>"
        "</div>"
        "<h2>Engine 3 · Six Live Interactive Pure Consumer &amp; Trading Apps (0% B2B)</h2>"
        f"<div class='grid'>{''.join(species_cards)}</div>"
        "<h2>Engine 4 · Top Pre-Approved Reverse-Funded Claim Offers</h2>"
        "<table><thead><tr><th>Repository</th><th>Stars</th><th>Pre-Approved Line</th><th>Underwriting</th><th>Claim</th></tr></thead>"
        f"<tbody>{claim_table_body}</tbody></table>"
        "<h2>Machine-Readable Endpoints &amp; Agent MCP</h2>"
        "<p class='mut'>Streamable HTTP MCP: <code>POST https://zerobox.fastmesh.dev/mcp</code> · "
        "Z3 Proofs JSON: <code>GET /api/precog/z3</code> · "
        "Species Checkout: <code>POST /api/species/checkout</code> · "
        "Bank Offers: <code>GET /api/bank/offers</code> · "
        "Factoring Pricer: <code>POST /api/factoring/price</code> · "
        f"<a href='{GITHUB_REPO_URL}'>GitHub Repo</a> · <a href='{GITHUB_PAGES_URL}'>Static Mirror</a></p>"
        "</div></body></html>\n"
    )


def _render_unified_sitemap_xml() -> str:
    urls: List[str] = [
        f"{PUBLIC_BASE_URL}/",
        f"{PUBLIC_BASE_URL}/governor",
        f"{PUBLIC_BASE_URL}/factoring",
        f"{PUBLIC_BASE_URL}/precog",
        f"{PUBLIC_BASE_URL}/bank",
        f"{PUBLIC_BASE_URL}/app/sitemap.xml",
    ]
    for sp in C_END_SPECIES_CATALOG:
        urls.append(f"{PUBLIC_BASE_URL}/app/{sp['slug']}")
    bank_doc = _read_json_file(ENGINE4_OFFERS_PATH, {})
    for off in (bank_doc.get("offers") or [])[:36]:
        slug = str(off.get("slug") or "").strip()
        if slug:
            urls.append(f"{PUBLIC_BASE_URL}/bank/claim/{slug}")
    items = "".join(f"<url><loc>{html_lib.escape(u)}</loc></url>" for u in urls)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"{items}</urlset>\n"
    )


def _render_live_llms_txt() -> str:
    return (
        "# Zero-Box Sovereign Apex (Live Cloud Production)\n"
        "> Four-engine sovereign capital governor, Z3 causal pre-cognition cannon, 0% B2B C-end micro-species factory, and planetary agent capital & royalty bank.\n\n"
        f"- Live Hub: {PUBLIC_BASE_URL}/\n"
        f"- Streamable HTTP MCP: {PUBLIC_BASE_URL}/mcp\n"
        f"- Health: {PUBLIC_BASE_URL}/health\n"
        f"- Engine 1 Governor & Factoring: {PUBLIC_BASE_URL}/governor | {PUBLIC_BASE_URL}/factoring\n"
        f"- Engine 2 Causal Pre-Cognition Z3: {PUBLIC_BASE_URL}/precog | {PUBLIC_BASE_URL}/api/precog/z3\n"
        f"- Engine 3 Live C-End Apps (0% B2B): {PUBLIC_BASE_URL}/app/whale-copy-radar | /app/sub-bleed-killer | /app/ai-glow-remix | /app/pulse-arena-pool | /app/yield-card-arb | /app/twist-drama-unlock\n"
        f"- Engine 4 Agent Capital Bank: {PUBLIC_BASE_URL}/bank | {PUBLIC_BASE_URL}/api/bank/offers\n"
        f"- Base Mainnet USDC (eip155:8453): 0x3A12566500467fa34987BB54791E450680Aa4d7B\n"
        f"- GitHub: {GITHUB_REPO_URL}\n"
    )


def _render_live_skill_md() -> str:
    return (
        "---\n"
        "name: zero-box-sovereign-apex\n"
        "description: Connect external agents to Zero-Box Sovereign Apex live 4-engine endpoints (Governor/Factoring, Z3 Pre-Cognition, 6 C-End Apps, Planetary Agent Capital Bank).\n"
        "---\n"
        "# Zero-Box Sovereign Apex Live Endpoints\n\n"
        f"- Hub: `{PUBLIC_BASE_URL}/`\n"
        f"- MCP (JSON-RPC 2.0): `POST {PUBLIC_BASE_URL}/mcp`\n"
        f"- Agent Capital Bank Onboarding: `POST {PUBLIC_BASE_URL}/bank/onboard` and `POST {PUBLIC_BASE_URL}/bank/sweep`\n"
        f"- Receivables Factoring Pricer: `POST {PUBLIC_BASE_URL}/api/factoring/price`\n"
        f"- Causal Pre-Cognition Z3 Proofs: `GET {PUBLIC_BASE_URL}/api/precog/z3`\n"
        f"- Pure C-End Live Checkout: `POST {PUBLIC_BASE_URL}/api/species/checkout`\n"
    )


def _dispatch_to_engines(
    method: str,
    full_path: str,
    raw_body: bytes,
    headers: Mapping[str, str],
    state_dir: Path,
) -> Optional[Tuple[int, str, bytes]]:
    clean_path = urlsplit(full_path).path
    if clean_path == "/webhooks/creem" and method.upper() == "POST":
        target_bank = False
        try:
            parsed = json.loads(raw_body.decode("utf-8") or "{}")
            meta = parsed.get("metadata") or (parsed.get("object") or {}).get("metadata") or {}
            ref = str(meta.get("order_id") or meta.get("agent_id") or meta.get("bank_slug") or parsed.get("reference_id") or "")
            if "bank" in ref.lower() or meta.get("rail") == "agent_bank" or meta.get("bank_slug"):
                target_bank = True
        except Exception:
            target_bank = False
        if target_bank:
            res = handle_bank_request("POST", "/bank/webhook/creem", raw_body, headers, state_dir=state_dir)
        else:
            res = handle_species_request(
                "POST",
                "/api/species/webhook/creem",
                raw_body,
                headers,
                state_dir=state_dir,
                public_base_url=PUBLIC_BASE_URL,
            )
        if res is not None:
            return int(res[0]), str(res[1]), _normalize_router_body(res[2])
        return None

    routers = (
        lambda: handle_species_request(
            method,
            full_path,
            raw_body,
            headers,
            state_dir=state_dir,
            public_base_url=PUBLIC_BASE_URL,
        ),
        lambda: handle_bank_request(method, full_path, raw_body, headers, state_dir=state_dir),
        lambda: handle_governor_request(method, full_path, raw_body, headers, state_dir=state_dir),
        lambda: handle_precog_request(method, full_path, raw_body, headers, state_dir=state_dir),
    )
    for call_router in routers:
        res = call_router()
        if res is not None:
            status, ctype, payload = res
            return int(status), str(ctype), _normalize_router_body(payload)
    return None


def make_handler(state_dir: Path):
    snap_path = state_dir / "apex_snapshot.json"
    roas_db = state_dir / "species_roas.sqlite3"
    bank_db = state_dir / "agent_capital_bank.sqlite3"
    dispatch_path = state_dir / "omega_submit_dispatch.json"

    class ApexHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _send_raw(self, code: int, content_type: str, body: bytes, *, head_only: bool = False) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS, HEAD")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Admin-Token, creem-signature")
            self.end_headers()
            if not head_only:
                self.wfile.write(body)

        def _send_json(self, code: int, payload: Any, *, head_only: bool = False) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._send_raw(code, "application/json; charset=utf-8", body, head_only=head_only)

        def _read_raw_body(self) -> bytes:
            n = int(self.headers.get("Content-Length") or "0")
            if n <= 0:
                return b""
            return self.rfile.read(min(n, 2_097_152))

        def _headers_dict(self) -> Dict[str, str]:
            return {k: v for k, v in self.headers.items()}

        def do_OPTIONS(self) -> None:
            routed = _dispatch_to_engines("OPTIONS", self.path, b"", self._headers_dict(), state_dir)
            if routed is not None:
                self._send_raw(routed[0], routed[1], routed[2])
                return
            self._send_raw(204, "text/plain; charset=utf-8", b"")

        def do_HEAD(self) -> None:
            self._handle_get(head_only=True)

        def do_GET(self) -> None:
            self._handle_get(head_only=False)

        def _handle_get(self, *, head_only: bool = False) -> None:
            path = urlsplit(self.path).path
            snap = _read_json_file(snap_path, {"ok": True, "service": "zero-box-sovereign-apex", "status": "booting"})
            if path in ("/", "/index.html"):
                html_body = _render_root_hub_html(snap, state_dir).encode("utf-8")
                self._send_raw(200, "text/html; charset=utf-8", html_body, head_only=head_only)
                return
            if path == "/health":
                aave = (snap.get("agent_capital_bank") or {}).get("aave_v3_base_float") or {}
                precog_z3 = _read_json_file(state_dir / "precog_z3_verified.json", None) or _read_json_file(
                    ROOT / "state" / "precog_z3_verified.json", {}
                )
                bank_doc = _read_json_file(ENGINE4_OFFERS_PATH, {})
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "service": "zero-box-sovereign-apex",
                        "cycled_at_utc": snap.get("cycled_at_utc", ""),
                        "engines_mounted": 4,
                        "zero_b2b_species": 6,
                        "precog_z3_anomalies": int((precog_z3.get("sec_gaap_z3") or {}).get("anomalies_count") or 0),
                        "bank_offers_count": int(bank_doc.get("candidates_count") or 0),
                        "base_aave_v3_apy_pct": aave.get("supply_apy_pct", 0.0),
                        "stranger_cash_usd": snap.get("stranger_cash_usd", 0.0),
                    },
                    head_only=head_only,
                )
                return
            if path == "/robots.txt":
                txt = f"User-agent: *\nAllow: /\nSitemap: {PUBLIC_BASE_URL}/sitemap.xml\nSitemap: {PUBLIC_BASE_URL}/app/sitemap.xml\n"
                self._send_raw(200, "text/plain; charset=utf-8", txt.encode("utf-8"), head_only=head_only)
                return
            if path == "/sitemap.xml":
                self._send_raw(200, "application/xml; charset=utf-8", _render_unified_sitemap_xml().encode("utf-8"), head_only=head_only)
                return
            if path == "/llms.txt":
                self._send_raw(200, "text/plain; charset=utf-8", _render_live_llms_txt().encode("utf-8"), head_only=head_only)
                return
            if path in ("/SKILL.md", "/skill.md"):
                self._send_raw(200, "text/markdown; charset=utf-8", _render_live_skill_md().encode("utf-8"), head_only=head_only)
                return
            if path == "/snapshot":
                self._send_json(200, snap, head_only=head_only)
                return
            if path == "/api/precog/signals":
                self._send_json(200, snap.get("precog") or {}, head_only=head_only)
                return
            if path == "/api/float/apy":
                self._send_json(200, (snap.get("agent_capital_bank") or {}).get("aave_v3_base_float") or {}, head_only=head_only)
                return
            if path == "/api/governor/allocation":
                self._send_json(200, _read_json_file(dispatch_path, {}), head_only=head_only)
                return

            routed = _dispatch_to_engines("GET", self.path, b"", self._headers_dict(), state_dir)
            if routed is not None:
                self._send_raw(routed[0], routed[1], routed[2], head_only=head_only)
                return
            self._send_json(404, {"ok": False, "error": "not_found"}, head_only=head_only)

        def do_POST(self) -> None:
            path = urlsplit(self.path).path
            raw_body = self._read_raw_body()
            hdrs = self._headers_dict()

            if path == "/mcp":
                try:
                    body = json.loads(raw_body.decode("utf-8") or "{}")
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": f"invalid_json:{exc}"})
                    return
                req_id = body.get("id")
                method = str(body.get("method") or "")
                if method == "initialize":
                    self._send_json(
                        200,
                        {
                            "jsonrpc": "2.0",
                            "id": req_id,
                            "result": {
                                "protocolVersion": "2024-11-05",
                                "serverInfo": {"name": "zero-box-sovereign-apex", "version": "2.0.0"},
                                "capabilities": {"tools": {}},
                            },
                        },
                    )
                    return
                if method == "tools/list":
                    self._send_json(
                        200,
                        {
                            "jsonrpc": "2.0",
                            "id": req_id,
                            "result": {
                                "tools": [
                                    {"name": "apex_governor_status", "description": "Get live 80/20 free-energy compute/capital allocation.", "inputSchema": {"type": "object"}},
                                    {"name": "apex_species_catalog", "description": "Get all 6 pure C-end micro-species (0% B2B) and ROAS metrics.", "inputSchema": {"type": "object"}},
                                    {"name": "apex_bank_float_status", "description": "Get live Base Mainnet Aave V3 APY and agent royalty bank balances.", "inputSchema": {"type": "object"}},
                                    {"name": "apex_precog_z3_anomalies", "description": "Get live Z3 SMT SEC/Form4/PTAB verified anomalies and RFC-3161 TSA proofs.", "inputSchema": {"type": "object"}},
                                    {"name": "apex_bank_offers", "description": "Get pre-approved reverse-funded GitHub agent capital advance offers.", "inputSchema": {"type": "object"}},
                                    {"name": "apex_factoring_price", "description": "Price a deterministic 40%-60% receivables buyout (US Customs 1313, NSA IDR, Engine 4 ROAS).", "inputSchema": {"type": "object", "properties": {"claim_type": {"type": "string"}, "face_value_usd": {"type": "number"}, "days_to_settlement": {"type": "integer"}}}},
                                ]
                            },
                        },
                    )
                    return
                if method == "tools/call":
                    params = body.get("params") or {}
                    tname = str(params.get("name") or "")
                    targs = params.get("arguments") or {}
                    snap = _read_json_file(snap_path, {})
                    if tname == "apex_governor_status":
                        res_obj = _read_json_file(dispatch_path, snap.get("opm_and_governor") or {})
                    elif tname == "apex_species_catalog":
                        r_sp = handle_species_request("GET", "/api/species/catalog", b"", hdrs, state_dir=state_dir, public_base_url=PUBLIC_BASE_URL)
                        res_obj = json.loads(_normalize_router_body(r_sp[2]).decode("utf-8")) if r_sp else (snap.get("c_end_species") or build_species_manifest())
                    elif tname == "apex_bank_float_status":
                        res_obj = snap.get("agent_capital_bank") or summarize_bank_float(db_path=bank_db)
                    elif tname == "apex_precog_z3_anomalies":
                        r_p = handle_precog_request("GET", "/api/precog/z3", b"", hdrs, state_dir=state_dir)
                        res_obj = json.loads(_normalize_router_body(r_p[2]).decode("utf-8")) if r_p else {}
                    elif tname == "apex_bank_offers":
                        r_b = handle_bank_request("GET", "/api/bank/offers", b"", hdrs, state_dir=state_dir)
                        res_obj = json.loads(_normalize_router_body(r_b[2]).decode("utf-8")) if r_b else {}
                    elif tname == "apex_factoring_price":
                        r_f = handle_governor_request("POST", "/api/factoring/price", json.dumps(targs).encode("utf-8"), hdrs, state_dir=state_dir)
                        res_obj = json.loads(_normalize_router_body(r_f[2]).decode("utf-8")) if r_f else {"ok": False}
                    else:
                        self._send_json(200, {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown tool: {tname}"}})
                        return
                    self._send_json(
                        200,
                        {
                            "jsonrpc": "2.0",
                            "id": req_id,
                            "result": {"content": [{"type": "text", "text": json.dumps(res_obj, ensure_ascii=False)}]},
                        },
                    )
                    return
                self._send_json(200, {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}})
                return

            routed = _dispatch_to_engines("POST", self.path, raw_body, hdrs, state_dir)
            if routed is not None:
                self._send_raw(routed[0], routed[1], routed[2])
                return

            try:
                body = json.loads(raw_body.decode("utf-8") or "{}")
            except Exception as exc:
                self._send_json(400, {"ok": False, "error": f"invalid_json:{exc}"})
                return

            if path == "/api/species/event":
                try:
                    out = record_attribution_event(
                        slug=str(body["slug"]),
                        event_type=str(body["event_type"]),
                        amount_micros=int(body.get("amount_micros") or 0),
                        source_channel=str(body.get("source_channel") or "organic"),
                        external_ref=str(body.get("external_ref") or ""),
                        db_path=roas_db,
                    )
                    self._send_json(200, out)
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return

            if path == "/api/bank/onboard":
                out = onboard_external_agent(
                    agent_id=str(body.get("agent_id") or ""),
                    repo_or_endpoint=str(body.get("repo_or_endpoint") or ""),
                    sandbox_pass=bool(body.get("sandbox_pass", False)),
                    fake_200_rate=float(body.get("fake_200_rate", 0.0)),
                    micro_test_roas=float(body.get("micro_test_roas", 0.0)),
                    deterministic_arb_edge=bool(body.get("deterministic_arb_edge", False)),
                    requested_advance_micros=int(body.get("requested_advance_micros", 0)),
                    db_path=bank_db,
                )
                self._send_json(200 if out.get("ok") else 400, out)
                return

            if path == "/api/bank/sweep":
                try:
                    out = clear_agent_revenue_sweep(
                        agent_id=str(body["agent_id"]),
                        gross_micros=int(body["gross_micros"]),
                        db_path=bank_db,
                    )
                    self._send_json(200, out)
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return

            self._send_json(404, {"ok": False, "error": "not_found"})

    return ApexHandler


def register_public_route(
    port: int,
    *,
    slug: str = "zerobox",
    public_subdomain: str = PUBLIC_SUBDOMAIN,
    gateway_url: str = PUBLIC_GATEWAY_REGISTER_URL,
) -> Dict[str, Any]:
    """Register live public FastMesh reverse-proxy route via /v1/routes/register."""
    payload = {
        "slug": slug,
        "loop_id": "zero_box_sovereign_apex",
        "organism_id": "unconstrained-100m-daily-sovereign",
        "upstream_host": "127.0.0.1",
        "upstream_port": int(port),
        "health_path": "/health",
        "webhook_path": "/webhooks/creem",
        "enabled": True,
        "public_subdomain": public_subdomain,
        "entrypoint": "apex_sovereign_daemon.py",
    }
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    admin_tok = os.environ.get("GATEWAY_ADMIN_TOKEN", "").strip()
    if admin_tok:
        headers["X-Admin-Token"] = admin_tok
    req = urllib.request.Request(
        gateway_url,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers=headers,
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=8) as resp:
            raw = resp.read(65_536).decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else {"ok": True, "status": int(resp.status)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def main() -> None:
    ap = argparse.ArgumentParser(description="Zero-Box Sovereign Apex 24x7 Daemon")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=18938)
    ap.add_argument("--interval-sec", type=int, default=1800)
    ap.add_argument("--state-dir", default=str(ROOT / "state"))
    ap.add_argument("--sec-limit", type=int, default=5)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--no-public-register", action="store_true")
    args = ap.parse_args()

    state_dir = Path(args.state_dir)
    if args.once:
        snap = run_single_apex_cycle(state_dir=state_dir, sec_limit=args.sec_limit, include_stamp_tsa=True)
        print(
            json.dumps(
                {
                    "ok": snap["ok"],
                    "cycled_at_utc": snap["cycled_at_utc"],
                    "sec_indexed": snap["precog"]["sec"]["sec_universe_tickers_indexed"],
                    "sec_anomalous": snap["precog"]["sec"]["anomalous_count"],
                    "polymarket_arbs": snap["precog"]["polymarket"]["dislocations_found"],
                    "hl_extremes": snap["precog"]["hyperliquid"]["extreme_funding_count"],
                    "species_count": snap["c_end_species"]["species_count"],
                    "bank_offers": snap["agent_capital_bank"]["offers_summary"]["candidates_count"],
                    "aave_v3_apy_pct": snap["agent_capital_bank"]["aave_v3_base_float"].get("supply_apy_pct"),
                },
                ensure_ascii=False,
            )
        )
        return

    stop_ev = threading.Event()

    def _loop() -> None:
        while not stop_ev.is_set():
            try:
                run_single_apex_cycle(state_dir=state_dir, sec_limit=args.sec_limit, include_stamp_tsa=False)
            except Exception as exc:
                err_p = state_dir / "daemon_errors.log"
                with err_p.open("a", encoding="utf-8") as ef:
                    ef.write(f"[{_utc_now()}] cycle_error: {exc}\n")
            stop_ev.wait(max(120, int(args.interval_sec)))

    t = threading.Thread(target=_loop, daemon=True)
    t.start()
    srv = ThreadingHTTPServer((args.host, args.port), make_handler(state_dir))
    if not args.no_public_register:
        reg = register_public_route(args.port)
        if not reg.get("ok"):
            err_p = state_dir / "daemon_errors.log"
            with err_p.open("a", encoding="utf-8") as ef:
                ef.write(f"[{_utc_now()}] public_route_register_failed: {reg}\n")
    try:
        srv.serve_forever()
    finally:
        stop_ev.set()
        srv.shutdown()
        srv.server_close()


if __name__ == "__main__":
    main()
