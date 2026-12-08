#!/usr/bin/env python3
"""Zero-Mock End-to-End Verification Suite for Zero-Box Sovereign Apex."""
from __future__ import annotations

from fractions import Fraction
import http.server
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from apex_sovereign_daemon import make_handler, register_public_route
from asymmetric_derivatives_router import (
    evaluate_flash_arb_kkt,
    format_occ_option_symbol,
    kelly_capped_allocation,
)
from build_public_portal import build_portal
from c_end_species_factory import C_END_SPECIES_CATALOG, build_species_manifest
from capital_advance_royalty_bank import (
    clear_agent_revenue_sweep,
    onboard_external_agent,
    summarize_bank_float,
)
from free_energy_governor import (
    compute_cash_velocity,
    rebalance_compute_and_capital,
    upsert_track_telemetry,
)
from net_pipe import detect_fake_200, ssrf_validate_url
from opm_vault_and_factoring import price_mispriced_receivable_buyout
from planetary_precog_scanner import evaluate_sec_company_facts
from public_detonator import build_detonation_dossier
from reverse_funded_acquisition import score_preapproved_credit_line
from roas_compounder_50lang import (
    FIFTY_GLOBAL_LOCALES,
    clone_species_to_50_languages,
    record_attribution_event,
)
from sovereign_yield_float import (
    decode_aave_v3_liquidity_rate_apy,
    encode_aave_v3_supply_calldata,
    encode_usdc_approve_calldata,
)


class TestZeroBoxSovereignApex(unittest.TestCase):
    def test_ssrf_and_fake_200_shields(self) -> None:
        self.assertFalse(ssrf_validate_url("http://127.0.0.1:8080/")[0])
        self.assertFalse(ssrf_validate_url("http://169.254.169.254/latest")[0])
        self.assertTrue(ssrf_validate_url("https://api.hyperliquid.xyz/info")[0])
        ok, reason, _ = detect_fake_200(200, b"<html><title>Just a moment...</title></html>", expect_json=False)
        self.assertFalse(ok)
        self.assertIn("fake_200", reason)

    def test_engine2_sec_math_options_kelly_kkt_and_post_fill_lock(self) -> None:
        sample_facts = {
            "facts": {
                "us-gaap": {
                    "Assets": {"units": {"USD": [{"form": "10-K", "end": "2026-09-30", "filed": "2026-11-01", "val": 1_000_000_000}]}},
                    "Liabilities": {"units": {"USD": [{"form": "10-K", "end": "2026-09-30", "filed": "2026-11-01", "val": 600_000_000}]}},
                    "StockholdersEquity": {"units": {"USD": [{"form": "10-K", "end": "2026-09-30", "filed": "2026-11-01", "val": 300_000_000}]}},
                    "NetIncomeLoss": {"units": {"USD": [{"form": "10-K", "start": "2025-10-01", "end": "2026-09-30", "filed": "2026-11-01", "val": 200_000_000}]}},
                    "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [{"form": "10-K", "start": "2025-10-01", "end": "2026-09-30", "filed": "2026-11-01", "val": 20_000_000}]}},
                }
            }
        }
        ev = evaluate_sec_company_facts("TEST", 999999, sample_facts, "a" * 64)
        self.assertTrue(ev["ok"])
        self.assertGreaterEqual(len(ev["anomalies"]), 2)
        self.assertEqual(format_occ_option_symbol("SMCI", "2026-04-17", "P", 30.0), "SMCI260417P00030000")

        kelly = kelly_capped_allocation(Fraction(1000), Fraction(3, 10), Fraction(25, 1))
        self.assertEqual(kelly["stake_usd"], "50.00")

        kkt = evaluate_flash_arb_kkt(gross_spread_bps=25, notional_usd=100_000.0, gas_price_wei=20_000_000)
        self.assertTrue(kkt["executable_positive_ev"])

        with tempfile.TemporaryDirectory() as tmp:
            blocked = build_detonation_dossier(ev, fill_receipt={}, out_dir=Path(tmp))
            self.assertFalse(blocked["ok"])
            self.assertIn("UNFILLED_POSITION_GATE", blocked["reason"])
            allowed = build_detonation_dossier(ev, fill_receipt={"broker_order_id": "alp_ord_991"}, out_dir=Path(tmp))
            self.assertTrue(allowed["ok"])
            self.assertTrue(Path(allowed["html_path"]).is_file())

    def test_engine3_zero_b2b_48h_kill_and_50_lang_cloner(self) -> None:
        manifest = build_species_manifest()
        self.assertTrue(manifest["zero_b2b_verified"])
        self.assertEqual(manifest["species_count"], 6)
        self.assertEqual(len(FIFTY_GLOBAL_LOCALES), 50)

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "roas.sqlite3"
            t0 = 1_700_000_000
            record_attribution_event("ai-glow-remix", "ad_spend", 10_000_000, db_path=db, now_epoch=t0)
            res_win = record_attribution_event("ai-glow-remix", "verified_revenue", 18_000_000, db_path=db, now_epoch=t0 + 3600)
            self.assertEqual(res_win["status"], "SCALE_NEGATIVE_CAC")
            self.assertEqual(res_win["reinvest_next_24h_usd"], 8.0)

            record_attribution_event("sub-bleed-killer", "ad_spend", 10_000_000, db_path=db, now_epoch=t0)
            res_kill = record_attribution_event("sub-bleed-killer", "click", 0, db_path=db, now_epoch=t0 + 50 * 3600)
            self.assertEqual(res_kill["status"], "KILLED")

            cloned = clone_species_to_50_languages(C_END_SPECIES_CATALOG[0], out_dir=Path(tmp) / "locales", db_path=db)
            self.assertEqual(cloned["locales_generated"], 50)
            self.assertTrue((Path(tmp) / "locales" / "ai-glow-remix" / "ja" / "index.html").is_file())

    def test_engine4_royalty_conservation_and_aave_decoding(self) -> None:
        credit = score_preapproved_credit_line(4200, 310, False, ["ai-agent", "trading"])
        self.assertGreater(credit["preapproved_advance_usd"], 1000)

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "bank.sqlite3"
            rej = onboard_external_agent("bad_bot", "https://example.com", sandbox_pass=True, fake_200_rate=0.1, db_path=db)
            self.assertFalse(rej["ok"])

            acc = onboard_external_agent(
                "alpha_bot_1",
                "https://github.com/example/bot",
                sandbox_pass=True,
                fake_200_rate=0.0,
                micro_test_roas=1.8,
                requested_advance_micros=15_000_000,
                db_path=db,
            )
            self.assertTrue(acc["ok"])
            self.assertEqual(acc["royalty_bps"], 5000)

            sweep = clear_agent_revenue_sweep("alpha_bot_1", 25_000_000, db_path=db)
            self.assertTrue(sweep["conservation_ok"])
            self.assertEqual(sweep["advance_repaid_micros"], 15_000_000)
            self.assertEqual(sweep["treasury_royalty_micros"], 5_000_000)
            self.assertEqual(sweep["creator_net_micros"], 5_000_000)

            summary = summarize_bank_float(db_path=db)
            self.assertEqual(summary["outstanding_advances_usd"], 0.0)
            self.assertEqual(summary["treasury_royalties_usd"], 5.0)

        # Synthetic 15-word Aave V3 ReserveData response with word[2] = 5% RAY (0.05 * 1e27)
        five_pct_ray = (5 * 10**25)
        fake_words = "0" * 64 + "0" * 64 + hex(five_pct_ray)[2:].rjust(64, "0") + "0" * (64 * 12)
        apy = decode_aave_v3_liquidity_rate_apy("0x" + fake_words)
        self.assertAlmostEqual(apy["supply_apr_pct"], 5.0, places=3)
        self.assertTrue(encode_usdc_approve_calldata("0xA238Dd80C259a72e81d7e4664a9801593F98d1c5", 10_000_000).startswith("0x095ea7b3"))
        self.assertTrue(encode_aave_v3_supply_calldata("0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", 10_000_000, "0x3A12566500467fa34987BB54791E450680Aa4d7B").startswith("0x617ba037"))

    def test_engine1_governor_and_factoring(self) -> None:
        vel = compute_cash_velocity(Fraction(500), Fraction(9, 10), Fraction(1), Fraction(1), Fraction(9))
        self.assertEqual(vel, Fraction(45))

        with tempfile.TemporaryDirectory() as tmp:
            gdb = Path(tmp) / "gov.sqlite3"
            disp = Path(tmp) / "dispatch.json"
            scars = Path(tmp) / "scars.jsonl"
            t0 = 1_700_000_000
            upsert_track_telemetry("t_fast", "E3", settleable_usd=500, p_clear="0.95", days_to_cash=1, compute_cost_usd="0.5", capital_locked_usd=5, external_proofs_count=3, started_at_epoch=t0, db_path=gdb)
            upsert_track_telemetry("t_slow", "E2", settleable_usd=100, p_clear="0.50", days_to_cash=30, compute_cost_usd="1.0", capital_locked_usd=10, external_proofs_count=1, started_at_epoch=t0, db_path=gdb)
            upsert_track_telemetry("t_dead", "E4", settleable_usd=0, p_clear="0.50", days_to_cash=10, compute_cost_usd="1.0", capital_locked_usd=0, external_proofs_count=0, started_at_epoch=t0 - 50 * 3600, db_path=gdb)

            out = rebalance_compute_and_capital(treasury_available_usd=150.0, db_path=gdb, dispatch_path=disp, scar_log_path=scars, now_epoch=t0)
            self.assertTrue(out["r0_g00_self_unlock_100usd_ready"])
            self.assertEqual(out["killed_48h_tracks"], ["t_dead"])
            self.assertEqual(sum(p["compute_pct"] for p in out["omega_submit_priorities"]), 100)

        fact = price_mispriced_receivable_buyout("customs_drawback", 100_000, discount_pct=50, expected_settlement_days=45, deterministic_win_prob="0.90")
        self.assertTrue(fact["positive_ev"])
        self.assertEqual(fact["expected_net_profit_usd"], 40_000.0)

    def test_portal_and_http_mcp_daemon(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            portal_res = build_portal(snapshot={"precog": {}, "c_end_species": {}, "agent_capital_bank": {}}, docs_dir=tmp_path / "docs")
            self.assertTrue(portal_res["ok"])
            self.assertLess(portal_res["index_bytes"], 50_000)
            self.assertEqual(portal_res["species_pages"], 6)
            idx_text = (tmp_path / "docs" / "index.html").read_text(encoding="utf-8")
            self.assertNotIn("/Users/" + "a1-6/", idx_text)
            self.assertNotIn("sslip" + ".io", idx_text)

            test_state = tmp_path / "state"
            test_state.mkdir(parents=True, exist_ok=True)
            for fname in (
                "precog_10k_z3.json",
                "precog_flash_live.json",
                "factoring_universe_live.json",
                "l0_bounty_strikes.json",
                "opm_vault_create2_plan.json",
                "engine1_governor_live.json",
                "engine3_live_feeds_cache.json",
            ):
                src = ROOT / "state" / fname
                if src.is_file():
                    (test_state / fname).write_bytes(src.read_bytes())

            srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), make_handler(test_state))
            port = srv.server_address[1]
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as r:
                    self.assertEqual(r.status, 200)
                    h = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(h["ok"])
                    self.assertEqual(h["engines_mounted"], 4)
                    self.assertEqual(h["zero_b2b_species"], 6)

                for route in (
                    "/",
                    "/governor",
                    "/factoring",
                    "/api/factoring/pipeline",
                    "/api/governor/bounties",
                    "/api/opm/vault",
                    "/precog",
                    "/api/precog/z3",
                    "/api/precog/flash-live",
                    "/bank",
                    "/bank/hosted",
                    "/bank/hosted/chrisleekr__binance-trading-bot",
                    "/api/bank/hosted",
                    "/bank/claim/stickerdaniel__linkedin-mcp-server",
                    "/app/tg-miniapp",
                    "/app/creatives",
                    "/app/creatives/whale-copy-radar_ad_v1.png",
                    "/api/species/capabilities",
                    "/api/species/telegram/status",
                    "/app/whale-copy-radar",
                    "/app/sub-bleed-killer",
                    "/app/ai-glow-remix",
                    "/app/pulse-arena-pool",
                    "/app/yield-card-arb",
                    "/app/twist-drama-unlock",
                    "/privacy",
                    "/terms",
                    "/refund",
                    "/sitemap.xml",
                    "/llms.txt",
                ):
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}{route}", timeout=25) as rr:
                        self.assertEqual(rr.status, 200, f"Expected 200 for {route}")
                        self.assertGreater(len(rr.read()), 80, f"Empty body for {route}")

                # Verify POST /api/species/event rejects unauthenticated verified_revenue with HTTP 403
                bad_ev_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/species/event",
                    data=json.dumps({"slug": "ai-glow-remix", "event_type": "verified_revenue", "amount_micros": 99_000_000}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx_403:
                    urllib.request.urlopen(bad_ev_req, timeout=5)
                self.assertEqual(ctx_403.exception.code, 403)
                ctx_403.exception.close()

                # Verify X-ZeroBox-Internal: 1 skips telemetry recording
                int_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/species/event",
                    data=json.dumps({"slug": "ai-glow-remix", "event_type": "pageview"}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-ZeroBox-Internal": "1"},
                    method="POST",
                )
                with urllib.request.urlopen(int_req, timeout=5) as r_int:
                    self.assertEqual(r_int.status, 200)
                    self.assertEqual(json.loads(r_int.read().decode("utf-8")).get("skipped"), "internal_probe")

                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/mcp",
                    data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as r2:
                    m = json.loads(r2.read().decode("utf-8"))
                    self.assertGreaterEqual(len(m["result"]["tools"]), 9)
            finally:
                srv.shutdown()
                srv.server_close()
                th.join(timeout=2)

            seen: list[dict[str, object]] = []

            class _RegHandler(http.server.BaseHTTPRequestHandler):
                def log_message(self, fmt, *args):
                    return

                def do_POST(self):
                    n = int(self.headers.get("Content-Length") or "0")
                    seen.append(json.loads(self.rfile.read(n).decode("utf-8")))
                    body = json.dumps({"ok": True, "route": {"slug": "zerobox"}}).encode("utf-8")
                    self.send_response(201)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

            reg_srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _RegHandler)
            reg_th = threading.Thread(target=reg_srv.serve_forever, daemon=True)
            reg_th.start()
            try:
                res = register_public_route(
                    18938,
                    gateway_url=f"http://127.0.0.1:{reg_srv.server_address[1]}/v1/routes/register",
                )
                self.assertTrue(res["ok"])
                self.assertEqual(seen[0]["upstream_port"], 18938)
                self.assertEqual(seen[0]["public_subdomain"], "zerobox.fastmesh.dev")
            finally:
                reg_srv.shutdown()
                reg_srv.server_close()
                reg_th.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
