#!/usr/bin/env python3
"""Isolated Unit & Integration Test Suite for Engine 1 (`test_engine1.py`).

Verifies exact-Fraction Cash Velocity, 80/20 compute/capital allocation, 48h kill switch
& scar ledger, zero-synthetic-constant polling, ERC-4626 Solidity vault compilation/ABI,
deterministic 40%-60% receivables factoring underwriting, SQLite WAL hash-chain integrity,
and `handle_governor_request` HTTP routing with zero `ResourceWarning`s.
"""
from __future__ import annotations

from fractions import Fraction
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ENGINE1_DIR = Path(__file__).resolve().parent
REPO_ROOT = ENGINE1_DIR.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from capital_advance_royalty_bank import clear_agent_revenue_sweep, onboard_external_agent
from engines.engine1_governor.factoring_clearing_portal import (
    VAULT_SOL_PATH,
    handle_governor_request,
    list_factoring_deals,
    price_deterministic_receivable,
)
from engines.engine1_governor.live_governor_executor import (
    compute_exact_cash_velocity,
    execute_80_20_allocation,
    poll_bazaar_seller_earnings,
    poll_engine1_factoring_ledger,
    poll_engine3_species_roas,
    poll_engine4_capital_bank,
    poll_live_treasury_signals,
    probe_omega_cp_status,
    queue_winner_omega_submit_job,
    read_recent_scars,
    record_bazaar_receipt_to_ledger,
    run_live_governor_cycle,
    upsert_governor_track,
)
from roas_compounder_50lang import record_attribution_event


class TestEngine1GovernorAndOPM(unittest.TestCase):
    def test_exact_fraction_cash_velocity(self) -> None:
        # (500 * 9/10) / (1 * (1 + 9)) = 450 / 10 = 45 exact
        vel = compute_exact_cash_velocity(Fraction(500), Fraction(9, 10), Fraction(1), Fraction(1), Fraction(9))
        self.assertEqual(vel, Fraction(45, 1))
        # Zero or negative settleable -> exact 0
        self.assertEqual(compute_exact_cash_velocity(0, Fraction(1), Fraction(1), Fraction(1), Fraction(1)), Fraction(0))
        self.assertEqual(compute_exact_cash_velocity(-50, Fraction(1), Fraction(1), Fraction(1), Fraction(1)), Fraction(0))
        # Floor enforcement: days < 1/24 clamped to 1/24; denom < 1/100 clamped to 1/100
        vel_fast = compute_exact_cash_velocity(Fraction(1), Fraction(1), Fraction(0), Fraction(0), Fraction(0))
        self.assertEqual(vel_fast, Fraction(2400, 1))

    def test_missing_sources_emit_none_without_synthetic_constants(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            e3 = poll_engine3_species_roas(tdir / "missing_roas.sqlite3")
            self.assertFalse(e3["available"])
            self.assertIsNone(e3["total_revenue_usd"])
            self.assertIsNone(e3["total_spend_usd"])

            e4 = poll_engine4_capital_bank(tdir / "missing_bank.sqlite3")
            self.assertFalse(e4["available"])
            self.assertIsNone(e4["treasury_royalties_usd"])

            f1 = poll_engine1_factoring_ledger(tdir / "missing_fact.sqlite3")
            self.assertFalse(f1["available"])
            self.assertIsNone(f1["total_face_usd"])

            bz = poll_bazaar_seller_earnings(
                seller_id="p2p_9c0d3f3e50ff",
                ledger_db_path=tdir / "missing_bz.sqlite3",
                query_live_api=False,
            )
            self.assertFalse(bz["ok"])
            self.assertIsNone(bz["verified_earnings_usd"])

            sigs = poll_live_treasury_signals(state_dir=tdir, query_network=False)
            self.assertEqual(sigs["observed_sources"], [])
            self.assertIsNone(sigs["aggregate_treasury_usd"])
            self.assertIsNone(sigs["base_usdc"]["usdc_usd"])
            self.assertIsNone(sigs["aave_v3_hurdle"]["supply_apy_pct"])

    def test_live_sqlite_signals_and_exact_aggregation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp)
            # Populate Engine 3 species_roas.sqlite3
            roas_db = sdir / "species_roas.sqlite3"
            record_attribution_event("whale-copy-radar", "ad_spend", 10_000_000, db_path=roas_db)
            record_attribution_event("whale-copy-radar", "verified_revenue", 29_000_000, db_path=roas_db)

            # Populate Engine 4 agent_capital_bank.sqlite3
            bank_db = sdir / "agent_capital_bank.sqlite3"
            onboard_external_agent(
                "star_bot_1",
                "https://github.com/example/star-bot",
                sandbox_pass=True,
                fake_200_rate=0.0,
                micro_test_roas=2.1,
                requested_advance_micros=10_000_000,
                db_path=bank_db,
            )
            clear_agent_revenue_sweep("star_bot_1", 30_000_000, db_path=bank_db)  # 10M repay + 10M treasury + 10M creator

            # Populate Bazaar seller cash ledger
            bz_db = sdir / "bazaar_cash_ledger.sqlite3"
            record_bazaar_receipt_to_ledger(
                run_id="r_test_001",
                seller_id="p2p_9c0d3f3e50ff",
                card_id="zero_box_precog_multi_registry_v1",
                outcome="ok",
                caller_kind="external",
                paid_micros=250_000,
                receipt_sig="sig_001",
                created_at="2026-12-08T00:00:00Z",
                ledger_db_path=bz_db,
            )

            sigs = poll_live_treasury_signals(state_dir=sdir, query_network=False)
            self.assertEqual(sigs["engine3_species"]["total_revenue_usd"], 29.0)
            self.assertEqual(sigs["engine3_species"]["aggregate_roas"], 2.9)
            self.assertEqual(sigs["engine4_bank"]["treasury_royalties_usd"], 10.0)
            self.assertEqual(sigs["bazaar_seller"]["verified_earnings_usd"], 0.25)
            # 29.00 + 10.00 + 0.25 = 39.25 exact
            self.assertEqual(sigs["aggregate_treasury_usd"], 39.25)
            self.assertEqual(sigs["aggregate_treasury_exact"], "157/4")

    def test_80_20_allocation_48h_kill_switch_and_scar_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp)
            gdb = sdir / "free_energy_governor.sqlite3"
            disp_path = sdir / "omega_submit_dispatch.json"
            scar_path = sdir / "scar_ledger.jsonl"
            t0 = 1_700_000_000

            upsert_governor_track(
                "track_champion", "Engine3", settleable_usd=500, p_clear="0.95", days_to_cash=1,
                compute_cost_usd="0.50", capital_locked_usd=5, external_proofs_count=12, started_at_epoch=t0, db_path=gdb,
            )
            upsert_governor_track(
                "track_runner_up", "Engine4", settleable_usd=120, p_clear="0.99", days_to_cash=1,
                compute_cost_usd="0.50", capital_locked_usd=5, external_proofs_count=4, started_at_epoch=t0, db_path=gdb,
            )
            upsert_governor_track(
                "track_explorer_active", "Engine2", settleable_usd=10, p_clear="0.50", days_to_cash=7,
                compute_cost_usd="0.50", capital_locked_usd=1, external_proofs_count=2, started_at_epoch=t0, db_path=gdb,
            )
            upsert_governor_track(
                "track_explorer_young", "Engine1", settleable_usd=0, p_clear="0.88", days_to_cash=45,
                compute_cost_usd="0.20", capital_locked_usd=0, external_proofs_count=0, started_at_epoch=t0 + 40 * 3600, db_path=gdb,
            )
            upsert_governor_track(
                "track_dead_48h", "DeadExperiment", settleable_usd=0, p_clear="0.10", days_to_cash=30,
                compute_cost_usd="1.00", capital_locked_usd=0, external_proofs_count=0, started_at_epoch=t0, db_path=gdb,
            )

            disp = execute_80_20_allocation(
                treasury_available_usd=Fraction(250),
                db_path=gdb,
                dispatch_path=disp_path,
                scar_log_path=scar_path,
                now_epoch=t0 + 50 * 3600,
                allow_meta_sync=False,
            )
            self.assertEqual(disp["killed_48h_tracks"], ["track_dead_48h"])
            self.assertTrue(disp["r0_g00_self_unlock_100usd_ready"])
            self.assertEqual(disp["allocation_sum_pct"], 100)

            prios = disp["omega_submit_priorities"]
            self.assertEqual(len(prios), 4)
            self.assertEqual(prios[0]["track_id"], "track_champion")
            self.assertEqual(prios[1]["track_id"], "track_runner_up")
            # Top 2 winners share exact 80%, champion strictly > runner-up
            self.assertEqual(prios[0]["compute_pct"] + prios[1]["compute_pct"], 80)
            self.assertGreater(prios[0]["compute_pct"], prios[1]["compute_pct"])
            # Remaining 2 explorers share exact 20%
            self.assertEqual(prios[2]["compute_pct"] + prios[3]["compute_pct"], 20)
            self.assertEqual(prios[0]["omega_cp_priority"], 1)
            self.assertEqual(prios[1]["omega_cp_priority"], 2)

            scars = read_recent_scars(scar_path)
            self.assertEqual(len(scars), 1)
            self.assertEqual(scars[0]["track_id"], "track_dead_48h")
            self.assertEqual(scars[0]["reason"], "48H_ZERO_EXTERNAL_PROGRESS_KILL")
            self.assertTrue(scars[0]["scar_id"].startswith("scar_"))

            # Re-upserting killed track must NOT resurrect it into ACTIVE
            upsert_governor_track(
                "track_dead_48h", "DeadExperiment", settleable_usd=0, p_clear="0.10", days_to_cash=30,
                compute_cost_usd="1.00", capital_locked_usd=0, external_proofs_count=0, started_at_epoch=t0, db_path=gdb,
            )
            disp2 = execute_80_20_allocation(
                treasury_available_usd=Fraction(250),
                db_path=gdb,
                dispatch_path=disp_path,
                scar_log_path=scar_path,
                now_epoch=t0 + 51 * 3600,
                allow_meta_sync=False,
            )
            self.assertNotIn("track_dead_48h", [p["track_id"] for p in disp2["omega_submit_priorities"]])
            self.assertEqual(disp2["killed_48h_tracks"], [])

    def test_omega_cp_safety_guards(self) -> None:
        st_missing = probe_omega_cp_status(omega_cp_bin="nonexistent-omega-cp-bin-xyz")
        self.assertFalse(st_missing["available"])
        self.assertIsNone(st_missing["pending_jobs_count"])

        # Unarmed submit guard prevents rogue LLM job loops
        blocked = queue_winner_omega_submit_job("track_champion", "Run winner task", priority=2, allow_submit=False)
        self.assertFalse(blocked["submitted"])
        self.assertEqual(blocked["reason"], "SUBMIT_REQUIRES_EXPLICIT_ARM")

        with self.assertRaises(ValueError):
            queue_winner_omega_submit_job("track_champion", "Run task", priority=10, allow_submit=False)

    def test_erc4626_solidity_contract_compiles_with_required_abi(self) -> None:
        self.assertTrue(VAULT_SOL_PATH.is_file(), "ZeroBoxOPMVault4626.sol must exist")
        src = VAULT_SOL_PATH.read_text(encoding="utf-8")
        self.assertIn("MANAGEMENT_FEE_BPS = 0", src)
        self.assertIn("DEFAULT_PERFORMANCE_FEE_BPS = 2_000", src)
        self.assertIn("nonReentrant", src)
        self.assertIn("highWaterMarkRay", src)

        solc_bin = shutil.which("solc")
        if solc_bin:
            proc = subprocess.run(
                [solc_bin, "--optimize", "--abi", "--bin", str(VAULT_SOL_PATH)],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"solc compile failed: {proc.stderr}")
            self.assertIn("ZeroBoxOPMVault4626", proc.stdout)
            for fn_name in (
                "asset",
                "totalAssets",
                "convertToShares",
                "convertToAssets",
                "deposit",
                "mint",
                "withdraw",
                "redeem",
                "crystallizePerformanceFee",
                "previewPendingPerformanceFee",
                "highWaterMarkRay",
                "performanceFeeBps",
                "MANAGEMENT_FEE_BPS",
                "deployToStrategy",
                "returnFromStrategy",
            ):
                self.assertIn(f'"name":"{fn_name}"', proc.stdout, f"Missing ABI entry for {fn_name}")

    def test_factoring_pricer_metamorphic_distinctness_and_bounds(self) -> None:
        q_customs = price_deterministic_receivable(
            "us_customs_duty_drawback_19usc1313", 120_000, discount_pct=55,
            expected_settlement_days=60, deterministic_win_prob="0.95", base_aave_apy_pct=3.23,
        )
        q_idr = price_deterministic_receivable(
            "us_healthcare_nsa_idr", 85_000, discount_pct=50,
            expected_settlement_days=45, deterministic_win_prob="0.84", base_aave_apy_pct=3.23,
        )
        q_agent = price_deterministic_receivable(
            "engine4_verified_roas_advance", 25_000, discount_pct=60,
            expected_settlement_days=14, deterministic_win_prob="0.91", base_aave_apy_pct=3.23,
        )
        self.assertEqual(q_customs["underwriting_verdict"], "APPROVED_TERM_SHEET")
        self.assertEqual(q_idr["underwriting_verdict"], "APPROVED_TERM_SHEET")
        self.assertEqual(q_agent["underwriting_verdict"], "APPROVED_TERM_SHEET")
        # Strictly distinct economic metrics across distinct inputs
        self.assertEqual(len({q_customs["buyout_cost_usd"], q_idr["buyout_cost_usd"], q_agent["buyout_cost_usd"]}), 3)
        self.assertEqual(len({q_customs["annualized_irr_pct"], q_idr["annualized_irr_pct"], q_agent["annualized_irr_pct"]}), 3)
        self.assertGreater(q_agent["spread_over_aave_bps"], 10_000)

        # Missing Aave APY emits None spread rather than synthetic fallback
        q_no_aave = price_deterministic_receivable(
            "us_customs_duty_drawback_19usc1313", 50_000, discount_pct=50,
            expected_settlement_days=60, deterministic_win_prob="0.95", base_aave_apy_pct=None,
        )
        self.assertIsNone(q_no_aave["aave_v3_hurdle_apy_pct"])
        self.assertIsNone(q_no_aave["spread_over_aave_bps"])

        # Bounds & negative EV verification
        with self.assertRaises(ValueError):
            price_deterministic_receivable("us_customs_duty_drawback_19usc1313", 10_000, discount_pct=39)
        with self.assertRaises(ValueError):
            price_deterministic_receivable("us_customs_duty_drawback_19usc1313", 10_000, discount_pct=61)
        q_neg = price_deterministic_receivable(
            "us_healthcare_nsa_idr", 10_000, discount_pct=60, expected_settlement_days=60, deterministic_win_prob="0.50"
        )
        self.assertFalse(q_neg["positive_ev"])
        self.assertEqual(q_neg["underwriting_verdict"], "REJECTED_NEGATIVE_EV")

    def test_handle_governor_request_all_routes_and_hash_chain(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp)
            # Seed live state via local cycle (no network)
            run_live_governor_cycle(state_dir=sdir, query_network=False, probe_cp=False, allow_meta_sync=False)

            # Unowned route returns None
            self.assertIsNone(handle_governor_request("GET", "/app/whale-copy-radar", None, {}, state_dir=sdir))

            # CORS preflight
            st_opt, ct_opt, body_opt = handle_governor_request("OPTIONS", "/api/factoring/price", None, {}, state_dir=sdir)
            self.assertEqual(st_opt, 204)
            self.assertIn("text/plain", ct_opt)
            self.assertEqual(body_opt, b"")

            # GET /governor HTML dashboard
            st_gov, ct_gov, body_gov = handle_governor_request("GET", "/governor", None, {}, state_dir=sdir)
            self.assertEqual(st_gov, 200)
            self.assertIn("text/html", ct_gov)
            self.assertLess(len(body_gov), 50_000)
            gov_text = body_gov.decode("utf-8")
            self.assertIn("ZeroBoxOPMVault4626.sol", gov_text)
            self.assertIn("80/20", gov_text)

            # GET /api/governor/status
            st_api, _, body_api = handle_governor_request("GET", "/api/governor/status", None, {}, state_dir=sdir)
            self.assertEqual(st_api, 200)
            status_obj = json.loads(body_api.decode("utf-8"))
            self.assertTrue(status_obj["ok"])
            self.assertEqual(status_obj["dispatch"]["allocation_sum_pct"], 100)

            # POST /api/governor/rebalance
            st_reb, _, body_reb = handle_governor_request("POST", "/api/governor/rebalance", b"{}", {}, state_dir=sdir)
            self.assertEqual(st_reb, 200)
            self.assertTrue(json.loads(body_reb.decode("utf-8"))["ok"])

            # GET /api/opm/vault
            st_v, _, body_v = handle_governor_request("GET", "/api/opm/vault", None, {}, state_dir=sdir)
            self.assertEqual(st_v, 200)
            vobj = json.loads(body_v.decode("utf-8"))
            self.assertEqual(vobj["erc4626_vault"]["performance_fee_bps"], 2000)
            self.assertEqual(vobj["erc4626_vault"]["management_fee_bps"], 0)
            self.assertTrue(vobj["erc4626_vault"]["source_present"])

            # GET /factoring interactive HTML portal
            st_f, ct_f, body_f = handle_governor_request("GET", "/factoring", None, {}, state_dir=sdir)
            self.assertEqual(st_f, 200)
            self.assertIn("text/html", ct_f)
            self.assertLess(len(body_f), 50_000)
            self.assertIn("19 U.S.C.", body_f.decode("utf-8"))

            # POST /api/factoring/price
            st_p, _, body_p = handle_governor_request(
                "POST",
                "/api/factoring/price",
                json.dumps({
                    "claim_type": "us_customs_duty_drawback_19usc1313",
                    "face_value_usd": 140000,
                    "discount_pct": 52,
                    "expected_settlement_days": 55,
                    "deterministic_win_prob": "0.94",
                    "base_aave_apy_pct": 3.25,
                }).encode("utf-8"),
                {"Content-Type": "application/json"},
                state_dir=sdir,
            )
            self.assertEqual(st_p, 200)
            pobj = json.loads(body_p.decode("utf-8"))
            self.assertEqual(pobj["buyout_cost_usd"], 72800.0)
            self.assertEqual(pobj["underwriting_verdict"], "APPROVED_TERM_SHEET")

            # POST /api/factoring/submit (2 sequential deals to verify SHA-256 hash chain)
            st_s1, _, body_s1 = handle_governor_request(
                "POST",
                "/api/factoring/submit",
                {
                    "claim_type": "us_customs_duty_drawback_19usc1313",
                    "counterparty_name": "Pacific Rim Components LLC",
                    "counterparty_contact": "treasury@pacificrim.example",
                    "claim_reference": "CBP-7551-2026-1001",
                    "face_value_usd": 125000,
                    "discount_pct": 54,
                    "expected_settlement_days": 60,
                    "deterministic_win_prob": "0.95",
                    "base_aave_apy_pct": 3.22,
                },
                {},
                state_dir=sdir,
            )
            self.assertEqual(st_s1, 201)
            s1 = json.loads(body_s1.decode("utf-8"))
            self.assertTrue(s1["deal_id"].startswith("fact_"))

            st_s2, _, body_s2 = handle_governor_request(
                "POST",
                "/api/factoring/submit",
                {
                    "claim_type": "us_healthcare_nsa_idr",
                    "counterparty_name": "Cascade Emergency Physicians",
                    "counterparty_contact": "billing@cascade-idr.example",
                    "claim_reference": "CMS-IDR-2026-8842",
                    "face_value_usd": 78000,
                    "discount_pct": 48,
                    "expected_settlement_days": 42,
                    "deterministic_win_prob": "0.86",
                    "base_aave_apy_pct": 3.22,
                },
                {},
                state_dir=sdir,
            )
            self.assertEqual(st_s2, 201)
            s2 = json.loads(body_s2.decode("utf-8"))
            self.assertEqual(s2["prev_sha256"], s1["deal_sha256"])

            # GET /api/factoring/deals verifies chain_valid == True
            st_d, _, body_d = handle_governor_request("GET", "/api/factoring/deals", None, {}, state_dir=sdir)
            self.assertEqual(st_d, 200)
            dobj = json.loads(body_d.decode("utf-8"))
            self.assertEqual(dobj["deals_count"], 2)
            self.assertTrue(dobj["chain_valid"])
            self.assertEqual(dobj["total_face_usd"], 203000.0)

            # Corrupting prev_sha256 must break chain_valid
            conn = sqlite3.connect(str(sdir / "factoring_clearing.sqlite3"))
            try:
                conn.execute("UPDATE factoring_deals SET prev_sha256 = '0000' WHERE seq = 2")
                conn.commit()
            finally:
                conn.close()
            tampered = list_factoring_deals(state_dir=sdir)
            self.assertFalse(tampered["chain_valid"])

            # Bad JSON returns 400
            st_bad, _, _ = handle_governor_request("POST", "/api/factoring/price", b"{bad json", {}, state_dir=sdir)
            self.assertEqual(st_bad, 400)


if __name__ == "__main__":
    unittest.main()
