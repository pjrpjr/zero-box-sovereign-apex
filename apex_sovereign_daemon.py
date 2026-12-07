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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import threading
from typing import Any, Dict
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
PUBLIC_GATEWAY_REGISTER_URL = os.environ.get(
    "FASTMESH_ROUTES_REGISTER_URL",
    "http://127.0.0.1:8700/v1/routes/register",
)
PUBLIC_SUBDOMAIN = os.environ.get("APEX_PUBLIC_SUBDOMAIN", "zerobox.fastmesh.dev")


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
    snap_path = state_dir / "apex_snapshot.json"
    tmp = snap_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(snap_path)
    return snapshot


def make_handler(state_dir: Path):
    snap_path = state_dir / "apex_snapshot.json"
    roas_db = state_dir / "species_roas.sqlite3"
    bank_db = state_dir / "agent_capital_bank.sqlite3"
    dispatch_path = state_dir / "omega_submit_dispatch.json"

    def _read_json(path: Path, default: Any) -> Any:
        if not path.is_file():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return default

    class ApexHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _send_json(self, code: int, payload: Any) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def _read_body_json(self) -> Dict[str, Any]:
            n = int(self.headers.get("Content-Length") or "0")
            raw = self.rfile.read(n) if n > 0 else b"{}"
            return json.loads(raw.decode("utf-8") or "{}")

        def do_GET(self) -> None:
            path = urlsplit(self.path).path
            snap = _read_json(snap_path, {"ok": True, "service": "zero-box-sovereign-apex", "status": "booting"})
            if path == "/health":
                aave = ((snap.get("agent_capital_bank") or {}).get("aave_v3_base_float") or {})
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "service": "zero-box-sovereign-apex",
                        "cycled_at_utc": snap.get("cycled_at_utc", ""),
                        "zero_b2b_species": 6,
                        "base_aave_v3_apy_pct": aave.get("supply_apy_pct", 0.0),
                        "stranger_cash_usd": snap.get("stranger_cash_usd", 0.0),
                    },
                )
                return
            if path == "/snapshot":
                self._send_json(200, snap)
                return
            if path == "/api/precog/signals":
                self._send_json(200, snap.get("precog") or {})
                return
            if path == "/api/species/catalog":
                self._send_json(200, snap.get("c_end_species") or build_species_manifest())
                return
            if path == "/api/bank/offers":
                self._send_json(200, (snap.get("agent_capital_bank") or {}).get("offers_summary") or {})
                return
            if path == "/api/float/apy":
                self._send_json(200, (snap.get("agent_capital_bank") or {}).get("aave_v3_base_float") or {})
                return
            if path == "/api/governor/allocation":
                self._send_json(200, _read_json(dispatch_path, {}))
                return
            self._send_json(404, {"ok": False, "error": "not_found"})

        def do_POST(self) -> None:
            path = urlsplit(self.path).path
            try:
                body = self._read_body_json()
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

            if path == "/mcp":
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
                                "serverInfo": {"name": "zero-box-sovereign-apex", "version": "1.0.0"},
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
                                    {"name": "apex_species_catalog", "description": "Get all 6 pure C-end micro-species and ROAS metrics.", "inputSchema": {"type": "object"}},
                                    {"name": "apex_bank_float_status", "description": "Get live Base Mainnet Aave V3 APY and agent royalty bank balances.", "inputSchema": {"type": "object"}},
                                ]
                            },
                        },
                    )
                    return
                if method == "tools/call":
                    params = body.get("params") or {}
                    tname = str(params.get("name") or "")
                    snap = _read_json(snap_path, {})
                    if tname == "apex_governor_status":
                        res_obj = _read_json(dispatch_path, snap.get("opm_and_governor") or {})
                    elif tname == "apex_species_catalog":
                        res_obj = snap.get("c_end_species") or build_species_manifest()
                    elif tname == "apex_bank_float_status":
                        res_obj = snap.get("agent_capital_bank") or summarize_bank_float(db_path=bank_db)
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
