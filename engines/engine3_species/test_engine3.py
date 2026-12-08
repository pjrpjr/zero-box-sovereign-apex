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
from engines.engine3_species.creem_usdc_rail import (
    BASE_PAY_TO,
    BASE_USDC_CONTRACT,
    CREEM_LIVE_PRODUCT_IDS,
    ERC20_TRANSFER_TOPIC,
    SPECIES_CREEM_PRODUCT_IDS,
    build_base_usdc_payment_instructions,
    create_live_checkout,
    parse_usdc_transfer_receipt,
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


if __name__ == "__main__":
    unittest.main()
