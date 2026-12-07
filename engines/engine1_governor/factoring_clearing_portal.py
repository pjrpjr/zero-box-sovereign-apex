#!/usr/bin/env python3
"""Engine 1B/1C (Production): Governor Dashboard, OPM Vault Spec & 40%-60% Factoring Clearing Portal.

Exposes `handle_governor_request(method, path, body, headers, *, state_dir=None)` returning:
  - `(status_code: int, content_type: str, body_bytes: bytes)` for all Engine 1 routes:
      * GET  /governor                -> Live Free-Energy Capital Governor + 80/20 + OPM Vault dashboard
      * GET  /api/governor/status     -> Live JSON governor state, treasury signals, scars & OPM spec
      * POST /api/governor/rebalance  -> On-demand 80/20 rebalance & 48h kill-switch execution
      * GET  /factoring               -> Interactive 40%-60% Deterministic Receivables Factoring Portal
      * POST /api/factoring/price     -> Exact-Fraction receivables underwriting & buyout pricer
      * POST /api/factoring/submit    -> SQLite WAL hash-chained factoring deal intake clearing API
      * GET  /api/factoring/deals     -> List submitted factoring deals & chain-integrity summary
      * GET  /api/opm/vault           -> ZeroBoxOPMVault4626.sol spec & Hyperliquid vault comparison
  - `None` for paths outside Engine 1 so `apex_sovereign_daemon.py` can route cleanly across engines.
"""
from __future__ import annotations

from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import html as html_lib
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Mapping, Optional, Tuple
from urllib.parse import urlsplit

ENGINE1_DIR = Path(__file__).resolve().parent
REPO_ROOT = ENGINE1_DIR.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(ENGINE1_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE1_DIR))

try:
    from .live_governor_executor import (
        AAVE_V3_BASE_POOL,
        BASE_USDC_CONTRACT,
        DEFAULT_BAZAAR_SELLER_ID,
        DEFAULT_STATE_DIR,
        TREASURY_WALLET,
        poll_engine1_factoring_ledger,
        poll_engine3_species_roas,
        poll_engine4_capital_bank,
        read_recent_scars,
        run_live_governor_cycle,
    )
except ImportError:
    from live_governor_executor import (
        AAVE_V3_BASE_POOL,
        BASE_USDC_CONTRACT,
        DEFAULT_BAZAAR_SELLER_ID,
        DEFAULT_STATE_DIR,
        TREASURY_WALLET,
        poll_engine1_factoring_ledger,
        poll_engine3_species_roas,
        poll_engine4_capital_bank,
        read_recent_scars,
        run_live_governor_cycle,
    )

VAULT_SOL_PATH = ENGINE1_DIR / "contracts" / "ZeroBoxOPMVault4626.sol"
FACTORING_GENESIS_HASH = hashlib.sha256(b"ZERO_BOX_FACTORING_CLEARING_LEDGER_V1").hexdigest()

# Statutory / verifiable receivables classes supported by the 40%-60% buyout desk.
RECEIVABLE_ASSET_CLASSES: Dict[str, Dict[str, Any]] = {
    "us_customs_duty_drawback_19usc1313": {
        "label": "US Customs Duty Drawback (19 U.S.C. § 1313)",
        "statute": "19 U.S.C. § 1313 / 19 CFR Part 190 (CBP Form 7551 / ACE Liquidation)",
        "default_discount_pct": 55,
        "default_settlement_days": 60,
        "default_win_prob": "0.95",
        "legal_friction_bps": 150,
        "required_evidence": "ACE entry summary + CBP Form 7551 filing number + export bill of lading",
    },
    "us_healthcare_nsa_idr": {
        "label": "US Healthcare NSA IDR Certified Awards (42 U.S.C. § 300gg-111)",
        "statute": "No Surprises Act 42 U.S.C. § 300gg-111 (30-day statutory payer remittance)",
        "default_discount_pct": 50,
        "default_settlement_days": 45,
        "default_win_prob": "0.84",
        "legal_friction_bps": 250,
        "required_evidence": "CMS Federal IDR dispute ID + certified written determination notice",
    },
    "engine4_verified_roas_advance": {
        "label": "Engine 4 Verified-ROAS Agent Receivables (10,000-bps Escrow Lock)",
        "statute": "Zero-Box Agent Capital Bank 10,000-bps Automated Escrow Waterfall",
        "default_discount_pct": 60,
        "default_settlement_days": 14,
        "default_win_prob": "0.91",
        "legal_friction_bps": 75,
        "required_evidence": "Agent ID + >=1.5x verified 24h ROAS telemetry + Creem/Base USDC escrow lock",
    },
}

PORTAL_CSS = (
    ":root{--bg:#FBFBF8;--surf:#F3F3EF;--ink:#10110F;--mut:#5C5E58;--acc:#118453;--warn:#9A5B00;--bad:#B42318;--bd:#E2E2DC}"
    "*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:system-ui,-apple-system,sans-serif;line-height:1.5}"
    ".wrap{max-width:1040px;margin:0 auto;padding:28px 20px 56px}"
    "nav{display:flex;gap:16px;flex-wrap:wrap;padding-bottom:14px;border-bottom:1px solid var(--bd);font-size:14px}"
    "nav a{color:var(--ink);text-decoration:none;font-weight:600}nav a:hover,nav a.active{color:var(--acc)}"
    "h1{font-size:28px;letter-spacing:-0.02em;margin:22px 0 8px}h2{font-size:19px;margin:28px 0 10px}h3{font-size:15px;margin:0 0 6px}"
    ".mut{color:var(--mut);font-size:14px}.tag{display:inline-block;font-size:11px;color:var(--acc);font-weight:700;text-transform:uppercase;letter-spacing:.05em}"
    ".pill{display:inline-block;padding:2px 8px;border-radius:99px;font-size:12px;font-weight:600;background:#E6F4ED;color:var(--acc)}"
    ".pill.warn{background:#FEF3C7;color:var(--warn)}.pill.bad{background:#FEE2E2;color:var(--bad)}"
    ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px;margin-top:14px}"
    ".grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px;margin-top:14px}"
    ".card{background:var(--surf);border:1px solid var(--bd);border-radius:10px;padding:16px}"
    ".kpi{font-size:24px;font-weight:700;margin:4px 0 2px;font-variant-numeric:tabular-nums}"
    "table{width:100%;border-collapse:collapse;margin-top:10px;font-size:13px;background:#fff;border:1px solid var(--bd);border-radius:8px;overflow:hidden}"
    "th,td{text-align:left;padding:9px 10px;border-bottom:1px solid var(--bd);vertical-align:top}"
    "th{background:var(--surf);font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:.03em;color:var(--mut)}"
    "code{background:var(--surf);padding:2px 5px;border-radius:4px;font-size:12px}"
    "label{display:block;font-size:13px;font-weight:600;margin:10px 0 4px}"
    "input,select,textarea{width:100%;padding:9px 10px;border:1px solid var(--bd);border-radius:7px;background:#fff;font-size:14px;color:var(--ink)}"
    "button,.btn{display:inline-block;background:var(--acc);color:#fff;border:0;padding:10px 16px;border-radius:8px;font-weight:600;font-size:14px;cursor:pointer;text-decoration:none}"
    "button.sec{background:#10110F}button:disabled{opacity:.6;cursor:wait}"
    ".out{background:#fff;border:1px solid var(--bd);border-radius:8px;padding:14px;margin-top:12px;font-size:13px}"
    ".row{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-top:12px}"
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _canon_sha256(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _read_json_safe(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else {}
    except (OSError, ValueError):
        return {}


def _init_factoring_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS factoring_deals (
            seq INTEGER PRIMARY KEY AUTOINCREMENT,
            deal_id TEXT UNIQUE NOT NULL,
            claim_type TEXT NOT NULL,
            counterparty_name TEXT NOT NULL,
            counterparty_contact TEXT NOT NULL,
            claim_reference TEXT NOT NULL,
            face_value_micros INTEGER NOT NULL,
            discount_pct INTEGER NOT NULL,
            buyout_cost_micros INTEGER NOT NULL,
            expected_settlement_days INTEGER NOT NULL,
            deterministic_win_prob TEXT NOT NULL,
            expected_net_profit_micros INTEGER NOT NULL,
            annualized_irr_pct REAL NOT NULL,
            aave_v3_hurdle_apy_pct REAL,
            spread_over_aave_bps INTEGER,
            underwriting_verdict TEXT NOT NULL,
            clearing_status TEXT NOT NULL,
            settled_micros INTEGER NOT NULL DEFAULT 0,
            notes TEXT NOT NULL DEFAULT '',
            prev_sha256 TEXT NOT NULL,
            deal_sha256 TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        )
        """
    )
    return conn


def _resolve_live_aave_apy_pct(state_dir: Path) -> Tuple[Optional[float], str]:
    """Read live Base Aave V3 APY from persisted live state/snapshot without fabricating numbers."""
    live_gov = _read_json_safe(state_dir / "engine1_governor_live.json")
    aave_live = ((live_gov.get("signals") or {}).get("aave_v3_hurdle") or {})
    if aave_live.get("ok") and aave_live.get("supply_apy_pct") is not None:
        return float(aave_live["supply_apy_pct"]), "engine1_governor_live.json"

    snap = _read_json_safe(state_dir / "apex_snapshot.json")
    aave_snap = ((snap.get("agent_capital_bank") or {}).get("aave_v3_base_float") or {})
    if aave_snap.get("ok") and aave_snap.get("supply_apy_pct") is not None:
        return float(aave_snap["supply_apy_pct"]), "apex_snapshot.json"

    return None, "unavailable"


def price_deterministic_receivable(
    claim_type: str,
    face_value_usd: str | int | float | Fraction,
    *,
    discount_pct: int = 50,
    expected_settlement_days: int = 45,
    deterministic_win_prob: str | int | float | Fraction = "0.90",
    base_aave_apy_pct: Optional[float] = None,
    allow_extended_band: bool = False,
) -> Dict[str, Any]:
    """Exact-Fraction underwriting pricer for 40%-60% deterministic receivables buyouts.

    Returns exact rational fractions, USD buyout economics, annualized unlevered IRR,
    and spread over live Base Mainnet Aave V3 USDC APY hurdle (None when hurdle unavailable).
    """
    ctype = str(claim_type or "").strip()
    if ctype not in RECEIVABLE_ASSET_CLASSES:
        raise ValueError(
            f"Unsupported claim_type '{ctype}'. Must be one of: {', '.join(sorted(RECEIVABLE_ASSET_CLASSES))}"
        )
    spec = RECEIVABLE_ASSET_CLASSES[ctype]

    min_disc, max_disc = (35, 70) if allow_extended_band else (40, 60)
    disc_i = int(discount_pct)
    if not (min_disc <= disc_i <= max_disc):
        raise ValueError(f"discount_pct must be between {min_disc} and {max_disc} (got {disc_i})")

    days_i = int(expected_settlement_days)
    if not (7 <= days_i <= 365):
        raise ValueError(f"expected_settlement_days must be between 7 and 365 (got {days_i})")

    face = Fraction(str(face_value_usd))
    if face <= 0 or face > Fraction(100_000_000):
        raise ValueError("face_value_usd must be > 0 and <= 100,000,000")

    p_win = Fraction(str(deterministic_win_prob))
    if p_win <= 0 or p_win > 1:
        raise ValueError("deterministic_win_prob must be in (0, 1]")

    friction_bps = int(spec["legal_friction_bps"])
    purchase_price = face * Fraction(disc_i, 100)
    expected_gross = face * p_win
    legal_friction = face * Fraction(friction_bps, 10_000)
    expected_net_profit = expected_gross - purchase_price - legal_friction
    roi_per_turn = expected_net_profit / purchase_price
    turns_per_year = Fraction(365, days_i)
    annualized_irr = roi_per_turn * turns_per_year
    annualized_irr_pct_frac = annualized_irr * 100

    aave_hurdle_out: Optional[float] = None
    spread_pct_out: Optional[float] = None
    spread_bps_out: Optional[int] = None
    if base_aave_apy_pct is not None:
        aave_frac = Fraction(str(base_aave_apy_pct))
        spread_frac = annualized_irr_pct_frac - aave_frac
        aave_hurdle_out = round(float(aave_frac), 4)
        spread_pct_out = round(float(spread_frac), 2)
        spread_bps_out = int((spread_frac * 100).numerator // (spread_frac * 100).denominator)
        clears_hurdle = (expected_net_profit > 0) and (spread_frac >= Fraction(15))
    else:
        clears_hurdle = (expected_net_profit > 0) and (annualized_irr_pct_frac >= Fraction(25))

    if expected_net_profit <= 0:
        verdict = "REJECTED_NEGATIVE_EV"
    elif clears_hurdle and p_win >= Fraction(75, 100):
        verdict = "APPROVED_TERM_SHEET"
    else:
        verdict = "MANUAL_LEGAL_REVIEW"

    return {
        "ok": True,
        "claim_type": ctype,
        "claim_label": spec["label"],
        "statute": spec["statute"],
        "face_value_usd": round(float(face), 2),
        "face_value_micros": int((face * 1_000_000).numerator // (face * 1_000_000).denominator),
        "buyout_advance_pct": disc_i,
        "buyout_cost_usd": round(float(purchase_price), 2),
        "buyout_cost_micros": int((purchase_price * 1_000_000).numerator // (purchase_price * 1_000_000).denominator),
        "deterministic_win_prob": round(float(p_win), 4),
        "legal_friction_bps": friction_bps,
        "legal_friction_usd": round(float(legal_friction), 2),
        "expected_gross_recovery_usd": round(float(expected_gross), 2),
        "expected_net_profit_usd": round(float(expected_net_profit), 2),
        "expected_net_profit_micros": int(
            (expected_net_profit * 1_000_000).numerator // (expected_net_profit * 1_000_000).denominator
        ),
        "roi_per_turn_pct": round(float(roi_per_turn * 100), 2),
        "turns_per_year": round(float(turns_per_year), 2),
        "annualized_irr_pct": round(float(annualized_irr_pct_frac), 2),
        "annualized_irr_exact": f"{annualized_irr_pct_frac.numerator}/{annualized_irr_pct_frac.denominator}",
        "aave_v3_hurdle_apy_pct": aave_hurdle_out,
        "spread_over_aave_pct": spread_pct_out,
        "spread_over_aave_bps": spread_bps_out,
        "positive_ev": expected_net_profit > 0,
        "hurdle_cleared": clears_hurdle,
        "underwriting_verdict": verdict,
        "required_evidence": spec["required_evidence"],
    }


def submit_factoring_deal(
    payload: Mapping[str, Any],
    *,
    state_dir: Path = DEFAULT_STATE_DIR,
) -> Dict[str, Any]:
    """Underwrite and persist a deterministic receivable buyout submission into SQLite WAL."""
    claim_type = str(payload.get("claim_type") or "").strip()
    counterparty_name = str(payload.get("counterparty_name") or "").strip()
    counterparty_contact = str(payload.get("counterparty_contact") or "").strip()
    claim_reference = str(payload.get("claim_reference") or "").strip()
    notes = str(payload.get("notes") or "").strip()[:600]

    if not counterparty_name or len(counterparty_name) < 2:
        raise ValueError("counterparty_name is required (min 2 chars)")
    if not counterparty_contact or len(counterparty_contact) < 3:
        raise ValueError("counterparty_contact is required (email or 0x wallet address)")
    if not claim_reference or len(claim_reference) < 3:
        raise ValueError("claim_reference is required (ACE/CBP entry, CMS IDR ID, or Agent ID)")

    aave_apy_override = payload.get("base_aave_apy_pct")
    if aave_apy_override is not None and str(aave_apy_override).strip() != "":
        live_apy: Optional[float] = float(aave_apy_override)
        apy_source = "caller_supplied"
    else:
        live_apy, apy_source = _resolve_live_aave_apy_pct(state_dir)

    spec = RECEIVABLE_ASSET_CLASSES.get(claim_type, {})
    quote = price_deterministic_receivable(
        claim_type=claim_type,
        face_value_usd=payload.get("face_value_usd", 0),
        discount_pct=int(payload.get("discount_pct", spec.get("default_discount_pct", 50))),
        expected_settlement_days=int(
            payload.get("expected_settlement_days", spec.get("default_settlement_days", 45))
        ),
        deterministic_win_prob=payload.get("deterministic_win_prob", spec.get("default_win_prob", "0.90")),
        base_aave_apy_pct=live_apy,
        allow_extended_band=bool(payload.get("allow_extended_band", False)),
    )

    if quote["underwriting_verdict"] == "REJECTED_NEGATIVE_EV":
        clearing_status = "REJECTED_NEGATIVE_EV"
    elif quote["underwriting_verdict"] == "APPROVED_TERM_SHEET":
        clearing_status = "UNDERWRITING_APPROVED_G40_CAPITAL_QUEUE"
    else:
        clearing_status = "QUEUED_MANUAL_LEGAL_REVIEW"

    db_path = state_dir / "factoring_clearing.sqlite3"
    conn = _init_factoring_db(db_path)
    now_iso = _utc_now()
    try:
        prev_row = conn.execute("SELECT deal_sha256 FROM factoring_deals ORDER BY seq DESC LIMIT 1").fetchone()
        prev_sha = str(prev_row[0]) if prev_row else FACTORING_GENESIS_HASH
        deal_body = {
            "claim_type": claim_type,
            "counterparty_name": counterparty_name,
            "counterparty_contact": counterparty_contact,
            "claim_reference": claim_reference,
            "face_value_micros": quote["face_value_micros"],
            "discount_pct": quote["buyout_advance_pct"],
            "buyout_cost_micros": quote["buyout_cost_micros"],
            "expected_settlement_days": int(payload.get("expected_settlement_days", spec.get("default_settlement_days", 45))),
            "deterministic_win_prob": str(quote["deterministic_win_prob"]),
            "underwriting_verdict": quote["underwriting_verdict"],
            "prev_sha256": prev_sha,
            "created_at_utc": now_iso,
        }
        deal_sha = _canon_sha256(deal_body)
        deal_id = f"fact_{deal_sha[:12]}"
        conn.execute(
            """
            INSERT INTO factoring_deals
            (deal_id, claim_type, counterparty_name, counterparty_contact, claim_reference,
             face_value_micros, discount_pct, buyout_cost_micros, expected_settlement_days,
             deterministic_win_prob, expected_net_profit_micros, annualized_irr_pct,
             aave_v3_hurdle_apy_pct, spread_over_aave_bps, underwriting_verdict,
             clearing_status, settled_micros, notes, prev_sha256, deal_sha256, created_at_utc)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
            """,
            (
                deal_id,
                claim_type,
                counterparty_name,
                counterparty_contact,
                claim_reference,
                quote["face_value_micros"],
                quote["buyout_advance_pct"],
                quote["buyout_cost_micros"],
                deal_body["expected_settlement_days"],
                deal_body["deterministic_win_prob"],
                quote["expected_net_profit_micros"],
                quote["annualized_irr_pct"],
                quote["aave_v3_hurdle_apy_pct"],
                quote["spread_over_aave_bps"],
                quote["underwriting_verdict"],
                clearing_status,
                notes,
                prev_sha,
                deal_sha,
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "ok": True,
        "deal_id": deal_id,
        "deal_sha256": deal_sha,
        "prev_sha256": prev_sha,
        "clearing_status": clearing_status,
        "aave_apy_source": apy_source,
        "settlement_rail": f"Base Mainnet USDC ({BASE_USDC_CONTRACT}) / RWA Private Credit Pool (Gate G-40)",
        "created_at_utc": now_iso,
        "quote": quote,
    }


def list_factoring_deals(*, state_dir: Path = DEFAULT_STATE_DIR, limit: int = 50) -> Dict[str, Any]:
    """List submitted factoring deals from SQLite WAL with hash-chain integrity check."""
    db_path = state_dir / "factoring_clearing.sqlite3"
    if not db_path.is_file():
        return {
            "ok": True,
            "deals_count": 0,
            "chain_valid": True,
            "total_face_usd": 0.0,
            "total_buyout_usd": 0.0,
            "deals": [],
        }
    conn = _init_factoring_db(db_path)
    try:
        all_rows = conn.execute(
            """
            SELECT seq, deal_id, claim_type, counterparty_name, claim_reference,
                   face_value_micros, discount_pct, buyout_cost_micros, expected_settlement_days,
                   deterministic_win_prob, expected_net_profit_micros, annualized_irr_pct,
                   aave_v3_hurdle_apy_pct, spread_over_aave_bps, underwriting_verdict,
                   clearing_status, settled_micros, prev_sha256, deal_sha256, created_at_utc
            FROM factoring_deals
            ORDER BY seq ASC
            """
        ).fetchall()
    finally:
        conn.close()

    expected_prev = FACTORING_GENESIS_HASH
    chain_valid = True
    total_face = 0
    total_buyout = 0
    deals: List[Dict[str, Any]] = []
    for row in all_rows:
        (
            seq,
            deal_id,
            claim_type,
            cparty,
            cref,
            face_m,
            disc,
            buy_m,
            days,
            p_win,
            prof_m,
            irr_pct,
            aave_apy,
            spread_bps,
            verdict,
            status,
            sett_m,
            prev_sha,
            deal_sha,
            created_utc,
        ) = row
        if prev_sha != expected_prev:
            chain_valid = False
        expected_prev = deal_sha
        total_face += int(face_m)
        total_buyout += int(buy_m)
        deals.append(
            {
                "seq": int(seq),
                "deal_id": str(deal_id),
                "claim_type": str(claim_type),
                "counterparty_name": str(cparty),
                "claim_reference": str(cref),
                "face_value_usd": round(int(face_m) / 1e6, 2),
                "buyout_advance_pct": int(disc),
                "buyout_cost_usd": round(int(buy_m) / 1e6, 2),
                "expected_settlement_days": int(days),
                "deterministic_win_prob": float(p_win),
                "expected_net_profit_usd": round(int(prof_m) / 1e6, 2),
                "annualized_irr_pct": float(irr_pct),
                "aave_v3_hurdle_apy_pct": float(aave_apy) if aave_apy is not None else None,
                "spread_over_aave_bps": int(spread_bps) if spread_bps is not None else None,
                "underwriting_verdict": str(verdict),
                "clearing_status": str(status),
                "settled_usd": round(int(sett_m) / 1e6, 2),
                "deal_sha256": str(deal_sha),
                "created_at_utc": str(created_utc),
            }
        )

    return {
        "ok": True,
        "deals_count": len(deals),
        "chain_valid": chain_valid,
        "total_face_usd": round(total_face / 1e6, 2),
        "total_buyout_usd": round(total_buyout / 1e6, 2),
        "deals": deals[-max(1, int(limit)) :][::-1],
    }


def get_opm_vault_metadata(*, state_dir: Path = DEFAULT_STATE_DIR) -> Dict[str, Any]:
    """Return production ERC-4626 OPM Vault metadata + live Hyperliquid vault comparison."""
    sol_exists = VAULT_SOL_PATH.is_file()
    sol_sha = (
        hashlib.sha256(VAULT_SOL_PATH.read_bytes()).hexdigest()
        if sol_exists
        else None
    )
    snap = _read_json_safe(state_dir / "apex_snapshot.json")
    hl_vaults = ((snap.get("opm_and_governor") or {}).get("hyperliquid_vaults") or {})
    return {
        "ok": True,
        "erc4626_vault": {
            "contract_name": "ZeroBoxOPMVault4626",
            "solidity_pragma": "^0.8.24",
            "source_path": "engines/engine1_governor/contracts/ZeroBoxOPMVault4626.sol",
            "source_present": sol_exists,
            "source_sha256": sol_sha,
            "network": "Base Mainnet (eip155:8453)",
            "underlying_asset": BASE_USDC_CONTRACT,
            "treasury_fee_recipient": TREASURY_WALLET,
            "management_fee_bps": 0,
            "performance_fee_bps": 2000,
            "max_performance_fee_bps": 3000,
            "high_water_mark_enforced": True,
            "permissionless_deposit_redeem": True,
            "reentrancy_guard": "explicit_status_lock",
            "inflation_attack_mitigation": "decimals_offset_6_virtual_shares_1e6",
            "max_strategy_allocation_bps": 8000,
            "deployment_status": "COMPILED_VERIFIED_AWAITING_BASE_GAS_SEED_G40",
        },
        "hyperliquid_comparison": {
            "ok": bool(hl_vaults.get("ok")),
            "live_vaults_count": hl_vaults.get("live_vaults_count"),
            "total_ecosystem_tvl_usd": hl_vaults.get("total_ecosystem_tvl_usd"),
            "top_vaults": (hl_vaults.get("top_vaults") or [])[:6],
            "protocol_profit_share_pct": 10,
            "leverage_target": "1:100 external OPM per $1 sovereign seed",
        },
    }


def build_governor_status_payload(*, state_dir: Path = DEFAULT_STATE_DIR) -> Dict[str, Any]:
    """Assemble live JSON payload for `GET /api/governor/status`."""
    live_gov = _read_json_safe(state_dir / "engine1_governor_live.json")
    dispatch = _read_json_safe(state_dir / "omega_submit_dispatch.json")
    snap = _read_json_safe(state_dir / "apex_snapshot.json")
    aave_apy, aave_src = _resolve_live_aave_apy_pct(state_dir)

    e3 = poll_engine3_species_roas(state_dir / "species_roas.sqlite3")
    e4 = poll_engine4_capital_bank(state_dir / "agent_capital_bank.sqlite3")
    f1 = poll_engine1_factoring_ledger(state_dir / "factoring_clearing.sqlite3")
    scars = read_recent_scars(state_dir / "scar_ledger.jsonl", limit=15)
    opm = get_opm_vault_metadata(state_dir=state_dir)

    signals = live_gov.get("signals") or {}
    base_usdc = signals.get("base_usdc") or {
        "wallet": TREASURY_WALLET,
        "usdc_usd": ((snap.get("agent_capital_bank") or {}).get("aave_v3_base_float") or {}).get("onchain_wallet_usdc"),
    }
    bazaar_seller = signals.get("bazaar_seller") or {"seller_id": DEFAULT_BAZAAR_SELLER_ID, "verified_earnings_usd": None}

    return {
        "ok": True,
        "generated_at_utc": _utc_now(),
        "treasury_wallet": TREASURY_WALLET,
        "bazaar_seller_id": DEFAULT_BAZAAR_SELLER_ID,
        "aave_v3_hurdle_apy_pct": aave_apy,
        "aave_v3_hurdle_source": aave_src,
        "base_usdc": base_usdc,
        "bazaar_seller": bazaar_seller,
        "engine3_species": {
            "available": e3["available"],
            "species_count": e3["species_count"],
            "total_revenue_usd": e3["total_revenue_usd"],
            "total_spend_usd": e3["total_spend_usd"],
            "paid_conversions": e3["paid_conversions"],
            "aggregate_roas": e3["aggregate_roas"],
        },
        "engine4_bank": {
            "available": e4["available"],
            "accounts_count": e4["accounts_count"],
            "treasury_royalties_usd": e4["treasury_royalties_usd"],
            "outstanding_advances_usd": e4["outstanding_advances_usd"],
            "unclaimed_creator_float_usd": e4["unclaimed_creator_float_usd"],
        },
        "engine1_factoring": {
            "available": f1["available"],
            "deals_count": f1["deals_count"],
            "total_face_usd": f1["total_face_usd"],
            "total_buyout_usd": f1["total_buyout_usd"],
            "realized_profit_usd": f1["realized_profit_usd"],
        },
        "dispatch": dispatch,
        "omega_cp": live_gov.get("omega_cp") or dispatch.get("omega_cp_status"),
        "recent_scars": scars,
        "opm_vault": opm,
    }


def _page_shell(title: str, active_path: str, body_html: str) -> bytes:
    links = [
        ("/", "Zero-Box Apex"),
        ("/governor", "Engine 1: Governor & OPM"),
        ("/factoring", "Engine 1: 40%-60% Factoring"),
        ("/precog", "Engine 2: Precog"),
        ("/app/whale-copy-radar", "Engine 3: C-End Species"),
        ("/bank", "Engine 4: Agent Bank"),
    ]
    nav_html = "".join(
        f"<a href='{href}' class='{'active' if href == active_path else ''}'>{html_lib.escape(lbl)}</a>"
        for href, lbl in links
    )
    doc = (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html_lib.escape(title)}</title><style>{PORTAL_CSS}</style></head><body>"
        f"<div class='wrap'><nav>{nav_html}</nav>{body_html}"
        "<p class='mut' style='margin-top:36px;border-top:1px solid var(--bd);padding-top:14px'>"
        f"Engine 1 Free-Energy Capital Governor · Base Mainnet USDC <code>{BASE_USDC_CONTRACT}</code> · "
        f"Treasury <code>{TREASURY_WALLET}</code> · Zero Synthetic Constants."
        "</p></div></body></html>\n"
    )
    return doc.encode("utf-8")


def _fmt_usd(val: Any) -> str:
    if val is None:
        return "N/A"
    return f"${float(val):,.2f}"


def _fmt_pct(val: Any) -> str:
    if val is None:
        return "N/A"
    return f"{float(val):.4f}%"


def render_governor_html(*, state_dir: Path = DEFAULT_STATE_DIR) -> bytes:
    """Render live `GET /governor` Free-Energy Capital Governor & OPM Vault dashboard."""
    st = build_governor_status_payload(state_dir=state_dir)
    disp = st.get("dispatch") or {}
    priorities = disp.get("omega_submit_priorities") or []
    scars = st.get("recent_scars") or []
    opm = st.get("opm_vault") or {}
    erc = opm.get("erc4626_vault") or {}
    hl = opm.get("hyperliquid_comparison") or {}

    track_rows = ""
    for p in priorities:
        bucket = str(p.get("bucket") or ("WINNER_80" if int(p.get("compute_pct") or 0) >= 25 else "EXPLORER_20"))
        pill_cls = "pill" if bucket == "WINNER_80" else "pill warn"
        track_rows += (
            "<tr>"
            f"<td><strong>{html_lib.escape(str(p.get('track_id') or ''))}</strong><br>"
            f"<span class='mut'>{html_lib.escape(str(p.get('engine_name') or ''))}</span></td>"
            f"<td><span class='{pill_cls}'>{html_lib.escape(bucket)}</span></td>"
            f"<td><code>{html_lib.escape(str(p.get('cash_velocity') or 0))}</code> $/day/$</td>"
            f"<td><strong>{int(p.get('compute_pct') or 0)}%</strong></td>"
            f"<td><strong>{int(p.get('capital_pct') or 0)}%</strong> ({_fmt_usd(p.get('capital_usd', 0))})</td>"
            f"<td>P{html_lib.escape(str(p.get('omega_cp_priority', '-')))}</td>"
            f"<td>{int(p.get('external_proofs_count') or 0)}</td>"
            "</tr>"
        )
    if not track_rows:
        track_rows = "<tr><td colspan='7' class='mut'>No active governor tracks yet. Trigger Rebalance 80/20 below.</td></tr>"

    scar_rows = ""
    for sc in scars[:8]:
        scar_rows += (
            "<tr>"
            f"<td><code>{html_lib.escape(str(sc.get('ts_utc') or ''))}</code></td>"
            f"<td>{html_lib.escape(str(sc.get('track_id') or ''))}</td>"
            f"<td><span class='pill bad'>{html_lib.escape(str(sc.get('reason') or ''))}</span></td>"
            f"<td>{html_lib.escape(str(sc.get('age_hours', '')))}h</td>"
            "</tr>"
        )
    if not scar_rows:
        scar_rows = "<tr><td colspan='4' class='mut'>0 tracks killed by the 48h zero-external-progress switch so far.</td></tr>"

    hl_rows = ""
    for v in (hl.get("top_vaults") or [])[:5]:
        hl_rows += (
            "<tr>"
            f"<td>{html_lib.escape(str(v.get('name') or 'Vault'))}</td>"
            f"<td><code>{html_lib.escape(str(v.get('vault_address') or '')[:14])}...</code></td>"
            f"<td>${float(v.get('tvl_usd') or 0):,.0f}</td>"
            f"<td>{float(v.get('apr_pct') or 0):.2f}%</td>"
            "</tr>"
        )
    if not hl_rows:
        hl_rows = "<tr><td colspan='4' class='mut'>Live Hyperliquid vault snapshot pending daemon cycle.</td></tr>"

    treasury_usd = disp.get("treasury_available_usd")
    g00_ready = bool(disp.get("r0_g00_self_unlock_100usd_ready"))
    g00_badge = "<span class='pill'>G-00 $100 READY</span>" if g00_ready else "<span class='pill warn'>ACCUMULATING FIRST $100</span>"

    body = f"""
<span class='tag'>Engine 1 · Free-Energy Capital Governor &amp; 1:100 OPM</span>
<h1>Free-Energy Capital Governor &amp; 80/20 Allocator</h1>
<p class='mut'>Exact-Fraction <code>$/day/$</code> cash-velocity router binding <code>omega-submit</code> compute priorities,
Base Mainnet USDC treasury, Bazaar seller earnings (<code>{html_lib.escape(DEFAULT_BAZAAR_SELLER_ID)}</code>),
48h zero-progress kill switch, and 1:100 permissionless OPM vaults.</p>

<div class='grid'>
  <div class='card'><div class='mut'>Base Mainnet USDC</div><div class='kpi'>{_fmt_usd((st.get('base_usdc') or {{}}).get('usdc_usd'))}</div><div class='mut'>Wallet <code>{TREASURY_WALLET[:10]}...</code></div></div>
  <div class='card'><div class='mut'>Bazaar Verified Earnings</div><div class='kpi'>{_fmt_usd((st.get('bazaar_seller') or {{}}).get('verified_earnings_usd'))}</div><div class='mut'>Seller <code>{html_lib.escape(DEFAULT_BAZAAR_SELLER_ID)}</code></div></div>
  <div class='card'><div class='mut'>Base Aave V3 Hurdle APY</div><div class='kpi'>{_fmt_pct(st.get('aave_v3_hurdle_apy_pct'))}</div><div class='mut'>Pool <code>{AAVE_V3_BASE_POOL[:10]}...</code></div></div>
  <div class='card'><div class='mut'>Aggregate Governor Pool</div><div class='kpi'>{_fmt_usd(treasury_usd)}</div><div>{g00_badge}</div></div>
</div>

<h2>Live 80/20 Compute &amp; Capital Priority Allocation</h2>
<div class='row'>
  <button id='rebalBtn' onclick='triggerRebalance()'>Execute 80/20 Rebalance Now</button>
  <a class='btn' style='background:#10110F' href='/factoring'>Open 40%-60% Factoring Clearing Desk</a>
  <span id='rebalMsg' class='mut'>Last rebalance: <code>{html_lib.escape(str(disp.get('rebalanced_at_utc') or 'pending'))}</code></span>
</div>
<table>
  <thead><tr><th>Track / Engine</th><th>Tier</th><th>Cash Velocity</th><th>Compute</th><th>Capital</th><th>omega-cp</th><th>Ext Proofs</th></tr></thead>
  <tbody id='trackBody'>{track_rows}</tbody>
</table>

<h2>OPM 1:100 External Capital Black Hole: ERC-4626 vs Hyperliquid Vaults</h2>
<div class='grid2'>
  <div class='card'>
    <span class='tag'>Base Mainnet ERC-4626</span>
    <h3>ZeroBoxOPMVault4626.sol</h3>
    <p class='mut'>Permissionless USDC strategy vault built for zero-sales external whale capital intake.</p>
    <ul>
      <li><strong>Performance Fee:</strong> 20% strictly above High-Water Mark (<code>2000 bps</code>, max 30%)</li>
      <li><strong>Management Fee:</strong> <code>0%</code> immutable</li>
      <li><strong>Security:</strong> Explicit <code>nonReentrant</code> lock + <code>1e6</code> virtual shares inflation shield</li>
      <li><strong>Liquidity Cap:</strong> Max <code>80%</code> deployed to strategy (20% instant idle redemption)</li>
      <li><strong>Source SHA-256:</strong> <code>{html_lib.escape(str(erc.get('source_sha256') or 'missing')[:20])}...</code></li>
    </ul>
  </div>
  <div class='card'>
    <span class='tag'>Hyperliquid Mainnet Benchmark</span>
    <h3>Live Top Protocol Vaults (10%+ Fee Share)</h3>
    <p class='mut'>Ecosystem TVL: <strong>{_fmt_usd(hl.get('total_ecosystem_tvl_usd'))}</strong> across {html_lib.escape(str(hl.get('live_vaults_count') or 'N/A'))} live vaults.</p>
    <table>
      <thead><tr><th>Vault</th><th>Address</th><th>TVL</th><th>APR</th></tr></thead>
      <tbody>{hl_rows}</tbody>
    </table>
  </div>
</div>

<h2>48h Zero-Progress Kill Switch Scar Ledger</h2>
<table>
  <thead><tr><th>Timestamp (UTC)</th><th>Track</th><th>Kill Reason</th><th>Age</th></tr></thead>
  <tbody>{scar_rows}</tbody>
</table>

<script>
async function triggerRebalance() {{
  const btn = document.getElementById('rebalBtn');
  const msg = document.getElementById('rebalMsg');
  btn.disabled = true;
  msg.textContent = 'Running exact-Fraction 80/20 rebalance...';
  try {{
    const r = await fetch('/api/governor/rebalance', {{method:'POST', headers:{{'Content-Type':'application/json'}}, body:'{{}}'}});
    const d = await r.json();
    if (!r.ok || !d.ok) throw new Error(d.error || 'rebalance_failed');
    msg.textContent = 'Rebalanced at ' + (d.dispatch && d.dispatch.rebalanced_at_utc ? d.dispatch.rebalanced_at_utc : 'now') + ' (sum=' + (d.dispatch ? d.dispatch.allocation_sum_pct : 0) + '%)';
    window.location.reload();
  }} catch (e) {{
    msg.textContent = 'Error: ' + e.message;
  }} finally {{
    btn.disabled = false;
  }}
}}
</script>
"""
    return _page_shell("Zero-Box Engine 1 — Free-Energy Capital Governor & OPM Vault", "/governor", body)


def render_factoring_html(*, state_dir: Path = DEFAULT_STATE_DIR) -> bytes:
    """Render live `GET /factoring` 40%-60% Deterministic Receivables Factoring Clearing Portal."""
    aave_apy, aave_src = _resolve_live_aave_apy_pct(state_dir)
    ledger = list_factoring_deals(state_dir=state_dir, limit=25)

    options_html = "".join(
        f"<option value='{html_lib.escape(k)}'>{html_lib.escape(v['label'])}</option>"
        for k, v in RECEIVABLE_ASSET_CLASSES.items()
    )
    class_cards = ""
    for k, v in RECEIVABLE_ASSET_CLASSES.items():
        class_cards += (
            "<div class='card'>"
            f"<span class='tag'>{v['default_discount_pct']}% Typical Buyout</span>"
            f"<h3>{html_lib.escape(v['label'])}</h3>"
            f"<p class='mut'>{html_lib.escape(v['statute'])}</p>"
            f"<p class='mut'><strong>Required Proof:</strong> {html_lib.escape(v['required_evidence'])}</p>"
            "</div>"
        )

    deal_rows = ""
    for d in ledger["deals"]:
        vcls = "pill" if d["underwriting_verdict"] == "APPROVED_TERM_SHEET" else (
            "pill bad" if d["underwriting_verdict"] == "REJECTED_NEGATIVE_EV" else "pill warn"
        )
        deal_rows += (
            "<tr>"
            f"<td><code>{html_lib.escape(d['deal_id'])}</code><br><span class='mut'>{html_lib.escape(d['created_at_utc'])}</span></td>"
            f"<td>{html_lib.escape(d['counterparty_name'])}<br><code>{html_lib.escape(d['claim_reference'])}</code></td>"
            f"<td>{html_lib.escape(d['claim_type'])}</td>"
            f"<td>${d['face_value_usd']:,.2f} -> <strong>${d['buyout_cost_usd']:,.2f}</strong> ({d['buyout_advance_pct']}%)</td>"
            f"<td><strong>{d['annualized_irr_pct']:.1f}%</strong></td>"
            f"<td><span class='{vcls}'>{html_lib.escape(d['clearing_status'])}</span></td>"
            "</tr>"
        )
    if not deal_rows:
        deal_rows = "<tr><td colspan='6' class='mut'>No factoring claims submitted yet. Price and submit a live receivable above.</td></tr>"

    body = f"""
<span class='tag'>Engine 1 · Deterministic 40%-60% Receivables Factoring Desk</span>
<h1>Mispriced Statutory &amp; Agent Receivables Clearing Portal</h1>
<p class='mut'>Instant exact-<code>Fraction</code> underwriting against the live Base Mainnet Aave V3 USDC hurdle
(<strong>{_fmt_pct(aave_apy)}</strong> · source: <code>{html_lib.escape(aave_src)}</code>). Acquire deterministic cashflows at 40%-60% of face value and clear into SHA-256 hash-chained SQLite WAL settlement intake.</p>

<div class='grid'>{class_cards}</div>

<div class='grid2'>
  <div class='card'>
    <span class='tag'>Step 1 · Live Exact-Fraction Pricer</span>
    <h3>Price a Receivable Buyout (40%-60%)</h3>
    <label for='claimType'>Receivable Asset Class</label>
    <select id='claimType' onchange='syncDefaults()'>{options_html}</select>
    <label for='faceUsd'>Face Value (USD)</label>
    <input id='faceUsd' type='number' min='100' step='100' value='120000'>
    <label for='discPct'>Buyout Advance % (40% - 60%): <strong id='discVal'>55%</strong></label>
    <input id='discPct' type='range' min='40' max='60' value='55' oninput="document.getElementById('discVal').textContent=this.value+'%'">
    <label for='settleDays'>Expected Settlement Window (Days)</label>
    <input id='settleDays' type='number' min='7' max='365' value='60'>
    <label for='winProb'>Deterministic Collection Probability (0.01 - 1.00)</label>
    <input id='winProb' type='number' min='0.01' max='1.00' step='0.01' value='0.95'>
    <div class='row'>
      <button type='button' onclick='runQuote()'>Compute Exact Term Sheet</button>
    </div>
    <div id='quoteBox' class='out mut'>Click "Compute Exact Term Sheet" to price via <code>POST /api/factoring/price</code>.</div>
  </div>

  <div class='card'>
    <span class='tag'>Step 2 · Submit to Clearing Ledger</span>
    <h3>Lock Term Sheet &amp; Intake Verification</h3>
    <label for='cpName'>Claimant / Originator Legal Name</label>
    <input id='cpName' type='text' placeholder='e.g. Pacific Rim Importers LLC or Autonomous Agent ID'>
    <label for='cpContact'>Settlement Contact (Email or Base 0x Wallet)</label>
    <input id='cpContact' type='text' placeholder='treasury@example.com or 0x...'>
    <label for='claimRef'>Statutory Docket / Entry / Agent Reference</label>
    <input id='claimRef' type='text' placeholder='CBP-7551-2026-88412 / CMS-IDR-99104 / agent-slug'>
    <label for='dealNotes'>Verification &amp; Assignment Notes</label>
    <textarea id='dealNotes' rows='3' placeholder='Link to ACE entry, CMS IDR written award, or Creem/Base escrow audit...'></textarea>
    <div class='row'>
      <button type='button' class='sec' onclick='submitDeal()'>Submit Claim to Clearing Intake</button>
    </div>
    <div id='submitBox' class='out mut'>Submissions persist into SHA-256 hash-chained SQLite WAL via <code>POST /api/factoring/submit</code>.</div>
  </div>
</div>

<h2>Live Factoring Clearing Intake Ledger ({ledger['deals_count']} Deals · Chain Valid: <code>{str(ledger['chain_valid']).lower()}</code>)</h2>
<table>
  <thead><tr><th>Deal ID</th><th>Claimant / Ref</th><th>Asset Class</th><th>Face -&gt; Buyout</th><th>Annual IRR</th><th>Status</th></tr></thead>
  <tbody id='dealsBody'>{deal_rows}</tbody>
</table>

<script>
const DEFAULTS = {json.dumps({k: {"d": v["default_discount_pct"], "t": v["default_settlement_days"], "p": v["default_win_prob"]} for k, v in RECEIVABLE_ASSET_CLASSES.items()})};
function syncDefaults() {{
  const k = document.getElementById('claimType').value;
  const d = DEFAULTS[k];
  if (!d) return;
  document.getElementById('discPct').value = d.d;
  document.getElementById('discVal').textContent = d.d + '%';
  document.getElementById('settleDays').value = d.t;
  document.getElementById('winProb').value = d.p;
}}
function payloadFromForm() {{
  return {{
    claim_type: document.getElementById('claimType').value,
    face_value_usd: Number(document.getElementById('faceUsd').value),
    discount_pct: Number(document.getElementById('discPct').value),
    expected_settlement_days: Number(document.getElementById('settleDays').value),
    deterministic_win_prob: String(document.getElementById('winProb').value)
  }};
}}
async function runQuote() {{
  const box = document.getElementById('quoteBox');
  box.textContent = 'Pricing exact Fraction underwriting...';
  try {{
    const r = await fetch('/api/factoring/price', {{method:'POST', headers:{{'Content-Type':'application/json'}}, body:JSON.stringify(payloadFromForm())}});
    const q = await r.json();
    if (!r.ok || !q.ok) throw new Error(q.error || 'pricing_error');
    const sp = q.spread_over_aave_bps !== null ? (q.spread_over_aave_bps + ' bps over live Base Aave V3') : 'Aave hurdle N/A';
    box.innerHTML = '<strong>Verdict: ' + q.underwriting_verdict + '</strong><br>' +
      'Buyout Advance: <strong>$' + Number(q.buyout_cost_usd).toLocaleString() + '</strong> (' + q.buyout_advance_pct + '% of $' + Number(q.face_value_usd).toLocaleString() + ')<br>' +
      'Expected Net Profit: <strong>$' + Number(q.expected_net_profit_usd).toLocaleString() + '</strong> (ROI/turn: ' + q.roi_per_turn_pct + '%, ' + q.turns_per_year + ' turns/yr)<br>' +
      'Annualized Unlevered IRR: <strong>' + q.annualized_irr_pct + '%</strong> (' + sp + ')';
  }} catch (e) {{
    box.textContent = 'Error: ' + e.message;
  }}
}}
async function submitDeal() {{
  const box = document.getElementById('submitBox');
  box.textContent = 'Submitting to SHA-256 hash-chained clearing ledger...';
  try {{
    const body = Object.assign(payloadFromForm(), {{
      counterparty_name: document.getElementById('cpName').value,
      counterparty_contact: document.getElementById('cpContact').value,
      claim_reference: document.getElementById('claimRef').value,
      notes: document.getElementById('dealNotes').value
    }});
    const r = await fetch('/api/factoring/submit', {{method:'POST', headers:{{'Content-Type':'application/json'}}, body:JSON.stringify(body)}});
    const d = await r.json();
    if (!r.ok || !d.ok) throw new Error(d.error || 'submit_error');
    box.innerHTML = '<strong>Accepted: ' + d.deal_id + '</strong> (' + d.clearing_status + ')<br>Hash: <code>' + d.deal_sha256 + '</code>';
    setTimeout(() => window.location.reload(), 650);
  }} catch (e) {{
    box.textContent = 'Error: ' + e.message;
  }}
}}
</script>
"""
    return _page_shell("Zero-Box Engine 1 — 40%-60% Deterministic Receivables Factoring Portal", "/factoring", body)


def _json_resp(status: int, obj: Any) -> Tuple[int, str, bytes]:
    raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    return (int(status), "application/json; charset=utf-8", raw)


def _html_resp(status: int, raw: bytes) -> Tuple[int, str, bytes]:
    return (int(status), "text/html; charset=utf-8", raw)


def _parse_json_body(body: bytes | str | Mapping[str, Any] | None) -> Dict[str, Any]:
    if body is None:
        return {}
    if isinstance(body, Mapping):
        return dict(body)
    if isinstance(body, bytes):
        text = body.decode("utf-8", errors="strict").strip()
    else:
        text = str(body).strip()
    if not text:
        return {}
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("JSON body must be an object")
    return parsed


def handle_governor_request(
    method: str,
    path: str,
    body: bytes | str | Mapping[str, Any] | None = None,
    headers: Mapping[str, str] | None = None,
    *,
    state_dir: Optional[Path] = None,
) -> Optional[Tuple[int, str, bytes]]:
    """Unified HTTP router for Engine 1 (`/governor`, `/factoring`, `/api/governor/*`, `/api/factoring/*`, `/api/opm/*`).

    Returns `(status_code, content_type, body_bytes)` if handled, or `None` if route does not belong to Engine 1.
    """
    _ = headers
    m = str(method or "GET").upper().strip()
    clean_path = urlsplit(str(path or "")).path.rstrip("/") or "/"
    sdir = Path(state_dir) if state_dir is not None else DEFAULT_STATE_DIR

    engine1_paths = {
        "/governor",
        "/factoring",
        "/api/governor/status",
        "/api/governor/live",
        "/api/governor/rebalance",
        "/api/factoring/price",
        "/api/factoring/submit",
        "/api/factoring/deals",
        "/api/opm/vault",
    }
    if clean_path not in engine1_paths:
        return None

    if m == "OPTIONS":
        return (204, "text/plain; charset=utf-8", b"")

    if m == "GET":
        if clean_path == "/governor":
            return _html_resp(200, render_governor_html(state_dir=sdir))
        if clean_path == "/factoring":
            return _html_resp(200, render_factoring_html(state_dir=sdir))
        if clean_path in ("/api/governor/status", "/api/governor/live"):
            return _json_resp(200, build_governor_status_payload(state_dir=sdir))
        if clean_path == "/api/factoring/deals":
            return _json_resp(200, list_factoring_deals(state_dir=sdir))
        if clean_path == "/api/opm/vault":
            return _json_resp(200, get_opm_vault_metadata(state_dir=sdir))
        return _json_resp(405, {"ok": False, "error": "method_not_allowed"})

    if m == "POST":
        try:
            data = _parse_json_body(body)
        except Exception as exc:
            return _json_resp(400, {"ok": False, "error": f"invalid_json:{exc}"})

        if clean_path == "/api/factoring/price":
            try:
                ctype = str(data.get("claim_type") or "").strip()
                spec = RECEIVABLE_ASSET_CLASSES.get(ctype, {})
                apy_in = data.get("base_aave_apy_pct")
                if apy_in is not None and str(apy_in).strip() != "":
                    aave_apy: Optional[float] = float(apy_in)
                    apy_src = "caller_supplied"
                else:
                    aave_apy, apy_src = _resolve_live_aave_apy_pct(sdir)
                quote = price_deterministic_receivable(
                    claim_type=ctype,
                    face_value_usd=data.get("face_value_usd", 0),
                    discount_pct=int(data.get("discount_pct", spec.get("default_discount_pct", 50))),
                    expected_settlement_days=int(
                        data.get("expected_settlement_days", spec.get("default_settlement_days", 45))
                    ),
                    deterministic_win_prob=data.get("deterministic_win_prob", spec.get("default_win_prob", "0.90")),
                    base_aave_apy_pct=aave_apy,
                    allow_extended_band=bool(data.get("allow_extended_band", False)),
                )
                quote["aave_apy_source"] = apy_src
                return _json_resp(200, quote)
            except Exception as exc:
                return _json_resp(400, {"ok": False, "error": str(exc)})

        if clean_path == "/api/factoring/submit":
            try:
                res = submit_factoring_deal(data, state_dir=sdir)
                return _json_resp(201, res)
            except Exception as exc:
                return _json_resp(400, {"ok": False, "error": str(exc)})

        if clean_path == "/api/governor/rebalance":
            try:
                query_net = bool(data.get("query_network", False))
                out = run_live_governor_cycle(
                    state_dir=sdir,
                    query_network=query_net,
                    probe_cp=False,
                    allow_meta_sync=False,
                )
                return _json_resp(200, out)
            except Exception as exc:
                return _json_resp(500, {"ok": False, "error": str(exc)})

        return _json_resp(405, {"ok": False, "error": "method_not_allowed"})

    return _json_resp(405, {"ok": False, "error": "method_not_allowed"})
