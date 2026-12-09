#!/usr/bin/env python3
"""Species #4: Sub-Bleed Killer (`sub-bleed-killer`) — Subscription Bleed Scanner & Live Statutory Refund Letter Dispatch.

Pure C-end consumer utility (0% B2B):
  - 3-second mobile 1-Tap Quick Subscription Picker (12 common apps) + 100% browser-local RFC-4180 multi-bank CSV parser
  - Detects recurring monthly, annual, weekly, biweekly & quarterly subscriptions, quiet price hikes, and ignores noise
  - Computes exact Monthly Bleed, Annual Bleed, 5-Year & 10-Year Compounded Waste
  - Free instant scan + redacted preview -> $9 / $19 / $49 Creem / Base USDC unlock powering:
      1. REAL server-side email dispatch of statutory cancellation & refund demand notices
         (`POST /api/species/sub-bleed/send-letter`, strictly gated by verified unlock_token + tier caps)
      2. Ready-to-send `.eml` + valid printable `.pdf` (`%PDF-1.4`) + full `.txt` bundle citing:
         * US FTC Click-to-Cancel / ROSCA (15 U.S.C. § 8403)
         * CFPB Regulation E / EFTA (15 U.S.C. § 1693e & 12 C.F.R. § 1005.10)
         * California Automatic Renewal Law (Cal. Bus. & Prof. Code § 17602)
         * EU Consumer Rights Directive (2011/83/EU)
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import html as html_lib
import json
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, Mapping, Sequence, Tuple

from ..ai_provider_client import (
    build_minimal_pdf_bytes,
    build_rfc5322_eml,
    dispatch_statutory_letter_email,
    validate_recipient_email,
)
from ..creem_usdc_rail import DEFAULT_ROAS_DB, verify_unlock_token
from .shared_ui import render_app_shell

MAX_DISPATCHES_PER_PAID_ORDER = 10
TIER_DISPATCH_CAPS: Dict[int, int] = {
    4: 3,
    9: 10,
    19: 30,
    49: 100,
}

QUICK_PICK_SUBSCRIPTIONS: Tuple[Dict[str, Any], ...] = (
    {"id": "netflix", "label": "Netflix", "price_label": "$22.99", "merchant": "NETFLIX", "monthly_usd": 22.99, "email": "support@netflix.com"},
    {"id": "spotify", "label": "Spotify", "price_label": "$11.99", "merchant": "SPOTIFY", "monthly_usd": 11.99, "email": "support@spotify.com"},
    {"id": "adobe", "label": "Adobe CC", "price_label": "$59.99", "merchant": "ADOBE CREATIVE CLOUD", "monthly_usd": 59.99, "email": "customercare@adobe.com"},
    {"id": "chatgpt", "label": "ChatGPT Plus", "price_label": "$20", "merchant": "CHATGPT PLUS", "monthly_usd": 20.00, "email": "support@openai.com"},
    {"id": "apple_one", "label": "Apple One", "price_label": "$19.95", "merchant": "APPLE ONE", "monthly_usd": 19.95, "email": "support@apple.com"},
    {"id": "prime", "label": "Amazon Prime", "price_label": "$14.99", "merchant": "AMAZON PRIME", "monthly_usd": 14.99, "email": "cs-reply@amazon.com"},
    {"id": "gym", "label": "Gym / Fitness", "price_label": "$49", "merchant": "GYM / FITNESS", "monthly_usd": 49.00, "email": "memberservices@planetfitness.com"},
    {"id": "icloud", "label": "iCloud+", "price_label": "$9.99", "merchant": "ICLOUD+", "monthly_usd": 9.99, "email": "support@apple.com"},
    {"id": "nyt", "label": "NYT Digital", "price_label": "$25", "merchant": "NYT DIGITAL", "monthly_usd": 25.00, "email": "customercare@nytimes.com"},
    {"id": "hulu", "label": "Hulu No-Ads", "price_label": "$17.99", "merchant": "HULU NO-ADS", "monthly_usd": 17.99, "email": "support@hulu.com"},
    {"id": "peloton", "label": "Peloton", "price_label": "$44", "merchant": "PELOTON", "monthly_usd": 44.00, "email": "support@onepeloton.com"},
    {"id": "audible", "label": "Audible", "price_label": "$14.95", "merchant": "AUDIBLE", "monthly_usd": 14.95, "email": "customersupport@audible.com"},
)

MERCHANT_EMAIL_DIRECTORY: Tuple[Dict[str, Any], ...] = (
    {"brand": "Adobe", "email": "customercare@adobe.com", "keys": ["ADOBE"]},
    {"brand": "Netflix", "email": "support@netflix.com", "keys": ["NETFLIX"]},
    {"brand": "Spotify", "email": "support@spotify.com", "keys": ["SPOTIFY"]},
    {"brand": "Peloton", "email": "support@onepeloton.com", "keys": ["PELOTON"]},
    {"brand": "NYT", "email": "customercare@nytimes.com", "keys": ["NYTIMES", "NEW YORK TIMES", "NYT"]},
    {"brand": "SiriusXM", "email": "listenercare@siriusxm.com", "keys": ["SIRIUS", "SXM"]},
    {"brand": "Planet Fitness", "email": "memberservices@planetfitness.com", "keys": ["PLANET FITNESS"]},
    {"brand": "LA Fitness", "email": "contact@lafitness.com", "keys": ["LA FITNESS"]},
    {"brand": "Audible", "email": "customersupport@audible.com", "keys": ["AUDIBLE"]},
    {"brand": "Hulu", "email": "support@hulu.com", "keys": ["HULU"]},
    {"brand": "Disney+", "email": "help@disneyplus.com", "keys": ["DISNEY"]},
    {"brand": "Dropbox", "email": "support@dropbox.com", "keys": ["DROPBOX"]},
    {"brand": "LinkedIn", "email": "cs@linkedin.com", "keys": ["LINKEDIN"]},
    {"brand": "Bumble", "email": "support@team.bumble.com", "keys": ["BUMBLE"]},
    {"brand": "Tinder", "email": "help@gotinder.com", "keys": ["TINDER"]},
    {"brand": "Canva", "email": "support@canva.com", "keys": ["CANVA"]},
    {"brand": "Duolingo", "email": "support@duolingo.com", "keys": ["DUOLINGO"]},
    {"brand": "Grammarly", "email": "support@grammarly.com", "keys": ["GRAMMARLY"]},
    {"brand": "ExpressVPN", "email": "support@expressvpn.com", "keys": ["EXPRESSVPN"]},
    {"brand": "NordVPN", "email": "support@nordvpn.com", "keys": ["NORDVPN"]},
)


def resolve_tier_dispatch_cap(tier_usd: int) -> int:
    """Resolve enforced server-side email dispatch allowance from paid order tier."""
    tier = int(tier_usd or 4)
    if tier >= 49:
        return TIER_DISPATCH_CAPS[49]
    if tier >= 19:
        return TIER_DISPATCH_CAPS[19]
    if tier >= 9:
        return TIER_DISPATCH_CAPS[9]
    return TIER_DISPATCH_CAPS[4]


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _init_dispatch_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sub_bleed_dispatches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id TEXT NOT NULL,
            merchant TEXT NOT NULL,
            recipient_email TEXT NOT NULL,
            jurisdiction TEXT NOT NULL,
            delivery_mode TEXT NOT NULL,
            provider TEXT NOT NULL,
            message_id TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def generate_statutory_refund_letters(
    *,
    consumer_name: str,
    consumer_email: str,
    jurisdiction: str,
    subscriptions: Sequence[Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    """Generate deterministic statutory cancellation & refund demand notices for selected subscriptions."""
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    jur = str(jurisdiction or "US_FEDERAL").upper()
    name = str(consumer_name or "Cardholder").strip() or "Cardholder"
    email = str(consumer_email or "").strip()

    statute_map = {
        "US_FEDERAL": (
            "Restore Online Shoppers' Confidence Act (ROSCA, 15 U.S.C. § 8403), "
            "Section 5 of the FTC Act (15 U.S.C. § 45), and the Electronic Fund Transfer Act / "
            "CFPB Regulation E (15 U.S.C. § 1693e; 12 C.F.R. § 1005.10)"
        ),
        "US_CA": (
            "California Automatic Renewal Law (Cal. Bus. & Prof. Code §§ 17600-17606), "
            "FTC ROSCA (15 U.S.C. § 8403), and CFPB Regulation E (12 C.F.R. § 1005.10)"
        ),
        "EU_UK": (
            "EU Consumer Rights Directive (2011/83/EU, Articles 8-14), EU Unfair Commercial Practices "
            "Directive (2005/29/EC), and UK Digital Markets, Competition and Consumers Act 2024"
        ),
    }
    citation = statute_map.get(jur, statute_map["US_FEDERAL"])

    letters: List[Dict[str, Any]] = []
    for sub in subscriptions:
        merchant = str(sub.get("merchant") or "Subscription Merchant").strip()
        monthly = float(sub.get("monthly_usd") or 0.0)
        annual = float(sub.get("annual_usd") or round(monthly * 12.0, 2))
        cadence = str(sub.get("cadence") or "monthly").strip().lower()
        charges_count = int(sub.get("charges_count") or 1)
        last_date = str(sub.get("last_date") or today)
        fallback_total = annual * max(1, charges_count) if cadence == "annual" else monthly * max(1, charges_count)
        refund_target = round(float(sub.get("total_charged_usd") or fallback_total), 2)

        if cadence == "annual":
            rate_desc = f"annual renewal rate ${annual:.2f}/year (approx. ${monthly:.2f}/month)"
        else:
            rate_desc = f"recurring rate approx. ${monthly:.2f}/month; projected annual cost ${annual:.2f}"

        subject = f"STATUTORY NOTICE OF IMMEDIATE CANCELLATION & REFUND DEMAND — {merchant} (${refund_target:.2f})"
        body = (
            f"Date: {today}\n"
            f"To: Billing & Legal Compliance Department, {merchant}\n"
            f"From: {name}" + (f" ({email})" if email else "") + "\n"
            f"Subject: {subject}\n\n"
            f"1. NOTICE OF IMMEDIATE REVOCATION OF RECURRING AUTHORIZATION\n"
            f"Pursuant to {citation}, I hereby revoke authorization for all recurring electronic debits "
            f"and automatic subscription renewals billed under '{merchant}' (most recent charge: {last_date}, "
            f"{rate_desc}).\n\n"
            f"2. DEMAND FOR REFUND OF UNUSED / UNAUTHORIZED RENEWAL CHARGES\n"
            f"Across {charges_count} recent billing cycle(s), ${refund_target:.2f} was drafted without clear, "
            f"conspicuous pre-renewal disclosure and one-step cancellation symmetry. Please issue a full refund "
            f"of ${refund_target:.2f} to the original payment method within ten (10) business days and send "
            f"written confirmation of permanent account cancellation.\n\n"
            f"3. PRESERVATION OF ESCALATION RIGHTS\n"
            f"If written confirmation and refund processing are not received within 10 business days, this notice "
            f"will be filed directly with my card issuer as a Regulation E / chargeback dispute and submitted to "
            f"the FTC / CFPB / applicable consumer protection authority.\n\n"
            f"Sincerely,\n{name}\n"
        )
        letters.append({
            "merchant": merchant,
            "jurisdiction": jur,
            "statute_citation": citation,
            "refund_target_usd": refund_target,
            "annual_savings_usd": round(annual, 2),
            "subject": subject,
            "body": body,
        })
    return letters


def execute_sub_bleed_send_letter(
    payload: Mapping[str, Any],
    *,
    db_path: Path = DEFAULT_ROAS_DB,
    mailer: Any = None,
) -> Dict[str, Any]:
    """Process `POST /api/species/sub-bleed/send-letter`: verify paid token -> enforce tier cap -> dispatch email or return PDF/EML."""
    tok = str(payload.get("unlock_token") or "").strip()
    ver = verify_unlock_token(tok, slug="sub-bleed-killer", db_path=db_path)
    if not ver.get("valid"):
        return {
            "ok": False,
            "http_status": 402,
            "error": f"payment_required:{ver.get('reason')}",
            "checkout_endpoint": "/api/species/checkout",
            "price_usd": 9,
        }

    order_id = str(ver["order_id"])
    tier_usd = int(ver.get("tier_usd") or 9)
    dispatch_cap = resolve_tier_dispatch_cap(tier_usd)

    delivery_mode = str(payload.get("delivery_mode") or "email").strip().lower()
    if delivery_mode not in ("email", "agentmail", "eml", "pdf"):
        return {"ok": False, "http_status": 400, "error": f"unsupported_delivery_mode:{delivery_mode}"}

    sub_obj = payload.get("subscription")
    if not isinstance(sub_obj, Mapping):
        subs = payload.get("subscriptions")
        sub_obj = subs[0] if isinstance(subs, list) and subs and isinstance(subs[0], Mapping) else None
    if not isinstance(sub_obj, Mapping):
        return {"ok": False, "http_status": 400, "error": "subscription_object_required"}

    consumer_name = str(payload.get("consumer_name") or "Cardholder").strip() or "Cardholder"
    consumer_email = str(payload.get("consumer_email") or "").strip()
    jurisdiction = str(payload.get("jurisdiction") or "US_FEDERAL").strip().upper()
    recipient_email = str(payload.get("recipient_email") or "").strip()

    letters = generate_statutory_refund_letters(
        consumer_name=consumer_name,
        consumer_email=consumer_email,
        jurisdiction=jurisdiction,
        subscriptions=[sub_obj],
    )
    letter = letters[0]
    eml_text = build_rfc5322_eml(
        from_email=consumer_email or "notices@fastmesh.dev",
        to_email=recipient_email or "billing@merchant.example",
        subject=letter["subject"],
        body_text=letter["body"],
        reply_to=consumer_email,
    )
    pdf_bytes = build_minimal_pdf_bytes(
        title=f"STATUTORY REFUND DEMAND — {letter['merchant']}",
        body_text=letter["body"],
    )
    pdf_b64 = base64.b64encode(pdf_bytes).decode("ascii")

    conn = _init_dispatch_db(db_path)
    try:
        sent_cnt = int(
            conn.execute(
                "SELECT COUNT(*) FROM sub_bleed_dispatches WHERE order_id = ? AND status = 'SENT'",
                (order_id,),
            ).fetchone()[0]
        )
    finally:
        conn.close()

    if delivery_mode in ("eml", "pdf"):
        return {
            "ok": True,
            "http_status": 200,
            "order_id": order_id,
            "tier_usd": tier_usd,
            "dispatch_cap": dispatch_cap,
            "dispatches_used": sent_cnt,
            "dispatches_remaining": max(0, dispatch_cap - sent_cnt),
            "delivery_mode": delivery_mode,
            "dispatched": False,
            "letter": letter,
            "eml_content": eml_text,
            "pdf_base64": pdf_b64,
            "pdf_bytes_len": len(pdf_bytes),
        }

    ok_to, clean_to_or_err = validate_recipient_email(recipient_email)
    if not ok_to:
        return {
            "ok": False,
            "http_status": 400,
            "error": clean_to_or_err,
            "tier_usd": tier_usd,
            "dispatch_cap": dispatch_cap,
            "dispatches_used": sent_cnt,
            "dispatches_remaining": max(0, dispatch_cap - sent_cnt),
            "eml_content": eml_text,
            "pdf_base64": pdf_b64,
        }

    if sent_cnt >= dispatch_cap:
        return {
            "ok": False,
            "http_status": 429,
            "error": f"order_dispatch_cap_reached:{dispatch_cap}",
            "tier_usd": tier_usd,
            "dispatch_cap": dispatch_cap,
            "dispatches_used": sent_cnt,
            "dispatches_remaining": 0,
            "eml_content": eml_text,
            "pdf_base64": pdf_b64,
        }

    send_fn = mailer or dispatch_statutory_letter_email
    send_res = send_fn(
        to_email=clean_to_or_err,
        subject=letter["subject"],
        body_text=letter["body"],
        reply_to=consumer_email,
        dry_run=bool(payload.get("dry_run", False)),
    )

    dispatched = bool(send_res.get("ok") and send_res.get("dispatched"))
    status_str = "SENT" if dispatched else ("DRY_RUN" if send_res.get("dry_run") else "FAILED")
    conn = _init_dispatch_db(db_path)
    try:
        conn.execute(
            """
            INSERT INTO sub_bleed_dispatches (
                order_id, merchant, recipient_email, jurisdiction, delivery_mode,
                provider, message_id, status, created_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                order_id,
                letter["merchant"][:80],
                clean_to_or_err[:180],
                jurisdiction[:24],
                delivery_mode,
                str(send_res.get("provider") or "none")[:40],
                str(send_res.get("message_id") or "")[:120],
                status_str,
                _utc_now(),
            ),
        )
        conn.commit()
    finally:
        conn.close()

    used_after = sent_cnt + (1 if dispatched else 0)
    return {
        "ok": bool(send_res.get("ok")),
        "http_status": 200 if send_res.get("ok") else 502,
        "order_id": order_id,
        "tier_usd": tier_usd,
        "dispatch_cap": dispatch_cap,
        "dispatches_used": used_after,
        "dispatches_remaining": max(0, dispatch_cap - used_after),
        "delivery_mode": delivery_mode,
        "dispatched": dispatched,
        "dispatch_receipt": send_res,
        "letter": letter,
        "eml_content": eml_text,
        "pdf_base64": pdf_b64,
        "pdf_bytes_len": len(pdf_bytes),
    }


def render_sub_bleed_killer(live_bundle: Mapping[str, Any] | None = None, *, lang: str = "en") -> str:
    aave_apy = ((live_bundle or {}).get("aave_feed") or {}).get("supply_apy_pct")
    comp_rate = float(aave_apy) if isinstance(aave_apy, (int, float)) and aave_apy > 0 else 4.0

    extra_head = (
        "<style>"
        ".demo-banner{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;"
        "padding:8px 12px;border-radius:9px;margin-bottom:10px;font-size:12px;font-weight:700;"
        "background:#FEF3C7;color:#92400E;border:1px solid #F59E0B}"
        ".demo-banner.live{background:#E7F6EE;color:#0B613C;border-color:#B7E4CA}"
        ".qp-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(132px,1fr));gap:7px;margin:8px 0 12px}"
        ".qp-chip{display:flex;align-items:center;justify-content:space-between;gap:6px;padding:8px 10px;"
        "border-radius:9px;border:1.5px solid var(--bd);background:var(--surf);color:var(--ink);"
        "font-size:12px;font-weight:700;cursor:pointer;text-align:left;transition:all .12s}"
        ".qp-chip:hover{border-color:var(--acc);background:#F4FBF7}"
        ".qp-chip.on{border-color:var(--acc);background:#E7F6EE;color:#0B613C}"
        ".qp-chip span.qp-pr{font-weight:600;color:var(--mut);font-size:11px;white-space:nowrap}"
        ".qp-chip.on span.qp-pr{color:#0B613C}"
        ".csv-dz{border:1.5px dashed var(--bd);border-radius:10px;padding:10px;background:var(--surf);transition:all .15s}"
        ".csv-dz.drag-over{border-color:var(--acc);background:#E7F6EE}"
        ".csv-dz-hint{font-size:12px;color:var(--mut);margin:0 0 6px;display:flex;justify-content:space-between;gap:6px;flex-wrap:wrap}"
        ".kpi-row-4{display:grid;grid-template-columns:repeat(auto-fit,minmax(118px,1fr));gap:8px;margin:12px 0}"
        ".row-acts{display:flex;gap:4px;flex-wrap:wrap}"
        ".btn.xs{padding:4px 7px;font-size:11px;border-radius:6px}"
        ".sent-tag{display:inline-block;background:#E7F6EE;color:#0B613C;border:1px solid #B7E4CA;"
        "padding:1px 6px;border-radius:999px;font-size:10px;font-weight:700;margin-left:4px}"
        ".cad-tag{display:inline-block;background:var(--surf);color:var(--mut);border:1px solid var(--bd);"
        "padding:1px 6px;border-radius:999px;font-size:10px;font-weight:700}"
        "</style>"
    )

    quick_pick_btns = "".join(
        f"<button type='button' class='qp-chip' data-qp-id='{html_lib.escape(item['id'])}' "
        f"onclick='window.__toggleQuickPick({json.dumps(item['id'])})'>"
        f"<span>{html_lib.escape(item['label'])}</span>"
        f"<span class='qp-pr'>{html_lib.escape(item['price_label'])}</span></button>"
        for item in QUICK_PICK_SUBSCRIPTIONS
    )

    dir_options = "".join(
        f"<option value='{html_lib.escape(entry['email'])}'>"
        f"{html_lib.escape(entry['brand'])} ({html_lib.escape(entry['email'])})</option>"
        for entry in MERCHANT_EMAIL_DIRECTORY
    )

    body_html = (
        "<div class='grid2'>"
        "<div class='panel'>"
        "<div id='demo-mode-badge' class='demo-banner'>"
        "<span id='demo-mode-text'>Demo Mode — Upload Your CSV or Tap Your Apps Below</span>"
        "</div>"
        "<div style='display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap'>"
        "<strong>1. 1-Tap Quick Picker (No CSV Needed — 3-Sec Check)</strong>"
        "<button type='button' class='btn sec xs' onclick='window.__clearQuickPicks()'>Clear Taps</button>"
        "</div>"
        f"<div id='quick-picker' class='qp-grid'>{quick_pick_btns}</div>"
        "<div style='display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin:10px 0 6px'>"
        "<strong>Or Drop Any Bank / Card CSV (Runs 100% Locally)</strong>"
        "<div style='display:flex;gap:6px;flex-wrap:wrap'>"
        "<label class='btn sm' style='cursor:pointer'>Upload CSV<input id='csv-file' type='file' accept='.csv,.txt,text/csv' style='display:none'></label>"
        "<button type='button' class='btn sec sm' onclick='window.__loadSampleCsv()'>Load 6-Month Sample</button>"
        "</div></div>"
        "<div id='csv-dropzone' class='csv-dz'>"
        "<div class='csv-dz-hint'><span>Drag &amp; drop Chase, Amex, Capital One, BofA, Apple Card, Wells Fargo, Citi, or PayPal CSV here</span>"
        "<span id='csv-parse-info'></span></div>"
        "<textarea id='csv-input' rows='6' placeholder='Date,Description,Amount&#10;2026-08-03,NETFLIX.COM*8492,-22.99&#10;2026-09-03,NETFLIX.COM*8492,-24.99'></textarea>"
        "</div>"
        "<button type='button' class='btn full' style='margin-top:8px' onclick='window.__analyzeCsv(true)'>Scan Hidden Subscriptions Now (Free)</button>"
        "<div class='kpi-row-4'>"
        "<div class='kpi'><div class='lbl'>Monthly Bleed</div><div class='val' id='kpi-mo'>$0.00</div></div>"
        "<div class='kpi'><div class='lbl'>Annual Bleed</div><div class='val' id='kpi-yr' style='color:var(--danger)'>$0.00</div></div>"
        "<div class='kpi'><div class='lbl'>5-Yr Compounded</div><div class='val' id='kpi-5yr'>$0</div></div>"
        "<div class='kpi'><div class='lbl'>10-Yr Bleed</div><div class='val' id='kpi-10yr' style='color:var(--danger)'>$0</div></div>"
        "</div>"
        "<div id='sub-roi-cta' class='lock-box' style='display:none;margin:10px 0'>"
        "<div id='sub-roi-copy' style='font-size:13px;font-weight:700;margin-bottom:8px'>Stop recurring bleed — unlock your ready-to-send statutory cancellation &amp; refund letters.</div>"
        "<button type='button' id='btn-sub-quick-9' class='btn full' onclick='window.__quickCreemCheckout(4,this)'>Unlock &amp; Send Legal Cancellation Letters &mdash; $4 One-Time (Apple Pay / Card)</button>"
        "<div class='mut' style='margin-top:6px;font-size:12px;text-align:center'>Pays for itself in week 1 &middot; No auto-renewal &middot; "
        "<a href='#' style='color:var(--acc);font-weight:600' onclick='window.__openCheckout(9);return false'>$9 (10 Sends) / $19 Household / Base USDC / Restore Key</a></div>"
        "</div>"
        "<div class='surf' style='margin:10px 0'>"
        "<div style='display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap'>"
        "<strong>Share Your Bleed Score (Zero-Upload Privacy)</strong>"
        "<div style='display:flex;gap:6px;flex-wrap:wrap'>"
        "<button type='button' class='btn sec sm' id='sub-share-x' onclick='window.__shareBleed(\"x\")'>Share on X</button>"
        "<button type='button' class='btn sec sm' id='sub-share-tg' onclick='window.__shareBleed(\"tg\")'>Share on Telegram</button>"
        "<button type='button' class='btn sec sm' id='sub-share-copy' onclick='window.__shareBleed(\"copy\")'>Copy Link</button>"
        "</div></div>"
        "<div id='sub-share-status' class='mut' style='margin-top:6px'>1-click share posts your annual bleed total with zero personal statement details.</div>"
        "</div>"
        "<div style='overflow:auto'><table><thead><tr><th>Kill</th><th>Merchant</th><th>Monthly</th><th>Annual</th><th>Flags</th><th>Deliver</th></tr></thead>"
        "<tbody id='bleed-rows'><tr><td colspan='6' class='mut'>Tap your apps above or drop your CSV to spot recurring waste in 3 seconds.</td></tr></tbody></table></div>"
        "</div>"
        "<div class='panel'>"
        "<h3>2. Statutory Cancellation &amp; Direct Refund Notice Kit</h3>"
        "<label class='fld' for='sub-name'>Your Name (Appears on Notice)</label>"
        "<input id='sub-name' placeholder='Jordan Taylor' value='Jordan Taylor'>"
        "<label class='fld' for='sub-email'>Your Reply-To Email (Receives Merchant Confirmation)</label>"
        "<input id='sub-email' placeholder='you@example.com'>"
        "<label class='fld' for='sub-target-select'>Active Subscription Target (Or Use Per-Row Buttons)</label>"
        "<select id='sub-target-select'></select>"
        "<label class='fld' for='sub-merchant-dir'>Merchant Support Email Directory (20 Common Subscriptions)</label>"
        "<select id='sub-merchant-dir'>"
        "<option value=''>-- Pick a merchant billing/support email --</option>"
        f"{dir_options}"
        "</select>"
        "<label class='fld' for='sub-merchant-email'>Merchant Billing / Support Email (For 1-Click Direct Send)</label>"
        "<input id='sub-merchant-email' placeholder='billing@merchant.com (or your own email to review &amp; forward)'>"
        "<label class='fld' for='sub-jur'>Statutory Jurisdiction</label>"
        "<select id='sub-jur'>"
        "<option value='US_FEDERAL'>United States — FTC Click-to-Cancel / ROSCA + CFPB Reg E</option>"
        "<option value='US_CA'>California — Cal. ARL (§ 17602) + FTC ROSCA + CFPB Reg E</option>"
        "<option value='EU_UK'>EU / UK — Consumer Rights Directive (2011/83/EU) + DMCC</option>"
        "</select>"
        "<div id='letter-preview' class='surf' style='margin-top:12px;white-space:pre-wrap;font-size:12px;max-height:260px;overflow:auto'>"
        "Tap your apps or scan your statement on the left to preview your statutory cancellation &amp; CFPB/FTC/EU refund letters."
        "</div>"
        "<div style='display:flex;gap:8px;flex-wrap:wrap;margin-top:12px'>"
        "<button type='button' id='btn-unlock-letters' class='btn sm' onclick='window.__generateOrUnlockLetters()'>Unlock Legal Letters ($4)</button>"
        "<button type='button' id='btn-send-email' class='btn sm' onclick='window.__sendStatutoryEmail(\"email\")'>Send Direct Email Now</button>"
        "<button type='button' class='btn sec sm' onclick='window.__sendStatutoryEmail(\"pdf\")'>Download Printable .PDF</button>"
        "<button type='button' class='btn sec sm' onclick='window.__sendStatutoryEmail(\"eml\")'>Download Ready .EML</button>"
        "<button type='button' class='btn sec sm' onclick='window.__downloadLettersTxt()'>Download All Letters Bundle (.txt)</button>"
        "<button type='button' class='btn sec sm' onclick='window.__copyLetters()'>Copy Text</button>"
        "</div>"
        "<div id='sub-msg' class='mut' style='margin-top:8px'></div>"
        "</div>"
        "</div>"
    )

    app_script_template = r"""(function(){
const COMP_RATE=__COMP_RATE__/100;
const QUICK_PICKS=__QUICK_PICKS__;
const MERCHANT_DIR=__MERCHANT_DIR__;
const STATE_KEY='zb_sub_bleed_state_v1';
const SAMPLE_CSV=[
  'Date,Description,Amount',
  '2026-06-04,NETFLIX.COM*8812,-15.49','2026-07-04,NETFLIX.COM*8812,-15.49','2026-08-04,NETFLIX.COM*8812,-22.99','2026-09-04,NETFLIX.COM*8812,-22.99',
  '2026-06-07,PLANET FITNESS CLUB 0412,-24.99','2026-07-07,PLANET FITNESS CLUB 0412,-24.99','2026-08-07,PLANET FITNESS CLUB 0412,-24.99','2026-09-07,PLANET FITNESS CLUB 0412,-24.99',
  '2026-06-11,APPLE.COM/BILL STORAGE+APPS,-14.99','2026-07-11,APPLE.COM/BILL STORAGE+APPS,-14.99','2026-08-11,APPLE.COM/BILL STORAGE+APPS,-19.99','2026-09-11,APPLE.COM/BILL STORAGE+APPS,-19.99',
  '2026-06-15,ADOBE CREATIVE CLOUD INDIV,-59.99','2026-07-15,ADOBE CREATIVE CLOUD INDIV,-59.99','2026-08-15,ADOBE CREATIVE CLOUD INDIV,-59.99','2026-09-15,ADOBE CREATIVE CLOUD INDIV,-59.99',
  '2026-06-19,NYTIMES DIGITAL SUB,-17.00','2026-07-19,NYTIMES DIGITAL SUB,-25.00','2026-08-19,NYTIMES DIGITAL SUB,-25.00','2026-09-19,NYTIMES DIGITAL SUB,-25.00',
  '2026-06-22,SIRIUSXM RADIO AUTO-RENEW,-23.99','2026-07-22,SIRIUSXM RADIO AUTO-RENEW,-23.99','2026-08-22,SIRIUSXM RADIO AUTO-RENEW,-23.99','2026-09-22,SIRIUSXM RADIO AUTO-RENEW,-23.99'
].join('\n');

let csvDetected=[];
let quickPicked=[];
let detected=[];
let checkedMap={};
let merchantEmailMap={};
let sentMap={};
let activeTargetMerchant='';
let isDemoMode=true;
let unlocked=false;
let unlockedText='';
let lastParseMeta='';

function escHtml(s){
  return String(s==null?'':s)
    .replace(/&/g,'&amp;')
    .replace(/</g,'&lt;')
    .replace(/>/g,'&gt;')
    .replace(/"/g,'&quot;')
    .replace(/'/g,'&#39;');
}

function todayIso(){
  const d=new Date();
  const y=d.getUTCFullYear();
  const m=String(d.getUTCMonth()+1).padStart(2,'0');
  const day=String(d.getUTCDate()).padStart(2,'0');
  return y+'-'+m+'-'+day;
}

function lookupDirectoryEmail(merchantName){
  const up=String(merchantName||'').toUpperCase();
  for(let i=0;i<MERCHANT_DIR.length;i++){
    const e=MERCHANT_DIR[i];
    for(let k=0;k<e.keys.length;k++){
      if(up.indexOf(e.keys[k])!==-1)return e.email;
    }
  }
  for(let j=0;j<QUICK_PICKS.length;j++){
    const q=QUICK_PICKS[j];
    if(q.email&&up.indexOf(q.merchant)!==-1)return q.email;
  }
  return '';
}

function getMerchantEmail(merchantName){
  if(merchantEmailMap[merchantName])return merchantEmailMap[merchantName];
  return lookupDirectoryEmail(merchantName);
}

function updateDemoBadge(customText){
  const box=document.getElementById('demo-mode-badge');
  const txt=document.getElementById('demo-mode-text');
  if(!box||!txt)return;
  if(isDemoMode){
    box.className='demo-banner';
    txt.textContent='Demo Mode — Upload Your CSV or Tap Your Apps Below';
  }else{
    box.className='demo-banner live';
    txt.textContent=customText||'Your Personal Scan · 100% Local in Browser';
  }
}

function emitHookComplete(sourceTag){
  if(typeof window.__postSpeciesEvent!=='function')return;
  const sel=detected.filter(d=>d.selected);
  const yr=sel.reduce((s,d)=>s+d.annual_usd,0);
  const ref='mode='+sourceTag+';count='+sel.length+';yr='+yr.toFixed(2);
  window.__postSpeciesEvent('hook_complete','sub_scan',ref);
}

function saveState(){
  try{
    const csvEl=document.getElementById('csv-input');
    const nameEl=document.getElementById('sub-name');
    const emailEl=document.getElementById('sub-email');
    const merchEmailEl=document.getElementById('sub-merchant-email');
    const jurEl=document.getElementById('sub-jur');
    const state={
      v:1,
      isDemo:!!isDemoMode,
      csvText:isDemoMode?'':(csvEl?csvEl.value:''),
      quickPicked:quickPicked.slice(),
      consumerName:nameEl?nameEl.value:'',
      consumerEmail:emailEl?emailEl.value:'',
      merchantEmail:merchEmailEl?merchEmailEl.value:'',
      jurisdiction:jurEl?jurEl.value:'US_FEDERAL',
      checkedMap:checkedMap,
      merchantEmailMap:merchantEmailMap,
      activeTargetMerchant:activeTargetMerchant,
      savedAt:Date.now()
    };
    localStorage.setItem(STATE_KEY,JSON.stringify(state));
  }catch(_){}
}

function loadSavedState(){
  try{
    const raw=localStorage.getItem(STATE_KEY);
    if(!raw)return null;
    const parsed=JSON.parse(raw);
    return (parsed&&typeof parsed==='object')?parsed:null;
  }catch(_){return null;}
}

// --- RFC-4180 CSV Tokenizer ---
function detectDelimiter(text){
  const lines=String(text||'').replace(/^\uFEFF/,'').split(/\r?\n/);
  for(let i=0;i<lines.length;i++){
    const ln=lines[i].trim();
    if(!ln)continue;
    let inQ=false,cComma=0,cSemi=0,cTab=0;
    for(let j=0;j<ln.length;j++){
      const ch=ln[j];
      if(ch==='"')inQ=!inQ;
      else if(!inQ){
        if(ch===',')cComma++;
        else if(ch===';')cSemi++;
        else if(ch==='\t')cTab++;
      }
    }
    if(cComma>=2)return ',';
    if(cTab>=2&&cTab>cComma)return '\t';
    if(cSemi>=2&&cSemi>cComma)return ';';
    if(cComma>0)return ',';
  }
  return ',';
}

function parseRfc4180(text){
  const src=String(text||'').replace(/^\uFEFF/,'');
  const delim=detectDelimiter(src);
  const rows=[];
  let row=[];
  let field='';
  let inQuotes=false;
  for(let i=0;i<src.length;i++){
    const ch=src[i];
    if(inQuotes){
      if(ch==='"'){
        if(src[i+1]==='"'){field+='"';i++;}
        else{inQuotes=false;}
      }else{
        field+=ch;
      }
    }else{
      if(ch==='"'&&field===''){
        inQuotes=true;
      }else if(ch===delim){
        row.push(field.trim());
        field='';
      }else if(ch==='\r'){
        if(src[i+1]==='\n')i++;
        row.push(field.trim());
        if(row.some(c=>c!==''))rows.push(row);
        row=[];field='';
      }else if(ch==='\n'){
        row.push(field.trim());
        if(row.some(c=>c!==''))rows.push(row);
        row=[];field='';
      }else{
        field+=ch;
      }
    }
  }
  if(field!==''||row.length>0){
    row.push(field.trim());
    if(row.some(c=>c!==''))rows.push(row);
  }
  return rows;
}

const MONTHS={jan:1,feb:2,mar:3,apr:4,may:5,jun:6,jul:7,aug:8,sep:9,sept:9,oct:10,nov:11,dec:12};

function parseDateInfo(raw){
  const s=String(raw||'').trim().replace(/^['"]+|['"]+$/g,'');
  if(!s||s.length<6||s.length>32)return null;
  let y=0,m=0,d=0;
  let mt=s.match(/^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[T\s].*)?$/);
  if(mt){y=+mt[1];m=+mt[2];d=+mt[3];}
  else{
    mt=s.match(/^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})(?:\s.*)?$/);
    if(mt){
      let p1=+mt[1],p2=+mt[2],p3=+mt[3];
      if(p3<100)p3+=p3>=70?1900:2000;
      if(p1>12&&p2<=12){d=p1;m=p2;y=p3;}
      else{m=p1;d=p2;y=p3;}
    }else{
      mt=s.match(/^([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{2,4})$/);
      if(mt&&MONTHS[mt[1].toLowerCase().slice(0,3)]){
        m=MONTHS[mt[1].toLowerCase().slice(0,3)];
        d=+mt[2];y=+mt[3];if(y<100)y+=2000;
      }else{
        mt=s.match(/^(\d{1,2})\s+([A-Za-z]{3,9})\.?,?\s+(\d{2,4})$/);
        if(mt&&MONTHS[mt[2].toLowerCase().slice(0,3)]){
          d=+mt[1];m=MONTHS[mt[2].toLowerCase().slice(0,3)];
          y=+mt[3];if(y<100)y+=2000;
        }
      }
    }
  }
  if(!y||y<1990||y>2100||m<1||m>12||d<1||d>31)return null;
  const ms=Date.UTC(y,m-1,d);
  const chk=new Date(ms);
  if(chk.getUTCFullYear()!==y||chk.getUTCMonth()!==m-1||chk.getUTCDate()!==d)return null;
  const iso=y+'-'+String(m).padStart(2,'0')+'-'+String(d).padStart(2,'0');
  return {ms:ms,iso:iso};
}

function parseAmount(raw){
  let s=String(raw||'').trim();
  if(!s||s==='-'||s==='--'||/^n\/?a$/i.test(s))return null;
  if(/^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$/.test(s)||/^\d{4}-\d{2}-\d{2}$/.test(s))return null;
  let neg=false;
  const paren=s.match(/^\(\s*([^)]+)\s*\)$/);
  if(paren){neg=true;s=paren[1].trim();}
  if(s.endsWith('-')){neg=true;s=s.slice(0,-1).trim();}
  if(s.startsWith('-')){neg=true;s=s.slice(1).trim();}
  else if(s.startsWith('+')){s=s.slice(1).trim();}
  s=s.replace(/[$€£¥,\s]/g,function(ch){return ch===','?',':'';});
  s=s.replace(/\b(USD|EUR|GBP|CAD|AUD)\b/ig,'').trim();
  if(s.startsWith('-')){neg=true;s=s.slice(1).trim();}
  const hasComma=s.indexOf(',')!==-1;
  const hasDot=s.indexOf('.')!==-1;
  if(hasComma&&hasDot){
    if(s.lastIndexOf(',')>s.lastIndexOf('.')){s=s.replace(/\./g,'').replace(',','.');}
    else{s=s.replace(/,/g,'');}
  }else if(hasComma){
    if(/^\d+,\d{2}$/.test(s)){s=s.replace(',','.');}
    else{s=s.replace(/,/g,'');}
  }
  if(!/^\d+(?:\.\d+)?$/.test(s))return null;
  const num=parseFloat(s);
  if(!isFinite(num))return null;
  return neg?-Math.abs(num):num;
}

function normMerchant(raw){
  let s=String(raw||'').toUpperCase();
  s=s.replace(/^(POS\s+DEBIT|ACH\s+DEBIT|RECURRING\s+CARD\s+PURCHASE|RECURRING\s+PAYMENT|DEBIT\s+CARD\s+PURCHASE|CHECKCARD|PURCHASE\s+AUTHORIZED\s+ON\s+\d{1,2}\/\d{1,2}|APLPAY|APPLE\s+PAY|PAYPAL\s*\*|SQ\s*\*|TST\s*\*|SP\s*\*)\s+/g,'');
  s=s.replace(/\*[0-9A-Z]+/g,'');
  s=s.replace(/#[0-9A-Z]+/g,'');
  s=s.replace(/\b\d{3}[-.]?\d{3}[-.]?\d{4}\b/g,'');
  s=s.replace(/\b\d{3,}\b/g,'');
  s=s.replace(/[^A-Z0-9 .\/+\-&']/g,' ');
  s=s.replace(/\s+/g,' ').trim();
  return s.slice(0,40);
}

const IGNORE_DESC_RE=/\b(AUTO[\s-]*PAY(MENT)?|PAYMENT\s*[-–—]?\s*THANK\s*YOU|THANK\s*YOU\s*[-–—]?\s*PAYMENT|ONLINE\s+PAYMENT|MOBILE\s+PAYMENT|CREDIT\s+CARD\s+PAYMENT|CARD\s+PAYMENT|BILL\s+PAY(MENT)?|DIRECT\s+DEP(OSIT)?|PAYROLL|SALARY|ACH\s+CREDIT|TRANSFER|XFER|ZELLE|WIRE\s+TRANSFER|INTERNAL\s+TRANSFER|BEGINNING\s+BALANCE|ENDING\s+BALANCE|PREVIOUS\s+BALANCE|RUNNING\s+BALANCE|OPENING\s+BALANCE|CLOSING\s+BALANCE|BALANCE\s+FORWARD|STATEMENT\s+BALANCE|BALANCE\s+SUMMARY|PAYMENT\s+REFUND|REFUND\s+CREDIT|CASH\s*BACK|CASHBACK|STATEMENT\s+CREDIT|INTEREST\s+PAID|DIVIDEND|CHECK\s+DEPOSIT|MOBILE\s+DEPOSIT|ATM\s+DEPOSIT|BANK\s+DEPOSIT|ACH\s+DEPOSIT)\b/i;
const IGNORE_EXACT_DESC_RE=/^(AUTOPAY|PAYMENT|DEPOSIT|CREDIT|TRANSFER|BALANCE|PAYROLL|REFUND|SUMMARY|WITHDRAWAL)$/i;
const IGNORE_TYPE_EXACT_RE=/^(payment|credit|refund|return|deposit|transfer|payroll|adjustment|interest|dividend|cashback|reward|atm|fee\s*reversal|bill\s*payment)$/i;
const IGNORE_TYPE_PARTIAL_RE=/\b(refund|deposit|transfer|payroll|credit\s+memo|payment\s+received|bank\s+deposit|withdrawal|currency\s+conversion|auto-sweep)\b/i;
const IGNORE_STATUS_RE=/\b(denied|reversed|failed|voided|canceled|cancelled|refunded|declined)\b/i;
const NON_SUB_RETAIL_RE=/\b(STARBUCKS|DUNKIN|PEET'?S|COFFEE|CAFE|ESPRESSO|ROASTERS|BAKERY|RESTAURANT|BISTRO|GRILL|PIZZA|BURGER|TACO|SUSHI|CHIPOTLE|MCDONALD|SWEETGREEN|CHICK-FIL-A|WENDY|SUBWAY|PANERA|GROCERY|SUPERMARKET|TRADER\s+JOE|WHOLE\s+FOODS|SAFEWAY|KROGER|PUBLIX|ALDI|COSTCO|TARGET|WALMART|WALGREENS|CVS|SHELL|CHEVRON|EXXON|MOBIL|BP\b|PARKING|LYFT|UBER(?!\s+ONE)|DOORDASH(?!\s*PASS)|GRUBHUB|INSTACART(?!\+))\b/i;
const SUB_HINT_RE=/\b(PASS|DASHPASS|PLUS|ONE|PRIME|MEMBER(SHIP)?|CLUB|SUB(SCRIPTION)?|PLAN|PRO|CLOUD|TV|MUSIC|NEWS|TIMES|FITNESS|GYM|STORAGE|VPN|AUTO-?RENEW)\b/i;

function detectHeaderSpec(rows){
  const limit=Math.min(rows.length,15);
  for(let r=0;r<limit;r++){
    const cols=rows[r];
    if(!cols||cols.length<3)continue;
    const low=cols.map(c=>String(c||'').toLowerCase().replace(/\s+/g,' ').trim());
    let dateIdx=-1,dateRank=0;
    let merchantIdx=-1,descIdx=-1,descRank=0;
    let amountIdx=-1,amtRank=0;
    let debitIdx=-1,creditIdx=-1;
    let typeIdx=-1,catIdx=-1,statusIdx=-1;

    for(let c=0;c<low.length;c++){
      const h=low[c];
      if(!h)continue;
      if(/^(transaction\s*date|trans\.?\s*date|date)$/.test(h)&&dateRank<3){dateIdx=c;dateRank=3;}
      else if(/^(posting\s*date|posted\s*date|post\s*date|purchase\s*date|activity\s*date|order\s*date|clearing\s*date)$/.test(h)&&dateRank<2){dateIdx=c;dateRank=2;}
      else if(/\bdate\b/.test(h)&&!/update|due|expir/.test(h)&&dateRank<1){dateIdx=c;dateRank=1;}

      if(/^(merchant(\s*name)?)$/.test(h)){merchantIdx=c;}
      if(/^(description|original\s*description|transaction\s*description|appears\s*on\s*your\s*statement\s*as)$/.test(h)&&descRank<3){descIdx=c;descRank=3;}
      else if(/^(payee|name|vendor|narrative)$/.test(h)&&descRank<2){descIdx=c;descRank=2;}
      else if(/^(memo|extended\s*details)$/.test(h)&&descRank<1){descIdx=c;descRank=1;}

      if(/^(debit|outflow|withdrawal|withdrawals|debit\s*amount|amount\s*debited|charge|charges)$/.test(h)){debitIdx=c;}
      if(/^(credit|inflow|deposit|deposits|credit\s*amount|amount\s*credited)$/.test(h)){creditIdx=c;}

      if(!/bal(ance)?|running|fee|tax|tip|check|card\s*no|account|ref|zip/.test(h)){
        if(/^(amount|amount\s*\(usd\)|transaction\s*amount|gross)$/.test(h)&&amtRank<3){amountIdx=c;amtRank=3;}
        else if(/^(net|total|value|usd|amt|price)$/.test(h)&&amtRank<2){amountIdx=c;amtRank=2;}
        else if(/\bamount\b/.test(h)&&amtRank<1){amountIdx=c;amtRank=1;}
      }

      if(/^(type|transaction\s*type|details|entry\s*type|debit\/credit|cr\/dr)$/.test(h)&&typeIdx===-1){typeIdx=c;}
      if(/^(category|spending\s*category)$/.test(h)&&catIdx===-1){catIdx=c;}
      if(/^(status|state)$/.test(h)&&statusIdx===-1){statusIdx=c;}
    }

    const hasDesc=(merchantIdx!==-1||descIdx!==-1);
    const hasAmt=(amountIdx!==-1||debitIdx!==-1);
    if(dateIdx!==-1&&hasDesc&&hasAmt){
      let bankHint='Generic CSV';
      let positiveIsExpense=null;
      const joined=low.join('|');
      if(joined.indexOf('clearing date')!==-1&&joined.indexOf('amount (usd)')!==-1){
        bankHint='Apple Card';positiveIsExpense=true;
      }else if(joined.indexOf('card member')!==-1||joined.indexOf('appears on your statement as')!==-1){
        bankHint='Amex';positiveIsExpense=true;
      }else if(joined.indexOf('card no.')!==-1&&debitIdx!==-1&&creditIdx!==-1){
        bankHint='Capital One';
      }else if(joined.indexOf('gross')!==-1&&joined.indexOf('timezone')!==-1){
        bankHint='PayPal';positiveIsExpense=false;
      }else if(joined.indexOf('running bal')!==-1||joined.indexOf('reference number')!==-1){
        bankHint='Bank of America';positiveIsExpense=false;
      }else if(joined.indexOf('transaction date')!==-1&&joined.indexOf('post date')!==-1&&joined.indexOf('memo')!==-1){
        bankHint='Chase';positiveIsExpense=false;
      }else if(joined.indexOf('status')!==-1&&debitIdx!==-1&&creditIdx!==-1){
        bankHint='Citi';
      }else if(debitIdx!==-1&&creditIdx!==-1){
        bankHint='Multi-Column Bank CSV';
      }
      return {
        headerRow:r,startRow:r+1,dateIdx:dateIdx,merchantIdx:merchantIdx,descIdx:descIdx,
        amountIdx:amountIdx,debitIdx:debitIdx,creditIdx:creditIdx,typeIdx:typeIdx,
        catIdx:catIdx,statusIdx:statusIdx,bankHint:bankHint,positiveIsExpense:positiveIsExpense
      };
    }
  }

  // Headerless CSV fallback (e.g., Wells Fargo: Date,Amount,*,*,Description or simple Date,Desc,Amount)
  const sample=rows.slice(0,Math.min(rows.length,12)).filter(r=>r.length>=3);
  if(!sample.length)return null;
  const maxCols=Math.max.apply(null,sample.map(r=>r.length));
  const dateScores=new Array(maxCols).fill(0);
  const amtScores=new Array(maxCols).fill(0);
  const txtScores=new Array(maxCols).fill(0);
  sample.forEach(r=>{
    for(let c=0;c<r.length;c++){
      const v=r[c];
      if(!v||v==='*')continue;
      if(parseDateInfo(v))dateScores[c]++;
      else if(parseAmount(v)!==null)amtScores[c]++;
      else if(/[A-Za-z]/.test(v))txtScores[c]+=Math.min(v.length,40);
    }
  });
  let dateIdx=-1,bestD=0,amountIdx=-1,bestA=0,descIdx=-1,bestT=0;
  for(let c=0;c<maxCols;c++){
    if(dateScores[c]>bestD){bestD=dateScores[c];dateIdx=c;}
  }
  for(let c=0;c<maxCols;c++){
    if(c===dateIdx)continue;
    if(amtScores[c]>bestA){bestA=amtScores[c];amountIdx=c;}
  }
  for(let c=0;c<maxCols;c++){
    if(c===dateIdx||c===amountIdx)continue;
    if(txtScores[c]>bestT){bestT=txtScores[c];descIdx=c;}
  }
  if(dateIdx===-1||amountIdx===-1||descIdx===-1)return null;
  const isWf=(maxCols>=5&&dateIdx===0&&amountIdx===1&&descIdx>=4);
  return {
    headerRow:-1,startRow:0,dateIdx:dateIdx,merchantIdx:-1,descIdx:descIdx,
    amountIdx:amountIdx,debitIdx:-1,creditIdx:-1,typeIdx:-1,catIdx:-1,statusIdx:-1,
    bankHint:isWf?'Wells Fargo (Headerless)':'Headerless CSV',positiveIsExpense:null
  };
}

function parseBankCsv(text){
  const rows=parseRfc4180(text);
  if(!rows.length)return {txns:[],bankHint:'Empty',rowsScanned:0};
  const spec=detectHeaderSpec(rows);
  if(!spec)return {txns:[],bankHint:'Unrecognized format',rowsScanned:rows.length};

  const candidates=[];
  let posRegular=0,negRegular=0,posNonCharge=0,negNonCharge=0;

  for(let r=spec.startRow;r<rows.length;r++){
    const cols=rows[r];
    if(!cols||cols.length<3)continue;
    const dt=parseDateInfo(cols[spec.dateIdx]);
    if(!dt)continue;

    const mRaw=spec.merchantIdx!==-1?(cols[spec.merchantIdx]||''):'';
    const dRaw=spec.descIdx!==-1?(cols[spec.descIdx]||''):'';
    const rawDesc=(mRaw&&mRaw.length>=2?mRaw:dRaw)||mRaw||dRaw;
    if(!rawDesc)continue;

    const typeVal=spec.typeIdx!==-1?String(cols[spec.typeIdx]||'').trim():'';
    const catVal=spec.catIdx!==-1?String(cols[spec.catIdx]||'').trim():'';
    const statusVal=spec.statusIdx!==-1?String(cols[spec.statusIdx]||'').trim():'';

    if(statusVal&&IGNORE_STATUS_RE.test(statusVal))continue;

    const isIgnoredDesc=IGNORE_DESC_RE.test(rawDesc)||IGNORE_EXACT_DESC_RE.test(rawDesc.trim())||(dRaw&&IGNORE_DESC_RE.test(dRaw));
    const isIgnoredType=(typeVal&&(IGNORE_TYPE_EXACT_RE.test(typeVal)||IGNORE_TYPE_PARTIAL_RE.test(typeVal)))
      ||(catVal&&/^(payment|credit|income|paycheck|transfer|deposit)$/i.test(catVal));

    if(spec.debitIdx!==-1){
      const deb=parseAmount(cols[spec.debitIdx]);
      const cred=spec.creditIdx!==-1?parseAmount(cols[spec.creditIdx]):null;
      if(isIgnoredDesc||isIgnoredType)continue;
      if(deb!==null&&Math.abs(deb)>0){
        const merch=normMerchant(rawDesc);
        if(merch)candidates.push({dateMs:dt.ms,dateIso:dt.iso,merchant:merch,rawDesc:rawDesc,amount:Math.abs(deb),splitMode:true});
      }else if(cred!==null){
        continue;
      }
      continue;
    }

    const signed=parseAmount(cols[spec.amountIdx]);
    if(signed===null||signed===0)continue;

    if(isIgnoredDesc||isIgnoredType){
      if(signed>0)posNonCharge++;else negNonCharge++;
      continue;
    }
    if(signed>0)posRegular++;else negRegular++;
    const merch=normMerchant(rawDesc);
    if(!merch)continue;
    candidates.push({dateMs:dt.ms,dateIso:dt.iso,merchant:merch,rawDesc:rawDesc,signed:signed,splitMode:false});
  }

  let positiveIsExpense=spec.positiveIsExpense;
  if(positiveIsExpense===null&&spec.debitIdx===-1){
    if(negRegular>0&&posRegular>0){
      if(posNonCharge>negNonCharge)positiveIsExpense=false;
      else if(negNonCharge>posNonCharge)positiveIsExpense=true;
      else positiveIsExpense=(posRegular>negRegular);
    }else if(negRegular>0){
      positiveIsExpense=false;
    }else{
      positiveIsExpense=true;
    }
  }

  const txns=[];
  for(let i=0;i<candidates.length;i++){
    const c=candidates[i];
    if(c.splitMode){
      txns.push({dateMs:c.dateMs,dateIso:c.dateIso,merchant:c.merchant,rawDesc:c.rawDesc,amount:c.amount});
    }else{
      if(positiveIsExpense&&c.signed<0)continue;
      if(!positiveIsExpense&&c.signed>0)continue;
      txns.push({dateMs:c.dateMs,dateIso:c.dateIso,merchant:c.merchant,rawDesc:c.rawDesc,amount:Math.abs(c.signed)});
    }
  }
  return {txns:txns,bankHint:spec.bankHint,rowsScanned:Math.max(0,rows.length-spec.startRow)};
}

function classifyCadence(medGap){
  if(medGap>=25&&medGap<=36)return {cadence:'monthly',cyclesPerYear:12,label:'Monthly'};
  if(medGap>=330&&medGap<=395)return {cadence:'annual',cyclesPerYear:1,label:'Annual'};
  if(medGap>=6&&medGap<=8)return {cadence:'weekly',cyclesPerYear:52,label:'Weekly'};
  if(medGap>=12&&medGap<=16)return {cadence:'biweekly',cyclesPerYear:26,label:'Biweekly'};
  if(medGap>=80&&medGap<=100)return {cadence:'quarterly',cyclesPerYear:4,label:'Quarterly'};
  return null;
}

function detectSubscriptionsFromTxns(txns){
  const byM={};
  txns.forEach(t=>{
    if(!byM[t.merchant])byM[t.merchant]=[];
    byM[t.merchant].push(t);
  });
  const out=[];
  Object.keys(byM).forEach(m=>{
    const list=byM[m].slice().sort((a,b)=>a.dateMs-b.dateMs);
    if(list.length<2)return;

    const gaps=[];
    for(let i=1;i<list.length;i++){
      const dDays=Math.round((list[i].dateMs-list[i-1].dateMs)/86400000);
      if(dDays>0)gaps.push(dDays);
    }
    if(!gaps.length)return;

    const sortedGaps=gaps.slice().sort((a,b)=>a-b);
    const medGap=sortedGaps[Math.floor(sortedGaps.length/2)];
    const cad=classifyCadence(medGap);
    if(!cad)return;

    // Require majority of observed gaps to match the detected cadence band
    let matchingGaps=0;
    for(let g=0;g<gaps.length;g++){
      const c2=classifyCadence(gaps[g]);
      if(c2&&c2.cadence===cad.cadence)matchingGaps++;
    }
    if(matchingGaps/gaps.length<0.5)return;

    // Amount consistency guard (reject random coffee/dining/retail visits at wildly different amounts)
    const amts=list.map(x=>x.amount);
    const minAmt=Math.min.apply(null,amts);
    const maxAmt=Math.max.apply(null,amts);
    const ratio=maxAmt/Math.max(minAmt,0.01);
    const sampleDesc=list[list.length-1].rawDesc||m;
    const isRetailNoise=NON_SUB_RETAIL_RE.test(sampleDesc)&&!SUB_HINT_RE.test(sampleDesc);

    if(isRetailNoise){
      if(ratio>1.03)return;
    }else if(list.length===2){
      const firstA=list[0].amount,lastA=list[1].amount;
      if(lastA<firstA*0.95)return;
      if(ratio>1.55)return;
      if(ratio>1.10&&minAmt<7.0)return;
    }else{
      let stablePairs=0;
      for(let i=1;i<amts.length;i++){
        const hi=Math.max(amts[i],amts[i-1]);
        const lo=Math.max(Math.min(amts[i],amts[i-1]),0.01);
        if(hi/lo<=1.06)stablePairs++;
      }
      if(ratio>1.65&&stablePairs/(amts.length-1)<0.5)return;
    }

    const latest=list[list.length-1].amount;
    const first=list[0].amount;
    const total=list.reduce((s,x)=>s+x.amount,0);
    const annualUsd=+(latest*cad.cyclesPerYear).toFixed(2);
    const monthlyUsd=+(annualUsd/12).toFixed(2);
    const hiked=latest>first*1.05;

    out.push({
      merchant:m,
      cadence:cad.cadence,
      cadence_label:cad.label,
      charge_amount:+latest.toFixed(2),
      monthly_usd:monthlyUsd,
      annual_usd:annualUsd,
      charges_count:list.length,
      total_charged_usd:+total.toFixed(2),
      last_date:list[list.length-1].dateIso,
      price_hiked:hiked,
      source:'csv',
      selected:checkedMap[m]!==undefined?!!checkedMap[m]:true
    });
  });
  return out;
}

function rebuildDetected(){
  const merged=[];
  const seen={};
  for(let i=0;i<csvDetected.length;i++){
    const item=Object.assign({},csvDetected[i]);
    item.selected=checkedMap[item.merchant]!==undefined?!!checkedMap[item.merchant]:true;
    merged.push(item);
    seen[item.merchant.toUpperCase()]=true;
  }
  const today=todayIso();
  for(let j=0;j<quickPicked.length;j++){
    const qid=quickPicked[j];
    const preset=QUICK_PICKS.find(p=>p.id===qid);
    if(!preset)continue;
    const already=merged.some(m=>m.merchant.toUpperCase().indexOf(preset.merchant)!==-1);
    if(already)continue;
    const annualUsd=+(preset.monthly_usd*12).toFixed(2);
    merged.push({
      merchant:preset.merchant,
      cadence:'monthly',
      cadence_label:'Monthly',
      charge_amount:preset.monthly_usd,
      monthly_usd:preset.monthly_usd,
      annual_usd:annualUsd,
      charges_count:1,
      total_charged_usd:preset.monthly_usd,
      last_date:today,
      price_hiked:false,
      source:'quick_pick',
      selected:checkedMap[preset.merchant]!==undefined?!!checkedMap[preset.merchant]:true
    });
  }
  merged.sort((a,b)=>b.annual_usd-a.annual_usd);
  detected=merged;
  renderQuickPickerState();
  renderBleedTable();
}

function renderQuickPickerState(){
  document.querySelectorAll('#quick-picker .qp-chip').forEach(btn=>{
    const id=btn.getAttribute('data-qp-id');
    btn.classList.toggle('on',quickPicked.indexOf(id)!==-1);
  });
}

function syncTargetSelector(){
  const selEl=document.getElementById('sub-target-select');
  if(!selEl)return;
  const sel=detected.filter(d=>d.selected);
  selEl.innerHTML='';
  if(!sel.length){
    const opt=document.createElement('option');
    opt.value='';
    opt.textContent='No subscriptions selected';
    selEl.appendChild(opt);
    return;
  }
  let foundActive=false;
  for(let i=0;i<detected.length;i++){
    const d=detected[i];
    if(!d.selected)continue;
    const opt=document.createElement('option');
    opt.value=String(i);
    opt.textContent=d.merchant+' ($'+d.annual_usd.toFixed(2)+'/yr)';
    if(d.merchant===activeTargetMerchant){opt.selected=true;foundActive=true;}
    selEl.appendChild(opt);
  }
  if(!foundActive&&selEl.options.length>0){
    selEl.selectedIndex=0;
    const firstIdx=parseInt(selEl.value,10);
    if(!isNaN(firstIdx)&&detected[firstIdx]){
      activeTargetMerchant=detected[firstIdx].merchant;
    }
  }
  syncMerchantEmailFieldForActive();
}

function syncMerchantEmailFieldForActive(){
  const inp=document.getElementById('sub-merchant-email');
  if(!inp||!activeTargetMerchant)return;
  const savedOrDir=getMerchantEmail(activeTargetMerchant);
  if(savedOrDir){
    inp.value=savedOrDir;
  }else if(inp.getAttribute('data-autofilled')==='1'){
    inp.value='';
  }
  inp.setAttribute('data-autofilled',savedOrDir&&!merchantEmailMap[activeTargetMerchant]?'1':'0');
}

function renderBleedTable(){
  const tb=document.getElementById('bleed-rows');
  const sel=detected.filter(d=>d.selected);
  const yr=sel.reduce((s,d)=>s+d.annual_usd,0);
  const mo=yr/12;
  const fv5=COMP_RATE>0?yr*((Math.pow(1+COMP_RATE,5)-1)/COMP_RATE):yr*5;
  const fv10=COMP_RATE>0?yr*((Math.pow(1+COMP_RATE,10)-1)/COMP_RATE):yr*10;

  document.getElementById('kpi-mo').textContent='$'+mo.toFixed(2);
  document.getElementById('kpi-yr').textContent='$'+yr.toFixed(2);
  document.getElementById('kpi-5yr').textContent='$'+Math.round(fv5).toLocaleString();
  const k10=document.getElementById('kpi-10yr');
  if(k10)k10.textContent='$'+Math.round(fv10).toLocaleString();

  const roiBox=document.getElementById('sub-roi-cta');
  const roiCopy=document.getElementById('sub-roi-copy');
  if(roiBox){
    if(!unlocked&&yr>0){
      roiBox.style.display='block';
      if(roiCopy){
        const mult=Math.max(1,Math.round(yr/4));
        roiCopy.textContent='Stop losing $'+yr.toFixed(2)+'/yr ('+mult+'x return on a $4 one-time kit) — unlock & send formal FTC/CFPB/EU cancellation letters now:';
      }
    }else{
      roiBox.style.display='none';
    }
  }

  const infoEl=document.getElementById('csv-parse-info');
  if(infoEl)infoEl.textContent=lastParseMeta;

  if(!detected.length){
    tb.innerHTML='<tr><td colspan="6" class="mut">Tap your apps above or upload 2+ billing cycles of CSV transactions to spot recurring waste.</td></tr>';
    syncTargetSelector();
    renderRedactedPreview();
    return;
  }

  tb.innerHTML=detected.map((d,i)=>{
    const em=getMerchantEmail(d.merchant);
    const flags=[];
    if(d.price_hiked)flags.push('<span class="pill" style="background:#FEF3C7;color:#B45309">Price Hike</span>');
    if(d.source==='quick_pick')flags.push('<span class="cad-tag">Quick Pick</span>');
    else flags.push('<span class="cad-tag">'+escHtml(d.cadence_label||'Monthly')+'</span>');
    const sentBadge=sentMap[d.merchant]?'<span class="sent-tag">Sent</span>':'';
    const subLine=d.source==='quick_pick'
      ?'1-tap estimate'+(em?' · '+escHtml(em):'')
      :escHtml(d.charges_count)+' charges · last '+escHtml(d.last_date)+(em?' · '+escHtml(em):'');
    return '<tr>'
      +'<td><input type="checkbox" '+(d.selected?'checked':'')+' onchange="window.__toggleSub('+i+',this.checked)"></td>'
      +'<td><strong>'+escHtml(d.merchant)+'</strong>'+sentBadge+'<div class="mut">'+subLine+'</div></td>'
      +'<td>$'+escHtml(d.monthly_usd.toFixed(2))+'</td>'
      +'<td><strong>$'+escHtml(d.annual_usd.toFixed(2))+'</strong></td>'
      +'<td>'+flags.join(' ')+'</td>'
      +'<td><div class="row-acts">'
      +'<button type="button" class="btn xs" onclick="window.__sendStatutoryEmail(\'email\','+i+')">Send</button>'
      +'<button type="button" class="btn sec xs" onclick="window.__sendStatutoryEmail(\'pdf\','+i+')">PDF</button>'
      +'<button type="button" class="btn sec xs" onclick="window.__sendStatutoryEmail(\'eml\','+i+')">EML</button>'
      +'</div></td></tr>';
  }).join('');

  syncTargetSelector();
  renderRedactedPreview();
}

function renderRedactedPreview(){
  const box=document.getElementById('letter-preview');
  if(!box)return;
  if(unlocked&&unlockedText){box.textContent=unlockedText;return;}
  const sel=detected.filter(d=>d.selected);
  if(!sel.length){
    box.textContent='Tap your apps or select at least one subscription to draft statutory refund notices.';
    return;
  }
  const tot=sel.reduce((s,d)=>s+d.total_charged_usd,0);
  const top=sel.find(d=>d.merchant===activeTargetMerchant)||sel[0];
  box.textContent='[FREE PREVIEW — '+sel.length+' STATUTORY DEMAND LETTERS READY · $'+tot.toFixed(2)+' CLAIMABLE]\n\n'
    +'To: Billing & Legal Compliance Department, '+top.merchant+'\n'
    +'Subject: STATUTORY NOTICE OF IMMEDIATE CANCELLATION & REFUND DEMAND ($'+top.total_charged_usd.toFixed(2)+')\n\n'
    +'Pursuant to FTC ROSCA (15 U.S.C. § 8403) & CFPB Regulation E (12 C.F.R. § 1005.10)...\n'
    +'[UNLOCK $9 KIT FOR DIRECT LEGAL EMAIL DISPATCH + PRINTABLE .PDF, READY .EML & ALL-LETTERS .TXT BUNDLE]';
}

window.__analyzeCsv=function(isUserAction){
  const raw=(document.getElementById('csv-input')||{}).value||'';
  if(isUserAction){
    isDemoMode=false;
    updateDemoBadge('Your Personal Scan · 100% Local in Browser');
  }
  const parsed=parseBankCsv(raw);
  csvDetected=detectSubscriptionsFromTxns(parsed.txns);
  lastParseMeta=raw.trim()
    ?(parsed.bankHint+' · '+parsed.rowsScanned+' rows · '+csvDetected.length+' recurring')
    :'';
  unlockedText='';
  rebuildDetected();
  saveState();
  if(isUserAction){
    emitHookComplete('csv_scan');
  }
};

window.__toggleQuickPick=function(id){
  if(isDemoMode){
    isDemoMode=false;
    csvDetected=[];
    const inp=document.getElementById('csv-input');
    if(inp)inp.value='';
    lastParseMeta='';
  }
  const idx=quickPicked.indexOf(id);
  if(idx===-1){quickPicked.push(id);}
  else{quickPicked.splice(idx,1);}
  unlockedText='';
  updateDemoBadge(quickPicked.length
    ?('Your Personal Scan · '+quickPicked.length+' App'+(quickPicked.length===1?'':'s')+' Picked')
    :'Your Personal Scan · Tap Apps or Drop CSV');
  rebuildDetected();
  saveState();
  emitHookComplete('quick_pick');
};

window.__clearQuickPicks=function(){
  quickPicked=[];
  unlockedText='';
  if(!csvDetected.length){
    updateDemoBadge('Tap Your Apps or Drop a Bank CSV Above');
  }
  rebuildDetected();
  saveState();
};

window.__toggleSub=function(i,checked){
  if(detected[i]){
    detected[i].selected=!!checked;
    checkedMap[detected[i].merchant]=!!checked;
    unlockedText='';
    renderBleedTable();
    saveState();
  }
};

function sanitizeFilenameSlug(name){
  return String(name||'subscription').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-+|-+$/g,'').slice(0,32)||'subscription';
}

function resolveTargetSubscription(rowIdx){
  if(typeof rowIdx==='number'&&detected[rowIdx])return detected[rowIdx];
  const selEl=document.getElementById('sub-target-select');
  if(selEl&&selEl.value!==''){
    const idx=parseInt(selEl.value,10);
    if(!isNaN(idx)&&detected[idx])return detected[idx];
  }
  const sel=detected.filter(d=>d.selected);
  return sel.length?sel[0]:null;
}

window.__generateOrUnlockLetters=async function(){
  const sel=detected.filter(d=>d.selected);
  if(!sel.length){
    document.getElementById('sub-msg').textContent='Tap your apps or run a scan and select at least 1 subscription first.';
    return false;
  }
  saveState();
  const u=window.__getSpeciesUnlock();
  if(!u||!u.unlock_token){window.__openCheckout(9);return false;}
  document.getElementById('sub-msg').textContent='Generating verified statutory refund & cancellation kit...';
  try{
    const r=await fetch('/api/species/sub-bleed/letters',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({
        unlock_token:u.unlock_token,
        consumer_name:document.getElementById('sub-name').value,
        consumer_email:document.getElementById('sub-email').value,
        jurisdiction:document.getElementById('sub-jur').value,
        subscriptions:sel
      })
    });
    const d=await r.json();
    if(d.ok&&d.letters){
      unlocked=true;
      unlockedText=d.letters.map(l=>l.body).join('\n'+'='.repeat(64)+'\n\n');
      document.getElementById('letter-preview').textContent=unlockedText;
      document.getElementById('sub-msg').textContent='Generated '+d.letters.length+' statutory demand letters! Send any row directly or download PDF, EML, or full .TXT bundle.';
      return true;
    }
    document.getElementById('sub-msg').textContent='Error: '+(d.error||'unlock_required');
    return false;
  }catch(e){
    document.getElementById('sub-msg').textContent='Error: '+e;
    return false;
  }
};

window.__sendStatutoryEmail=async function(mode,rowIdx){
  const target=resolveTargetSubscription(rowIdx);
  if(!target){
    document.getElementById('sub-msg').textContent='Select at least 1 subscription first.';
    return;
  }
  activeTargetMerchant=target.merchant;
  const selEl=document.getElementById('sub-target-select');
  if(selEl&&typeof rowIdx==='number'){
    selEl.value=String(rowIdx);
  }

  let recEmail='';
  const emailInp=document.getElementById('sub-merchant-email');
  if(typeof rowIdx==='number'){
    recEmail=(merchantEmailMap[target.merchant]||lookupDirectoryEmail(target.merchant)||'').trim();
    if(recEmail&&emailInp){
      emailInp.value=recEmail;
      emailInp.setAttribute('data-autofilled',merchantEmailMap[target.merchant]?'0':'1');
    }else if(emailInp){
      const curVal=(emailInp.value||'').trim();
      const isAuto=emailInp.getAttribute('data-autofilled')==='1';
      if(curVal&&!isAuto&&!Object.values(merchantEmailMap).includes(curVal)){recEmail=curVal;}
    }
  }else{
    recEmail=((emailInp&&emailInp.value)||merchantEmailMap[target.merchant]||lookupDirectoryEmail(target.merchant)||'').trim();
  }

  saveState();
  const u=window.__getSpeciesUnlock();
  if(!u||!u.unlock_token){window.__openCheckout(9);return;}

  const isDirectSend=(mode!=='pdf'&&mode!=='eml');
  const apiMode=isDirectSend?'email':mode;
  if(isDirectSend&&!recEmail){
    if(emailInp)emailInp.focus();
    document.getElementById('sub-msg').textContent='Pick a billing email from the directory or enter one for '+target.merchant+' before sending.';
    return;
  }

  document.getElementById('sub-msg').textContent=isDirectSend
    ?('Sending statutory notice for '+target.merchant+' to '+recEmail+'...')
    :('Building formal '+mode.toUpperCase()+' statutory notice for '+target.merchant+'...');

  try{
    const r=await fetch('/api/species/sub-bleed/send-letter',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({
        unlock_token:u.unlock_token,
        delivery_mode:apiMode,
        recipient_email:recEmail,
        consumer_name:document.getElementById('sub-name').value,
        consumer_email:document.getElementById('sub-email').value,
        jurisdiction:document.getElementById('sub-jur').value,
        subscription:target
      })
    });
    const d=await r.json();
    if(d.letter&&d.letter.body){
      unlocked=true;
      unlockedText=d.letter.body;
      document.getElementById('letter-preview').textContent=d.letter.body;
    }
    const slug=sanitizeFilenameSlug(target.merchant);
    if(mode==='pdf'&&d.pdf_base64){
      const bin=atob(d.pdf_base64);
      const arr=new Uint8Array(bin.length);
      for(let i=0;i<bin.length;i++)arr[i]=bin.charCodeAt(i);
      const blob=new Blob([arr],{type:'application/pdf'});
      const a=document.createElement('a');
      a.href=URL.createObjectURL(blob);
      a.download='statutory-refund-'+slug+'.pdf';
      a.click();
      document.getElementById('sub-msg').textContent='Downloaded printable PDF notice for '+target.merchant+' ('+(d.pdf_bytes_len||0)+' bytes).';
      return;
    }
    if(mode==='eml'&&d.eml_content){
      const blob=new Blob([d.eml_content],{type:'message/rfc822'});
      const a=document.createElement('a');
      a.href=URL.createObjectURL(blob);
      a.download='statutory-refund-'+slug+'.eml';
      a.click();
      document.getElementById('sub-msg').textContent='Downloaded ready-to-send .EML file for '+target.merchant+'.';
      return;
    }
    if(d.ok&&d.dispatched){
      sentMap[target.merchant]=true;
      renderBleedTable();
      const rc=d.dispatch_receipt||{};
      const rem=(typeof d.dispatches_remaining==='number'&&typeof d.dispatch_cap==='number')
        ?(' · '+d.dispatches_remaining+' of '+d.dispatch_cap+' sends remaining')
        :'';
      document.getElementById('sub-msg').textContent='SENT LIVE for '+target.merchant+' to '+recEmail+' (Ref: '+(rc.message_id||'confirmed')+')'+rem+'!';
    }else{
      document.getElementById('sub-msg').textContent='Delivery error: '+(d.error||(d.dispatch_receipt&&d.dispatch_receipt.error)||'failed')+' — use Printable .PDF or Ready .EML fallback.';
    }
  }catch(e){
    document.getElementById('sub-msg').textContent='Error: '+e;
  }
};

window.__copyLetters=async function(){
  saveState();
  const u=window.__getSpeciesUnlock();
  if(!u||!u.unlock_token){window.__openCheckout(9);return;}
  if(!unlockedText){
    const ok=await window.__generateOrUnlockLetters();
    if(!ok)return;
  }
  if(navigator.clipboard)navigator.clipboard.writeText(unlockedText);
  document.getElementById('sub-msg').textContent='Copied full statutory letters to clipboard.';
};

window.__downloadLettersTxt=async function(){
  saveState();
  const u=window.__getSpeciesUnlock();
  if(!u||!u.unlock_token){window.__openCheckout(9);return;}
  const ok=await window.__generateOrUnlockLetters();
  if(!ok||!unlockedText)return;
  const blob=new Blob([unlockedText],{type:'text/plain;charset=utf-8'});
  const a=document.createElement('a');
  a.href=URL.createObjectURL(blob);
  a.download='statutory-refund-letters-bundle.txt';
  a.click();
  document.getElementById('sub-msg').textContent='Downloaded full statutory refund letters bundle (.txt).';
};

window.__loadSampleCsv=function(){
  isDemoMode=true;
  quickPicked=[];
  checkedMap={};
  const inp=document.getElementById('csv-input');
  if(inp)inp.value=SAMPLE_CSV;
  updateDemoBadge();
  const parsed=parseBankCsv(SAMPLE_CSV);
  csvDetected=detectSubscriptionsFromTxns(parsed.txns);
  lastParseMeta='Sample Statement · 6 recurring subscriptions';
  unlockedText='';
  rebuildDetected();
};

window.__shareBleed=function(channel){
  const sel=detected.filter(d=>d.selected);
  const yr=sel.reduce((s,d)=>s+d.annual_usd,0);
  const cnt=sel.length;
  const msg='I just found $'+yr.toFixed(2)+'/yr in hidden recurring subscriptions ('+cnt+' charges) in 3 seconds using a 100% browser-local scanner (0 server upload):';
  window.__shareViral(channel,msg,'sub-share-status');
};

window.__onSpeciesUnlocked=function(rec){
  unlocked=true;
  const roiBox=document.getElementById('sub-roi-cta');
  if(roiBox)roiBox.style.display='none';
  const b=document.getElementById('btn-unlock-letters');
  if(b)b.textContent='Generate All Legal Letters';
  const tier=rec&&rec.tier_usd?Number(rec.tier_usd):4;
  const cap=tier>=49?100:(tier>=19?30:(tier>=9?10:3));
  const msgEl=document.getElementById('sub-msg');
  if(msgEl&&!msgEl.textContent){
    msgEl.textContent='Unlocked ($'+tier+' tier · '+cap+' direct email sends + unlimited PDF/EML/TXT downloads).';
  }
  if(detected.length)window.__generateOrUnlockLetters();
};

window.__beforeCheckoutRedirect=saveState;
// Wrap checkout helpers so user state is ALWAYS persisted before leaving for checkout
if(typeof window.__openCheckout==='function'){
  const _origOpen=window.__openCheckout;
  window.__openCheckout=function(usd){saveState();return _origOpen(usd);};
}
if(typeof window.__launchCreemCheckout==='function'){
  const _origLaunch=window.__launchCreemCheckout;
  window.__launchCreemCheckout=function(){saveState();return _origLaunch();};
}

// File upload + Drag-and-Drop wiring
function handleCsvFile(file){
  if(!file)return;
  const rd=new FileReader();
  rd.onload=function(e){
    const inp=document.getElementById('csv-input');
    if(inp)inp.value=String((e&&e.target&&e.target.result)||'');
    isDemoMode=false;
    updateDemoBadge('Uploaded: '+file.name+' · 100% Local in Browser');
    window.__analyzeCsv(true);
  };
  rd.readAsText(file);
}

const fileInput=document.getElementById('csv-file');
if(fileInput){
  fileInput.addEventListener('change',function(ev){
    const f=ev.target.files&&ev.target.files[0];
    if(f)handleCsvFile(f);
  });
}

const dropzone=document.getElementById('csv-dropzone');
if(dropzone){
  dropzone.addEventListener('dragover',function(ev){
    ev.preventDefault();
    ev.stopPropagation();
    dropzone.classList.add('drag-over');
  });
  dropzone.addEventListener('dragleave',function(ev){
    ev.preventDefault();
    dropzone.classList.remove('drag-over');
  });
  dropzone.addEventListener('drop',function(ev){
    ev.preventDefault();
    ev.stopPropagation();
    dropzone.classList.remove('drag-over');
    const f=ev.dataTransfer&&ev.dataTransfer.files&&ev.dataTransfer.files[0];
    if(f)handleCsvFile(f);
  });
}

// Form input persistence & directory wiring
['sub-name','sub-email','sub-jur'].forEach(function(id){
  const el=document.getElementById(id);
  if(el){
    el.addEventListener('input',saveState);
    el.addEventListener('change',saveState);
  }
});

const csvTextarea=document.getElementById('csv-input');
if(csvTextarea){
  csvTextarea.addEventListener('input',function(){
    if(csvTextarea.value!==SAMPLE_CSV){
      isDemoMode=false;
      updateDemoBadge('Your Personal Scan · Click Scan Below');
    }
    saveState();
  });
}

const merchEmailEl=document.getElementById('sub-merchant-email');
if(merchEmailEl){
  merchEmailEl.addEventListener('input',function(){
    merchEmailEl.setAttribute('data-autofilled','0');
    if(activeTargetMerchant){
      merchantEmailMap[activeTargetMerchant]=merchEmailEl.value.trim();
    }
    saveState();
  });
}

const dirEl=document.getElementById('sub-merchant-dir');
if(dirEl){
  dirEl.addEventListener('change',function(){
    const val=dirEl.value;
    if(val&&merchEmailEl){
      merchEmailEl.value=val;
      merchEmailEl.setAttribute('data-autofilled','0');
      if(activeTargetMerchant){
        merchantEmailMap[activeTargetMerchant]=val;
      }
      renderBleedTable();
      saveState();
    }
  });
}

const targetSelEl=document.getElementById('sub-target-select');
if(targetSelEl){
  targetSelEl.addEventListener('change',function(){
    const idx=parseInt(targetSelEl.value,10);
    if(!isNaN(idx)&&detected[idx]){
      activeTargetMerchant=detected[idx].merchant;
      syncMerchantEmailFieldForActive();
      renderRedactedPreview();
      saveState();
    }
  });
}

window.addEventListener('pagehide',function(){if(!isDemoMode)saveState();});

// Restore user state FIRST on load / checkout return; only load demo sample if no saved scan AND not returning from checkout
(function initApp(){
  const params=new URLSearchParams(window.location.search);
  const isCheckoutReturn=!!(params.get('checkout_status')||params.get('order_id'));
  const saved=loadSavedState();

  if(saved){
    const nameEl=document.getElementById('sub-name');
    const emailEl=document.getElementById('sub-email');
    const jurEl=document.getElementById('sub-jur');
    if(nameEl&&typeof saved.consumerName==='string'&&saved.consumerName)nameEl.value=saved.consumerName;
    if(emailEl&&typeof saved.consumerEmail==='string')emailEl.value=saved.consumerEmail;
    if(jurEl&&typeof saved.jurisdiction==='string'&&saved.jurisdiction)jurEl.value=saved.jurisdiction;
    if(saved.checkedMap&&typeof saved.checkedMap==='object')checkedMap=saved.checkedMap;
    if(saved.merchantEmailMap&&typeof saved.merchantEmailMap==='object')merchantEmailMap=saved.merchantEmailMap;
    if(typeof saved.activeTargetMerchant==='string')activeTargetMerchant=saved.activeTargetMerchant;
    if(merchEmailEl&&typeof saved.merchantEmail==='string'&&saved.merchantEmail){
      merchEmailEl.value=saved.merchantEmail;
      merchEmailEl.setAttribute('data-autofilled','0');
    }
    const hasSavedCsv=!!(saved.csvText&&String(saved.csvText).trim());
    const hasSavedPicks=Array.isArray(saved.quickPicked)&&saved.quickPicked.length>0;
    if(!saved.isDemo&&(hasSavedCsv||hasSavedPicks)){
      isDemoMode=false;
      quickPicked=hasSavedPicks?saved.quickPicked.slice():[];
      if(hasSavedCsv&&csvTextarea){
        csvTextarea.value=saved.csvText;
        const parsed=parseBankCsv(saved.csvText);
        csvDetected=detectSubscriptionsFromTxns(parsed.txns);
        lastParseMeta=parsed.bankHint+' · '+parsed.rowsScanned+' rows · '+csvDetected.length+' recurring';
      }else{
        csvDetected=[];
      }
      updateDemoBadge(isCheckoutReturn
        ?'Welcome Back — Your Saved Scan Is Restored'
        :'Restored Your Personal Scan · 100% Local');
      rebuildDetected();
      return;
    }
  }

  if(isCheckoutReturn){
    isDemoMode=false;
    csvDetected=[];
    quickPicked=[];
    updateDemoBadge('Checkout Return — Tap Your Subscriptions or Drop Your CSV Below');
    rebuildDetected();
    return;
  }

  window.__loadSampleCsv();
})();
})();"""

    app_script = (
        app_script_template
        .replace("__COMP_RATE__", json.dumps(comp_rate))
        .replace("__QUICK_PICKS__", json.dumps(list(QUICK_PICK_SUBSCRIPTIONS)))
        .replace("__MERCHANT_DIR__", json.dumps(list(MERCHANT_EMAIL_DIRECTORY)))
    )

    return render_app_shell(
        slug="sub-bleed-killer",
        title="Sub-Bleed Killer — Hidden Subscription Scanner & Live Refund Dispatch",
        badge="100% On-Device Privacy · Direct Statutory Refund Dispatch",
        headline="Find Hidden Subscriptions in 3 Seconds & Fire Statutory Refund Notices",
        lead="Tap your subscriptions or drop any bank/card CSV right in your browser (0 server upload) to expose quiet price hikes and 10-year waste. Unlock $9 direct legal email dispatch + printable PDF/EML FTC ROSCA, CFPB Reg E, California ARL & EU 2011/83/EU refund notices.",
        body_html=body_html,
        tiers=(
            (4, "Quick Kill Kit", "All US/CA/EU letters + 3 direct email sends + unlimited PDF/EML"),
            (9, "Full Refund Kit", "All letters + PDF/EML + 10 direct email sends"),
            (19, "Household Pack", "Multi-statement kit + 30 direct email sends (one-time)"),
        ),
        app_script=app_script,
        lang=lang,
        extra_head=extra_head,
    )
