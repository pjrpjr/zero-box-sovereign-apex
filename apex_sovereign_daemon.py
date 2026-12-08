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
from engines.engine1_governor.real_factoring_universe import load_or_refresh_factoring_universe
from engines.engine2_precog.detonator_bundle import handle_precog_request
from engines.engine3_species.creem_usdc_rail import (
    dispatch_paid_whale_alerts,
    reconcile_pending_creem_orders,
)
from engines.engine3_species.species_router import (
    ALLOWED_PUBLIC_EVENT_TYPES,
    handle_species_request,
    refresh_engine3_live_cache,
)
from engines.engine4_bank.bank_portal_router import handle_bank_request
from engines.engine4_bank.hosted_oss_proxy import (
    HOSTED_OSS_SPECS,
    ensure_hosted_oss_escrow_accounts,
)
from free_energy_governor import (
    DEFAULT_DISPATCH_PATH,
    DEFAULT_GOV_DB,
    DEFAULT_LOCAL_SCAR_LOG,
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


BIG_TECH_EXCLUDED_OWNERS = frozenset(
    {
        "microsoft",
        "github",
        "awslabs",
        "aws",
        "googleapis",
        "google",
        "openai",
        "anthropics",
        "anthropic",
        "meta",
        "facebook",
        "facebookresearch",
        "getsentry",
        "modelcontextprotocol",
        "langchain-ai",
        "cloudflare",
        "vercel",
        "stripe",
        "apple",
        "amazon",
    }
)


def _is_independent_offer(off: Mapping[str, Any]) -> bool:
    owner = str(off.get("owner_login") or "").strip().lower()
    if not owner:
        repo = str(off.get("repo") or "").strip().lower()
        owner = repo.split("/", 1)[0] if "/" in repo else ""
    return bool(owner) and owner not in BIG_TECH_EXCLUDED_OWNERS


def _render_legal_page_html(kind: str) -> str:
    k = kind.strip().lower()
    if k == "privacy":
        title = "Privacy Policy — Zero-Box Sovereign Apex"
        heading = "Privacy Policy"
        sections = (
            "<p class='mut'>Effective Date: December 2026 · Support: <a href='mailto:register-anything-pjrpjr@agentmail.to'>register-anything-pjrpjr@agentmail.to</a></p>"
            "<h2>1. Information We Collect</h2>"
            "<p>We collect only the minimum information required to deliver requested API responses, institutional research feeds, "
            "receivables origination dossiers, and creator payout onboarding: (a) IP addresses for API rate-limiting and abuse prevention; "
            "(b) email addresses or payout wallet details voluntarily submitted by customers or open-source maintainers; and "
            "(c) payment confirmation metadata processed by our merchant-of-record (Creem) or public Base Mainnet USDC transaction receipts.</p>"
            "<h2>2. How We Use Information</h2>"
            "<p>Submitted details are used solely to fulfill data/API access, deliver purchased reports, verify GitHub repository ownership "
            "for zero-fee creator royalty payouts, and respond to support or refund inquiries. We never sell personal data to third-party brokers.</p>"
            "<h2>3. Payment Security &amp; Retention</h2>"
            "<p>Card and Apple Pay details are handled directly by Creem; Zero-Box servers never see or store raw card numbers. "
            "Request deletion or export of any submitted contact or payout record at any time by emailing "
            "<a href='mailto:register-anything-pjrpjr@agentmail.to'>register-anything-pjrpjr@agentmail.to</a>.</p>"
        )
    elif k == "refund":
        title = "Refund & Cancellation Policy — Zero-Box Sovereign Apex"
        heading = "Refund &amp; Cancellation Policy"
        sections = (
            "<p class='mut'>Effective Date: December 2026 · Billing Support: <a href='mailto:register-anything-pjrpjr@agentmail.to'>register-anything-pjrpjr@agentmail.to</a></p>"
            "<h2>1. 14-Day Straightforward Refund Guarantee</h2>"
            "<p>All card/Apple Pay purchases made via Creem are eligible for a full refund within 14 calendar days if the delivered feed, "
            "API credits, or dossier does not work as described or was purchased in error. Email "
            "<a href='mailto:register-anything-pjrpjr@agentmail.to'>register-anything-pjrpjr@agentmail.to</a> with your checkout receipt ID "
            "and we will issue a full refund within 2 business days.</p>"
            "<h2>2. Zero Upfront Fees for Open-Source Maintainers</h2>"
            "<p>Open-source maintainers claiming a hosted API or escrow royalty account pay <strong>$0 upfront</strong>. "
            "There are no application fees, verification fees, or advance fees of any kind.</p>"
            "<h2>3. Subscriptions &amp; On-Chain Settlements</h2>"
            "<p>Any recurring subscription may be cancelled immediately before the next billing cycle via your Creem receipt link or by emailing support. "
            "On-chain Base Mainnet USDC transfers are settled directly on-chain; if a duplicate or erroneous USDC transfer occurs, contact support with your transaction hash for manual reconciliation.</p>"
        )
    else:
        title = "Terms of Service — Zero-Box Sovereign Apex"
        heading = "Terms of Service"
        sections = (
            "<p class='mut'>Effective Date: December 2026 · Legal &amp; Support: <a href='mailto:register-anything-pjrpjr@agentmail.to'>register-anything-pjrpjr@agentmail.to</a></p>"
            "<h2>1. Scope of Services</h2>"
            "<p>Zero-Box Sovereign Apex provides automated quantitative forensic data tooling (reproducible Z3 SMT checks over official public SEC EDGAR, "
            "USASpending, and OpenFDA feeds), hosted open-source API infrastructure under upstream MIT/Apache-2.0 licenses, and consumer web applications.</p>"
            "<h2>2. Informational &amp; Non-Advisory Notice</h2>"
            "<p>All SEC XBRL mathematical anomaly proofs, Form 4 summaries, and USASpending receivables tapes are strictly informational and derived from "
            "primary public government datasets. Nothing on this site constitutes investment advice, legal advice, a solicitation to buy or sell securities, "
            "or an allegation of wrongdoing by any issuer. Users are responsible for independent verification using the provided primary-source reproduction scripts.</p>"
            "<h2>3. Open-Source Attribution &amp; Maintainer Control</h2>"
            "<p>Hosted MIT and Apache-2.0 tools preserve upstream attribution and licenses. Verified repository owners may claim 70% of settled hosted API revenue "
            "at zero upfront cost or request immediate takedown of a hosted proxy at any time by emailing "
            "<a href='mailto:register-anything-pjrpjr@agentmail.to'>register-anything-pjrpjr@agentmail.to</a>.</p>"
            "<h2>4. Refunds &amp; Support</h2>"
            "<p>See our <a href='/refund'>Refund Policy</a> and <a href='/privacy'>Privacy Policy</a>. Direct inquiries to "
            "<a href='mailto:register-anything-pjrpjr@agentmail.to'>register-anything-pjrpjr@agentmail.to</a>.</p>"
        )
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html_lib.escape(title)}</title><style>{HUB_CSS}</style></head><body><div class='wrap'>"
        "<nav><a href='/'>Home</a><a href='/precog'>Forensic Z3 Feed</a><a href='/factoring'>Factoring Tape</a>"
        "<a href='/bank'>Creator Capital</a><a href='/terms'>Terms</a><a href='/privacy'>Privacy</a><a href='/refund'>Refunds</a></nav>"
        f"<h1>{heading}</h1>{sections}"
        "<p class='mut' style='margin-top:36px;border-top:1px solid var(--bd);padding-top:14px'>"
        "Zero-Box Sovereign Apex · <a href='/terms'>Terms</a> · <a href='/privacy'>Privacy</a> · <a href='/refund'>Refunds</a> · "
        "Support: <a href='mailto:register-anything-pjrpjr@agentmail.to'>register-anything-pjrpjr@agentmail.to</a>"
        "</p></div></body></html>\n"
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

    # Engine 4: Reverse Funded Acquisition + Central Bank + Live Hosted Escrow + Live Base Aave V3 Float
    try:
        ensure_hosted_oss_escrow_accounts(db_path=bank_db)
    except Exception:
        pass
    offers = scan_unmonetized_high_star_agents(per_query=10)
    bank_float = summarize_bank_float(db_path=bank_db)
    pooled_float = bank_float["treasury_royalties_usd"] + bank_float["unclaimed_creator_float_usd"]
    try:
        aave_float = query_live_base_aave_float_yield(pooled_float_usd=pooled_float)
    except Exception as exc:
        aave_float = {"ok": False, "error": str(exc), "supply_apy_pct": 0.0, "onchain_wallet_usdc": 0.0}
    gc.collect()

    # Engine 1: OPM Vault Benchmarks + Live Statutory/SEC/Agent Factoring + True Live Free-Energy Governor
    vaults = fetch_hyperliquid_vault_benchmarks(limit=6)
    try:
        factoring = load_or_refresh_factoring_universe(state_dir=state_dir, refresh=False)
    except Exception:
        factoring = default_factoring_pipeline_snapshot()
    gc.collect()

    treasury_usd = float(aave_float.get("onchain_wallet_usdc") or 0.0) + float(bank_float.get("treasury_royalties_usd") or 0.0)
    species_rev_usd = sum(float(r.get("revenue_usd") or 0.0) for r in roas_summary)
    treasury_usd += species_rev_usd

    try:
        governor_live = run_live_governor_cycle(
            state_dir=state_dir,
            arm_omega_submit=True,
            query_network=True,
            probe_cp=True,
        )
    except Exception as exc:
        governor_live = {"ok": False, "error": str(exc), "dispatch": _read_json_file(dispatch_path, {})}
    dispatch = governor_live.get("dispatch") or _read_json_file(dispatch_path, {})
    gc.collect()

    snapshot = {
        "ok": True,
        "service": "zero-box-sovereign-apex",
        "version": "3.0.0",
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
            "hosted_oss_count": len(HOSTED_OSS_SPECS),
            "bank_float": bank_float,
            "aave_v3_base_float": aave_float,
        },
        "opm_and_governor": {
            "hyperliquid_vaults": vaults,
            "factoring_pipeline": factoring,
            "governor_dispatch": dispatch,
            "governor_live_ok": bool(governor_live.get("ok")),
        },
    }
    # Refresh Engine 3 hydrated feed cache cleanly & trigger paid whale alert dispatch
    try:
        live_e3_bundle = refresh_engine3_live_cache(state_dir=state_dir)
        if isinstance(live_e3_bundle, dict) and live_e3_bundle.get("ok"):
            dispatch_paid_whale_alerts(live_e3_bundle, db_path=roas_db)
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


def _load_best_precog_z3(state_dir: Path) -> Dict[str, Any]:
    for cand in (
        state_dir / "precog_10k_z3.json",
        ROOT / "state" / "precog_10k_z3.json",
        state_dir / "precog_z3_verified.json",
        ROOT / "state" / "precog_z3_verified.json",
    ):
        data = _read_json_file(cand, None)
        if isinstance(data, dict) and data:
            return data
    return {}


def _extract_precog_metrics(precog_z3: Mapping[str, Any], precog_flash: Mapping[str, Any], snap: Mapping[str, Any]) -> Dict[str, int]:
    p_sum = precog_z3.get("summary") or {}
    z3_sec = precog_z3.get("sec_gaap_z3") or {}
    va = precog_z3.get("verified_anomalies") or []
    u_proof = precog_z3.get("universe_proof") or {}
    tsa_cnt = int(p_sum.get("tsa_receipts_count") or p_sum.get("tsa_stamped_count") or (precog_z3.get("tsa_proofs") or {}).get("stamped_count") or 0)
    if tsa_cnt == 0 and (va or u_proof):
        tsa_cnt = sum(1 for a in va if isinstance(a, Mapping) and a.get("tsa_receipt")) + (1 if u_proof.get("tsa_receipt") else 0)
    f_sum = precog_flash.get("summary") or {}
    return {
        "ciks": int(p_sum.get("sec_ciks_verified") or z3_sec.get("valid_issuers_audited") or z3_sec.get("audited_count") or (snap.get("precog") or {}).get("sec", {}).get("ciks_evaluated", 0)),
        "unsat": int(p_sum.get("total_z3_unsat_issuers") or z3_sec.get("anomalies_count") or (snap.get("precog") or {}).get("sec", {}).get("anomalous_count", 0)),
        "tsa": tsa_cnt,
        "ptab": int(p_sum.get("ptab_disclosures_count") or (precog_z3.get("ptab_ipr") or {}).get("count") or 0),
        "flash_low_hf": int(f_sum.get("at_risk_borrowers_hf_lt_115_count") or 0),
        "flash_pos_routes": int(f_sum.get("positive_net_spread_routes_count") or 0),
    }


def _render_root_hub_html(snap: Mapping[str, Any], state_dir: Path) -> str:
    precog_z3 = _load_best_precog_z3(state_dir)
    precog_flash = _read_json_file(state_dir / "precog_flash_live.json", None) or _read_json_file(
        ROOT / "state" / "precog_flash_live.json", {}
    )
    factoring_doc = _read_json_file(state_dir / "factoring_universe_live.json", None) or _read_json_file(
        ROOT / "state" / "factoring_universe_live.json", {}
    )
    bank_offers_doc = _read_json_file(ENGINE4_OFFERS_PATH, {})
    e3_cache = _read_json_file(ENGINE3_CACHE_PATH, {})

    pm = _extract_precog_metrics(precog_z3, precog_flash, snap)
    z3_ciks = pm["ciks"]
    z3_anoms = pm["unsat"]
    z3_tsa = pm["tsa"]
    z3_ptab = pm["ptab"]
    flash_low_hf = pm["flash_low_hf"]
    flash_pos_routes = pm["flash_pos_routes"]
    factoring_targets = int(factoring_doc.get("targets_count") or len(factoring_doc.get("targets") or []) or 0)

    offers_list: List[Dict[str, Any]] = [
        o for o in (bank_offers_doc.get("offers") or []) if _is_independent_offer(o)
    ]
    if not offers_list:
        offers_list = [
            o
            for o in (((snap.get("agent_capital_bank") or {}).get("offers_summary") or {}).get("top_offers") or [])
            if _is_independent_offer(o)
        ]
    bank_count = len(offers_list)
    credit_pool_usd = sum(int(o.get("preapproved_advance_usd") or 0) for o in offers_list)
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
        "<title>Zero-Box Sovereign Apex v3 · 4-Engine Live Cloud Reactor</title>"
        f"<style>{HUB_CSS}</style></head><body><div class='wrap'>"
        "<nav>"
        "<a href='/'>Command Hub</a>"
        "<a href='/governor'>Engine 1 · Governor</a>"
        "<a href='/factoring'>Factoring</a>"
        "<a href='/precog'>Engine 2 · 10k+ Z3</a>"
        "<a href='/app/tg-miniapp'>Engine 3 · TG MiniApp</a>"
        "<a href='/app/creatives'>AI Creatives</a>"
        "<a href='/bank'>Engine 4 · Bank</a>"
        "<a href='/bank/hosted'>Hosted OSS</a>"
        "<a href='/health'>/health</a>"
        "<a href='/llms.txt'>llms.txt</a>"
        "</nav>"
        "<span class='tag'>Zero-Box Sovereign Apex v3.0 · Live Cloud Production</span>"
        "<h1>Four-Engine Autonomous Cash, Pre-Cognition &amp; Agent Capital Reactor</h1>"
        "<p class='mut'>Live interactive production cluster on <code>zerobox.fastmesh.dev</code>. "
        "Settlement rails: Live Creem Card/Apple Pay + Base Mainnet USDC (<code>eip155:8453</code>). "
        f"Last sweep: <code>{cycled}</code>.</p>"
        "<div class='grid'>"
        "<div class='card'><div><span class='tag'>Engine 1 · Live Governor &amp; OPM</span>"
        f"<div class='kpi'>{factoring_targets} Live Targets · CREATE2</div>"
        "<p class='mut'>Exact-Fraction 80/20 allocator + 0%-rake Bazaar sweeper, 48h kill switch, deterministic CREATE2 ERC-4626 OPM Vault, L0 bounty sniper, and live federal/SEC/agent receivables factoring.</p>"
        "</div><div style='display:flex;gap:8px;flex-wrap:wrap'><a class='btn' href='/governor'>Open Governor</a>"
        "<a class='btn sec' href='/factoring'>Factoring Portal</a></div></div>"
        "<div class='card'><div><span class='tag'>Engine 2 · 10k+ SEC Z3 &amp; Flash Arb</span>"
        f"<div class='kpi'>{z3_anoms:,} UNSAT / {z3_ciks:,} CIKs</div>"
        f"<p class='mut'>{z3_tsa} DigiCert TSA proofs, {z3_ptab} PTAB filings, {flash_low_hf} Base Aave V3 borrowers (&lt;1.15 HF), and {flash_pos_routes} positive-EV Base DEX flash-arb routes.</p>"
        "</div><div style='display:flex;gap:8px;flex-wrap:wrap'><a class='btn' href='/precog'>10k Z3 Explorer</a>"
        "<a class='btn sec' href='/api/precog/flash-live'>Base Flash JSON</a></div></div>"
        "<div class='card'><div><span class='tag'>Engine 3 · Pure C-End AI Factory (0% B2B)</span>"
        "<div class='kpi'>6 AI Apps · TG MiniApp</div>"
        "<p class='mut'>Real Gemini/FLUX img2img remix, AgentMail statutory refund dispatch, Gemini 2.5 Flash drama LLM, 6 AI 9:16 ad posters, Telegram Mini App, and 50-language matrix.</p>"
        "</div><div style='display:flex;gap:8px;flex-wrap:wrap'><a class='btn' href='/app/tg-miniapp'>TG MiniApp</a>"
        "<a class='btn sec' href='/app/creatives'>AI Creatives</a></div></div>"
        "<div class='card'><div><span class='tag'>Engine 4 · Planetary Agent Bank</span>"
        f"<div class='kpi'>5 Hosted · ${credit_pool_usd:,} Pool</div>"
        f"<p class='mut'>5 live MIT/Apache hosted APIs (70% creator escrow / 30% bank royalty), {bank_count} underwritten &gt;=500-star repos, and {aave_apy}% Base Mainnet Aave V3 float APY.</p>"
        "</div><div style='display:flex;gap:8px;flex-wrap:wrap'><a class='btn' href='/bank/hosted'>Hosted OSS APIs</a>"
        "<a class='btn sec' href='/bank'>Capital Bank</a></div></div>"
        "</div>"
        "<h2>Engine 3 · Six Live Interactive Pure Consumer &amp; Trading Apps (0% B2B)</h2>"
        f"<div class='grid'>{''.join(species_cards)}</div>"
        "<h2>Engine 4 · Top Pre-Approved Reverse-Funded Claim Offers</h2>"
        "<table><thead><tr><th>Repository</th><th>Stars</th><th>Pre-Approved Line</th><th>Underwriting</th><th>Claim</th></tr></thead>"
        f"<tbody>{claim_table_body}</tbody></table>"
        "<h2>Machine-Readable Endpoints &amp; Agent MCP (v3.0.0)</h2>"
        "<p class='mut'>Streamable HTTP MCP (9 tools): <code>POST https://zerobox.fastmesh.dev/mcp</code> · "
        "10k Z3 Proofs: <code>GET /api/precog/z3</code> · "
        "Base Flash Live: <code>GET /api/precog/flash-live</code> · "
        "Factoring Pipeline: <code>GET /api/factoring/pipeline</code> · "
        "Hosted OSS Bank: <code>GET /api/bank/hosted</code> · "
        f"<a href='{GITHUB_REPO_URL}'>GitHub Repo</a> · <a href='{GITHUB_PAGES_URL}'>Static Mirror</a></p>"
        "<p class='mut' style='margin-top:24px;border-top:1px solid var(--bd);padding-top:14px'>"
        "<a href='/terms'>Terms of Service</a> · <a href='/privacy'>Privacy Policy</a> · <a href='/refund'>Refund Policy</a> · "
        "Support: <a href='mailto:register-anything-pjrpjr@agentmail.to'>register-anything-pjrpjr@agentmail.to</a></p>"
        "</div></body></html>\n"
    )


def _render_unified_sitemap_xml() -> str:
    urls: List[str] = [
        f"{PUBLIC_BASE_URL}/",
        f"{PUBLIC_BASE_URL}/governor",
        f"{PUBLIC_BASE_URL}/factoring",
        f"{PUBLIC_BASE_URL}/precog",
        f"{PUBLIC_BASE_URL}/bank",
        f"{PUBLIC_BASE_URL}/bank/hosted",
        f"{PUBLIC_BASE_URL}/app/tg-miniapp",
        f"{PUBLIC_BASE_URL}/app/creatives",
        f"{PUBLIC_BASE_URL}/app/sitemap.xml",
    ]
    for sp in C_END_SPECIES_CATALOG:
        urls.append(f"{PUBLIC_BASE_URL}/app/{sp['slug']}")
    for h in HOSTED_OSS_SPECS:
        urls.append(f"{PUBLIC_BASE_URL}/bank/hosted/{h['slug']}")
    bank_doc = _read_json_file(ENGINE4_OFFERS_PATH, {})
    for off in (bank_doc.get("offers") or [])[:90]:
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
        "# Zero-Box Sovereign Apex v3.0 (Live Cloud Production)\n"
        "> Four-engine live free-energy capital governor, 10k+ SEC Z3 causal pre-cognition & Base flash-arb hunter, 0% B2B AI consumer micro-species factory + Telegram Mini App, and planetary agent capital bank hosting live OSS APIs.\n\n"
        f"- Live Hub: {PUBLIC_BASE_URL}/\n"
        f"- Streamable HTTP MCP (9 tools): {PUBLIC_BASE_URL}/mcp\n"
        f"- Health: {PUBLIC_BASE_URL}/health\n"
        f"- Engine 1 Governor, Bounties & Factoring: {PUBLIC_BASE_URL}/governor | {PUBLIC_BASE_URL}/factoring | {PUBLIC_BASE_URL}/api/factoring/pipeline | {PUBLIC_BASE_URL}/api/governor/bounties | {PUBLIC_BASE_URL}/api/opm/vault\n"
        f"- Engine 2 10k+ SEC Z3 & Base Flash Hunter: {PUBLIC_BASE_URL}/precog | {PUBLIC_BASE_URL}/api/precog/z3 | {PUBLIC_BASE_URL}/api/precog/flash-live\n"
        f"- Engine 3 Live C-End AI Apps (0% B2B): {PUBLIC_BASE_URL}/app/tg-miniapp | {PUBLIC_BASE_URL}/app/creatives | /app/whale-copy-radar | /app/sub-bleed-killer | /app/ai-glow-remix | /app/pulse-arena-pool | /app/yield-card-arb | /app/twist-drama-unlock\n"
        f"- Engine 4 Agent Capital Bank & Hosted OSS: {PUBLIC_BASE_URL}/bank | {PUBLIC_BASE_URL}/bank/hosted | {PUBLIC_BASE_URL}/api/bank/hosted | {PUBLIC_BASE_URL}/api/bank/offers\n"
        "- Causal Bazaar x402 MCP Cards (proven): bank_hosted_grid_signal_oracle_v1 | bank_hosted_ffmpeg_pipeline_compiler_v1 | zero_box_precog_multi_registry_v1 | zero_box_viral_species_hook_miner_v1 | zero_box_agent_royalty_float_bank_v1\n"
        f"- Base Mainnet USDC (eip155:8453): 0x3A12566500467fa34987BB54791E450680Aa4d7B\n"
        f"- GitHub: {GITHUB_REPO_URL}\n"
    )


def _render_live_skill_md() -> str:
    return (
        "---\n"
        "name: zero-box-sovereign-apex\n"
        "description: Connect external agents to Zero-Box Sovereign Apex v3.0 live 4-engine endpoints (Governor/Factoring, 10k+ SEC Z3 & Base Flash Arb, 6 C-End AI Apps + TG MiniApp, Planetary Agent Capital Bank + 5 Hosted OSS APIs).\n"
        "---\n"
        "# Zero-Box Sovereign Apex v3.0 Live Endpoints\n\n"
        f"- Hub: `{PUBLIC_BASE_URL}/`\n"
        f"- MCP (JSON-RPC 2.0, 9 tools): `POST {PUBLIC_BASE_URL}/mcp`\n"
        f"- Hosted OSS APIs (1 free demo/day -> x402/Creem): `GET {PUBLIC_BASE_URL}/bank/hosted` and `POST {PUBLIC_BASE_URL}/api/bank/hosted/<slug>/invoke`\n"
        f"- Agent Capital Bank Onboarding: `POST {PUBLIC_BASE_URL}/bank/onboard` and `POST {PUBLIC_BASE_URL}/bank/sweep`\n"
        f"- Live Receivables Factoring Pipeline & Pricer: `GET {PUBLIC_BASE_URL}/api/factoring/pipeline` and `POST {PUBLIC_BASE_URL}/api/factoring/price`\n"
        f"- 10k+ SEC Z3 Proofs & Base Flash Hunter: `GET {PUBLIC_BASE_URL}/api/precog/z3` and `GET {PUBLIC_BASE_URL}/api/precog/flash-live`\n"
        f"- Pure C-End AI Apps, Creatives & Telegram MiniApp: `GET {PUBLIC_BASE_URL}/app/tg-miniapp`, `GET {PUBLIC_BASE_URL}/app/creatives`, `POST {PUBLIC_BASE_URL}/api/species/checkout`\n"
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
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Admin-Token, creem-signature, X-Payment, Payment-Signature, X-Telegram-Bot-Api-Secret-Token, X-Unlock-Token, X-ZeroBox-Internal")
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
            return self.rfile.read(min(n, 8_388_608))

        def _headers_dict(self) -> Dict[str, str]:
            d = {k: v for k, v in self.headers.items()}
            if "remote-addr" not in {k.lower() for k in d} and getattr(self, "client_address", None):
                d["Remote-Addr"] = str(self.client_address[0])
            return d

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
                precog_z3 = _load_best_precog_z3(state_dir)
                precog_flash = _read_json_file(state_dir / "precog_flash_live.json", None) or _read_json_file(
                    ROOT / "state" / "precog_flash_live.json", {}
                )
                factoring_doc = _read_json_file(state_dir / "factoring_universe_live.json", None) or _read_json_file(
                    ROOT / "state" / "factoring_universe_live.json", {}
                )
                bank_doc = _read_json_file(ENGINE4_OFFERS_PATH, {})
                pm = _extract_precog_metrics(precog_z3, precog_flash, snap)
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "service": "zero-box-sovereign-apex",
                        "version": "3.0.0",
                        "cycled_at_utc": snap.get("cycled_at_utc", ""),
                        "engines_mounted": 4,
                        "zero_b2b_species": 6,
                        "precog_10k_ciks_audited": pm["ciks"],
                        "precog_z3_anomalies": pm["unsat"],
                        "precog_tsa_proofs": pm["tsa"],
                        "base_aave_borrowers_low_hf": pm["flash_low_hf"],
                        "base_dex_positive_routes": pm["flash_pos_routes"],
                        "factoring_live_targets": int(factoring_doc.get("targets_count") or len(factoring_doc.get("targets") or []) or 0),
                        "bank_hosted_endpoints": len(HOSTED_OSS_SPECS),
                        "bank_offers_count": int(bank_doc.get("candidates_count") or 0),
                        "base_aave_v3_apy_pct": aave.get("supply_apy_pct", 0.0),
                        "stranger_cash_usd": snap.get("stranger_cash_usd", 0.0),
                    },
                    head_only=head_only,
                )
                return
            if path in ("/privacy", "/terms", "/refund"):
                legal_html = _render_legal_page_html(path.lstrip("/")).encode("utf-8")
                self._send_raw(200, "text/html; charset=utf-8", legal_html, head_only=head_only)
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
                                "serverInfo": {"name": "zero-box-sovereign-apex", "version": "3.0.0"},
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
                                    {"name": "apex_governor_status", "description": "Get live 80/20 free-energy compute/capital allocation and Bazaar sweep status.", "inputSchema": {"type": "object"}},
                                    {"name": "apex_species_catalog", "description": "Get all 6 pure C-end AI micro-species (0% B2B), Telegram Mini App, creatives and ROAS metrics.", "inputSchema": {"type": "object"}},
                                    {"name": "apex_bank_float_status", "description": "Get live Base Mainnet Aave V3 APY and agent royalty bank balances.", "inputSchema": {"type": "object"}},
                                    {"name": "apex_bank_hosted_catalog", "description": "Get the 5 live MIT/Apache hosted OSS APIs with creator escrow balances and x402 pricing.", "inputSchema": {"type": "object"}},
                                    {"name": "apex_precog_z3_anomalies", "description": "Get 10k+ SEC Z3 SMT verified anomalies, Form 4/PTAB/FDA/Freight/Oracle cross-feeds, and DigiCert RFC-3161 TSA proofs.", "inputSchema": {"type": "object"}},
                                    {"name": "apex_precog_flash_live", "description": "Get live Base Mainnet Aave V3 low-health-factor borrowers, DEX spreads, and ZeroBoxFlashArb calldata.", "inputSchema": {"type": "object"}},
                                    {"name": "apex_bank_offers", "description": "Get 80+ pre-approved reverse-funded GitHub agent capital advance offers.", "inputSchema": {"type": "object"}},
                                    {"name": "apex_factoring_pipeline", "description": "Get 25+ real live USAspending federal, SEC EDGAR, and hosted-agent receivables factoring targets.", "inputSchema": {"type": "object"}},
                                    {
                                        "name": "apex_factoring_price",
                                        "description": "Price a deterministic 40%-60% receivables buyout (US Federal 3901, Customs 1313, NSA IDR, Engine 4 ROAS).",
                                        "inputSchema": {
                                            "type": "object",
                                            "properties": {
                                                "claim_type": {
                                                    "type": "string",
                                                    "enum": [
                                                        "us_federal_prompt_pay_31usc3901",
                                                        "us_customs_duty_drawback_19usc1313",
                                                        "us_healthcare_nsa_idr",
                                                        "engine4_verified_roas_advance",
                                                    ],
                                                },
                                                "face_value_usd": {"type": "number"},
                                                "days_to_settlement": {"type": "integer"},
                                            },
                                            "required": ["claim_type", "face_value_usd"],
                                        },
                                    },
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
                        r_g = handle_governor_request("GET", "/api/governor/status", b"", hdrs, state_dir=state_dir)
                        res_obj = json.loads(_normalize_router_body(r_g[2]).decode("utf-8")) if r_g else _read_json_file(dispatch_path, {})
                    elif tname == "apex_species_catalog":
                        r_sp = handle_species_request("GET", "/api/species/catalog", b"", hdrs, state_dir=state_dir, public_base_url=PUBLIC_BASE_URL)
                        res_obj = json.loads(_normalize_router_body(r_sp[2]).decode("utf-8")) if r_sp else (snap.get("c_end_species") or build_species_manifest())
                    elif tname == "apex_bank_float_status":
                        res_obj = snap.get("agent_capital_bank") or summarize_bank_float(db_path=bank_db)
                    elif tname == "apex_bank_hosted_catalog":
                        r_bh = handle_bank_request("GET", "/api/bank/hosted", b"", hdrs, state_dir=state_dir)
                        res_obj = json.loads(_normalize_router_body(r_bh[2]).decode("utf-8")) if r_bh else {}
                    elif tname == "apex_precog_z3_anomalies":
                        r_p = handle_precog_request("GET", "/api/precog/z3", b"", hdrs, state_dir=state_dir)
                        res_obj = json.loads(_normalize_router_body(r_p[2]).decode("utf-8")) if r_p else {}
                    elif tname == "apex_precog_flash_live":
                        r_pf = handle_precog_request("GET", "/api/precog/flash-live", b"", hdrs, state_dir=state_dir)
                        res_obj = json.loads(_normalize_router_body(r_pf[2]).decode("utf-8")) if r_pf else {}
                    elif tname == "apex_bank_offers":
                        r_b = handle_bank_request("GET", "/api/bank/offers", b"", hdrs, state_dir=state_dir)
                        res_obj = json.loads(_normalize_router_body(r_b[2]).decode("utf-8")) if r_b else {}
                    elif tname == "apex_factoring_pipeline":
                        r_fp = handle_governor_request("GET", "/api/factoring/pipeline", b"", hdrs, state_dir=state_dir)
                        res_obj = json.loads(_normalize_router_body(r_fp[2]).decode("utf-8")) if r_fp else {}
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
                norm_hdrs = {str(k).lower(): str(v) for k, v in hdrs.items()}
                if norm_hdrs.get("x-zerobox-internal", "").strip().lower() in ("1", "true", "yes"):
                    self._send_json(200, {"ok": True, "skipped": "internal_probe"})
                    return
                ev_type = str(body.get("event_type") or "").strip().lower()
                if ev_type not in ALLOWED_PUBLIC_EVENT_TYPES:
                    self._send_json(
                        403,
                        {
                            "ok": False,
                            "error": f"forbidden_public_event_type:{ev_type or 'missing'}",
                            "allowed_event_types": sorted(ALLOWED_PUBLIC_EVENT_TYPES),
                        },
                    )
                    return
                try:
                    out = record_attribution_event(
                        slug=str(body["slug"]),
                        event_type=ev_type,
                        amount_micros=0,
                        source_channel=str(body.get("source_channel") or "organic")[:64],
                        external_ref=str(body.get("external_ref") or "")[:180],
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
    try:
        ensure_hosted_oss_escrow_accounts(db_path=state_dir / "agent_capital_bank.sqlite3")
    except Exception:
        pass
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

    def _reconcile_creem_loop() -> None:
        roas_db_path = state_dir / "species_roas.sqlite3"
        while not stop_ev.is_set():
            try:
                reconcile_pending_creem_orders(roas_db_path)
            except Exception as exc:
                try:
                    err_p = state_dir / "daemon_errors.log"
                    with err_p.open("a", encoding="utf-8") as ef:
                        ef.write(f"[{_utc_now()}] creem_reconcile_error: {exc}\n")
                except OSError:
                    pass
            stop_ev.wait(60)

    t = threading.Thread(target=_loop, daemon=True)
    t.start()
    t_reconcile = threading.Thread(target=_reconcile_creem_loop, daemon=True)
    t_reconcile.start()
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
