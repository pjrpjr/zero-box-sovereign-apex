#!/usr/bin/env python3
"""Isolated Unit & Integration Test Suite for Engine 1 (`test_engine1.py`).

Verifies exact-Fraction Cash Velocity, 80/20 compute/capital allocation, 48h kill switch
& scar ledger, zero-synthetic-constant polling, ERC-4626 Solidity vault compilation/ABI,
deterministic 40%-60% receivables factoring underwriting, SQLite WAL hash-chain integrity,
and `handle_governor_request` HTTP routing with zero `ResourceWarning`s.
"""
from __future__ import annotations

from fractions import Fraction
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import urllib.error

ENGINE1_DIR = Path(__file__).resolve().parent
REPO_ROOT = ENGINE1_DIR.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from capital_advance_royalty_bank import clear_agent_revenue_sweep, onboard_external_agent
from engines.engine1_governor.contracts.deploy_opm_vault import (
    CANONICAL_CREATE2_DEPLOYER,
    build_opm_vault_deployment_plan,
    compute_create2_address,
    encode_vault_constructor_args,
    keccak256,
    to_checksum_address,
)
from engines.engine1_governor.factoring_clearing_portal import (
    VAULT_SOL_PATH,
    handle_governor_request,
    list_factoring_deals,
    price_deterministic_receivable,
)
from engines.engine1_governor.l0_bounty_sniper import (
    _is_honeypot_url,
    execute_verified_bounty_pr_strike,
    run_l0_bounty_sniper_scan,
    score_bounty_opportunity,
)
from engines.engine1_governor.live_governor_executor import (
    compute_exact_cash_velocity,
    dispatch_winner_omega_submit,
    execute_80_20_allocation,
    poll_bazaar_seller_earnings,
    poll_creem_verified_orders,
    poll_engine1_factoring_ledger,
    poll_engine3_species_roas,
    poll_engine4_capital_bank,
    poll_live_treasury_signals,
    probe_omega_cp_status,
    queue_winner_omega_submit_job,
    read_recent_scars,
    record_bazaar_receipt_to_ledger,
    record_bazaar_sweep_to_ledger,
    run_live_governor_cycle,
    sweep_bazaar_seller_earnings,
    upsert_governor_track,
)
from engines.engine1_governor.real_factoring_universe import (
    build_real_factoring_universe,
    compute_dynamic_factoring_terms,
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
                timeout=90,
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
            # Seed live state via local cycle (no network, unarmed submit for isolated test)
            run_live_governor_cycle(sdir, arm_omega_submit=False, query_network=False, probe_cp=False, allow_meta_sync=False)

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

            # GET /api/factoring/pipeline & GET /api/governor/bounties return 200
            st_pipe, _, body_pipe = handle_governor_request("GET", "/api/factoring/pipeline", None, {}, state_dir=sdir)
            self.assertEqual(st_pipe, 200)
            self.assertIn("targets", json.loads(body_pipe.decode("utf-8")))

            st_bty, _, body_bty = handle_governor_request("GET", "/api/governor/bounties", None, {}, state_dir=sdir)
            self.assertEqual(st_bty, 200)
            self.assertTrue(json.loads(body_bty.decode("utf-8"))["ok"])

    def test_bazaar_sweeper_creem_orders_and_idempotent_omega_submit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp)
            seat_key = sdir / ".bridge_seat_key"
            seat_key.write_text("dummy_test_seat_token_never_echoed\n", encoding="utf-8")
            bz_db = sdir / "bazaar_cash_ledger.sqlite3"

            class _FakeResp:
                def __init__(self, payload: dict) -> None:
                    self._raw = json.dumps(payload).encode("utf-8")
                    self.status = 200

                def read(self, _n: int = -1) -> bytes:
                    return self._raw

                def __enter__(self) -> "_FakeResp":
                    return self

                def __exit__(self, *args: object) -> None:
                    return None

            # Case 1: Live HTTP 200 sweep transfers unswept micros into balance
            calls_1 = [
                _FakeResp({"ok": True, "owner_id": "p2p_9c0d3f3e50ff", "balance_micros": 0, "inflight_reserved_micros": 0}),
                _FakeResp({
                    "ok": True,
                    "topup_id": "top_test_sweep_01",
                    "swept_micros": 13_195_000,
                    "earned_total_micros": 13_195_000,
                    "earned_swept_micros": 13_195_000,
                    "earned_unswept_micros": 0,
                    "balance_micros": 13_195_000,
                }),
            ]
            with mock.patch("urllib.request.urlopen", side_effect=calls_1):
                res1 = sweep_bazaar_seller_earnings(
                    ledger_db_path=bz_db,
                    seat_key_path=seat_key,
                    allow_ssh_helper=False,
                )
            self.assertTrue(res1["ok"])
            self.assertEqual(res1["status_code"], "SWEPT")
            self.assertEqual(res1["swept_usd"], 13.195)
            self.assertEqual(res1["balance_usd"], 13.195)

            # Case 2: Subsequent HTTP 400 nothing_to_sweep handled cleanly while preserving $13.195 balance
            err_400 = urllib.error.HTTPError(
                "https://bazaar.fastmesh.dev/api/wallet/sweep-earnings",
                400,
                "Bad Request",
                {},
                io.BytesIO(json.dumps({"ok": False, "code": "nothing_to_sweep"}).encode("utf-8")),
            )
            calls_2 = [
                _FakeResp({"ok": True, "owner_id": "p2p_9c0d3f3e50ff", "balance_micros": 13_195_000, "inflight_reserved_micros": 0}),
                err_400,
            ]
            with mock.patch("urllib.request.urlopen", side_effect=calls_2):
                res2 = sweep_bazaar_seller_earnings(
                    ledger_db_path=bz_db,
                    seat_key_path=seat_key,
                    allow_ssh_helper=False,
                )
            self.assertTrue(res2["ok"])
            self.assertEqual(res2["status_code"], "NOTHING_TO_SWEEP")
            self.assertEqual(res2["swept_micros"], 0)
            self.assertEqual(res2["balance_usd"], 13.195)

            # Populate Creem verified orders in species_roas.sqlite3 and confirm exact aggregation
            roas_db = sdir / "species_roas.sqlite3"
            conn = sqlite3.connect(str(roas_db))
            try:
                conn.execute(
                    """
                    CREATE TABLE checkout_orders (
                        order_id TEXT PRIMARY KEY,
                        rail TEXT NOT NULL,
                        status TEXT NOT NULL,
                        amount_micros INTEGER NOT NULL
                    )
                    """
                )
                conn.execute("INSERT INTO checkout_orders VALUES ('ord_1', 'creem_fiat', 'PAID', 19000000)")
                conn.execute("INSERT INTO checkout_orders VALUES ('ord_2', 'creem_fiat', 'PENDING', 49000000)")
                conn.execute("INSERT INTO checkout_orders VALUES ('ord_3', 'base_usdc', 'PAID', 9000000)")
                conn.commit()
            finally:
                conn.close()
            creem = poll_creem_verified_orders(sdir)
            self.assertTrue(creem["available"])
            self.assertEqual(creem["creem_paid_orders_count"], 1)
            self.assertEqual(creem["creem_verified_usd"], 19.0)
            self.assertEqual(creem["usdc_paid_orders_count"], 1)

            # Create isolated fake omega-cp & omega-submit executables to test real armed dispatch + 6h dedup
            log_file = sdir / "omega_calls.log"
            fake_cp = sdir / "fake-omega-cp"
            fake_cp.write_text(
                f"#!/bin/sh\necho \"CP:$@\" >> \"{log_file}\"\nif [ \"$1\" = \"status\" ]; then echo '{{\"schema_version\":\"1\",\"host\":{{\"platform\":\"test\"}},\"queue\":{{\"pending\":0}}}}'; fi\nexit 0\n",
                encoding="utf-8",
            )
            fake_cp.chmod(fake_cp.stat().st_mode | stat.S_IXUSR)

            fake_sub = sdir / "fake-omega-submit"
            fake_sub.write_text(
                f"#!/bin/sh\necho \"SUB:$@\" >> \"{log_file}\"\necho \"queued_ok\"\nexit 0\n",
                encoding="utf-8",
            )
            fake_sub.chmod(fake_sub.stat().st_mode | stat.S_IXUSR)

            t_now = 1_765_000_000
            c1 = run_live_governor_cycle(
                sdir,
                arm_omega_submit=True,
                query_network=False,
                sweep_bazaar=False,
                probe_cp=True,
                omega_cp_bin=str(fake_cp),
                omega_submit_bin=str(fake_sub),
                now_epoch=t_now,
            )
            self.assertTrue(c1["dispatch"]["omega_cp_meta_sync"]["synced"])
            self.assertTrue(c1["omega_submit_execution"]["dispatched"])
            self.assertFalse(c1["omega_submit_execution"]["deduplicated"])
            # 13.195 (Bazaar swept) + 19.00 (Creem verified) = 32.195 exact
            self.assertEqual(c1["signals"]["aggregate_treasury_usd"], 32.195)

            # Second run within same 6h window MUST deduplicate and never spam omega-submit
            c2 = run_live_governor_cycle(
                sdir,
                arm_omega_submit=True,
                query_network=False,
                sweep_bazaar=False,
                probe_cp=True,
                omega_cp_bin=str(fake_cp),
                omega_submit_bin=str(fake_sub),
                now_epoch=t_now + 600,
            )
            self.assertFalse(c2["omega_submit_execution"]["dispatched"])
            self.assertTrue(c2["omega_submit_execution"]["deduplicated"])
            self.assertEqual(c2["omega_submit_execution"]["reason"], "ALREADY_DISPATCHED_IN_6H_WINDOW")

            sub_lines = [ln for ln in log_file.read_text(encoding="utf-8").splitlines() if ln.startswith("SUB:")]
            self.assertEqual(len(sub_lines), 1)

    def test_real_factoring_universe_dynamic_pricing_and_l0_bounty_sniper(self) -> None:
        # 1. Verify dynamic pricing produces strictly distinct economic outputs across targets (TG-032 Check G)
        samples = [
            compute_dynamic_factoring_terms(
                claim_type="us_federal_prompt_pay_31usc3901",
                face_value_usd=Fraction(85_000 + i * 37_500),
                settlement_days=31 + i * 5,
                risk_ratio=Fraction(12 + i * 4, 100),
                credit_strength=Fraction(968 - i * 9, 1000),
                base_aave_apy_pct=3.2768,
            )
            for i in range(6)
        ]
        self.assertEqual(len({s["buyout_advance_pct"] for s in samples}), 6)
        self.assertEqual(len({s["annualized_irr_pct"] for s in samples}), 6)
        self.assertEqual(len({s["legal_friction_bps"] for s in samples}), 6)
        for s in samples:
            self.assertGreaterEqual(s["buyout_advance_pct"], 40.0)
            self.assertLessEqual(s["buyout_advance_pct"], 60.0)

        # 2. Verify fractional discount_pct works cleanly in factoring pricer & submitter
        q_fed = price_deterministic_receivable(
            "us_federal_prompt_pay_31usc3901",
            215_000,
            discount_pct=53.25,
            expected_settlement_days=41,
            deterministic_win_prob="0.9612",
            base_aave_apy_pct=3.2768,
        )
        self.assertEqual(q_fed["buyout_advance_pct"], 53.25)
        self.assertEqual(q_fed["underwriting_verdict"], "APPROVED_TERM_SHEET")

        # 3. Verify L0 Bounty Sniper honeypot shield & fail-closed PR strike verifier
        self.assertTrue(_is_honeypot_url("https://github.com/UnsafeLabs/Bounty-Hunters/issues/919")[0])
        self.assertTrue(_is_honeypot_url("https://github.com/WholeTroutMedia/agent-conformance-quarantine/issues/1")[0])
        self.assertFalse(_is_honeypot_url("https://github.com/oven-sh/bun/issues/1234")[0])

        s_a = score_bounty_opportunity({
            "issue_url": "https://github.com/orgA/repoA/issues/10",
            "title": "Fix parser edge case in streaming decoder",
            "bounty_usd": 450,
            "comments": 2,
            "linked_open_prs": 0,
            "repo_stars": 1200,
            "recent_merged_prs": 4,
            "deliverable_kind": "github_pr",
        })
        s_b = score_bounty_opportunity({
            "issue_url": "https://github.com/orgB/repoB/issues/42",
            "title": "Optimize Merkle proof verification loop",
            "bounty_usd": 1200,
            "comments": 7,
            "linked_open_prs": 1,
            "repo_stars": 380,
            "recent_merged_prs": 2,
            "deliverable_kind": "github_pr",
        })
        self.assertNotEqual(s_a["ev_usd"], s_b["ev_usd"])
        self.assertNotEqual(s_a["p_solve"], s_b["p_solve"])
        self.assertGreater(s_a["ev_usd"], 0)

        with tempfile.TemporaryDirectory() as tmp:
            wdir = Path(tmp)
            # Test fail-closed abort when tests fail
            aborted = execute_verified_bounty_pr_strike(
                repo="example/repo",
                issue_number=1,
                branch_name="fix/test",
                pr_title="Fix",
                pr_body="Body",
                work_dir=wdir,
                test_cmd=[sys.executable, "-c", "raise SystemExit(1)"],
                submit_pr=False,
            )
            self.assertFalse(aborted["ok"])
            self.assertEqual(aborted["reason"], "TESTS_FAILED_PR_ABORTED")

            # Offline sniper scan persists valid JSON cleanly
            scan_out = run_l0_bounty_sniper_scan(
                state_dir=wdir,
                query_bazaar=False,
                query_direct_apis=False,
            )
            self.assertTrue(scan_out["ok"])
            self.assertTrue((wdir / "l0_bounty_strikes.json").is_file())

    def test_create2_opm_vault_keccak_abi_and_plan(self) -> None:
        # Canonical Ethereum Keccak-256 test vectors (distinct from NIST SHA3-256)
        self.assertEqual(
            keccak256(b"").hex(),
            "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470",
        )
        self.assertEqual(keccak256(b"transfer(address,uint256)").hex()[:8], "a9059cbb")
        self.assertEqual(keccak256(b"deposit(uint256,address)").hex()[:8], "6e553f65")
        self.assertEqual(
            to_checksum_address("0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"),
            "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
        )

        ctor = encode_vault_constructor_args()
        self.assertEqual(len(ctor), 288)
        self.assertTrue(ctor.hex().startswith("000000000000000000000000833589fcd6edb6e08f4c7c32d4f71b54bda02913"))

        with tempfile.TemporaryDirectory() as tmp:
            plan = build_opm_vault_deployment_plan(
                network="base-mainnet",
                query_rpc=False,
                plan_out_path=Path(tmp) / "plan.json",
            )
            self.assertTrue(plan["ok"])
            self.assertEqual(plan["create2_deployer"], CANONICAL_CREATE2_DEPLOYER)
            self.assertEqual(plan["predicted_create2_address"], "0x61674435949cF90ddFfE46729636797BcAe78614")
            self.assertEqual(len(plan["creation_bytecode_keccak256"]), 66)
            self.assertEqual(len(plan["init_code_keccak256"]), 66)
            # Deterministic re-computation matches
            addr2, hash2 = compute_create2_address(
                deployer=CANONICAL_CREATE2_DEPLOYER,
                salt=bytes.fromhex(plan["create2_salt_hex"][2:]),
                init_code=bytes.fromhex(
                    json.loads((VAULT_SOL_PATH.parent / "ZeroBoxOPMVault4626.artifact.json").read_text())["creation_bytecode_hex"]
                )
                + ctor,
            )
            self.assertEqual(addr2, plan["predicted_create2_address"])
            self.assertEqual(hash2, plan["init_code_keccak256"])


if __name__ == "__main__":
    unittest.main()
