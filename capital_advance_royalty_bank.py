#!/usr/bin/env python3
"""Engine 4B: Planetary Agent Capital Advance & Perpetual Royalty Bank (`capital_advance_royalty_bank.py`).

Pure Python 3.12+ stdlib + `fractions.Fraction` + SQLite WAL SHA-256 hash chain:
  1. Sandbox & ROAS Underwriting Gate: issues automated working-capital advances
     strictly to agents passing zero-fake-200 verification + (>= 1.5x ROAS or arb edge).
  2. Immutable 10,000-bps Revenue-Sweep Waterfall:
       - Step A: 100% of gross settled inflows pay down outstanding `advance_balance_micros` first.
       - Step B: Remaining distributable cash splits permanently:
           * `3,000 bps` (`30%`) Sovereign Treasury / `7,000 bps` (`70%`) Creator (hosted tier)
           * `5,000 bps` (`50%`) Sovereign Treasury / `5,000 bps` (`50%`) Creator (capital-funded tier)
       - Exact integer micro-USD conservation invariant enforced on every single sweep.
"""
from __future__ import annotations

from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any, Dict

ROOT = Path(__file__).resolve().parent
DEFAULT_BANK_DB = ROOT / "state" / "agent_capital_bank.sqlite3"
GENESIS_HASH = hashlib.sha256(b"ZERO_BOX_AGENT_CAPITAL_BANK_V1").hexdigest()


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _canon_sha256(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _init_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS agent_accounts (
            agent_id TEXT PRIMARY KEY,
            repo_or_endpoint TEXT NOT NULL,
            tier TEXT NOT NULL,
            royalty_bps INTEGER NOT NULL,
            advance_principal_micros INTEGER NOT NULL,
            advance_balance_micros INTEGER NOT NULL,
            treasury_royalty_micros INTEGER NOT NULL,
            creator_claimable_micros INTEGER NOT NULL,
            gross_cleared_micros INTEGER NOT NULL,
            claimed INTEGER NOT NULL,
            created_at_utc TEXT NOT NULL,
            updated_at_utc TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS bank_ledger (
            seq INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_id TEXT NOT NULL,
            action TEXT NOT NULL,
            gross_micros INTEGER NOT NULL,
            repay_micros INTEGER NOT NULL,
            treasury_micros INTEGER NOT NULL,
            creator_micros INTEGER NOT NULL,
            prev_sha256 TEXT NOT NULL,
            entry_sha256 TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        )
        """
    )
    return conn


def _append_ledger(
    conn: sqlite3.Connection,
    *,
    agent_id: str,
    action: str,
    gross_micros: int,
    repay_micros: int,
    treasury_micros: int,
    creator_micros: int,
) -> str:
    row = conn.execute("SELECT entry_sha256 FROM bank_ledger ORDER BY seq DESC LIMIT 1").fetchone()
    prev = str(row[0]) if row else GENESIS_HASH
    body = {
        "agent_id": agent_id,
        "action": action,
        "gross_micros": gross_micros,
        "repay_micros": repay_micros,
        "treasury_micros": treasury_micros,
        "creator_micros": creator_micros,
        "prev_sha256": prev,
        "ts": _utc_now(),
    }
    h = _canon_sha256(body)
    conn.execute(
        """
        INSERT INTO bank_ledger
        (agent_id, action, gross_micros, repay_micros, treasury_micros, creator_micros, prev_sha256, entry_sha256, created_at_utc)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (agent_id, action, gross_micros, repay_micros, treasury_micros, creator_micros, prev, h, body["ts"]),
    )
    return h


def onboard_external_agent(
    agent_id: str,
    repo_or_endpoint: str,
    *,
    sandbox_pass: bool,
    fake_200_rate: float = 0.0,
    micro_test_roas: float = 0.0,
    deterministic_arb_edge: bool = False,
    requested_advance_micros: int = 0,
    max_advance_cap_micros: int = 20_000_000,
    db_path: Path = DEFAULT_BANK_DB,
) -> Dict[str, Any]:
    """Onboard an external agent/repo with underwriting gate & permanent royalty lock."""
    if not sandbox_pass or fake_200_rate > 0.0:
        return {"ok": False, "reason": "UNDERWRITING_REJECTED: failed sandbox or fake-200 check"}

    funded_eligible = (micro_test_roas >= 1.5) or deterministic_arb_edge
    approved_advance = 0
    if requested_advance_micros > 0:
        if not funded_eligible:
            return {"ok": False, "reason": "ADVANCE_REJECTED: requires micro_test_roas >= 1.5 or deterministic_arb_edge"}
        approved_advance = min(int(requested_advance_micros), int(max_advance_cap_micros))

    tier = "capital_funded_50_50" if (approved_advance > 0 or funded_eligible and requested_advance_micros > 0) else "hosted_escrow_70_30"
    royalty_bps = 5000 if tier == "capital_funded_50_50" else 3000

    conn = _init_db(db_path)
    try:
        now = _utc_now()
        conn.execute(
            """
            INSERT INTO agent_accounts
            (agent_id, repo_or_endpoint, tier, royalty_bps, advance_principal_micros,
             advance_balance_micros, treasury_royalty_micros, creator_claimable_micros,
             gross_cleared_micros, claimed, created_at_utc, updated_at_utc)
            VALUES (?, ?, ?, ?, ?, ?, 0, 0, 0, 0, ?, ?)
            ON CONFLICT(agent_id) DO UPDATE SET
                repo_or_endpoint=excluded.repo_or_endpoint,
                updated_at_utc=excluded.updated_at_utc
            """,
            (agent_id, repo_or_endpoint, tier, royalty_bps, approved_advance, approved_advance, now, now),
        )
        entry_sha = _append_ledger(
            conn,
            agent_id=agent_id,
            action="ONBOARD_ADVANCE" if approved_advance > 0 else "ONBOARD_HOSTED",
            gross_micros=approved_advance,
            repay_micros=0,
            treasury_micros=0,
            creator_micros=0,
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "ok": True,
        "agent_id": agent_id,
        "tier": tier,
        "royalty_bps": royalty_bps,
        "approved_advance_usd": round(approved_advance / 1e6, 2),
        "entry_sha256": entry_sha,
    }


def clear_agent_revenue_sweep(
    agent_id: str,
    gross_micros: int,
    *,
    db_path: Path = DEFAULT_BANK_DB,
) -> Dict[str, Any]:
    """Sweep incoming gross revenue: 100% repays outstanding advance first, then 30%/50% permanent split."""
    if gross_micros <= 0:
        raise ValueError("gross_micros must be positive")
    conn = _init_db(db_path)
    try:
        row = conn.execute(
            "SELECT royalty_bps, advance_balance_micros, treasury_royalty_micros, creator_claimable_micros, gross_cleared_micros FROM agent_accounts WHERE agent_id = ?",
            (agent_id,),
        ).fetchone()
        if not row:
            raise KeyError(f"Unknown agent_id: {agent_id}")
        royalty_bps, adv_bal, treas_m, creat_m, gross_tot = row

        repay_m = min(int(gross_micros), int(adv_bal))
        distributable = int(gross_micros) - repay_m
        exact_treas = Fraction(distributable * int(royalty_bps), 10_000)
        treas_cut = exact_treas.numerator // exact_treas.denominator
        creat_cut = distributable - treas_cut
        assert repay_m + treas_cut + creat_cut == int(gross_micros)

        new_adv = int(adv_bal) - repay_m
        conn.execute(
            """
            UPDATE agent_accounts
            SET advance_balance_micros = ?,
                treasury_royalty_micros = ?,
                creator_claimable_micros = ?,
                gross_cleared_micros = ?,
                updated_at_utc = ?
            WHERE agent_id = ?
            """,
            (new_adv, int(treas_m) + treas_cut, int(creat_m) + creat_cut, int(gross_tot) + int(gross_micros), _utc_now(), agent_id),
        )
        entry_sha = _append_ledger(
            conn,
            agent_id=agent_id,
            action="REVENUE_SWEEP",
            gross_micros=int(gross_micros),
            repay_micros=repay_m,
            treasury_micros=treas_cut,
            creator_micros=creat_cut,
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "ok": True,
        "agent_id": agent_id,
        "gross_micros": int(gross_micros),
        "advance_repaid_micros": repay_m,
        "remaining_advance_micros": new_adv,
        "treasury_royalty_micros": treas_cut,
        "creator_net_micros": creat_cut,
        "conservation_ok": (repay_m + treas_cut + creat_cut == int(gross_micros)),
        "entry_sha256": entry_sha,
    }


def summarize_bank_float(*, db_path: Path = DEFAULT_BANK_DB) -> Dict[str, Any]:
    """Return total active pool balances available for sovereign float yield."""
    conn = _init_db(db_path)
    try:
        row = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(advance_balance_micros),0), COALESCE(SUM(treasury_royalty_micros),0), COALESCE(SUM(creator_claimable_micros),0), COALESCE(SUM(gross_cleared_micros),0) FROM agent_accounts"
        ).fetchone()
        cnt, adv_out, treas_m, creat_m, gross_m = row
    finally:
        conn.close()
    return {
        "accounts_count": int(cnt),
        "outstanding_advances_usd": round(int(adv_out) / 1e6, 6),
        "treasury_royalties_usd": round(int(treas_m) / 1e6, 6),
        "unclaimed_creator_float_usd": round(int(creat_m) / 1e6, 6),
        "total_gross_cleared_usd": round(int(gross_m) / 1e6, 6),
    }
