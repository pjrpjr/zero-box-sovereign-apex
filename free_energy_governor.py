#!/usr/bin/env python3
"""Engine 1A: Free-Energy Capital & Compute Governor (`free_energy_governor.py`).

Central Darwinian router overriding Engines 2, 3, 4 and Mispriced Receivables:
  1. Scores every active track by exact-Fraction Cash Velocity (`$/day/$`).
  2. Reallocates 80% of cloud compute (`omega-submit` manifest) and 80% of
     reinvestment treasury to the top 1-2 highest-velocity winners every 6 hours.
  3. Enforces strict 48h kill switch on 0-external-progress tentacles and logs scars.
  4. Triggers automatic R0 `$100` self-unlock for `G-00` ($29.5k EV ready bounties)
     the moment sovereign cash crosses $100.
"""
from __future__ import annotations

from datetime import datetime, timezone
from fractions import Fraction
import json
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, Mapping, Optional

ROOT = Path(__file__).resolve().parent
DEFAULT_GOV_DB = ROOT / "state" / "free_energy_governor.sqlite3"
DEFAULT_DISPATCH_PATH = ROOT / "state" / "omega_submit_dispatch.json"
DEFAULT_LOCAL_SCAR_LOG = ROOT / "state" / "scar_ledger.jsonl"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _init_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS governor_tracks (
            track_id TEXT PRIMARY KEY,
            engine_name TEXT NOT NULL,
            status TEXT NOT NULL,
            started_at_epoch INTEGER NOT NULL,
            settleable_usd TEXT NOT NULL,
            p_clear TEXT NOT NULL,
            days_to_cash TEXT NOT NULL,
            compute_cost_usd TEXT NOT NULL,
            capital_locked_usd TEXT NOT NULL,
            external_proofs_count INTEGER NOT NULL,
            cash_velocity REAL NOT NULL,
            allocated_compute_pct INTEGER NOT NULL,
            allocated_capital_pct INTEGER NOT NULL,
            updated_at_utc TEXT NOT NULL
        )
        """
    )
    return conn


def compute_cash_velocity(
    settleable_usd: Fraction,
    p_clear: Fraction,
    days_to_cash: Fraction,
    compute_cost_usd: Fraction,
    capital_locked_usd: Fraction,
) -> Fraction:
    """Exact rational Cash Velocity = (Settleable * P_clear) / (Days * (Compute + Capital))."""
    if settleable_usd <= 0 or p_clear <= 0:
        return Fraction(0)
    days_eff = max(Fraction(1, 24), days_to_cash)  # >= 1 hour floor
    denom_cap = max(Fraction(1, 100), compute_cost_usd + capital_locked_usd)  # >= $0.01 floor
    return (settleable_usd * p_clear) / (days_eff * denom_cap)


def upsert_track_telemetry(
    track_id: str,
    engine_name: str,
    *,
    settleable_usd: str | float | int | Fraction,
    p_clear: str | float | int | Fraction,
    days_to_cash: str | float | int | Fraction,
    compute_cost_usd: str | float | int | Fraction,
    capital_locked_usd: str | float | int | Fraction,
    external_proofs_count: int = 0,
    started_at_epoch: Optional[int] = None,
    db_path: Path = DEFAULT_GOV_DB,
) -> Dict[str, Any]:
    """Persist live track economics into SQLite WAL."""
    ts = int(started_at_epoch if started_at_epoch is not None else datetime.now(timezone.utc).timestamp())
    s_usd = Fraction(str(settleable_usd))
    p_cl = min(Fraction(1), max(Fraction(0), Fraction(str(p_clear))))
    days = Fraction(str(days_to_cash))
    comp = Fraction(str(compute_cost_usd))
    cap = Fraction(str(capital_locked_usd))
    vel = compute_cash_velocity(s_usd, p_cl, days, comp, cap)

    conn = _init_db(db_path)
    try:
        conn.execute(
            """
            INSERT INTO governor_tracks
            (track_id, engine_name, status, started_at_epoch, settleable_usd, p_clear,
             days_to_cash, compute_cost_usd, capital_locked_usd, external_proofs_count,
             cash_velocity, allocated_compute_pct, allocated_capital_pct, updated_at_utc)
            VALUES (?, ?, 'ACTIVE', ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?)
            ON CONFLICT(track_id) DO UPDATE SET
                engine_name=excluded.engine_name,
                settleable_usd=excluded.settleable_usd,
                p_clear=excluded.p_clear,
                days_to_cash=excluded.days_to_cash,
                compute_cost_usd=excluded.compute_cost_usd,
                capital_locked_usd=excluded.capital_locked_usd,
                external_proofs_count=excluded.external_proofs_count,
                cash_velocity=excluded.cash_velocity,
                updated_at_utc=excluded.updated_at_utc
            """,
            (
                track_id,
                engine_name,
                ts,
                str(s_usd),
                str(p_cl),
                str(days),
                str(comp),
                str(cap),
                int(external_proofs_count),
                round(float(vel), 6),
                _utc_now(),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return {"track_id": track_id, "cash_velocity": round(float(vel), 6)}


def rebalance_compute_and_capital(
    *,
    treasury_available_usd: float = 0.0,
    db_path: Path = DEFAULT_GOV_DB,
    dispatch_path: Path = DEFAULT_DISPATCH_PATH,
    scar_log_path: Path = DEFAULT_LOCAL_SCAR_LOG,
    now_epoch: Optional[int] = None,
) -> Dict[str, Any]:
    """Apply 80/20 winner allocation, 48h kill switch, and R0 $100 G-00 self-unlock trigger."""
    ts = int(now_epoch if now_epoch is not None else datetime.now(timezone.utc).timestamp())
    conn = _init_db(db_path)
    killed: List[str] = []
    active_rows: List[Dict[str, Any]] = []

    try:
        rows = conn.execute(
            "SELECT track_id, engine_name, status, started_at_epoch, settleable_usd, external_proofs_count, cash_velocity FROM governor_tracks"
        ).fetchall()
        for tid, eng, st, started, sett_s, proofs_cnt, vel in rows:
            age_h = max(0.0, (ts - int(started)) / 3600.0)
            sett_val = Fraction(sett_s)
            if st != "KILLED" and age_h >= 48.0 and sett_val <= 0 and int(proofs_cnt) == 0:
                conn.execute("UPDATE governor_tracks SET status='KILLED', allocated_compute_pct=0, allocated_capital_pct=0, updated_at_utc=? WHERE track_id=?", (_utc_now(), tid))
                killed.append(tid)
                scar_log_path.parent.mkdir(parents=True, exist_ok=True)
                with scar_log_path.open("a", encoding="utf-8") as sf:
                    sf.write(json.dumps({"ts_utc": _utc_now(), "track_id": tid, "reason": "48H_ZERO_EXTERNAL_PROGRESS_KILL"}, ensure_ascii=False) + "\n")
            elif st != "KILLED":
                active_rows.append({
                    "track_id": tid,
                    "engine_name": eng,
                    "age_hours": round(age_h, 2),
                    "cash_velocity": float(vel),
                    "settleable_usd": float(sett_val),
                    "external_proofs_count": int(proofs_cnt),
                })

        active_rows.sort(key=lambda x: (x["cash_velocity"], x["external_proofs_count"]), reverse=True)
        n = len(active_rows)
        if n > 0:
            winners = active_rows[: min(2, n)]
            explorers = active_rows[min(2, n) :]
            win_pool = 80 if explorers else 100
            exp_pool = 100 - win_pool

            for i, w in enumerate(winners):
                share = (win_pool // len(winners)) + (win_pool % len(winners) if i == 0 else 0)
                w["allocated_compute_pct"] = share
                w["allocated_capital_pct"] = share
            for i, ex in enumerate(explorers):
                share = (exp_pool // len(explorers)) + (exp_pool % len(explorers) if i == 0 else 0)
                ex["allocated_compute_pct"] = share
                ex["allocated_capital_pct"] = share

            for item in winners + explorers:
                conn.execute(
                    "UPDATE governor_tracks SET allocated_compute_pct=?, allocated_capital_pct=?, updated_at_utc=? WHERE track_id=?",
                    (item["allocated_compute_pct"], item["allocated_capital_pct"], _utc_now(), item["track_id"]),
                )
        conn.commit()
    finally:
        conn.close()

    g00_self_unlock_ready = treasury_available_usd >= 100.0
    dispatch_manifest = {
        "rebalanced_at_utc": _utc_now(),
        "rule": "80_20_cash_velocity_winner_take_most",
        "treasury_available_usd": round(treasury_available_usd, 4),
        "r0_g00_self_unlock_100usd_ready": g00_self_unlock_ready,
        "r0_g00_action": "SUBMIT_ALCH02_HARVEST_29K_EV" if g00_self_unlock_ready else "ACCUMULATING_FIRST_100_USD",
        "killed_48h_tracks": killed,
        "omega_submit_priorities": [
            {
                "track_id": r["track_id"],
                "engine_name": r["engine_name"],
                "compute_pct": r["allocated_compute_pct"],
                "capital_pct": r["allocated_capital_pct"],
                "cash_velocity": r["cash_velocity"],
                "capital_usd": round(treasury_available_usd * r["allocated_capital_pct"] / 100.0, 2),
            }
            for r in active_rows
        ],
    }
    dispatch_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = dispatch_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(dispatch_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(dispatch_path)
    return dispatch_manifest
