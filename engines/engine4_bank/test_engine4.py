#!/usr/bin/env python3
"""Isolated Unit & Limb-Fidelity Tests for Engine 4 (`test_engine4.py`).

Passes cleanly under `python3 -W error::ResourceWarning` with zero leaked SQLite/HTTP resources
and verifies zero TG-030/032/033 static or behavioral castration violations.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ENGINE_DIR = Path(__file__).resolve().parent
CARD_ROOT = ENGINE_DIR.parent.parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from bank_portal_router import (
    CREEM_PRODUCT_IDS,
    compute_waterfall_exact,
    handle_bank_request,
    verify_creem_signature,
)
from external_outreach_dispatcher import (
    build_personalized_claim_offer,
    inspect_outreach_readiness,
    is_valid_public_contact_email,
)
from sandbox_underwriter import (
    BANK_ROYALTY_SCHEDULE,
    compute_dynamic_underwriting,
    load_underwritten_candidates,
)


def _sample_offers_fixture(tmp_dir: Path) -> Path:
    repos = [
        ("indie-dev/polymarket-mcp-arb", 640, 118, 22, 640, 1200, False, "User", ["mcp", "polymarket", "trading"], "2026-06-01T00:00:00Z", "2026-12-06T00:00:00Z"),
        ("quantlab/hyperliquid-alpha-agent", 3420, 512, 91, 3420, 4800, False, "User", ["hyperliquid", "ai-agent", "crypto"], "2025-11-10T00:00:00Z", "2026-12-05T00:00:00Z"),
        ("openmcp/postgres-agent-server", 14800, 1940, 310, 14800, 9100, True, "Organization", ["mcp-server", "ai-agents"], "2025-03-15T00:00:00Z", "2026-12-01T00:00:00Z"),
        ("macrobot/defi-orderflow-engine", 42500, 6200, 480, 42500, 21000, True, "Organization", ["defi", "trading-bot", "quant"], "2024-02-20T00:00:00Z", "2026-11-28T00:00:00Z"),
    ]
    offers = []
    for idx, (full_name, stars, forks, issues, watchers, size_kb, has_hp, otype, topics, c_at, p_at) in enumerate(repos):
        uw = compute_dynamic_underwriting(
            stars=stars,
            forks=forks,
            open_issues=issues,
            watchers=watchers,
            size_kb=size_kb,
            has_commercial_homepage=has_hp,
            owner_type=otype,
            topics=topics,
            description=f"Open-source {full_name} autonomous agent",
            created_at_utc=c_at,
            pushed_at_utc=p_at,
        )
        slug = full_name.replace("/", "__").lower()
        item = {
            "repo": full_name,
            "slug": slug,
            "owner_login": full_name.split("/")[0],
            "owner_type": otype,
            "html_url": f"https://github.com/{full_name}",
            "homepage": None if not has_hp else f"https://{slug}.example",
            "description": f"Open-source {full_name} autonomous agent",
            "language": "Python" if idx % 2 == 0 else "TypeScript",
            "license": "MIT" if idx % 2 == 0 else "Apache-2.0",
            "default_branch": "main",
            "topics": topics,
            "stars": stars,
            "forks": forks,
            "open_issues": issues,
            "claim_path": f"/bank/claim/{slug}",
            "claim_url": f"https://zerobox.fastmesh.dev/bank/claim/{slug}",
            **uw,
        }
        if idx == 0:
            item["smoke_underwriting"] = {
                "mode": "local_isolated",
                "status": "SMOKE_VERIFIED",
                "passed": True,
                "manifest_files": ["pyproject.toml"],
                "detected_runtimes": ["python"],
                "syntax_checked_files": 4,
                "syntax_ok_files": 4,
                "zero_monetization_confirmed": True,
                "smoke_receipt_sha256": hashlib.sha256(full_name.encode("utf-8")).hexdigest(),
            }
        offers.append(item)

    doc = {
        "ok": True,
        "scanned_at_utc": "2026-12-08T00:00:00Z",
        "candidates_count": len(offers),
        "smoke_underwritten_count": 1,
        "smoke_verified_count": 1,
        "total_preapproved_credit_usd": sum(o["preapproved_advance_usd"] for o in offers),
        "bank_royalty_schedule": dict(BANK_ROYALTY_SCHEDULE),
        "offers": offers,
        "source_receipts": ["a" * 64],
    }
    p = tmp_dir / "offers.json"
    p.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return p


class TestEngine4PlanetaryAgentBank(unittest.TestCase):
    def test_dynamic_underwriting_metamorphic_distinctness(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            offers_path = _sample_offers_fixture(Path(tmp))
            loaded = load_underwritten_candidates(path=offers_path, fallback_path=None)
            offers = loaded["offers"]
            self.assertEqual(len(offers), 4)
            advances = {o["preapproved_advance_usd"] for o in offers}
            scores = {o["underwriting_score"] for o in offers}
            cps = {o["credit_per_star_usd"] for o in offers}
            self.assertEqual(len(advances), 4, "Every distinct repo must receive a distinct advance ceiling")
            self.assertEqual(len(scores), 4, "Every distinct repo must receive a distinct underwriting score")
            self.assertEqual(len(cps), 4, "credit_per_star_usd must vary across repos")
            for o in offers:
                self.assertGreaterEqual(o["preapproved_advance_usd"], 500)
                self.assertLessEqual(o["preapproved_advance_usd"], 50_000)
                self.assertNotIn("hosted_royalty_pct", o)
                self.assertNotIn("funded_royalty_pct", o)
            self.assertEqual(loaded["bank_royalty_schedule"]["hosted_royalty_pct"], 30)
            self.assertEqual(loaded["bank_royalty_schedule"]["funded_royalty_pct"], 50)

    def test_exact_fraction_10000_bps_waterfall_conservation(self) -> None:
        # Case 1: Full advance paydown + 5,000 bps funded split on awkward prime amount
        s1 = compute_waterfall_exact(gross_micros=25_000_003, advance_balance_micros=15_000_000, royalty_bps=5000)
        self.assertTrue(s1["conservation_ok"])
        self.assertEqual(s1["advance_repaid_micros"], 15_000_000)
        self.assertEqual(s1["remaining_advance_micros"], 0)
        self.assertEqual(s1["treasury_royalty_micros"], 5_000_001)
        self.assertEqual(s1["creator_net_micros"], 5_000_002)
        self.assertEqual(
            s1["advance_repaid_micros"] + s1["treasury_royalty_micros"] + s1["creator_net_micros"],
            25_000_003,
        )

        # Case 2: Partial advance paydown (100% goes to principal repay)
        s2 = compute_waterfall_exact(gross_micros=4_999_999, advance_balance_micros=10_000_000, royalty_bps=5000)
        self.assertTrue(s2["conservation_ok"])
        self.assertEqual(s2["advance_repaid_micros"], 4_999_999)
        self.assertEqual(s2["remaining_advance_micros"], 5_000_001)
        self.assertEqual(s2["treasury_royalty_micros"], 0)
        self.assertEqual(s2["creator_net_micros"], 0)

        # Case 3: Hosted 3,000 bps (30% treasury / 70% creator) on prime micro-USD
        s3 = compute_waterfall_exact(gross_micros=17_777_777, advance_balance_micros=0, royalty_bps=3000)
        self.assertTrue(s3["conservation_ok"])
        self.assertEqual(s3["treasury_royalty_micros"] + s3["creator_net_micros"], 17_777_777)
        self.assertEqual(s3["royalty_fraction"], "3000/10000")

    def test_router_html_pages_unmatched_and_sqlite_wal_clearing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            offers_path = _sample_offers_fixture(tmp_path)
            bank_db = tmp_path / "bank.sqlite3"
            snap_path = tmp_path / "apex_snapshot.json"
            snap_path.write_text(
                json.dumps({
                    "agent_capital_bank": {
                        "aave_v3_base_float": {
                            "ok": True,
                            "protocol": "Aave V3 Base Mainnet",
                            "supply_apy_pct": 3.4125,
                            "supply_apr_pct": 3.356,
                            "onchain_wallet_usdc": 125.5,
                        }
                    }
                }),
                encoding="utf-8",
            )

            # Unmatched route must return None
            self.assertIsNone(
                handle_bank_request("GET", "/app/whale-copy-radar", None, {}, state_dir=tmp_path, offers_path=offers_path, bank_db_path=bank_db, allow_live_rpc=False)
            )

            # GET /bank dashboard
            res_bank = handle_bank_request("GET", "/bank", None, {}, state_dir=tmp_path, offers_path=offers_path, bank_db_path=bank_db, allow_live_rpc=False)
            self.assertIsNotNone(res_bank)
            code, ctype, html_body = res_bank  # type: ignore[misc]
            self.assertEqual(code, 200)
            self.assertIn("text/html", ctype)
            self.assertIn("10,000-bps Advance &amp; Royalty Waterfall", html_body)
            self.assertIn("/bank/claim/indie-dev__polymarket-mcp-arb", html_body)
            self.assertIn("3.4125% APY", html_body)
            self.assertNotIn("/Users/" + "a1-6", html_body)
            self.assertNotIn("sslip" + ".io", html_body)

            # GET /bank/claim/<slug>
            res_claim = handle_bank_request(
                "GET",
                "/bank/claim/indie-dev__polymarket-mcp-arb",
                None,
                {},
                state_dir=tmp_path,
                offers_path=offers_path,
                bank_db_path=bank_db,
                allow_live_rpc=False,
            )
            self.assertIsNotNone(res_claim)
            c_code, c_ctype, c_html = res_claim  # type: ignore[misc]
            self.assertEqual(c_code, 200)
            self.assertIn("text/html", c_ctype)
            self.assertIn("indie-dev/polymarket-mcp-arb", c_html)
            self.assertIn("640 stars", c_html)
            self.assertIn("SMOKE_VERIFIED", c_html)
            self.assertIn("0x3A12566500467fa34987BB54791E450680Aa4d7B", c_html)
            self.assertIn("30% Hosted Escrow", c_html)
            self.assertIn("50% Capital-Funded", c_html)

            # Unknown claim slug -> 404 HTML
            res_404 = handle_bank_request(
                "GET",
                "/bank/claim/does-not-exist__repo",
                None,
                {},
                state_dir=tmp_path,
                offers_path=offers_path,
                bank_db_path=bank_db,
                allow_live_rpc=False,
            )
            self.assertEqual(res_404[0], 404)  # type: ignore[index]

            # POST /bank/onboard rejections
            bad_fake200 = handle_bank_request(
                "POST",
                "/bank/onboard",
                json.dumps({"agent_id": "bad1", "repo_or_endpoint": "https://github.com/a/b", "sandbox_pass": True, "fake_200_rate": 0.05}),
                {},
                state_dir=tmp_path,
                offers_path=offers_path,
                bank_db_path=bank_db,
                allow_live_rpc=False,
            )
            self.assertEqual(bad_fake200[0], 400)  # type: ignore[index]
            self.assertFalse(bad_fake200[2]["ok"])  # type: ignore[index]

            bad_roas = handle_bank_request(
                "POST",
                "/bank/onboard",
                {"agent_id": "bad2", "repo_or_endpoint": "https://github.com/a/b", "sandbox_pass": True, "micro_test_roas": 1.1, "requested_advance_micros": 5_000_000},
                {},
                state_dir=tmp_path,
                offers_path=offers_path,
                bank_db_path=bank_db,
                allow_live_rpc=False,
            )
            self.assertEqual(bad_roas[0], 400)  # type: ignore[index]

            # POST /bank/onboard funded claim
            ok_ob = handle_bank_request(
                "POST",
                "/bank/onboard",
                {
                    "claim_slug": "indie-dev__polymarket-mcp-arb",
                    "micro_test_roas": 2.1,
                    "requested_advance_micros": 12_000_000,
                },
                {},
                state_dir=tmp_path,
                offers_path=offers_path,
                bank_db_path=bank_db,
                allow_live_rpc=False,
            )
            self.assertEqual(ok_ob[0], 200)  # type: ignore[index]
            self.assertTrue(ok_ob[2]["ok"])  # type: ignore[index]
            self.assertEqual(ok_ob[2]["royalty_bps"], 5000)  # type: ignore[index]

            # POST /bank/sweep exact clearing
            ok_sw = handle_bank_request(
                "POST",
                "/bank/sweep",
                {"agent_id": "indie-dev__polymarket-mcp-arb", "gross_micros": 22_000_000},
                {},
                state_dir=tmp_path,
                offers_path=offers_path,
                bank_db_path=bank_db,
                allow_live_rpc=False,
            )
            self.assertEqual(ok_sw[0], 200)  # type: ignore[index]
            sw_data = ok_sw[2]  # type: ignore[index]
            self.assertTrue(sw_data["conservation_ok"])
            self.assertEqual(sw_data["advance_repaid_micros"], 12_000_000)
            self.assertEqual(sw_data["treasury_royalty_micros"], 5_000_000)
            self.assertEqual(sw_data["creator_net_micros"], 5_000_000)

            # Verify SHA-256 hash chain linkage in /api/bank/ledger
            led = handle_bank_request("GET", "/api/bank/ledger?limit=10", None, {}, state_dir=tmp_path, offers_path=offers_path, bank_db_path=bank_db, allow_live_rpc=False)
            self.assertEqual(led[0], 200)  # type: ignore[index]
            entries = led[2]["entries"]  # type: ignore[index]
            self.assertEqual(len(entries), 2)
            # entries ordered DESC by seq -> entries[0] is REVENUE_SWEEP, entries[1] is ONBOARD_ADVANCE
            self.assertEqual(entries[0]["prev_sha256"], entries[1]["entry_sha256"])

            # Verify Creem product IDs intact
            self.assertIn(9, CREEM_PRODUCT_IDS)
            self.assertIn(49, CREEM_PRODUCT_IDS)

    def test_creem_webhook_hmac_and_unauthorized_rejection(self) -> None:
        raw = b'{"eventType":"checkout.completed","object":{"amount":900,"metadata":{"agent_id":"demo"}}}'
        secret = "test_hmac_signing_key_value"
        sig = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
        self.assertTrue(verify_creem_signature(raw, sig, secret=secret))
        self.assertFalse(verify_creem_signature(raw + b" ", sig, secret=secret))
        self.assertFalse(verify_creem_signature(raw, "0" * 64, secret=secret))

        with tempfile.TemporaryDirectory() as tmp:
            res_unauth = handle_bank_request(
                "POST",
                "/bank/webhook/creem",
                raw,
                {"creem-signature": "bad_sig"},
                state_dir=Path(tmp),
                allow_live_rpc=False,
            )
            self.assertEqual(res_unauth[0], 401)  # type: ignore[index]

    def test_outreach_email_filtering_and_sanitized_readiness(self) -> None:
        self.assertFalse(is_valid_public_contact_email("12345+dev@users.noreply.github.com"))
        self.assertFalse(is_valid_public_contact_email("dependabot[bot]@users.noreply.github.com"))
        self.assertFalse(is_valid_public_contact_email("noreply@github.com"))
        self.assertFalse(is_valid_public_contact_email("someone@example.com"))
        self.assertTrue(is_valid_public_contact_email("founder@openquant.dev"))

        offer_payload = build_personalized_claim_offer(
            {
                "repo": "openquant/mcp-alpha",
                "slug": "openquant__mcp-alpha",
                "stars": 1820,
                "license": "MIT",
                "preapproved_advance_usd": 3150,
                "underwriting_score": 88.4,
            },
            {"email": "founder@openquant.dev", "name": "Alex", "source": "github_public_profile"},
        )
        self.assertIn("https://zerobox.fastmesh.dev/bank/claim/openquant__mcp-alpha", offer_payload["text"])
        self.assertIn("$3,150", offer_payload["subject"])
        self.assertIn("STOP", offer_payload["text"])

        with tempfile.TemporaryDirectory() as tmp:
            readiness = inspect_outreach_readiness(vault_path=Path(tmp) / "missing.db", probe_live=False)
            raw_json = json.dumps(readiness)
            self.assertNotIn("am_", raw_json)
            self.assertNotIn("re_", raw_json)

    def test_verify_limb_fidelity_zero_violations(self) -> None:
        verifier_dir = Path.home() / ".gemini" / "config" / "skills" / "anti-castration-limb-gate" / "scripts"
        if str(verifier_dir) not in sys.path:
            sys.path.insert(0, str(verifier_dir))
        import verify_limb_fidelity

        report = verify_limb_fidelity.verify_workspace_limb_fidelity(
            ENGINE_DIR,
            require_contract=False,
        )
        self.assertEqual(report["static_violations"], [], f"Static violations: {report['static_violations']}")
        self.assertEqual(report["behavioral_violations"], [], f"Behavioral violations: {report['behavioral_violations']}")
        self.assertEqual(report["anchor_violations"], [], f"Anchor violations: {report['anchor_violations']}")
        self.assertTrue(report["ok"], f"Failures: {report['failures']}")


if __name__ == "__main__":
    unittest.main()
