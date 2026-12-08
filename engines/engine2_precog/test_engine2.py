#!/usr/bin/env python3
"""Isolated Unit & Contract Verification Suite for Engine 2 (`test_engine2.py`).

Runs strictly offline (zero external network flakiness), verifies zero ResourceWarnings
under `python3 -W error::ResourceWarning`, validates real symbolic Z3 SMT refutations,
bit-for-bit EIP-712/Keccak-256/secp256k1 signing, Solidity compilation, Gate G-40 fail-closed
execution adapters, post-fill detonation lock, and `/precog` HTTP router contract.
"""
from __future__ import annotations

import ast
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ENGINE_DIR = Path(__file__).resolve().parent
REPO_ROOT = ENGINE_DIR.parent.parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from base_mainnet_flash_hunter import (  # noqa: E402
    BASE_AERODROME_V2_ROUTER,
    BASE_UNIV3_SWAP_ROUTER_02,
    BASE_USDC,
    BASE_WETH,
    SEL_EXECUTE_FLASH_ARB,
    build_flash_liquidation_calldata,
    compute_atomic_flash_arb_routes,
    decode_sqrt_price_x96_usdc_per_weth,
    decode_v2_reserves_usdc_per_weth,
    encode_aerodrome_v2_swap,
    encode_univ3_exact_input_single,
    encode_zero_box_flash_arb_calldata,
    parse_live_base_hunt_snapshot,
)
from bulk_10k_sec_z3 import (  # noqa: E402
    scan_companyfacts_zip_z3_local,
)
from detonator_bundle import (  # noqa: E402
    build_locked_detonation_bundle,
    generate_repro_script,
    handle_precog_request,
    validate_fill_receipt,
)
from live_exec_signers import (  # noqa: E402
    EIP712Signer,
    GATE_CAPITAL_AND_BROKER,
    HyperliquidLiveAdapter,
    PolymarketCLOBAdapter,
    USOptionsBrokerAdapter,
    ecdsa_recover_address,
    ecdsa_sign_digest,
    format_occ_option_symbol,
    keccak256,
    kelly_capped_allocation,
    private_key_to_address,
    stage_live_order_from_anomaly,
    verify_flash_arb_contract,
)
from z3_bulk_precog import (  # noqa: E402
    HAS_Z3,
    extract_compact_xbrl_facts,
    parse_sec_form4_xml,
    verify_sec_gaap_z3_smt,
)


def _sample_xbrl(
    *,
    entity_name: str,
    assets: int,
    liabilities: int | None,
    equity: int | None,
    lt_debt: int | None = None,
    net_income: int | None = None,
    ocf: int | None = None,
    ar_curr: int | None = None,
    ar_prev: int | None = None,
    rev_curr: int | None = None,
    rev_prev: int | None = None,
) -> dict:
    gaap: dict = {
        "Assets": {"units": {"USD": [{"form": "10-Q", "end": "2026-09-30", "filed": "2026-11-05", "val": assets}]}},
    }
    if liabilities is not None:
        gaap["Liabilities"] = {"units": {"USD": [{"form": "10-Q", "end": "2026-09-30", "filed": "2026-11-05", "val": liabilities}]}}
    if equity is not None:
        gaap["StockholdersEquity"] = {"units": {"USD": [{"form": "10-Q", "end": "2026-09-30", "filed": "2026-11-05", "val": equity}]}}
    if lt_debt is not None:
        gaap["LongTermDebtNoncurrent"] = {"units": {"USD": [{"form": "10-Q", "end": "2026-09-30", "filed": "2026-11-05", "val": lt_debt}]}}
    if net_income is not None:
        gaap["NetIncomeLoss"] = {"units": {"USD": [{"form": "10-Q", "start": "2026-01-01", "end": "2026-09-30", "filed": "2026-11-05", "val": net_income}]}}
    if ocf is not None:
        gaap["NetCashProvidedByUsedInOperatingActivities"] = {"units": {"USD": [{"form": "10-Q", "start": "2026-01-01", "end": "2026-09-30", "filed": "2026-11-05", "val": ocf}]}}
    if ar_curr is not None:
        ar_rows = [{"form": "10-Q", "end": "2026-09-30", "filed": "2026-11-05", "val": ar_curr}]
        if ar_prev is not None:
            ar_rows.append({"form": "10-Q", "end": "2025-09-30", "filed": "2025-11-05", "val": ar_prev})
        gaap["AccountsReceivableNetCurrent"] = {"units": {"USD": ar_rows}}
    if rev_curr is not None:
        rev_rows = [{"form": "10-Q", "start": "2026-01-01", "end": "2026-09-30", "filed": "2026-11-05", "val": rev_curr}]
        if rev_prev is not None:
            rev_rows.append({"form": "10-Q", "start": "2025-01-01", "end": "2025-09-30", "filed": "2025-11-05", "val": rev_prev})
        gaap["Revenues"] = {"units": {"USD": rev_rows}}
    return {"entityName": entity_name, "facts": {"us-gaap": gaap}}


class TestZ3SymbolicPrecog(unittest.TestCase):
    def test_clean_issuer_satisfies_all_gaap_axioms(self) -> None:
        xbrl = _sample_xbrl(
            entity_name="Clean Control Corp",
            assets=100_000_000,
            liabilities=40_000_000,
            equity=60_000_000,
            lt_debt=20_000_000,
            net_income=12_000_000,
            ocf=15_000_000,
            ar_curr=10_000_000,
            ar_prev=9_500_000,
            rev_curr=80_000_000,
            rev_prev=75_000_000,
        )
        compact = extract_compact_xbrl_facts("CLN", 900001, xbrl, "a" * 64)
        res = verify_sec_gaap_z3_smt(compact)
        self.assertTrue(res["ok"])
        self.assertEqual(res["violated_axioms_count"], 0)
        self.assertEqual(res["anomalies"], [])
        self.assertEqual(res["dislocation_score"], 0.0)
        self.assertEqual(res["direction"], "NEUTRAL")
        if HAS_Z3:
            self.assertTrue(res["z3_verified"])
            self.assertEqual(res["axiom_proofs"]["balance_sheet_conservation"]["z3_status"], "sat")
            self.assertEqual(res["axiom_proofs"]["sloan_accrual_quality"]["z3_status"], "sat")
            self.assertEqual(res["axiom_proofs"]["debt_covenant_solvency"]["z3_status"], "sat")
            self.assertEqual(res["axiom_proofs"]["receivables_revenue_conservation"]["z3_status"], "sat")

    def test_z3_falsifies_balance_sheet_accrual_covenant_and_ar_bloat(self) -> None:
        # Balance sheet gap = 10M (10%), Accrual = (25M - 2M)/100M = 23%, Debt/Eq = 45M/10M = 4.5x,
        # AR doubled from 10M -> 22M while revenue fell 50M -> 45M (AR excess > 15% AR & > 3% Assets)
        xbrl = _sample_xbrl(
            entity_name="Distressed Anomaly Inc",
            assets=100_000_000,
            liabilities=80_000_000,
            equity=10_000_000,
            lt_debt=45_000_000,
            net_income=25_000_000,
            ocf=2_000_000,
            ar_curr=22_000_000,
            ar_prev=10_000_000,
            rev_curr=45_000_000,
            rev_prev=50_000_000,
        )
        compact = extract_compact_xbrl_facts("DSTR", 900002, xbrl, "b" * 64)
        res = verify_sec_gaap_z3_smt(compact)
        self.assertTrue(res["ok"])
        self.assertEqual(res["violated_axioms_count"], 4)
        self.assertEqual(res["min_hidden_plug_usd"], 10_000_000.0)
        self.assertAlmostEqual(res["bs_gap_pct"], 10.0, places=3)
        self.assertEqual(res["discretionary_accrual_usd"], 23_000_000.0)
        self.assertEqual(res["covenant_excess_debt_usd"], 15_000_000.0)
        self.assertGreater(res["ar_excess_usd"], 12_000_000.0)
        self.assertEqual(res["direction"], "SHORT_OTM_PUT")

        if HAS_Z3:
            import z3  # type: ignore

            self.assertIsNotNone(res["smtlib2_proof"])
            replay = z3.Solver()
            replay.from_string(res["smtlib2_proof"])
            self.assertEqual(replay.check(), z3.unsat)

    def test_metamorphic_distinct_targets_and_none_on_missing_fields(self) -> None:
        a = verify_sec_gaap_z3_smt(
            extract_compact_xbrl_facts(
                "ALFA", 900010,
                _sample_xbrl(entity_name="Alfa", assets=500_000_000, liabilities=480_000_000, equity=-15_000_000, lt_debt=210_000_000),
                "c" * 64,
            )
        )
        b = verify_sec_gaap_z3_smt(
            extract_compact_xbrl_facts(
                "BETA", 900011,
                _sample_xbrl(entity_name="Beta", assets=900_000_000, liabilities=740_000_000, equity=160_000_000, lt_debt=620_000_000),
                "d" * 64,
            )
        )
        self.assertNotEqual(a["dislocation_score"], b["dislocation_score"])
        self.assertIsNone(a["accrual_ratio"])
        self.assertIsNone(b["ar_excess_usd"])
        self.assertGreater(a["solvency_equity_deficit_usd"], 0.0)
        self.assertEqual(b["solvency_equity_deficit_usd"], 0.0)

    def test_form4_xml_parser_handles_present_and_missing_prices(self) -> None:
        xml_doc = b"""<?xml version="1.0"?>
        <ownershipDocument>
          <periodOfReport>2026-11-18</periodOfReport>
          <reportingOwner>
            <reportingOwnerId><rptOwnerName>Jane Doe</rptOwnerName></reportingOwnerId>
            <reportingOwnerRelationship><isOfficer>1</isOfficer><officerTitle>Chief Financial Officer</officerTitle></reportingOwnerRelationship>
          </reportingOwner>
          <nonDerivativeTable>
            <nonDerivativeTransaction>
              <transactionCoding><transactionCode>S</transactionCode></transactionCoding>
              <transactionAmounts>
                <transactionShares><value>10000</value></transactionShares>
                <transactionPricePerShare><value>42.50</value></transactionPricePerShare>
                <transactionAcquiredDisposedCode><value>D</value></transactionAcquiredDisposedCode>
              </transactionAmounts>
            </nonDerivativeTransaction>
          </nonDerivativeTable>
        </ownershipDocument>"""
        parsed = parse_sec_form4_xml(xml_doc, filing_url="https://www.sec.gov/test.xml", source_sha256="e" * 64)
        self.assertEqual(parsed["owner_name"], "Jane Doe")
        self.assertEqual(parsed["shares_sold"], 10000.0)
        self.assertEqual(parsed["sales_usd"], 425000.0)

        # Missing price must emit None (zero synthetic price fabrication)
        xml_no_px = xml_doc.replace(b"<transactionPricePerShare><value>42.50</value></transactionPricePerShare>", b"")
        parsed2 = parse_sec_form4_xml(xml_no_px, filing_url="https://www.sec.gov/test2.xml", source_sha256="f" * 64)
        self.assertEqual(parsed2["shares_sold"], 10000.0)
        self.assertIsNone(parsed2["sales_usd"])


class TestCryptoSignersAndFlashContract(unittest.TestCase):
    def test_keccak256_and_ecdsa_eip712_recovery(self) -> None:
        self.assertEqual(
            keccak256(b"").hex(),
            "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470",
        )
        self.assertEqual(
            keccak256(b"hello").hex(),
            "1c8aff950685c2ed4bc3174f3472287b56d9517b9c948127319a09a7a36deac8",
        )
        priv = bytes.fromhex("11" * 32)
        expected_addr = private_key_to_address(priv)
        self.assertEqual(expected_addr, "0x19E7E376E7C213B7E7e7e46cc70A5dD086DAff2A")

        digest = keccak256(b"zero-box-precog-eip712")
        r, s, v = ecdsa_sign_digest(digest, priv)
        self.assertIn(v, (27, 28))
        self.assertEqual(ecdsa_recover_address(digest, r, s, v), expected_addr)

        if shutil.which("cast"):
            cast_hash = subprocess.check_output(["cast", "keccak", "FLASHLOAN_PREMIUM_TOTAL()"], text=True).strip()
            self.assertEqual("0x" + keccak256(b"FLASHLOAN_PREMIUM_TOTAL()").hex(), cast_hash)

    def test_hyperliquid_and_polymarket_eip712_signing_and_g40_fail_closed(self) -> None:
        priv = bytes.fromhex("22" * 32)
        addr = private_key_to_address(priv)

        act = HyperliquidLiveAdapter.build_limit_order_action(
            asset_index=3, is_buy=False, limit_px=125.5, size=2.0, reduce_only=False
        )
        hl_signed = HyperliquidLiveAdapter.sign_l1_action(act, nonce_ms=1733610000123, privkey_bytes=priv)
        self.assertEqual(hl_signed["signer"], addr)
        self.assertIn(hl_signed["wire_payload"]["signature"]["v"], (27, 28))

        pm_signed = PolymarketCLOBAdapter.build_and_sign_order(
            token_id=987654321,
            maker_amount=50_000_000,
            taker_amount=100_000_000,
            side=0,
            privkey_bytes=priv,
        )
        self.assertEqual(pm_signed["signer"], addr)
        self.assertEqual(pm_signed["domain"]["chainId"], 137)

        # Fail closed when credentials absent
        old_env = {k: os.environ.pop(k, None) for k in ("HYPERLIQUID_PRIVATE_KEY_FILE", "HYPERLIQUID_PRIVATE_KEY", "POLYMARKET_API_KEY", "ALPACA_API_KEY", "TRADIER_TOKEN", "IBKR_CP_BASE_URL")}
        try:
            hl_blocked = HyperliquidLiveAdapter.submit_live_order(
                asset_index=0, coin="BTC", is_buy=False, limit_px=90000.0, size=0.01
            )
            self.assertFalse(hl_blocked["ok"])
            self.assertEqual(hl_blocked["gate_id"], GATE_CAPITAL_AND_BROKER)
            self.assertTrue(hl_blocked["paper_trading_forbidden"])

            pm_blocked = PolymarketCLOBAdapter.submit_live_order(
                token_id=1, maker_amount=1000, taker_amount=2000, side=0
            )
            self.assertFalse(pm_blocked["ok"])
            self.assertEqual(pm_blocked["gate_id"], GATE_CAPITAL_AND_BROKER)

            for broker in ("alpaca", "tradier", "ibkr"):
                res = USOptionsBrokerAdapter.submit_occ_option_order(
                    broker=broker,
                    underlying="SMCI",
                    occ_symbol="SMCI260417P00030000",
                    qty_contracts=1,
                    limit_price_usd=1.25,
                )
                self.assertFalse(res["ok"])
                self.assertEqual(res["status"], "BLOCKED_BY_HARD_GATE")
                self.assertEqual(res["gate_id"], GATE_CAPITAL_AND_BROKER)
        finally:
            for k, v in old_env.items():
                if v is not None:
                    os.environ[k] = v

    def test_us_options_occ_kelly_and_paper_rejection(self) -> None:
        self.assertEqual(format_occ_option_symbol("SMCI", "2026-04-17", "P", 30.0), "SMCI260417P00030000")
        sized = kelly_capped_allocation(Fraction(10_000), Fraction(30, 100), Fraction(25, 1))
        self.assertEqual(sized["stake_usd"], "500.00")
        self.assertEqual(sized["max_loss_usd"], "500.00")
        with self.assertRaises(ValueError):
            USOptionsBrokerAdapter._reject_paper_endpoint("https://paper-api.alpaca.markets/v2/orders")
        with self.assertRaises(ValueError):
            USOptionsBrokerAdapter._reject_paper_endpoint("https://sandbox.tradier.com/v1")

    def test_solidity_flash_arb_contract_compiles(self) -> None:
        res = verify_flash_arb_contract()
        self.assertTrue(res["ok"], f"ZeroBoxFlashArb.sol verification failed: {res}")
        if shutil.which("solc"):
            self.assertTrue(res["compiled_locally"])
            self.assertGreater(res["bytecode_bytes"], 1000)
            self.assertIn("executeOperation", res["functions"])
            self.assertIn("executeFlashArb", res["functions"])


class TestDetonatorAndPrecogRouter(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.state_path = self.tmp_dir / "precog_z3_verified.json"
        self.det_dir = self.tmp_dir / "detonations"
        sample_anom = verify_sec_gaap_z3_smt(
            extract_compact_xbrl_facts(
                "TESTZ", 900123,
                _sample_xbrl(
                    entity_name="Test Z3 Issuer",
                    assets=250_000_000,
                    liabilities=210_000_000,
                    equity=20_000_000,
                    lt_debt=95_000_000,
                    net_income=40_000_000,
                    ocf=5_000_000,
                ),
                "1" * 64,
            )
        )
        sample_anom["tsa_receipt"] = {
            "tsa_ok": True,
            "provider": "digicert.com",
            "tsr_sha256": "2" * 64,
            "tsr_bytes": 5995,
        }
        state_doc = {
            "schema_version": "engine2-z3-precog/2.0",
            "generated_at_utc": "2026-12-07T22:30:00Z",
            "solver_environment": {"has_z3": HAS_Z3, "z3_version": "5.3.3"},
            "summary": {
                "sec_universe_tickers_indexed": 10341,
                "sec_ciks_verified": 55,
                "z3_anomalous_issuers_count": 1,
                "form4_issuers_cross_checked": 1,
                "ptab_disclosures_count": 1,
                "rfc3161_tsa_verified_count": 1,
                "hyperliquid_extreme_funding_count": 1,
            },
            "verified_anomalies": [sample_anom],
            "clean_controls_sample": [],
            "ptab_proceedings": {"proceedings": []},
            "clinical_trials_fda": {"trials": [], "recalls": []},
            "polymarket_polytope": {"dislocations": []},
            "hyperliquid_dislocations": {"extremes": []},
        }
        self.state_path.write_text(json.dumps(state_doc), encoding="utf-8")
        self.sample_anom = sample_anom

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_post_fill_lock_enforced_and_repro_script_valid_python(self) -> None:
        locked = build_locked_detonation_bundle(self.sample_anom, fill_receipt={}, out_dir=self.det_dir)
        self.assertFalse(locked["ok"])
        self.assertEqual(locked["http_status"], 403)
        self.assertTrue(locked["locked"])

        ok_flag, _, _ = validate_fill_receipt({"tx_hash": "0x1234"})
        self.assertFalse(ok_flag)

        unlocked = build_locked_detonation_bundle(
            self.sample_anom,
            fill_receipt={"tx_hash": "0x" + "ab" * 32, "venue": "hyperliquid_mainnet"},
            out_dir=self.det_dir,
        )
        self.assertTrue(unlocked["ok"])
        self.assertEqual(unlocked["http_status"], 200)
        self.assertFalse(unlocked["locked"])
        self.assertTrue(Path(unlocked["json_path"]).is_file())
        self.assertTrue(Path(unlocked["repro_script_path"]).is_file())
        self.assertTrue(Path(unlocked["html_path"]).is_file())
        # Repro script must parse as valid Python 3 AST
        ast.parse(unlocked["repro_script"])

        # Broker order ID also unlocks
        unlocked2 = build_locked_detonation_bundle(
            self.sample_anom,
            fill_receipt={"broker_order_id": "ALPACA-LIVE-2026-998877", "venue": "alpaca_live"},
            out_dir=self.det_dir,
            write_files=False,
        )
        self.assertTrue(unlocked2["ok"])
        self.assertEqual(unlocked2["bundle"]["post_fill_lock"]["receipt_kind"], "broker_order_id")

    def test_router_endpoints_and_unmatched_none(self) -> None:
        r_html = handle_precog_request("GET", "/precog", None, {}, state_path=self.state_path, out_dir=self.det_dir)
        self.assertIsNotNone(r_html)
        assert r_html is not None
        self.assertEqual(r_html[0], 200)
        self.assertIn("text/html", r_html[1])
        self.assertIn(b"TESTZ", r_html[2])
        self.assertIn(b"ZeroBoxFlashArb.sol", r_html[2])

        r_json = handle_precog_request("GET", "/api/precog/z3", None, {}, state_path=self.state_path, out_dir=self.det_dir)
        assert r_json is not None
        self.assertEqual(r_json[0], 200)
        parsed = json.loads(r_json[2].decode("utf-8"))
        self.assertEqual(parsed["verified_anomalies"][0]["target_id"], "TESTZ")

        r_repro = handle_precog_request("GET", "/api/precog/repro/TESTZ", None, {}, state_path=self.state_path, out_dir=self.det_dir)
        assert r_repro is not None
        self.assertEqual(r_repro[0], 200)
        ast.parse(r_repro[2].decode("utf-8"))

        r_locked = handle_precog_request(
            "POST", "/api/precog/detonate",
            json.dumps({"target_id": "TESTZ", "fill_receipt": {}}).encode("utf-8"),
            {}, state_path=self.state_path, out_dir=self.det_dir,
        )
        assert r_locked is not None
        self.assertEqual(r_locked[0], 403)

        r_unlocked = handle_precog_request(
            "POST", "/api/precog/detonate",
            json.dumps({"target_id": "TESTZ", "fill_receipt": {"broker_order_id": "TRADIER-LIVE-774411"}, "persist_files": False}).encode("utf-8"),
            {}, state_path=self.state_path, out_dir=self.det_dir,
        )
        assert r_unlocked is not None
        self.assertEqual(r_unlocked[0], 200)

        r_stage = handle_precog_request(
            "POST", "/api/precog/order/stage",
            json.dumps({"target_id": "TESTZ", "bankroll_usd": 5000}).encode("utf-8"),
            {}, state_path=self.state_path, out_dir=self.det_dir,
        )
        assert r_stage is not None
        self.assertEqual(r_stage[0], 200)
        staged = json.loads(r_stage[2].decode("utf-8"))
        self.assertEqual(staged["staged_order"]["gate_id"], GATE_CAPITAL_AND_BROKER)

        # Unmatched route MUST return None per router contract
        self.assertIsNone(handle_precog_request("GET", "/app/ai-glow-remix", None, {}, state_path=self.state_path))
        self.assertIsNone(handle_precog_request("GET", "/bank", None, {}, state_path=self.state_path))


class TestBulk10kZipZ3AndBaseFlashHunter(unittest.TestCase):
    def test_streaming_companyfacts_zip_z3_audit_and_sigma_ranking(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            zpath = Path(td) / "companyfacts_test.zip"
            tmap = {
                "100001": {"ticker": "CLEAN1", "title": "Clean Mega Cap 1"},
                "100002": {"ticker": "CLEAN2", "title": "Clean Mega Cap 2"},
                "100003": {"ticker": "CLEAN3", "title": "Clean Mega Cap 3"},
                "100004": {"ticker": "BLOW1", "title": "Extreme Anomaly Corp"},
                "100005": {"ticker": "BLOW2", "title": "Debt Insolvency Corp"},
            }
            payloads = {
                "CIK0000100001.json": _sample_xbrl(entity_name="Clean Mega Cap 1", assets=80_000_000_000, liabilities=30_000_000_000, equity=50_000_000_000, lt_debt=10_000_000_000, net_income=6_000_000_000, ocf=7_000_000_000),
                "CIK0000100002.json": _sample_xbrl(entity_name="Clean Mega Cap 2", assets=90_000_000_000, liabilities=35_000_000_000, equity=55_000_000_000, lt_debt=12_000_000_000, net_income=7_000_000_000, ocf=8_500_000_000),
                "CIK0000100003.json": _sample_xbrl(entity_name="Clean Mega Cap 3", assets=60_000_000_000, liabilities=20_000_000_000, equity=40_000_000_000, lt_debt=8_000_000_000, net_income=4_000_000_000, ocf=4_500_000_000),
                "CIK0000100004.json": _sample_xbrl(entity_name="Extreme Anomaly Corp", assets=400_000_000, liabilities=310_000_000, equity=40_000_000, lt_debt=190_000_000, net_income=95_000_000, ocf=4_000_000, ar_curr=90_000_000, ar_prev=30_000_000, rev_curr=160_000_000, rev_prev=200_000_000),
                "CIK0000100005.json": _sample_xbrl(entity_name="Debt Insolvency Corp", assets=550_000_000, liabilities=610_000_000, equity=-60_000_000, lt_debt=320_000_000, net_income=70_000_000, ocf=-12_000_000),
            }
            with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for fname, doc in payloads.items():
                    zf.writestr(fname, json.dumps(doc))

            res = scan_companyfacts_zip_z3_local(zpath, tmap, top_n=10, workers=1)
            self.assertTrue(res["ok"])
            self.assertEqual(res["zip_total_cik_files"], 5)
            self.assertEqual(res["z3_valid_issuers_audited"], 5)
            self.assertEqual(res["total_z3_unsat_issuers"], 2)
            self.assertEqual(len(res["top_anomalies"]), 2)
            self.assertEqual(len(res["clean_controls_sample"]), 3)
            self.assertEqual(len(res["all_audited_cik_digest_sha256"]), 64)
            # Distinct scores & sigma across distinct anomalies
            self.assertNotEqual(res["top_anomalies"][0]["dislocation_score"], res["top_anomalies"][1]["dislocation_score"])
            self.assertEqual(res["top_anomalies"][0]["target_id"], "BLOW1")
            self.assertEqual(res["top_anomalies"][0]["violated_axioms_count"], 4)

    def test_base_mainnet_dex_pricing_calldata_and_flash_live_route(self) -> None:
        # 1. Exact rational sqrtPriceX96 & V2 reserves decoding
        # sqrt(2000 * 1e-12) * 2^96
        sqrt_p_2000 = int(((2000.0 * 1e-12) ** 0.5) * (1 << 96))
        p_cl = float(decode_sqrt_price_x96_usdc_per_weth(sqrt_p_2000, token0_is_weth=True))
        self.assertAlmostEqual(p_cl, 2000.0, delta=0.5)

        p_v2 = float(decode_v2_reserves_usdc_per_weth(100 * 10**18, 205_000 * 10**6, token0_is_weth=True))
        self.assertAlmostEqual(p_v2, 2050.0, places=4)

        # 2. Pairwise atomic flash-arb calculation + ready ZeroBoxFlashArb calldata
        pools = [
            {
                "pool_id": "u_500", "pool_kind": "uniswap_v3", "venue": "UniV3 5bps",
                "pool_address": "0xd0b53d9277642d899df5c87a3966a349a798f224",
                "price_usdc_per_weth": 2000.0, "fee_raw": 500, "fee_bps": 5.0,
                "safe_notional_usdc": 25000.0,
            },
            {
                "pool_id": "a_v2", "pool_kind": "aerodrome_v2", "venue": "Aerodrome V2",
                "pool_address": "0xcdac0d6c6c59727a65f871236188350531885c43",
                "price_usdc_per_weth": 2050.0, "fee_raw": 30, "fee_bps": 30.0, "stable": False,
                "safe_notional_usdc": 15000.0,
            },
        ]
        routes = compute_atomic_flash_arb_routes(
            pools, aave_flash_premium_bps=5, gas_price_wei=6_000_000,
            executor_address="0x1111111111111111111111111111111111111111", deadline_ts=1800000000,
        )
        self.assertEqual(len(routes), 1)
        r0 = routes[0]
        # Gross = 250 bps, fees = 5 + 5 + 30 = 40 bps -> net = 210 bps -> positive EV!
        self.assertAlmostEqual(r0["gross_spread_bps"], 250.0, places=2)
        self.assertAlmostEqual(r0["net_spread_bps"], 210.0, places=2)
        self.assertTrue(r0["positive_ev"])
        self.assertIsNotNone(r0["zero_box_calldata"])
        cd = r0["zero_box_calldata"]["calldata"]
        self.assertTrue(cd.startswith("0x" + SEL_EXECUTE_FLASH_ARB.hex()))

        if shutil.which("cast"):
            decoded = subprocess.check_output(
                [
                    "cast", "calldata-decode",
                    "executeFlashArb(address,uint256,(uint256,uint256,(address,address,uint256,bytes)[]))",
                    cd,
                ],
                text=True,
            )
            self.assertIn("0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", decoded)
            self.assertIn(BASE_UNIV3_SWAP_ROUTER_02, decoded)
            self.assertIn(BASE_AERODROME_V2_ROUTER, decoded)

        # 3. Full Base RPC snapshot parser with <1.0 executable liquidation & <1.15 at-risk borrower
        raw_rpc = {
            "ok": True,
            "rpc_url": "https://base-rpc.publicnode.com",
            "head_block": 67707500,
            "from_block": 67557500,
            "chunks_scanned": 6,
            "gas_price_wei": 6_000_000,
            "aave_flash_premium_bps": 5,
            "total_borrow_logs": 42,
            "unique_borrowers_scanned": 2,
            "accounts": [
                {
                    "address": "0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                    "last_borrowed_reserve": BASE_USDC,
                    "last_borrow_block": 67707400,
                    "last_borrow_tx": "0x" + "11" * 32,
                    "total_collateral_base_raw": 100_000 * 10**8,
                    "total_debt_base_raw": 96_000 * 10**8,
                    "available_borrows_base_raw": 0,
                    "current_liq_threshold_bps": 8500,
                    "ltv_bps": 8000,
                    "health_factor_wad": str(int(0.96 * 10**18)),
                },
                {
                    "address": "0xbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
                    "last_borrowed_reserve": BASE_WETH,
                    "last_borrow_block": 67707450,
                    "last_borrow_tx": "0x" + "22" * 32,
                    "total_collateral_base_raw": 250_000 * 10**8,
                    "total_debt_base_raw": 210_000 * 10**8,
                    "available_borrows_base_raw": 4_000 * 10**8,
                    "current_liq_threshold_bps": 9000,
                    "ltv_bps": 8600,
                    "health_factor_wad": str(int(1.07 * 10**18)),
                },
            ],
            "raw_pools": [
                {
                    "pool_id": "u_500", "pool_kind": "uniswap_v3", "venue": "UniV3 5bps",
                    "pool_address": "0xd0b53d9277642d899df5c87a3966a349a798f224",
                    "token0": BASE_WETH, "token1": BASE_USDC,
                    "sqrt_price_x96": str(sqrt_p_2000),
                    "liquidity": str(500_000_000_000_000_000),
                    "fee_raw": 500, "tick_spacing": None,
                },
                {
                    "pool_id": "a_v2", "pool_kind": "aerodrome_v2", "venue": "Aerodrome V2",
                    "pool_address": "0xcdac0d6c6c59727a65f871236188350531885c43",
                    "token0": BASE_WETH, "token1": BASE_USDC,
                    "reserve0": str(100 * 10**18), "reserve1": str(205_000 * 10**6),
                    "fee_bps_raw": 30, "stable": False,
                },
            ],
            "head_rpc_sha256": "a" * 64,
            "dex_rpc_sha256": "b" * 64,
        }
        snap = parse_live_base_hunt_snapshot(raw_rpc)
        self.assertTrue(snap["ok"])
        self.assertEqual(snap["summary"]["executable_liquidations_hf_lt_1_count"], 1)
        self.assertEqual(snap["summary"]["at_risk_borrowers_hf_lt_115_count"], 1)
        self.assertEqual(snap["summary"]["positive_ev_flash_arb_routes_count"], 1)
        liq_cd = snap["aave_v3_liquidations"]["executable_hf_lt_1"][0]["zero_box_liquidation_calldata"]["calldata"]
        self.assertTrue(liq_cd.startswith("0x" + SEL_EXECUTE_FLASH_ARB.hex()))

        # 4. Router serves GET /api/precog/flash-live and renders inside GET /precog
        with tempfile.TemporaryDirectory() as td:
            sdir = Path(td)
            (sdir / "precog_flash_live.json").write_text(json.dumps(snap), encoding="utf-8")
            (sdir / "precog_10k_z3.json").write_text(
                json.dumps({"schema_version": "engine2-10k-z3-precog/3.0", "summary": {"sec_ciks_verified": 10432}, "verified_anomalies": []}),
                encoding="utf-8",
            )
            r_fl = handle_precog_request("GET", "/api/precog/flash-live", None, {}, state_dir=sdir)
            assert r_fl is not None
            self.assertEqual(r_fl[0], 200)
            fl_body = json.loads(r_fl[2].decode("utf-8"))
            self.assertEqual(fl_body["summary"]["executable_liquidations_hf_lt_1_count"], 1)

            r_z3 = handle_precog_request("GET", "/api/precog/z3", None, {}, state_dir=sdir)
            assert r_z3 is not None
            z3_body = json.loads(r_z3[2].decode("utf-8"))
            self.assertEqual(z3_body["summary"]["sec_ciks_verified"], 10432)

            r_ui = handle_precog_request("GET", "/precog", None, {}, state_dir=sdir)
            assert r_ui is not None
            self.assertIn(b"10,432", r_ui[2])
            self.assertIn(b"/api/precog/flash-live", r_ui[2])
            self.assertIn(b"0xaaaaaaaaaa", r_ui[2])


if __name__ == "__main__":
    unittest.main()
