#!/usr/bin/env python3
"""Isolated Verification Suite for Engine 3 Pure C-End Viral Cash-Species Factory (`test_engine3.py`).

Run cleanly with:
    python3 -W error::ResourceWarning -m unittest engines/engine3_species/test_engine3.py -v

Covers:
  1. Strict 0% B2B invariant across viral hook decompiler, 6 interactive apps, and 50-language matrix
  2. Router signature & return tuple contract `(status_code, content_type, body)` + `None` for unmatched paths
  3. All 6 interactive consumer web apps (`/app/<slug>`) verifying genuine interactive features (not static brochures)
  4. Live Creem webhook HMAC-SHA256 verification, idempotent order settlement, unlock token HMAC validation,
     paid delivery endpoints (`/api/species/sub-bleed/letters` & `/api/species/whales/alert-subscribe`)
  5. Base Mainnet USDC `Transfer` log receipt verification (exact pay-to, amount checks, replay defense)
  6. 50-language SEO/GEO landing matrix + 307-URL `sitemap.xml` + 48h kill switch + ROAS >= 1.5 Gate G-41 auto-scale
  7. Zero secret leaks & budget cap enforcement (`<= $0.25` / `250_000` micros)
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
import xml.etree.ElementTree as ET

CARD_ROOT = Path(__file__).resolve().parents[2]
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from roas_compounder_50lang import FIFTY_GLOBAL_LOCALES, record_attribution_event

from engines.engine3_species.apps import (
    SPECIES_CATALOG,
    execute_ai_glow_remix_request,
    execute_sub_bleed_send_letter,
    generate_paid_drama_ending,
    generate_statutory_refund_letters,
)
from engines.engine3_species.creative_pack_generator import (
    STATIC_CREATIVES_DIR,
    build_15s_storyboard,
    resolve_static_creative_file,
)
from engines.engine3_species import creem_usdc_rail
from engines.engine3_species.creem_usdc_rail import (
    BASE_PAY_TO,
    BASE_USDC_CONTRACT,
    CREEM_LIVE_PRODUCT_IDS,
    ERC20_TRANSFER_TOPIC,
    SPECIES_CREEM_PRODUCT_IDS,
    build_base_usdc_payment_instructions,
    check_order_status,
    create_live_checkout,
    dispatch_paid_whale_alerts,
    fetch_creem_checkout_status,
    parse_usdc_transfer_receipt,
    reconcile_pending_creem_orders,
    verify_base_usdc_tx_and_unlock,
    verify_creem_webhook_signature,
    verify_unlock_token,
)
from engines.engine3_species.deploy_50lang_matrix import (
    GATE_G41_ID,
    build_50lang_sitemap_xml,
    deploy_50lang_matrix,
    evaluate_48h_darwinian_cull,
    evaluate_all_species_roas_with_gate_g41,
    render_localized_species_page,
)
from engines.engine3_species.species_router import handle_species_request
from engines.engine3_species.telegram_bot_webhook import handle_telegram_webhook
from engines.engine3_species.viral_hook_decompiler import (
    MAX_SWEEP_BAZAAR_BUDGET_MICROS,
    decompile_viral_hooks,
    fetch_bazaar_tiktok_hooks,
    is_pure_c_end_text,
)


def _sample_live_bundle() -> dict:
    return {
        "ok": True,
        "whales_feed": {
            "ok": True,
            "whales": [
                {
                    "trader": "0x87f9cd15f5050a9283b8896300f7c8cf69ece2cf",
                    "display_name": "AlphaWhale",
                    "account_value_usd": 112_800_000.0,
                    "day_pnl_usd": 1_240_500.0,
                    "week_pnl_usd": 8_420_000.0,
                    "all_time_pnl_usd": 42_100_000.0,
                    "day_roi_pct": 1.12,
                    "open_positions": [
                        {
                            "coin": "BTC",
                            "side": "LONG",
                            "size": 120.5,
                            "entry_px": 94200.0,
                            "position_value_usd": 11_500_000.0,
                            "unrealized_pnl_usd": 410_000.0,
                            "leverage_x": 5.0,
                        }
                    ],
                },
                {
                    "trader": "0x2222222222222222222222222222222222222222",
                    "display_name": "SolMomentum",
                    "account_value_usd": 4_250_000.0,
                    "day_pnl_usd": -84_000.0,
                    "week_pnl_usd": 612_000.0,
                    "all_time_pnl_usd": 3_190_000.0,
                    "day_roi_pct": -1.94,
                    "open_positions": [],
                },
            ],
        },
        "funding_feed": {
            "ok": True,
            "majors": [
                {"coin": "BTC", "mark_px": 96500.0, "funding_1h_pct": 0.0012, "funding_apr_pct": 10.51},
                {"coin": "ETH", "mark_px": 3420.0, "funding_1h_pct": 0.0015, "funding_apr_pct": 13.14},
            ],
            "top_funding": [
                {"coin": "AZTEC", "mark_px": 0.0091, "funding_1h_pct": -0.1188, "funding_apr_pct": -1041.0},
                {"coin": "RESOLV", "mark_px": 0.0099, "funding_1h_pct": 0.0562, "funding_apr_pct": 492.89},
            ],
        },
        "apple_feed": {
            "ok": True,
            "apps": [
                {"chart_rank": 1, "name": "CapCut", "artist": "Bytedance", "genres": ["Photo & Video"]},
                {"chart_rank": 2, "name": "ReelShort", "artist": "Crazy Maple", "genres": ["Entertainment"]},
            ],
        },
        "polymarket_feed": {
            "ok": True,
            "events": [
                {
                    "slug": "btc-above-100k-dec",
                    "question": "Will Bitcoin trade above $100,000 this month?",
                    "outcomes": ["Yes", "No"],
                    "yes_prob_pct": 63.5,
                    "no_prob_pct": 36.5,
                    "volume_24h_usd": 14_820_500.0,
                    "liquidity_usd": 3_210_000.0,
                    "polymarket_url": "https://polymarket.com/event/btc-above-100k-dec",
                }
            ],
        },
        "aave_feed": {
            "ok": True,
            "supply_apy_pct": 3.2353,
            "supply_apr_pct": 3.184,
            "ready_calldata": {
                "step1_approve_to": BASE_USDC_CONTRACT,
                "step1_approve_data": "0x095ea7b3" + "0" * 128,
            },
        },
        "bazaar_hooks": {
            "ok": True,
            "budget_cap_micros": MAX_SWEEP_BAZAAR_BUDGET_MICROS,
            "spent_micros": 25_000,
            "ad_hooks": [
                {"brand": "capcut", "hook_text": "OpenCut: consumer video editing pricing pain"}
            ],
        },
        "hook_blueprints": [],
    }


def _make_usdc_receipt(tx_hash: str, to_addr: str, amount_micros: int, status: str = "0x1") -> dict:
    from_topic = "0x" + ("11" * 20).rjust(64, "0")
    to_topic = "0x" + to_addr.lower().removeprefix("0x").rjust(64, "0")
    data_hex = "0x" + hex(amount_micros)[2:].rjust(64, "0")
    return {
        "status": status,
        "blockNumber": "0x18a9f20",
        "transactionHash": tx_hash,
        "logs": [
            {
                "address": BASE_USDC_CONTRACT,
                "topics": [ERC20_TRANSFER_TOPIC, from_topic, to_topic],
                "data": data_hex,
            }
        ],
    }


class TestEngine3SpeciesFactory(unittest.TestCase):
    def test_zero_b2b_enforcement_and_hook_decompiler(self) -> None:
        self.assertTrue(is_pure_c_end_text("CapCut 4K selfie glow remix", ["Photo & Video"]))
        self.assertFalse(is_pure_c_end_text("Enterprise CRM B2B SaaS Platform", ["Business"]))
        self.assertFalse(is_pure_c_end_text("Datadog APM monitor", ["Developer Tools"]))
        self.assertFalse(is_pure_c_end_text("Salesforce lead pipeline", ["Productivity"]))

        with self.assertRaises(ValueError):
            fetch_bazaar_tiktok_hooks(consumer_brand="salesforce", budget_micros=0, cache_path=None)

        bundle = _sample_live_bundle()
        hooks = decompile_viral_hooks(
            bazaar_hooks=bundle["bazaar_hooks"],
            whales_feed=bundle["whales_feed"],
            apple_feed=bundle["apple_feed"],
            polymarket_feed=bundle["polymarket_feed"],
            funding_feed=bundle["funding_feed"],
            aave_feed=bundle["aave_feed"],
        )
        self.assertEqual(len(hooks), 6)
        self.assertEqual({h["species_slug"] for h in hooks}, {s["slug"] for s in SPECIES_CATALOG})
        for h in hooks:
            self.assertFalse(h["b2b_flag"])
            self.assertTrue(is_pure_c_end_text(h["hook_3s"]))
        self.assertIn("AlphaWhale", hooks[5]["hook_3s"])
        self.assertIn("3.2353", hooks[2]["hook_3s"])

    def test_all_six_interactive_apps_and_router_contract(self) -> None:
        bundle = _sample_live_bundle()
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp)
            # Unmatched route MUST return None
            self.assertIsNone(handle_species_request("GET", "/bank", state_dir=sdir, live_bundle=bundle))
            self.assertIsNone(handle_species_request("GET", "/health", state_dir=sdir, live_bundle=bundle))

            # Directory index `/app`
            res_idx = handle_species_request("GET", "/app", state_dir=sdir, live_bundle=bundle)
            self.assertIsNotNone(res_idx)
            code, ctype, body = res_idx
            self.assertEqual(code, 200)
            self.assertIn("text/html", ctype)
            self.assertNotIn("B2B", body)
            for sp in SPECIES_CATALOG:
                self.assertIn(f"/app/{sp['slug']}", body)

            # Interactive functional assertions for EVERY single one of the 6 species
            expected_markers = {
                "ai-glow-remix": ("glow-canvas", "__exportCubeLut", "LUT_3D_SIZE", "Tokyo Neon", "/api/species/checkout", "__runRealAiRemix", "/api/species/ai-glow/remix", "ai-mode-badge"),
                "pulse-arena-pool": ("pulse-markets", "__recalcPool", "2.5%", "Will Bitcoin trade above", "/api/species/verify-unlock"),
                "yield-card-arb": ("arb-table", "3.2353%", "app.hyperliquid.xyz", "app.aave.com", "AZTEC"),
                "sub-bleed-killer": ("csv-input", "__analyzeCsv", "FTC", "CFPB", "2011/83/EU", "/api/species/sub-bleed/letters", "/api/species/sub-bleed/send-letter", "__sendStatutoryEmail", "sub-merchant-email"),
                "twist-drama-unlock": ("drama-choices", "__pickChoice", "SILK & LEDGER", "__forgeCustomEnding", "Chapter 4", "/api/species/twist-drama/generate-ending", "custom-twist"),
                "whale-copy-radar": ("whale-tbody", "AlphaWhale", "__activateWhaleAlerts", "app.hyperliquid.xyz", "/api/species/whales/alert-subscribe"),
            }
            for slug, markers in expected_markers.items():
                resp = handle_species_request("GET", f"/app/{slug}", state_dir=sdir, live_bundle=bundle)
                self.assertIsNotNone(resp)
                st, ct, html = resp
                self.assertEqual(st, 200, f"{slug} failed")
                self.assertIn("text/html", ct)
                self.assertIn(BASE_PAY_TO, html)
                self.assertNotIn("sk2_", html)
                self.assertNotIn("B2B", html)
                for mk in markers:
                    self.assertIn(mk, html, f"Interactive marker '{mk}' missing in /app/{slug}")

            # Live data API returns hydrated market feeds
            st_w, ct_w, data_w = handle_species_request("GET", "/api/species/live-data/whale-copy-radar", state_dir=sdir, live_bundle=bundle)
            self.assertEqual(st_w, 200)
            self.assertEqual(ct_w, "application/json; charset=utf-8")
            self.assertEqual(data_w["whales"][0]["display_name"], "AlphaWhale")

    def test_base_usdc_verification_and_paid_unlock_endpoints(self) -> None:
        tx_good = "0x" + "ab" * 32
        tx_low = "0x" + "cd" * 32
        tx_wrong_to = "0x" + "ef" * 32

        good_rcpt = _make_usdc_receipt(tx_good, BASE_PAY_TO, 9_000_000)
        low_rcpt = _make_usdc_receipt(tx_low, BASE_PAY_TO, 4_000_000)
        wrong_rcpt = _make_usdc_receipt(tx_wrong_to, "0x000000000000000000000000000000000000dead", 9_000_000)

        self.assertTrue(parse_usdc_transfer_receipt(good_rcpt, min_amount_micros=9_000_000)["verified"])
        self.assertFalse(parse_usdc_transfer_receipt(low_rcpt, min_amount_micros=9_000_000)["verified"])
        self.assertFalse(parse_usdc_transfer_receipt(wrong_rcpt, min_amount_micros=9_000_000)["verified"])

        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp)
            db = sdir / "species_roas.sqlite3"

            # Unpaid request to statutory letters MUST fail closed with 402
            st_unpaid, _, body_unpaid = handle_species_request(
                "POST",
                "/api/species/sub-bleed/letters",
                body={"unlock_token": "", "subscriptions": [{"merchant": "NETFLIX", "monthly_usd": 22.99}]},
                state_dir=sdir,
            )
            self.assertEqual(st_unpaid, 402)
            self.assertFalse(body_unpaid["ok"])

            # Verify Base USDC receipt -> issues HMAC unlock token & credits ROAS DB
            settled = verify_base_usdc_tx_and_unlock(
                tx_hash=tx_good,
                slug="sub-bleed-killer",
                tier_usd=9,
                db_path=db,
                receipt_override=good_rcpt,
            )
            self.assertTrue(settled["ok"])
            tok = settled["unlock_token"]
            self.assertTrue(verify_unlock_token(tok, slug="sub-bleed-killer", db_path=db)["valid"])
            self.assertFalse(verify_unlock_token(tok, slug="whale-copy-radar", db_path=db)["valid"])

            # Replay same tx_hash on different species MUST be rejected
            replay_bad = verify_base_usdc_tx_and_unlock(
                tx_hash=tx_good,
                slug="whale-copy-radar",
                tier_usd=9,
                db_path=db,
                receipt_override=good_rcpt,
            )
            self.assertFalse(replay_bad["ok"])
            self.assertEqual(replay_bad["error"], "tx_hash_already_redeemed_for_other_species")

            # Paid statutory letters endpoint succeeds with FTC/CFPB/EU citations
            st_paid, _, body_paid = handle_species_request(
                "POST",
                "/api/species/sub-bleed/letters",
                body={
                    "unlock_token": tok,
                    "consumer_name": "Alex Rivera",
                    "consumer_email": "alex@example.com",
                    "jurisdiction": "EU_UK",
                    "subscriptions": [
                        {"merchant": "STREAMBOX PRO", "monthly_usd": 19.99, "charges_count": 3, "total_charged_usd": 59.97}
                    ],
                },
                state_dir=sdir,
            )
            self.assertEqual(st_paid, 200)
            self.assertEqual(body_paid["letters_count"], 1)
            self.assertIn("2011/83/EU", body_paid["letters"][0]["body"])
            self.assertIn("STREAMBOX PRO", body_paid["letters"][0]["body"])

            # Also verify US_FEDERAL statutory generator directly
            us_letters = generate_statutory_refund_letters(
                consumer_name="Pat",
                consumer_email="",
                jurisdiction="US_FEDERAL",
                subscriptions=[{"merchant": "GYM CLUB", "monthly_usd": 29.99, "charges_count": 2}],
            )
            self.assertIn("15 U.S.C. § 8403", us_letters[0]["body"])
            self.assertIn("12 C.F.R. § 1005.10", us_letters[0]["body"])

    def test_creem_webhook_hmac_checkout_and_gate_g41_roas_lifecycle(self) -> None:
        secret = "test_creem_whsec_9918273645"
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp)
            db = sdir / "species_roas.sqlite3"

            # Verify Base USDC rail checkout creation (no external network call needed)
            usdc_ord = create_live_checkout(
                slug="whale-copy-radar",
                tier_usd=19,
                rail="base_usdc",
                db_path=db,
            )
            self.assertTrue(usdc_ord["ok"])
            self.assertEqual(usdc_ord["product_id"], SPECIES_CREEM_PRODUCT_IDS["whale-copy-radar"][19])
            self.assertEqual(usdc_ord["base_usdc"]["pay_to"], BASE_PAY_TO)
            self.assertIn("@8453/transfer", usdc_ord["base_usdc"]["eip681_uri"])

            # Verify Creem webhook rejects missing/invalid signature
            wh_payload = json.dumps({
                "eventType": "checkout.completed",
                "object": {
                    "id": "ch_live_987654",
                    "order": {"amount": 1900},
                    "metadata": {"order_id": usdc_ord["order_id"], "slug": "whale-copy-radar"},
                },
            }).encode("utf-8")

            ok_bad, _ = verify_creem_webhook_signature(wh_payload, "deadbeef", secret=secret)
            self.assertFalse(ok_bad)

            valid_sig = hmac.new(secret.encode("utf-8"), wh_payload, hashlib.sha256).hexdigest()
            st_wh, _, res_wh = handle_species_request(
                "POST",
                "/api/species/webhook/creem",
                body=wh_payload,
                headers={"creem-signature": valid_sig},
                state_dir=sdir,
                creem_webhook_secret=secret,
            )
            self.assertEqual(st_wh, 200)
            self.assertTrue(res_wh["ok"])
            self.assertTrue(res_wh["unlock_token"].startswith("zb_"))

            # Order status now returns unlock_token
            st_os, _, res_os = handle_species_request(
                "GET",
                f"/api/species/order-status?order_id={usdc_ord['order_id']}",
                state_dir=sdir,
            )
            self.assertEqual(st_os, 200)
            self.assertEqual(res_os["status"], "PAID")
            self.assertEqual(res_os["unlock_token"], res_wh["unlock_token"])

            # Whale alert subscription works with paid token
            st_al, _, res_al = handle_species_request(
                "POST",
                "/api/species/whales/alert-subscribe",
                body={
                    "unlock_token": res_wh["unlock_token"],
                    "wallet_filter": "TOP_25",
                    "min_position_usd": 250000,
                    "destination_channel": "telegram",
                    "destination_target": "@trader_whale_alerts",
                },
                state_dir=sdir,
            )
            self.assertEqual(st_al, 200)
            self.assertEqual(res_al["status"], "ACTIVE")

            # Verify 48h kill switch AND ROAS >= 1.5 Gate G-41 auto-scale trigger
            t0 = 1_750_000_000
            db2 = sdir / "roas_lifecycle.sqlite3"
            record_attribution_event("ai-glow-remix", "ad_spend", 10_000_000, db_path=db2, now_epoch=t0)
            record_attribution_event("ai-glow-remix", "verified_revenue", 18_000_000, db_path=db2, now_epoch=t0 + 7200)
            record_attribution_event("twist-drama-unlock", "ad_spend", 10_000_000, db_path=db2, now_epoch=t0)
            ev_all = evaluate_all_species_roas_with_gate_g41(db_path=db2, now_epoch=t0 + 50 * 3600)
            self.assertEqual(ev_all["gate_ref"], GATE_G41_ID)
            self.assertIn("twist-drama-unlock", ev_all["killed_48h_slugs"])
            g41_slugs = [t["slug"] for t in ev_all["scale_g41_triggers"]]
            self.assertIn("ai-glow-remix", g41_slugs)
            self.assertEqual(ev_all["scale_g41_triggers"][0]["gate_id"], "G-41")
            self.assertEqual(ev_all["scale_g41_triggers"][0]["reinvest_100pct_net_profit_usd"], 8.0)

    def test_50lang_matrix_seo_geo_and_sitemap(self) -> None:
        self.assertEqual(len(FIFTY_GLOBAL_LOCALES), 50)
        ar_html = render_localized_species_page("ai-glow-remix", "ar")
        self.assertIn("dir='rtl'", ar_html)
        self.assertIn("application/ld+json", ar_html)
        self.assertIn("hreflang='ja'", ar_html)
        self.assertIn("hreflang='x-default'", ar_html)
        self.assertNotIn("B2B", ar_html)

        sitemap = build_50lang_sitemap_xml()
        root = ET.fromstring(sitemap)
        ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        urls = root.findall("sm:url", ns)
        # 1 (/app) + 6 (/app/<slug>) + 300 (/app/<slug>/<lang>) = 307
        self.assertEqual(len(urls), 307)

        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            db = tpath / "roas.sqlite3"
            out = deploy_50lang_matrix(out_dir=tpath / "matrix", db_path=db)
            self.assertTrue(out["ok"])
            self.assertEqual(out["species_deployed"], 6)
            self.assertEqual(out["total_localized_pages"], 300)
            self.assertEqual(out["sitemap_url_count"], 307)
            self.assertTrue((tpath / "matrix" / "sitemap.xml").is_file())
            self.assertTrue((tpath / "matrix" / "whale-copy-radar" / "ja" / "index.html").is_file())

            # Localized router endpoint `/app/<slug>/<lang>` works for all 50 languages
            st_ja, ct_ja, body_ja = handle_species_request("GET", "/app/sub-bleed-killer/ja", state_dir=tpath)
            self.assertEqual(st_ja, 200)
            self.assertIn("text/html", ct_ja)
            self.assertIn("日本語", body_ja)

            st_sm, ct_sm, body_sm = handle_species_request("GET", "/app/sitemap.xml", state_dir=tpath)
            self.assertEqual(st_sm, 200)
            self.assertIn("xml", ct_sm)
            self.assertIn("https://zerobox.fastmesh.dev/app/whale-copy-radar/zh", body_sm)

        # Base USDC instructions sanity
        ins = build_base_usdc_payment_instructions(order_id="ord_test_1", slug="ai-glow-remix", tier_usd=9)
        self.assertEqual(ins["chain_id"], 8453)
        self.assertEqual(ins["amount_micros"], 9_000_000)

    def test_zero_cac_viral_share_hooks_and_utm_ref_attribution(self) -> None:
        bundle = _sample_live_bundle()
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp)
            # 1. Verify sub-bleed-killer renders 1-click X / Telegram / Copy-Link viral bleed share hooks
            st_s, _, html_s = handle_species_request("GET", "/app/sub-bleed-killer", state_dir=sdir, live_bundle=bundle)
            self.assertEqual(st_s, 200)
            for mk in (
                "__shareBleed",
                "__shareViral",
                "twitter.com/intent/tweet",
                "t.me/share/url",
                "?ref=share_",
                "/api/species/event",
                "sub-share-x",
                "sub-share-tg",
                "sub-share-copy",
            ):
                self.assertIn(mk, html_s, f"Missing viral share marker '{mk}' in sub-bleed-killer")
            self.assertNotIn("B2B", html_s)

            # 2. Verify whale-copy-radar renders 1-click X / Telegram / Copy-Link live 7d PnL whale share hooks
            st_w, _, html_w = handle_species_request("GET", "/app/whale-copy-radar", state_dir=sdir, live_bundle=bundle)
            self.assertEqual(st_w, 200)
            for mk in (
                "__shareWhale",
                "__shareViral",
                "7d PnL",
                "whale-share-x",
                "whale-share-tg",
                "whale-share-copy",
                "?ref=share_",
                "/api/species/event",
            ):
                self.assertIn(mk, html_w, f"Missing viral share marker '{mk}' in whale-copy-radar")
            self.assertNotIn("B2B", html_w)

            # 3. Verify POST /api/species/event records ?ref=<channel> attribution into species_roas.sqlite3
            st_ev1, _, body_ev1 = handle_species_request(
                "POST",
                "/api/species/event",
                body={
                    "slug": "sub-bleed-killer",
                    "event_type": "click",
                    "amount_micros": 0,
                    "source_channel": "ref_share_x",
                    "external_ref": "https://zerobox.fastmesh.dev/app/sub-bleed-killer?ref=share_x",
                },
                state_dir=sdir,
            )
            self.assertEqual(st_ev1, 200)
            self.assertEqual(body_ev1["clicks"], 1)

            st_ev2, _, body_ev2 = handle_species_request(
                "POST",
                "/api/species/event",
                body={
                    "slug": "whale-copy-radar",
                    "event_type": "click",
                    "amount_micros": 0,
                    "source_channel": "share_tg",
                    "external_ref": "https://zerobox.fastmesh.dev/app/whale-copy-radar?ref=share_tg",
                },
                state_dir=sdir,
            )
            self.assertEqual(st_ev2, 200)
            self.assertEqual(body_ev2["clicks"], 1)

            import sqlite3
            conn = sqlite3.connect(str(sdir / "species_roas.sqlite3"))
            try:
                rows = conn.execute(
                    "SELECT slug, event_type, source_channel, external_ref FROM attribution_events ORDER BY id ASC"
                ).fetchall()
            finally:
                conn.close()
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0][0], "sub-bleed-killer")
            self.assertEqual(rows[0][2], "ref_share_x")
            self.assertIn("?ref=share_x", rows[0][3])
            self.assertEqual(rows[1][0], "whale-copy-radar")
            self.assertEqual(rows[1][2], "share_tg")
            self.assertIn("?ref=share_tg", rows[1][3])

    def test_wave3_real_ai_glow_sub_bleed_dispatch_and_drama_llm(self) -> None:
        import base64

        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp)
            db = sdir / "species_roas.sqlite3"

            # 1. AI Glow Remix: real AI path, free preview limit -> 402, paid unlock, and honest non-AI fallback
            fake_png_b64 = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 1200).decode("ascii")

            def _stub_ai_ok(**kwargs: object) -> dict:
                return {
                    "ok": True,
                    "ai_generated": True,
                    "mode": "img2img_ai",
                    "provider": "treg:google-ai.image-gen.gemini-3-1-flash-lite-image",
                    "model": "gemini-3.1-flash-lite-image",
                    "style_id": kwargs.get("style_id", "tokyo"),
                    "style_name": "Tokyo Neon Cyber-Portrait",
                    "mime_type": "image/png",
                    "image_base64": fake_png_b64,
                    "bytes_len": 1208,
                    "sha256": "abc123",
                }

            r1 = execute_ai_glow_remix_request({"style_id": "tokyo"}, db_path=db, session_key="ip1", ai_generator=_stub_ai_ok)
            self.assertTrue(r1["ok"])
            self.assertTrue(r1["ai_generated"])
            self.assertFalse(r1["paid_hd_unlocked"])
            r2 = execute_ai_glow_remix_request({"style_id": "seoul"}, db_path=db, session_key="ip1", ai_generator=_stub_ai_ok)
            self.assertTrue(r2["ok"])
            # 3rd free preview hits 402 paywall
            r3 = execute_ai_glow_remix_request({"style_id": "noir"}, db_path=db, session_key="ip1", ai_generator=_stub_ai_ok)
            self.assertEqual(r3["http_status"], 402)
            self.assertFalse(r3["ai_generated"])

            # Honest fallback when upstream rate-limits: NEVER claims ai_generated=True
            r_fail = execute_ai_glow_remix_request(
                {"style_id": "tokyo"},
                db_path=db,
                session_key="ip2",
                ai_generator=lambda **kw: {"ok": False, "ai_generated": False, "error": "429_rate_limited"},
            )
            self.assertFalse(r_fail["ok"])
            self.assertFalse(r_fail["ai_generated"])
            self.assertEqual(r_fail["fallback_mode"], "client_lut_studio")

            # 2. Sub-Bleed Killer live dispatch (`send-letter`): 402 unpaid -> 200 paid PDF/EML + AgentMail dispatch
            st_u, _, body_u = handle_species_request(
                "POST",
                "/api/species/sub-bleed/send-letter",
                body={"unlock_token": "", "subscription": {"merchant": "NETFLIX", "monthly_usd": 22.99}},
                state_dir=sdir,
            )
            self.assertEqual(st_u, 402)

            tx_sub = "0x" + "77" * 32
            settled_sub = verify_base_usdc_tx_and_unlock(
                tx_hash=tx_sub,
                slug="sub-bleed-killer",
                tier_usd=9,
                db_path=db,
                receipt_override=_make_usdc_receipt(tx_sub, BASE_PAY_TO, 9_000_000),
            )
            sub_tok = settled_sub["unlock_token"]

            st_pdf, _, res_pdf = handle_species_request(
                "POST",
                "/api/species/sub-bleed/send-letter",
                body={
                    "unlock_token": sub_tok,
                    "delivery_mode": "pdf",
                    "consumer_name": "Alex Rivera",
                    "jurisdiction": "US_FEDERAL",
                    "subscription": {"merchant": "NETFLIX", "monthly_usd": 22.99, "charges_count": 3, "total_charged_usd": 68.97},
                },
                state_dir=sdir,
            )
            self.assertEqual(st_pdf, 200)
            pdf_raw = base64.b64decode(res_pdf["pdf_base64"])
            self.assertTrue(pdf_raw.startswith(b"%PDF-1.4"))
            self.assertIn(b"%%EOF", pdf_raw)
            self.assertIn("Subject: STATUTORY NOTICE", res_pdf["eml_content"])

            dispatched_calls = []

            def _stub_mailer(**kw: object) -> dict:
                dispatched_calls.append(kw)
                return {
                    "ok": True,
                    "dispatched": True,
                    "provider": "agentmail",
                    "message_id": "am_msg_test_001",
                    "http_status": 200,
                }

            res_send = execute_sub_bleed_send_letter(
                {
                    "unlock_token": sub_tok,
                    "delivery_mode": "agentmail",
                    "recipient_email": "billing@streambox-test.org",
                    "consumer_name": "Alex Rivera",
                    "consumer_email": "alex@consumer-test.org",
                    "jurisdiction": "EU_UK",
                    "subscription": {"merchant": "STREAMBOX", "monthly_usd": 19.99, "charges_count": 2},
                },
                db_path=db,
                mailer=_stub_mailer,
            )
            self.assertTrue(res_send["ok"])
            self.assertTrue(res_send["dispatched"])
            self.assertEqual(res_send["dispatch_receipt"]["message_id"], "am_msg_test_001")
            self.assertEqual(len(dispatched_calls), 1)
            self.assertIn("2011/83/EU", str(dispatched_calls[0]["body_text"]))

            # 3. TwistFate paid LLM custom ending (`POST /api/species/twist-drama/generate-ending`)
            st_du, _, _ = handle_species_request(
                "POST",
                "/api/species/twist-drama/generate-ending",
                body={"unlock_token": "", "hero_name": "Kai"},
                state_dir=sdir,
            )
            self.assertEqual(st_du, 402)

            tx_dr = "0x" + "88" * 32
            settled_dr = verify_base_usdc_tx_and_unlock(
                tx_hash=tx_dr,
                slug="twist-drama-unlock",
                tier_usd=9,
                db_path=db,
                receipt_override=_make_usdc_receipt(tx_dr, BASE_PAY_TO, 9_000_000),
            )
            dr_res = generate_paid_drama_ending(
                {
                    "unlock_token": settled_dr["unlock_token"],
                    "hero_name": "Kai Chen",
                    "rival_fate": "exiled in Monaco with zero voting shares",
                    "archetype": "Shadow Strategist",
                    "tension": 88,
                    "trust": 42,
                    "custom_twist": "Clara reveals a third vault under Kowloon",
                    "choice_log": ["Ch 1: Service lift", "Ch 3: Beacon triggered"],
                },
                db_path=db,
                llm_generator=lambda **kw: {
                    "ok": True,
                    "ai_generated": True,
                    "provider": "gemini",
                    "model": "gemini-2.5-flash",
                    "text": "SCENE VI: Kai Chen watched rain streak Victoria Harbour as Clara unlocked the Kowloon vault.",
                    "sha256": "deadbeef1234",
                },
            )
            self.assertTrue(dr_res["ok"])
            self.assertTrue(dr_res["ai_generated"])
            self.assertEqual(dr_res["model"], "gemini-2.5-flash")
            self.assertIn("Kowloon", dr_res["ending_text"])

    def test_wave3_creatives_telegram_miniapp_and_48h_darwinian_cull(self) -> None:
        bundle = _sample_live_bundle()
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp)
            cdir = sdir / "creatives"
            cdir.mkdir(parents=True, exist_ok=True)
            sample_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 128
            (cdir / "whale-copy-radar_ad_v1.png").write_bytes(sample_png)
            sb = build_15s_storyboard(slug="whale-copy-radar", tiktok_pattern="Live 7d PnL reveal", live_anchor="Top Whale")
            (cdir / "creative_pack_manifest.json").write_text(
                json.dumps({
                    "ok": True,
                    "zero_b2b_verified": True,
                    "posters_ready_count": 1,
                    "total_species": 1,
                    "live_tiktok_spotlight": {"ok": True, "ads_count": 4},
                    "creatives": [{
                        "slug": "whale-copy-radar",
                        "short_name": "Whale Copy Radar",
                        "headline": "Track Hyperliquid Whales Live",
                        "poster_file": "whale-copy-radar_ad_v1.png",
                        "storyboard_15s": sb,
                        "image_meta": {"model": "black-forest-labs/flux-schnell"},
                    }],
                }),
                encoding="utf-8",
            )

            # Gallery + static PNG serving + path traversal protection
            st_g, ct_g, html_g = handle_species_request("GET", "/app/creatives", state_dir=sdir, creatives_dir=cdir)
            self.assertEqual(st_g, 200)
            self.assertIn("text/html", ct_g)
            self.assertIn("whale-copy-radar_ad_v1.png", html_g)
            self.assertNotIn("B2B", html_g)

            st_p, ct_p, raw_p = handle_species_request("GET", "/app/creatives/whale-copy-radar_ad_v1.png", state_dir=sdir, creatives_dir=cdir)
            self.assertEqual(st_p, 200)
            self.assertEqual(ct_p, "image/png")
            self.assertEqual(raw_p, sample_png)
            self.assertIsNone(resolve_static_creative_file("../species_router.py", out_dir=cdir))

            st_m, _, man_m = handle_species_request("GET", "/api/species/creatives", state_dir=sdir, creatives_dir=cdir)
            self.assertEqual(st_m, 200)
            self.assertEqual(man_m["posters_ready_count"], 1)

            # Telegram Mini App (`GET /app/tg-miniapp`) & Bot Webhook (`POST /telegram/webhook`)
            st_tg, ct_tg, html_tg = handle_species_request("GET", "/app/tg-miniapp", state_dir=sdir, live_bundle=bundle)
            self.assertEqual(st_tg, 200)
            self.assertIn("text/html", ct_tg)
            self.assertIn("telegram-web-app.js", html_tg)
            self.assertIn("Telegram.WebApp", html_tg)
            self.assertIn("AlphaWhale", html_tg)
            self.assertIn("?ref=tg_miniapp", html_tg)
            self.assertNotIn("B2B", html_tg)

            st_ts, _, tg_stat = handle_species_request("GET", "/api/species/telegram/status", state_dir=sdir)
            self.assertEqual(st_ts, 200)
            self.assertTrue(tg_stat["miniapp_sdk_ready"])
            self.assertIn("setWebhook", tg_stat["one_step_botfather_bind"]["step_3"])

            # Webhook secret rejection + valid `/whales` reply + live Bot API dispatch hook
            bad_wh = handle_telegram_webhook(
                {"message": {"chat": {"id": 9001}, "text": "/whales"}},
                headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
                db_path=sdir / "species_roas.sqlite3",
                webhook_secret_override="good_secret_123",
            )
            self.assertEqual(bad_wh["http_status"], 401)

            sent_tg = []
            ok_wh = handle_telegram_webhook(
                {"message": {"chat": {"id": 9001}, "from": {"username": "whalehunter", "first_name": "Leo"}, "text": "/whales"}},
                headers={"X-Telegram-Bot-Api-Secret-Token": "good_secret_123"},
                db_path=sdir / "species_roas.sqlite3",
                live_bundle=bundle,
                bot_token_override="123456:fake_bot_token",
                webhook_secret_override="good_secret_123",
                sender_fn=lambda **kw: (sent_tg.append(kw) or {"sent": True, "http_status": 200, "telegram_message_id": 42}),
            )
            self.assertTrue(ok_wh["ok"])
            self.assertEqual(ok_wh["target_slug"], "whale-copy-radar")
            self.assertIn("AlphaWhale", ok_wh["reply_preview"])
            self.assertTrue(ok_wh["delivery"]["sent"])
            self.assertEqual(len(sent_tg), 1)

            # 48h Darwinian ROAS Cull audit (`evaluate_48h_darwinian_cull` + HTTP route)
            t0 = 1_760_000_000
            cull_db = sdir / "cull_test.sqlite3"
            scar_log = sdir / "scars.jsonl"
            record_attribution_event("whale-copy-radar", "ad_spend", 10_000_000, db_path=cull_db, now_epoch=t0)
            record_attribution_event("whale-copy-radar", "verified_revenue", 38_000_000, db_path=cull_db, now_epoch=t0 + 3600)
            record_attribution_event("pulse-arena-pool", "ad_spend", 10_000_000, db_path=cull_db, now_epoch=t0)
            cull = evaluate_48h_darwinian_cull(db_path=cull_db, now_epoch=t0 + 49 * 3600, scar_log_path=scar_log)
            self.assertTrue(cull["ok"])
            self.assertIn("pulse-arena-pool", cull["killed_48h_slugs"])
            self.assertIn("whale-copy-radar", [w["slug"] for w in cull["scale_winners"]])
            self.assertTrue(scar_log.is_file())

            st_dc, _, body_dc = handle_species_request("GET", "/api/species/roas/darwinian-cull", state_dir=sdir)
            self.assertEqual(st_dc, 200)
            self.assertEqual(body_dc["total_species"], 6)

    def test_direct_creem_18_product_mapping_and_no_bazaar_proxy(self) -> None:
        from unittest import mock

        expected_21 = {
            "ai-glow-remix": {
                4: "prod_MBGLnSCFgq42nDCucPgtx",
                9: "prod_5PKmo0H0NOeQBCZUVNGrPx",
                19: "prod_6S1B7kAG20Jp2mkHNpbncn",
                49: "prod_7bAFzcztSmOIx3Y4bgUoZr",
            },
            "sub-bleed-killer": {
                4: "prod_5FYAek4LebiW7B79pcE2gS",
                9: "prod_Ud2BeujTLTPThxTvLzQ0u",
                19: "prod_2gikQeLYjV5q5tciuQq54F",
                49: "prod_6ZMjUF6AgQe8hgmjf0OAov",
            },
            "whale-copy-radar": {
                4: "prod_6ByYxnZws9DvPImnJCzvgq",
                9: "prod_7PozPqGxNnxnt0J6Uhnj8S",
                19: "prod_1qjMg8R3wJlu5y1qcpZNhn",
                49: "prod_5VW2pdjCZiJF5omlyuHOtm",
            },
            "pulse-arena-pool": {
                9: "prod_4nOquDK6S2xr8tuT7QnfXD",
                19: "prod_7jLkhvtEODc153dcXuM8BW",
                49: "prod_4svKEf7l4nfxoXVFkrgrXk",
            },
            "yield-card-arb": {
                9: "prod_6VsB04x8DbyTdlaY86I6Rm",
                19: "prod_3kUlXsPht3dxtIsETHmFUP",
                49: "prod_1gli2vSFzMJGKwvFUGWDlO",
            },
            "twist-drama-unlock": {
                9: "prod_690e4y8ZDYZi0IQGMa9mkZ",
                19: "prod_4H7pagKKcQplcS9QsH9tZf",
                49: "prod_34HKme0gndHx3qegSA38Le",
            },
        }
        self.assertEqual(SPECIES_CREEM_PRODUCT_IDS, expected_21)
        all_pids = [pid for tmap in SPECIES_CREEM_PRODUCT_IDS.values() for pid in tmap.values()]
        self.assertEqual(len(all_pids), 21)
        self.assertEqual(len(set(all_pids)), 21)

        calls = []

        def _fake_fetch(url: str, *, method: str = "GET", headers=None, json_body=None, **kw):
            calls.append({"url": url, "method": method, "headers": headers or {}, "body": json_body or {}})
            pid = (json_body or {}).get("product_id", "")
            return {
                "ok": True,
                "http_status": 200,
                "json": {
                    "id": f"ch_live_{pid[-6:]}",
                    "checkout_url": f"https://www.creem.io/checkout/{pid}/ch_live_{pid[-6:]}",
                    "mode": "live",
                },
                "raw_http_sha256": "0" * 64,
            }

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "species_roas.sqlite3"
            with mock.patch.object(creem_usdc_rail, "_load_creem_api_key", return_value="creem_test_key_placeholder"), \
                 mock.patch.object(creem_usdc_rail, "fetch_json_with_receipt", side_effect=_fake_fetch):
                for slug, tier_map in expected_21.items():
                    for tier, expected_pid in tier_map.items():
                        res = create_live_checkout(slug=slug, tier_usd=tier, rail="creem", db_path=db)
                        self.assertTrue(res["ok"])
                        self.assertEqual(res["product_id"], expected_pid)
                        self.assertEqual(res["session_source"], "creem_direct_onetime_api")
                        self.assertIn(f"zb_order_id={res['order_id']}", res["success_url"])
                        self.assertNotIn("&order_id=", res["success_url"])
                        self.assertNotIn("bazaar.fastmesh.dev", res["checkout_url"])

            self.assertEqual(len(calls), 21)
            for c in calls:
                self.assertEqual(c["url"], f"{creem_usdc_rail.CREEM_DIRECT_API_BASE}/v1/checkouts")
                self.assertEqual(c["method"], "POST")
                self.assertEqual(c["body"]["metadata"]["service"], "zerobox")

            # Without API key, fallback MUST be direct Creem product URL (NEVER Bazaar B2B proxy)
            with mock.patch.object(creem_usdc_rail, "_load_creem_api_key", return_value=""):
                fb = create_live_checkout(slug="ai-glow-remix", tier_usd=9, rail="creem", db_path=db)
                self.assertTrue(fb["ok"])
                self.assertEqual(fb["checkout_url"], "https://www.creem.io/product/prod_5PKmo0H0NOeQBCZUVNGrPx")
                self.assertNotIn("bazaar.fastmesh.dev", fb["checkout_url"])

    def test_creem_reconciliation_dual_webhook_secrets_and_whale_alerts(self) -> None:
        from unittest import mock

        # 1. Dual webhook secret & optional sha256= prefix verification
        raw_body = b'{"eventType":"checkout.completed","object":{"id":"ch_1"}}'
        sec_primary = "whsec_primary_alpha_001"
        sec_secondary = "whsec_secondary_beta_002"
        sig_primary = hmac.new(sec_primary.encode(), raw_body, hashlib.sha256).hexdigest()
        sig_secondary_prefixed = "sha256=" + hmac.new(sec_secondary.encode(), raw_body, hashlib.sha256).hexdigest()

        with mock.patch.object(creem_usdc_rail, "_load_creem_webhook_secrets", return_value=[sec_primary, sec_secondary]):
            self.assertTrue(verify_creem_webhook_signature(raw_body, sig_primary)[0])
            self.assertTrue(verify_creem_webhook_signature(raw_body, sig_secondary_prefixed)[0])
            self.assertFalse(verify_creem_webhook_signature(raw_body, "sha256=" + "0" * 64)[0])

        # 2. Live reconciliation on check_order_status (PAID + EXPIRED + 3s throttle) and reconcile_pending_creem_orders
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "species_roas.sqlite3"
            creem_usdc_rail._ORDER_RECONCILE_LAST_TS.clear()

            def _fake_create_checkout(url: str, *, method: str = "GET", json_body=None, **kw):
                oid = (json_body or {}).get("request_id", "x")
                cid = f"ch_rec_{oid[-6:]}"
                return {"ok": True, "http_status": 200, "json": {"id": cid, "checkout_url": f"https://www.creem.io/checkout/p/{cid}", "mode": "live"}}

            with mock.patch.object(creem_usdc_rail, "_load_creem_api_key", return_value="creem_key_placeholder"), \
                 mock.patch.object(creem_usdc_rail, "fetch_json_with_receipt", side_effect=_fake_create_checkout):
                ord_paid = create_live_checkout(slug="ai-glow-remix", tier_usd=9, rail="creem", db_path=db)
                ord_exp = create_live_checkout(slug="pulse-arena-pool", tier_usd=19, rail="creem", db_path=db)
                ord_wait = create_live_checkout(slug="yield-card-arb", tier_usd=9, rail="creem", db_path=db)
                ord_batch = create_live_checkout(slug="whale-copy-radar", tier_usd=19, rail="creem", db_path=db)

            status_calls = []

            def _fake_status_api(url: str, *, method: str = "GET", **kw):
                status_calls.append(url)
                if ord_paid["checkout_id"] in url:
                    return {"ok": True, "http_status": 200, "json": {"id": ord_paid["checkout_id"], "status": "completed", "order": {"id": "ord_creem_paid_1", "status": "paid"}}}
                if ord_exp["checkout_id"] in url:
                    return {"ok": True, "http_status": 200, "json": {"id": ord_exp["checkout_id"], "status": "expired"}}
                if ord_batch["checkout_id"] in url:
                    return {"ok": True, "http_status": 200, "json": {"id": ord_batch["checkout_id"], "status": "paid", "order": {"id": "ord_creem_batch_1", "status": "paid"}}}
                if "/v1/transactions/search" in url:
                    return {
                        "ok": True,
                        "http_status": 200,
                        "json": {
                            "items": [
                                {
                                    "id": "tx_c_end_991",
                                    "status": "paid",
                                    "amount_paid": 4900,
                                    "product": SPECIES_CREEM_PRODUCT_IDS["sub-bleed-killer"][49],
                                    "metadata": {"source_channel": "direct_link"},
                                },
                                {
                                    "id": "tx_unrelated_b2b",
                                    "status": "paid",
                                    "amount_paid": 5000,
                                    "product": "prod_unrelated_bazaar_xyz",
                                },
                            ]
                        },
                    }
                return {"ok": True, "http_status": 200, "json": {"id": ord_wait["checkout_id"], "status": "pending"}}

            with mock.patch.object(creem_usdc_rail, "_load_creem_api_key", return_value="creem_key_placeholder"), \
                 mock.patch.object(creem_usdc_rail, "fetch_json_with_receipt", side_effect=_fake_status_api):
                # Instant PAID unlock on check_order_status without webhook
                st_p = check_order_status(ord_paid["order_id"], db_path=db, reconcile_live=True)
                self.assertEqual(st_p["status"], "PAID")
                self.assertTrue(st_p["unlock_token"].startswith("zb_"))

                # EXPIRED marking on check_order_status
                st_e = check_order_status(ord_exp["order_id"], db_path=db, reconcile_live=True)
                self.assertEqual(st_e["status"], "EXPIRED")

                # 3s in-memory throttle on still-PENDING order
                before_cnt = len(status_calls)
                st_w1 = check_order_status(ord_wait["order_id"], db_path=db, reconcile_live=True)
                st_w2 = check_order_status(ord_wait["order_id"], db_path=db, reconcile_live=True)
                self.assertEqual(st_w1["status"], "PENDING")
                self.assertEqual(st_w2["status"], "PENDING")
                self.assertEqual(len(status_calls) - before_cnt, 1)

                # Batch reconciliation settles pending checkout AND matching C-end transaction (ignores unrelated product)
                rec_out = reconcile_pending_creem_orders(db_path=db, max_age_hours=72, max_checks=20, scan_transactions=True)
                self.assertTrue(rec_out["ok"])
                self.assertEqual(rec_out["settled"], 1)
                self.assertEqual(rec_out["transactions_settled"], 1)

            # 3. Paid Whale Alerts dispatch + snapshot-hash deduplication
            whale_ord = check_order_status(ord_batch["order_id"], db_path=db, reconcile_live=False)
            whale_tok = whale_ord["unlock_token"]
            self.assertTrue(whale_tok.startswith("zb_"))
            creem_usdc_rail.register_whale_alert_subscription(
                unlock_token=whale_tok,
                wallet_filter="TOP_25",
                min_position_usd=100_000.0,
                destination_channel="email",
                destination_target="trader@example.com",
                db_path=db,
            )
            creem_usdc_rail.register_whale_alert_subscription(
                unlock_token=whale_tok,
                wallet_filter="TOP_25",
                min_position_usd=100_000.0,
                destination_channel="discord",
                destination_target="https://discord.com/api/webhooks/123456/token_placeholder",
                db_path=db,
            )
            sent_emails = []
            sent_hooks = []
            bundle = _sample_live_bundle()
            with mock.patch.object(creem_usdc_rail, "ssrf_validate_url", return_value=(True, "ok")):
                d1 = dispatch_paid_whale_alerts(
                    bundle,
                    db_path=db,
                    mailer=lambda **kw: (sent_emails.append(kw) or {"ok": True}),
                    webhook_sender=lambda **kw: (sent_hooks.append(kw) or {"ok": True}),
                )
                self.assertEqual(d1["sent"], 2)
                self.assertEqual(d1["deduplicated"], 0)
                self.assertEqual(len(sent_emails), 1)
                self.assertEqual(len(sent_hooks), 1)

                # Identical snapshot -> deduplicated, zero spam!
                d2 = dispatch_paid_whale_alerts(
                    bundle,
                    db_path=db,
                    mailer=lambda **kw: (sent_emails.append(kw) or {"ok": True}),
                    webhook_sender=lambda **kw: (sent_hooks.append(kw) or {"ok": True}),
                )
                self.assertEqual(d2["sent"], 0)
                self.assertEqual(d2["deduplicated"], 2)

                # Material position size change -> dispatches fresh alert
                bundle["whales_feed"]["whales"][0]["open_positions"][0]["position_value_usd"] = 14_500_000.0
                d3 = dispatch_paid_whale_alerts(
                    bundle,
                    db_path=db,
                    mailer=lambda **kw: (sent_emails.append(kw) or {"ok": True}),
                    webhook_sender=lambda **kw: (sent_hooks.append(kw) or {"ok": True}),
                )
                self.assertEqual(d3["sent"], 2)

    def test_public_event_403_guard_internal_probe_and_live_data_sanitization(self) -> None:
        import sqlite3

        bundle = _sample_live_bundle()
        bundle["hook_blueprints"] = [
            {"species_slug": "ai-glow-remix", "b2b_flag": False, "bazaar_ad_signal": "internal", "treg_org": "org_x", "zero_b2b_verified": True, "hook_3s": "Clean hook"}
        ]
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp)
            db = sdir / "species_roas.sqlite3"

            # Unauthenticated verified_revenue & ad_spend MUST return HTTP 403
            for bad_ev in ("verified_revenue", "ad_spend", "unknown_event"):
                st, _, res = handle_species_request(
                    "POST",
                    "/api/species/event",
                    body={"slug": "ai-glow-remix", "event_type": bad_ev, "amount_micros": 99_000_000},
                    state_dir=sdir,
                )
                self.assertEqual(st, 403, f"Expected 403 for {bad_ev}")
                self.assertFalse(res["ok"])

            # Allowed public telemetry events succeed (and force amount_micros=0)
            for good_ev in ("pageview", "hook_complete", "checkout_start", "click"):
                st, _, res = handle_species_request(
                    "POST",
                    "/api/species/event",
                    body={"slug": "ai-glow-remix", "event_type": good_ev, "amount_micros": 50_000_000, "source_channel": "organic"},
                    state_dir=sdir,
                )
                self.assertEqual(st, 200, f"Expected 200 for {good_ev}")
                self.assertEqual(res["revenue_usd"], 0.0)

            # X-ZeroBox-Internal: 1 skips recording on BOTH /api/species/event and /api/species/click
            st_i1, _, res_i1 = handle_species_request(
                "POST",
                "/api/species/event",
                body={"slug": "ai-glow-remix", "event_type": "pageview"},
                headers={"X-ZeroBox-Internal": "1"},
                state_dir=sdir,
            )
            self.assertEqual(st_i1, 200)
            self.assertEqual(res_i1.get("skipped"), "internal_probe")

            st_i2, _, res_i2 = handle_species_request(
                "POST",
                "/api/species/click",
                body={"slug": "ai-glow-remix", "source_channel": "audit_probe"},
                headers={"X-ZeroBox-Internal": "1"},
                state_dir=sdir,
            )
            self.assertEqual(st_i2, 200)
            self.assertEqual(res_i2.get("skipped"), "internal_probe")

            conn = sqlite3.connect(str(db))
            try:
                cnt = conn.execute("SELECT COUNT(*) FROM attribution_events").fetchone()[0]
            finally:
                conn.close()
            self.assertEqual(cnt, 4)

            # Public /api/species/live-data/* strips internal plumbing keys
            st_ld, _, ld = handle_species_request("GET", "/api/species/live-data/ai-glow-remix", state_dir=sdir, live_bundle=bundle)
            self.assertEqual(st_ld, 200)
            ld_str = json.dumps(ld)
            for internal_key in ("b2b_flag", "bazaar_ad_signal", "treg_org", "zero_b2b_verified"):
                self.assertNotIn(internal_key, ld_str)

            # Catalog & ROAS preserve zero_b2b_verified=True
            st_cat, _, cat = handle_species_request("GET", "/api/species/catalog", state_dir=sdir)
            self.assertEqual(st_cat, 200)
            self.assertTrue(cat["zero_b2b_verified"])

            # Unlock key restore via GET /api/species/order-status?unlock_token=...&slug=...
            tx_r = "0x" + "55" * 32
            settled = verify_base_usdc_tx_and_unlock(
                tx_hash=tx_r,
                slug="ai-glow-remix",
                tier_usd=19,
                db_path=db,
                receipt_override=_make_usdc_receipt(tx_r, BASE_PAY_TO, 19_000_000),
            )
            st_ok, _, res_ok = handle_species_request(
                "GET",
                f"/api/species/order-status?unlock_token={settled['unlock_token']}&slug=ai-glow-remix",
                state_dir=sdir,
            )
            self.assertEqual(st_ok, 200)
            self.assertEqual(res_ok["tier_usd"], 19)
            st_bad, _, _ = handle_species_request(
                "GET",
                f"/api/species/order-status?unlock_token={settled['unlock_token']}&slug=whale-copy-radar",
                state_dir=sdir,
            )
            self.assertEqual(st_bad, 404)

    def test_phase1_and_phase2_six_species_p0_contracts_and_ui_hygiene(self) -> None:
        import base64
        import re
        import subprocess

        bundle = _sample_live_bundle()
        for i in range(3, 11):
            bundle["whales_feed"]["whales"].append({
                "trader": f"0x{i:040x}",
                "display_name": f"ProSecretWhale{i}",
                "account_value_usd": 1_000_000.0 + i * 50_000,
                "day_pnl_usd": 20_000.0 * i,
                "week_pnl_usd": 90_000.0 * i,
                "all_time_pnl_usd": 400_000.0 * i,
                "day_roi_pct": 1.8,
                "open_positions": [
                    {"coin": "SOL", "side": "LONG", "size": 500.0, "entry_px": 180.0, "position_value_usd": 90_000.0, "unrealized_pnl_usd": 3200.0, "leverage_x": 3.0}
                ],
            })

        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp)
            db = sdir / "species_roas.sqlite3"

            # 1. AI Glow: preview watermark + preview_id -> /api/species/ai-glow/download (402 unpaid -> 200 paid clean HD)
            raw_png = b"\x89PNG\r\n\x1a\n" + b"A" * 1600
            fake_png_b64 = base64.b64encode(raw_png).decode("ascii")
            prev = execute_ai_glow_remix_request(
                {"style_id": "tokyo"},
                db_path=db,
                session_key="preview_user",
                ai_generator=lambda **kw: {
                    "ok": True,
                    "ai_generated": True,
                    "mode": "img2img_ai",
                    "provider": "test_ai",
                    "model": "test-image",
                    "mime_type": "image/png",
                    "image_base64": fake_png_b64,
                    "bytes_len": len(raw_png),
                },
            )
            self.assertTrue(prev["ok"])
            self.assertTrue(prev["watermark_applied"])
            pid = prev["preview_id"]
            self.assertTrue(pid)

            st_dl_402, _, _ = handle_species_request(
                "POST", "/api/species/ai-glow/download", body={"preview_id": pid, "unlock_token": ""}, state_dir=sdir
            )
            self.assertEqual(st_dl_402, 402)

            tx_g = "0x" + "12" * 32
            glow_tok = verify_base_usdc_tx_and_unlock(
                tx_hash=tx_g,
                slug="ai-glow-remix",
                tier_usd=9,
                db_path=db,
                receipt_override=_make_usdc_receipt(tx_g, BASE_PAY_TO, 9_000_000),
            )["unlock_token"]
            st_dl_200, _, dl_res = handle_species_request(
                "POST", "/api/species/ai-glow/download", body={"preview_id": pid, "unlock_token": glow_tok}, state_dir=sdir
            )
            self.assertEqual(st_dl_200, 200)
            self.assertTrue(dl_res["paid_hd_unlocked"])
            self.assertFalse(dl_res["watermark_applied"])
            self.assertEqual(base64.b64decode(dl_res["image_base64"]), raw_png)

            # 2. Whale Copy Radar: public /api/species/live-data masks #6-#10, pro-feed 402 -> 200 unmasks all 10 + CSV
            st_w_pub, _, w_pub = handle_species_request(
                "GET", "/api/species/live-data/whale-copy-radar", state_dir=sdir, live_bundle=bundle
            )
            self.assertEqual(st_w_pub, 200)
            self.assertFalse(w_pub["pro_unlocked"])
            self.assertEqual(len(w_pub["whales"]), 10)
            self.assertFalse(w_pub["whales"][0]["locked"])
            self.assertTrue(w_pub["whales"][5]["locked"])
            self.assertNotIn("trader", w_pub["whales"][5])
            self.assertNotIn("ProSecretWhale6", json.dumps(w_pub))

            st_pf_402, _, _ = handle_species_request(
                "POST", "/api/species/whales/pro-feed", body={"unlock_token": ""}, state_dir=sdir, live_bundle=bundle
            )
            self.assertEqual(st_pf_402, 402)

            tx_w = "0x" + "34" * 32
            whale_tok = verify_base_usdc_tx_and_unlock(
                tx_hash=tx_w,
                slug="whale-copy-radar",
                tier_usd=19,
                db_path=db,
                receipt_override=_make_usdc_receipt(tx_w, BASE_PAY_TO, 19_000_000),
            )["unlock_token"]
            st_pf_200, _, pf_res = handle_species_request(
                "POST", "/api/species/whales/pro-feed", body={"unlock_token": whale_tok}, state_dir=sdir, live_bundle=bundle
            )
            self.assertEqual(st_pf_200, 200)
            self.assertEqual(pf_res["whales_count"], 10)
            self.assertEqual(pf_res["whales"][5]["display_name"], "ProSecretWhale6")
            self.assertIn("ProSecretWhale6", pf_res["csv_content"])

            st_w_pro, _, w_pro = handle_species_request(
                "GET",
                "/api/species/live-data/whale-copy-radar",
                headers={"X-Unlock-Token": whale_tok},
                state_dir=sdir,
                live_bundle=bundle,
            )
            self.assertEqual(st_w_pro, 200)
            self.assertTrue(w_pro["pro_unlocked"])
            self.assertEqual(w_pro["whales"][5]["display_name"], "ProSecretWhale6")

            # 3. TwistFate Drama: Ch 4-5 absent from public HTML, /api/species/twist-drama/chapters 402 -> 200
            _, _, drama_html = handle_species_request("GET", "/app/twist-drama-unlock", state_dir=sdir, live_bundle=bundle)
            self.assertNotIn("The Pilot's Mask Drops", drama_html)
            self.assertNotIn("Dawn Over the Harbour", drama_html)
            st_ch_402, _, _ = handle_species_request(
                "POST", "/api/species/twist-drama/chapters", body={"unlock_token": ""}, state_dir=sdir
            )
            self.assertEqual(st_ch_402, 402)

            tx_t = "0x" + "45" * 32
            drama_tok = verify_base_usdc_tx_and_unlock(
                tx_hash=tx_t,
                slug="twist-drama-unlock",
                tier_usd=9,
                db_path=db,
                receipt_override=_make_usdc_receipt(tx_t, BASE_PAY_TO, 9_000_000),
            )["unlock_token"]
            st_ch_200, _, ch_res = handle_species_request(
                "POST", "/api/species/twist-drama/chapters", body={"unlock_token": drama_tok}, state_dir=sdir
            )
            self.assertEqual(st_ch_200, 200)
            self.assertEqual(len(ch_res["chapters"]), 2)
            self.assertIn("The Pilot's Mask Drops", ch_res["chapters"][0]["title"])

            # 4. Pulse Arena: ZERO #pulse-usdc-link raw EOA betting link, direct Polymarket outbound CTA present
            _, _, pulse_html = handle_species_request("GET", "/app/pulse-arena-pool", state_dir=sdir, live_bundle=bundle)
            self.assertNotIn("pulse-usdc-link", pulse_html)
            self.assertIn("pulse-polymarket-link", pulse_html)

            # 5. Yield & Card Arb: ZERO treasury CALLDATA export
            _, _, yield_html = handle_species_request("GET", "/app/yield-card-arb", state_dir=sdir, live_bundle=bundle)
            self.assertNotIn("CALLDATA", yield_html)
            self.assertNotIn("ready_calldata", yield_html)

            # 6. Sub-Bleed Killer: Chase, BofA, Amex multi-bank CSV parsing verified in Node runtime
            _, _, sub_html = handle_species_request("GET", "/app/sub-bleed-killer", state_dir=sdir, live_bundle=bundle)
            self.assertNotIn("AgentMail", sub_html)
            self.assertNotIn("RFC-5322", sub_html)
            scripts = re.findall(r"<script[^>]*>(.*?)</script>", sub_html, re.S)
            app_js = scripts[-1]
            node_harness = (
                "const els={};"
                "function mkEl(id){if(!els[id])els[id]={id,value:'',textContent:'',innerHTML:'',children:[],get options(){return this.children;},style:{},dataset:{},disabled:false,classList:{toggle(){},add(){},remove(){}},addEventListener(){},appendChild(c){this.children.push(c);return c;},remove(){}};return els[id];}"
                "global.window={location:{origin:'https://zerobox.fastmesh.dev',search:'',pathname:'/app/sub-bleed-killer'},addEventListener(){},__postSpeciesEvent(){},__trackClick(){},__getSpeciesUnlock(){return null;}};"
                "global.document={getElementById:mkEl,querySelectorAll(){return [];},createElement(tag){return mkEl(tag+'_'+Math.random());},body:{appendChild(){}}};"
                "global.localStorage={_d:{},getItem(k){return this._d[k]||null;},setItem(k,v){this._d[k]=String(v);},removeItem(k){delete this._d[k];}};"
                "global.sessionStorage={_d:{},getItem(k){return this._d[k]||null;},setItem(k,v){this._d[k]=String(v);}};"
                "global.navigator={webdriver:true};"
                + app_js +
                "\nconst samples={\n"
                "  chase:'Transaction Date,Post Date,Description,Category,Type,Amount\\n01/15/2026,01/16/2026,NETFLIX.COM,Entertainment,Sale,-22.99\\n02/15/2026,02/16/2026,NETFLIX.COM,Entertainment,Sale,-22.99\\n03/15/2026,03/16/2026,NETFLIX.COM,Entertainment,Sale,-22.99',\n"
                "  bofa:'Description,,Summary Amt.\\nBeginning balance as of 01/01/2026,,1000.00\\n\\nDate,Description,Amount,Running Bal.\\n01/10/2026,\"SPOTIFY USA\",-11.99,988.01\\n02/10/2026,\"SPOTIFY USA\",-11.99,976.02\\n03/10/2026,\"SPOTIFY USA\",-11.99,964.03',\n"
                "  amex:'Date,Description,Amount\\n01/05/2026,ADOBE CREATIVE CLOUD,59.99\\n02/05/2026,ADOBE CREATIVE CLOUD,59.99\\n03/05/2026,ADOBE CREATIVE CLOUD,59.99'\n"
                "};\n"
                "const out={};\n"
                "for(const [k,csv] of Object.entries(samples)){els['csv-input'].value=csv;window.__analyzeCsv();out[k]=els['kpi-mo'].textContent;}\n"
                "console.log(JSON.stringify(out));\n"
            )
            proc = subprocess.run(["node", "-e", node_harness], capture_output=True, text=True, timeout=15)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            parsed_mo = json.loads(proc.stdout.strip().splitlines()[-1])
            self.assertEqual(parsed_mo["chase"], "$22.99")
            self.assertEqual(parsed_mo["bofa"], "$11.99")
            self.assertEqual(parsed_mo["amex"], "$59.99")

            # 7. Pure C-End UI hygiene across /app, all 6 /app/<slug>, and top-12 localized pages
            for forbidden in ("Zero-Box C-End Lab", "Creem Live", "All 50 (Sitemap)", "Direct Settlement Rails", "USD / USD"):
                self.assertNotIn(forbidden, pulse_html)
                self.assertNotIn(forbidden, yield_html)
                self.assertNotIn(forbidden, sub_html)
            for req_legal in ("/privacy", "/terms", "/refund"):
                self.assertIn(req_legal, pulse_html)
            zh_page = render_localized_species_page("ai-glow-remix", "zh")
            self.assertIn("3秒把普通自拍变成电影级光影大片", zh_page)
            self.assertIn("ref=seo_zh", zh_page)
            self.assertNotIn("Direct Settlement Rails", zh_page)
            self.assertNotIn("USD / USD", zh_page)
            self.assertNotIn(BASE_PAY_TO, zh_page)

    def test_13_ai_glow_async_job_and_one_click_checkout(self) -> None:
        """Async AI Glow job returns 202 immediately (<1s) so 10s proxy timeouts never drop renders; 1-click checkout wired."""
        import base64
        import time
        from engines.engine3_species.apps.ai_glow_remix import (
            get_ai_glow_remix_job,
            start_ai_glow_remix_job,
        )

        # Tiny valid 1x1 PNG bytes
        png_1x1 = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
        )
        png_b64 = base64.b64encode(png_1x1).decode("ascii")

        def fake_slow_ai(**kwargs):
            time.sleep(0.08)
            return {
                "ok": True,
                "ai_generated": True,
                "mode": "img2img_ai",
                "provider": "mock_gemini",
                "model": "mock-image",
                "style_name": "Tokyo Neon",
                "mime_type": "image/png",
                "image_base64": png_b64,
                "bytes_len": len(png_1x1),
            }

        with tempfile.TemporaryDirectory() as td:
            sdir = Path(td)
            roas_db = sdir / "species_roas.sqlite3"
            start = start_ai_glow_remix_job(
                {"style_id": "tokyo", "image_base64": f"data:image/png;base64,{png_b64}", "async_mode": True},
                db_path=roas_db,
                session_key="198.51.100.77",
                ai_generator=fake_slow_ai,
            )
            self.assertEqual(start.get("http_status"), 202)
            self.assertTrue(start.get("async"))
            jid = str(start.get("job_id") or "")
            self.assertTrue(len(jid) >= 16)

            # Wrong session cannot read another user's job
            wrong = get_ai_glow_remix_job(jid, session_key="198.51.100.99")
            self.assertEqual(wrong.get("http_status"), 404)

            # Poll until done
            done = {}
            for _ in range(30):
                done = get_ai_glow_remix_job(jid, session_key="198.51.100.77")
                if done.get("status") == "done":
                    break
                time.sleep(0.03)
            self.assertEqual(done.get("status"), "done")
            self.assertEqual(done.get("http_status"), 200)
            self.assertTrue(done.get("ok"))
            self.assertTrue(done.get("watermark_applied"))
            self.assertTrue(bool(done.get("preview_id")))

            # Router GET /api/species/ai-glow/job returns 404 on unknown job_id
            st404, _, body404 = handle_species_request(
                "GET", "/api/species/ai-glow/job?job_id=deadbeefdeadbeef", state_dir=sdir
            )
            self.assertEqual(st404, 404)
            self.assertFalse(body404.get("ok"))

            # Verify 1-click __quickCreemCheckout + dynamic modal price ($4 Gen-2 impulse) + sub-roi-cta
            from engines.engine3_species.creem_usdc_rail import resolve_creem_product
            self.assertEqual(resolve_creem_product("ai-glow-remix", 4)["product_id"], "prod_MBGLnSCFgq42nDCucPgtx")
            self.assertEqual(resolve_creem_product("sub-bleed-killer", 4)["product_id"], "prod_5FYAek4LebiW7B79pcE2gS")
            self.assertEqual(resolve_creem_product("whale-copy-radar", 4)["product_id"], "prod_6ByYxnZws9DvPImnJCzvgq")

            _, _, glow_html = handle_species_request("GET", "/app/ai-glow-remix", state_dir=sdir)
            self.assertIn("window.__quickCreemCheckout(4,this)", glow_html)
            self.assertIn("async_mode:true", glow_html)
            self.assertIn("/api/species/ai-glow/job?job_id=", glow_html)
            self.assertIn("Pay $4 One-Time", glow_html)

            _, _, sub_html = handle_species_request("GET", "/app/sub-bleed-killer", state_dir=sdir)
            self.assertIn("sub-roi-cta", sub_html)
            self.assertIn("window.__quickCreemCheckout(4,this)", sub_html)

            _, _, whale_html = handle_species_request("GET", "/app/whale-copy-radar", state_dir=sdir)
            self.assertIn("window.__quickCreemCheckout(4,this)", whale_html)
            self.assertIn("Pay $4 One-Time", whale_html)


if __name__ == "__main__":
    unittest.main()
