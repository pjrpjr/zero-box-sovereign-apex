#!/usr/bin/env python3
"""Engine 1A (Production): Live Free-Energy Capital Governor & 80/20 Allocator.

Polls REAL live treasury & revenue telemetry with zero synthetic fallback constants:
  1. Base Mainnet USDC + ETH gas balances of treasury wallet
     `0x3A12566500467fa34987BB54791E450680Aa4d7B` via live Base RPC (`eth_call`).
  2. Base Mainnet Aave V3 USDC Supply APY (`0xA238Dd80C259a72e81d7e4664a9801593F98d1c5`).
  3. Live Causal Bazaar seller earnings for `p2p_9c0d3f3e50ff` via public Store API
     (`/card/<card_id>` + `/x402/credit`) persisted into SQLite WAL cash ledger.
  4. Live Engine 3 `species_roas.sqlite3` (C-end species spend, revenue, ROAS, kills).
  5. Live Engine 4 `agent_capital_bank.sqlite3` (advances, royalties, creator float).
  6. Live Engine 1 `factoring_clearing.sqlite3` (deterministic receivables intake ledger).

Computes exact-`Fraction` Cash Velocity (`$/day/$`), executes real 80/20 compute and
capital priority allocation (integrating with `omega-cp status` / `set-meta` and
explicitly armed `omega-submit` dispatch without spawning rogue LLM loops), and enforces
the strict 48h zero-external-progress kill switch appending structured scars to
`state/scar_ledger.jsonl`.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

ENGINE1_DIR = Path(__file__).resolve().parent
REPO_ROOT = ENGINE1_DIR.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from net_pipe import _racknerd_py, fetch_json_with_receipt, is_us_cloud_host, json_rpc_call
from sovereign_yield_float import (
    AAVE_V3_BASE_POOL,
    BASE_RPC_URL,
    BASE_USDC_CONTRACT,
    TREASURY_WALLET,
    decode_aave_v3_liquidity_rate_apy,
)

DEFAULT_STATE_DIR = REPO_ROOT / "state"
DEFAULT_GOV_DB = DEFAULT_STATE_DIR / "free_energy_governor.sqlite3"
DEFAULT_DISPATCH_PATH = DEFAULT_STATE_DIR / "omega_submit_dispatch.json"
DEFAULT_SCAR_LOG = DEFAULT_STATE_DIR / "scar_ledger.jsonl"
DEFAULT_BAZAAR_LEDGER_DB = DEFAULT_STATE_DIR / "bazaar_cash_ledger.sqlite3"
DEFAULT_ROAS_DB = DEFAULT_STATE_DIR / "species_roas.sqlite3"
DEFAULT_BANK_DB = DEFAULT_STATE_DIR / "agent_capital_bank.sqlite3"
DEFAULT_FACTORING_DB = DEFAULT_STATE_DIR / "factoring_clearing.sqlite3"
DEFAULT_LIVE_STATE_PATH = DEFAULT_STATE_DIR / "engine1_governor_live.json"
DEFAULT_L0_BOUNTY_STRIKES_PATH = DEFAULT_STATE_DIR / "l0_bounty_strikes.json"
DEFAULT_BRIDGE_SEAT_KEY_PATH = Path("/root/ainaive-work/bazaar-hand-runner/state/.bridge_seat_key")
CREEM_ORDER_DB_CANDIDATES: Tuple[str, ...] = (
    "species_roas.sqlite3",
    "creem_orders.sqlite3",
    "species_checkout_orders.sqlite3",
)

BAZAAR_STORE_URL = os.environ.get("BAZAAR_STORE_URL", "https://bazaar.fastmesh.dev").rstrip("/")
DEFAULT_BAZAAR_SELLER_ID = os.environ.get("APEX_BAZAAR_SELLER_ID", "p2p_9c0d3f3e50ff")
DEFAULT_SELLER_CARD_IDS: Tuple[str, ...] = (
    "zero_box_precog_multi_registry_v1",
    "zero_box_viral_species_hook_miner_v1",
    "zero_box_agent_royalty_float_bank_v1",
)
MICROS_PER_USD = Fraction(1_000_000)

# Operational track scheduling parameters (no synthetic revenue fabrication; revenue comes strictly from live DBs/APIs)
TRACK_SCHEDULE_PROFILES: Dict[str, Dict[str, Any]] = {
    "engine2_precog_cannon": {
        "engine_name": "CausalPrecognitionCannon",
        "baseline_p_clear": Fraction(35, 100),
        "days_to_cash": Fraction(1),
        "compute_cost": Fraction(1, 2),
    },
    "engine3_c_end_viral_factory": {
        "engine_name": "NegativeCACSpeciesFactory",
        "baseline_p_clear": Fraction(95, 100),
        "days_to_cash": Fraction(1),
        "compute_cost": Fraction(1, 4),
    },
    "engine4_agent_capital_bank": {
        "engine_name": "PlanetaryAgentCapitalBank",
        "baseline_p_clear": Fraction(99, 100),
        "days_to_cash": Fraction(1),
        "compute_cost": Fraction(1, 4),
    },
    "engine1_receivables_factoring": {
        "engine_name": "OPMReceivablesFactoring",
        "baseline_p_clear": Fraction(88, 100),
        "days_to_cash": Fraction(45),
        "compute_cost": Fraction(1, 5),
    },
    "l0_bounty_seed_ignition": {
        "engine_name": "L0BountySeedSniper",
        "baseline_p_clear": Fraction(65, 100),
        "days_to_cash": Fraction(7),
        "compute_cost": Fraction(1, 10),
    },
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pad32_addr(addr: str) -> str:
    return addr.lower().removeprefix("0x").rjust(64, "0")


def _to_fraction(value: str | int | float | Fraction) -> Fraction:
    if isinstance(value, Fraction):
        return value
    return Fraction(str(value))


def _micros_to_usd_float(micros: Optional[int]) -> Optional[float]:
    if micros is None:
        return None
    return round(float(Fraction(int(micros), 1_000_000)), 6)


def _init_governor_db(db_path: Path) -> sqlite3.Connection:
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
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS governor_rebalance_history (
            seq INTEGER PRIMARY KEY AUTOINCREMENT,
            rebalanced_at_utc TEXT NOT NULL,
            treasury_available_usd TEXT NOT NULL,
            active_tracks_count INTEGER NOT NULL,
            killed_tracks_json TEXT NOT NULL,
            dispatch_sha256 TEXT NOT NULL,
            omega_cp_synced INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS governor_submit_dedup (
            dedup_key TEXT PRIMARY KEY,
            job_id TEXT NOT NULL,
            track_id TEXT NOT NULL,
            priority INTEGER NOT NULL,
            window_id TEXT NOT NULL,
            submitted INTEGER NOT NULL,
            returncode INTEGER,
            stdout_snippet TEXT NOT NULL DEFAULT '',
            created_at_utc TEXT NOT NULL
        )
        """
    )
    return conn


def _init_bazaar_ledger_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS bazaar_seller_receipts (
            run_id TEXT PRIMARY KEY,
            seller_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            outcome TEXT NOT NULL,
            caller_kind TEXT NOT NULL,
            paid_micros INTEGER NOT NULL,
            receipt_sig TEXT NOT NULL,
            created_at TEXT NOT NULL,
            recorded_at_utc TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS bazaar_wallet_sweeps (
            sweep_id TEXT PRIMARY KEY,
            seller_id TEXT NOT NULL,
            topup_id TEXT NOT NULL,
            swept_micros INTEGER NOT NULL,
            earned_total_micros INTEGER,
            earned_swept_micros INTEGER,
            earned_unswept_micros INTEGER,
            balance_micros INTEGER,
            status_code TEXT NOT NULL,
            recorded_at_utc TEXT NOT NULL
        )
        """
    )
    return conn


def compute_exact_cash_velocity(
    settleable_usd: str | int | float | Fraction,
    p_clear: str | int | float | Fraction,
    days_to_cash: str | int | float | Fraction,
    compute_cost_usd: str | int | float | Fraction,
    capital_locked_usd: str | int | float | Fraction,
) -> Fraction:
    """Exact rational Cash Velocity = (Settleable * P_clear) / (Days * (Compute + Capital)).

    Units: `$/day/$` (expected daily cash return per dollar of compute + locked capital).
    Floors: `days_to_cash >= 1/24` day (1 hour), `compute + capital >= $0.01`.
    """
    sett = _to_fraction(settleable_usd)
    prob = min(Fraction(1), max(Fraction(0), _to_fraction(p_clear)))
    days = _to_fraction(days_to_cash)
    comp = max(Fraction(0), _to_fraction(compute_cost_usd))
    cap = max(Fraction(0), _to_fraction(capital_locked_usd))
    if sett <= 0 or prob <= 0:
        return Fraction(0)
    days_eff = max(Fraction(1, 24), days)
    denom_cap = max(Fraction(1, 100), comp + cap)
    return (sett * prob) / (days_eff * denom_cap)


def poll_base_usdc_balance(
    *,
    wallet: str = TREASURY_WALLET,
    rpc_url: str = BASE_RPC_URL,
    timeout_s: int = 15,
) -> Dict[str, Any]:
    """Query LIVE Base Mainnet USDC & ETH balances via JSON-RPC. Emits None on RPC failure."""
    ts = _utc_now()
    try:
        bal_call = "0x70a08231" + _pad32_addr(wallet)
        raw_usdc, rec_usdc = json_rpc_call(
            rpc_url,
            "eth_call",
            [{"to": BASE_USDC_CONTRACT, "data": bal_call}, "latest"],
            timeout_s=timeout_s,
        )
        raw_eth, rec_eth = json_rpc_call(
            rpc_url,
            "eth_getBalance",
            [wallet, "latest"],
            timeout_s=timeout_s,
        )
        usdc_micros = int(str(raw_usdc or "0x0"), 16)
        eth_wei = int(str(raw_eth or "0x0"), 16)
        usdc_frac = Fraction(usdc_micros, 1_000_000)
        eth_frac = Fraction(eth_wei, 10**18)
        return {
            "ok": True,
            "checked_at_utc": ts,
            "network": "eip155:8453",
            "wallet": wallet,
            "usdc_contract": BASE_USDC_CONTRACT,
            "usdc_micros": usdc_micros,
            "usdc_exact": f"{usdc_frac.numerator}/{usdc_frac.denominator}",
            "usdc_usd": round(float(usdc_frac), 6),
            "eth_wei": str(eth_wei),
            "eth_balance": round(float(eth_frac), 8),
            "rpc_receipts": [rec_usdc["raw_http_sha256"], rec_eth["raw_http_sha256"]],
        }
    except Exception as exc:
        return {
            "ok": False,
            "checked_at_utc": ts,
            "network": "eip155:8453",
            "wallet": wallet,
            "usdc_contract": BASE_USDC_CONTRACT,
            "usdc_micros": None,
            "usdc_exact": None,
            "usdc_usd": None,
            "eth_wei": None,
            "eth_balance": None,
            "error": str(exc),
        }


def poll_base_aave_v3_hurdle(
    *,
    rpc_url: str = BASE_RPC_URL,
    timeout_s: int = 15,
) -> Dict[str, Any]:
    """Query LIVE Base Mainnet Aave V3 USDC Supply APY hurdle. Emits None on RPC failure."""
    ts = _utc_now()
    try:
        reserve_call = "0x35ea6a75" + _pad32_addr(BASE_USDC_CONTRACT)
        raw_res, rpc_rec = json_rpc_call(
            rpc_url,
            "eth_call",
            [{"to": AAVE_V3_BASE_POOL, "data": reserve_call}, "latest"],
            timeout_s=timeout_s,
        )
        decoded = decode_aave_v3_liquidity_rate_apy(str(raw_res))
        return {
            "ok": True,
            "checked_at_utc": ts,
            "protocol": "Aave V3 Base Mainnet",
            "pool_address": AAVE_V3_BASE_POOL,
            "asset_address": BASE_USDC_CONTRACT,
            **decoded,
            "rpc_receipt": rpc_rec["raw_http_sha256"],
        }
    except Exception as exc:
        return {
            "ok": False,
            "checked_at_utc": ts,
            "protocol": "Aave V3 Base Mainnet",
            "pool_address": AAVE_V3_BASE_POOL,
            "asset_address": BASE_USDC_CONTRACT,
            "liquidity_rate_ray": None,
            "supply_apr_pct": None,
            "supply_apy_pct": None,
            "error": str(exc),
        }


def _discover_seller_card_ids(repo_root: Path = REPO_ROOT) -> List[str]:
    card_state = repo_root / "CARD_STATE.json"
    if card_state.is_file():
        try:
            doc = json.loads(card_state.read_text(encoding="utf-8"))
            ids = doc.get("byproduct_bazaar_ids")
            if isinstance(ids, list) and ids:
                return [str(x).strip() for x in ids if str(x).strip()]
        except (OSError, ValueError):
            pass
    return list(DEFAULT_SELLER_CARD_IDS)


def record_bazaar_receipt_to_ledger(
    *,
    run_id: str,
    seller_id: str,
    card_id: str,
    outcome: str,
    caller_kind: str,
    paid_micros: int,
    receipt_sig: str,
    created_at: str,
    ledger_db_path: Path = DEFAULT_BAZAAR_LEDGER_DB,
) -> None:
    """Idempotently persist a verified Bazaar seller receipt into SQLite WAL."""
    conn = _init_bazaar_ledger_db(ledger_db_path)
    try:
        conn.execute(
            """
            INSERT INTO bazaar_seller_receipts
            (run_id, seller_id, card_id, outcome, caller_kind, paid_micros, receipt_sig, created_at, recorded_at_utc)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_id) DO UPDATE SET
                outcome=excluded.outcome,
                paid_micros=excluded.paid_micros,
                receipt_sig=excluded.receipt_sig,
                recorded_at_utc=excluded.recorded_at_utc
            """,
            (
                run_id,
                seller_id,
                card_id,
                outcome,
                caller_kind,
                int(paid_micros),
                receipt_sig,
                created_at,
                _utc_now(),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def record_bazaar_sweep_to_ledger(
    *,
    seller_id: str,
    topup_id: str,
    swept_micros: int,
    earned_total_micros: Optional[int],
    earned_swept_micros: Optional[int],
    earned_unswept_micros: Optional[int],
    balance_micros: Optional[int],
    status_code: str,
    ledger_db_path: Path = DEFAULT_BAZAAR_LEDGER_DB,
) -> None:
    """Idempotently record a Bazaar seller wallet sweep or live balance observation into SQLite WAL."""
    ts = _utc_now()
    sweep_key = topup_id.strip() if topup_id and topup_id.strip() else f"obs:{seller_id}:{status_code}"
    conn = _init_bazaar_ledger_db(ledger_db_path)
    try:
        conn.execute(
            """
            INSERT INTO bazaar_wallet_sweeps
            (sweep_id, seller_id, topup_id, swept_micros, earned_total_micros,
             earned_swept_micros, earned_unswept_micros, balance_micros, status_code, recorded_at_utc)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(sweep_id) DO UPDATE SET
                swept_micros=excluded.swept_micros,
                earned_total_micros=COALESCE(excluded.earned_total_micros, bazaar_wallet_sweeps.earned_total_micros),
                earned_swept_micros=COALESCE(excluded.earned_swept_micros, bazaar_wallet_sweeps.earned_swept_micros),
                earned_unswept_micros=COALESCE(excluded.earned_unswept_micros, bazaar_wallet_sweeps.earned_unswept_micros),
                balance_micros=COALESCE(excluded.balance_micros, bazaar_wallet_sweeps.balance_micros),
                status_code=excluded.status_code,
                recorded_at_utc=excluded.recorded_at_utc
            """,
            (
                sweep_key,
                seller_id,
                topup_id or "",
                int(swept_micros),
                int(earned_total_micros) if earned_total_micros is not None else None,
                int(earned_swept_micros) if earned_swept_micros is not None else None,
                int(earned_unswept_micros) if earned_unswept_micros is not None else None,
                int(balance_micros) if balance_micros is not None else None,
                str(status_code),
                ts,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def summarize_bazaar_wallet_sweeps(
    ledger_db_path: Path = DEFAULT_BAZAAR_LEDGER_DB,
    *,
    seller_id: str = DEFAULT_BAZAAR_SELLER_ID,
) -> Dict[str, Any]:
    """Summarize durable Bazaar 0%-rake sweep receipts & latest observed seller balance."""
    if not ledger_db_path.is_file():
        return {
            "available": False,
            "sweeps_count": 0,
            "total_swept_micros": None,
            "latest_balance_micros": None,
            "max_earned_total_micros": None,
            "last_topup_id": None,
            "last_recorded_at_utc": None,
        }
    conn = _init_bazaar_ledger_db(ledger_db_path)
    try:
        agg = conn.execute(
            """
            SELECT
                SUM(CASE WHEN topup_id != '' AND swept_micros > 0 THEN 1 ELSE 0 END),
                COALESCE(SUM(CASE WHEN topup_id != '' AND swept_micros > 0 THEN swept_micros ELSE 0 END), 0),
                MAX(earned_total_micros),
                MAX(balance_micros)
            FROM bazaar_wallet_sweeps
            WHERE seller_id = ?
            """,
            (seller_id,),
        ).fetchone()
        latest_row = conn.execute(
            """
            SELECT balance_micros, topup_id, recorded_at_utc
            FROM bazaar_wallet_sweeps
            WHERE seller_id = ?
            ORDER BY recorded_at_utc DESC
            LIMIT 1
            """,
            (seller_id,),
        ).fetchone()
        last_topup = conn.execute(
            """
            SELECT topup_id
            FROM bazaar_wallet_sweeps
            WHERE seller_id = ? AND topup_id != ''
            ORDER BY recorded_at_utc DESC
            LIMIT 1
            """,
            (seller_id,),
        ).fetchone()
    finally:
        conn.close()

    if latest_row is None:
        return {
            "available": False,
            "sweeps_count": 0,
            "total_swept_micros": None,
            "latest_balance_micros": None,
            "max_earned_total_micros": None,
            "last_topup_id": None,
            "last_recorded_at_utc": None,
        }
    sweeps_cnt = int(agg[0] or 0)
    total_swept = int(agg[1] or 0)
    max_earned = int(agg[2]) if agg[2] is not None else None
    latest_bal = int(latest_row[0]) if latest_row[0] is not None else (int(agg[3]) if agg[3] is not None else None)
    return {
        "available": True,
        "sweeps_count": sweeps_cnt,
        "total_swept_micros": total_swept,
        "latest_balance_micros": latest_bal,
        "max_earned_total_micros": max_earned,
        "last_topup_id": str(last_topup[0]) if last_topup and last_topup[0] else None,
        "last_recorded_at_utc": str(latest_row[2]) if latest_row[2] else None,
    }


def _read_seat_key_in_memory(seat_key_path: Optional[Path] = None) -> str:
    """Load Bazaar bridge seat key strictly into memory (NEVER log, return, or echo)."""
    if seat_key_path is not None and seat_key_path.is_file():
        try:
            return seat_key_path.read_text(encoding="utf-8").strip()
        except OSError:
            return ""
    env_key = os.environ.get("BAZAAR_SELLER_KEY", "").strip()
    if env_key:
        return env_key
    if DEFAULT_BRIDGE_SEAT_KEY_PATH.is_file():
        try:
            return DEFAULT_BRIDGE_SEAT_KEY_PATH.read_text(encoding="utf-8").strip()
        except OSError:
            return ""
    return ""


def sweep_bazaar_seller_earnings(
    *,
    seller_id: str = DEFAULT_BAZAAR_SELLER_ID,
    store_base_url: str = BAZAAR_STORE_URL,
    ledger_db_path: Path = DEFAULT_BAZAAR_LEDGER_DB,
    seat_key_path: Optional[Path] = None,
    allow_ssh_helper: bool = True,
    timeout_s: int = 15,
) -> Dict[str, Any]:
    """Check `/whoami` and sweep 0%-rake seller earnings via `POST /api/wallet/sweep-earnings`.

    Loads `.bridge_seat_key` strictly in memory (on RackNerd directly or via zero-echo
    in-memory SSH helper when run locally on Mac). NEVER echoes or logs raw credentials.
    Handles HTTP 400 `nothing_to_sweep` cleanly as `swept_micros=0`.
    """
    import urllib.error
    import urllib.request

    ts = _utc_now()
    base = store_base_url.rstrip("/")
    local_key = _read_seat_key_in_memory(seat_key_path)

    def _call_direct(api_key: str) -> Dict[str, Any]:
        hdrs = {
            "Authorization": f"Bearer {api_key}",
            "X-API-Key": api_key,
            "Content-Type": "application/json",
            "User-Agent": "ZeroBoxGovernorSweeper/2.0",
        }
        whoami_obj: Dict[str, Any] = {}
        try:
            req_w = urllib.request.Request(f"{base}/whoami", headers=hdrs, method="GET")
            with urllib.request.urlopen(req_w, timeout=timeout_s) as resp:
                whoami_obj = json.loads(resp.read(16384).decode("utf-8", "replace"))
        except urllib.error.HTTPError as exc:
            try:
                return {"ok": False, "error": f"whoami_http_{exc.code}", "status_code": "WHOAMI_ERROR"}
            finally:
                exc.close()
        except Exception as exc:
            return {"ok": False, "error": f"whoami_err:{exc}", "status_code": "WHOAMI_ERROR"}

        owner_id = str(whoami_obj.get("owner_id") or seller_id)
        pre_balance = int(whoami_obj["balance_micros"]) if whoami_obj.get("balance_micros") is not None else None
        inflight = (
            int(whoami_obj["inflight_reserved_micros"])
            if whoami_obj.get("inflight_reserved_micros") is not None
            else None
        )

        sweep_req = urllib.request.Request(
            f"{base}/api/wallet/sweep-earnings",
            data=b"{}",
            headers=hdrs,
            method="POST",
        )
        try:
            with urllib.request.urlopen(sweep_req, timeout=timeout_s) as sresp:
                sdata = json.loads(sresp.read(16384).decode("utf-8", "replace"))
                swept_m = int(sdata.get("swept_micros") or 0)
                bal_m = int(sdata["balance_micros"]) if sdata.get("balance_micros") is not None else pre_balance
                return {
                    "ok": bool(sdata.get("ok", True)),
                    "owner_id": owner_id,
                    "status_code": "SWEPT" if swept_m > 0 else "NO_DELTA",
                    "topup_id": str(sdata.get("topup_id") or ""),
                    "swept_micros": swept_m,
                    "earned_total_micros": (
                        int(sdata["earned_total_micros"]) if sdata.get("earned_total_micros") is not None else None
                    ),
                    "earned_swept_micros": (
                        int(sdata["earned_swept_micros"]) if sdata.get("earned_swept_micros") is not None else None
                    ),
                    "earned_unswept_micros": (
                        int(sdata["earned_unswept_micros"]) if sdata.get("earned_unswept_micros") is not None else 0
                    ),
                    "balance_micros": bal_m,
                    "inflight_reserved_micros": inflight,
                    "transport": "direct_in_memory",
                }
        except urllib.error.HTTPError as exc:
            try:
                err_raw = exc.read(4096).decode("utf-8", "replace")
            finally:
                exc.close()
            err_obj: Dict[str, Any] = {}
            try:
                err_obj = json.loads(err_raw)
            except ValueError:
                err_obj = {}
            code = str(err_obj.get("code") or "")
            if exc.code == 400 and code == "nothing_to_sweep":
                return {
                    "ok": True,
                    "owner_id": owner_id,
                    "status_code": "NOTHING_TO_SWEEP",
                    "topup_id": "",
                    "swept_micros": 0,
                    "earned_total_micros": None,
                    "earned_swept_micros": None,
                    "earned_unswept_micros": 0,
                    "balance_micros": pre_balance,
                    "inflight_reserved_micros": inflight,
                    "transport": "direct_in_memory",
                }
            return {
                "ok": False,
                "owner_id": owner_id,
                "status_code": f"SWEEP_HTTP_{exc.code}",
                "error": code or f"http_{exc.code}",
                "balance_micros": pre_balance,
                "transport": "direct_in_memory",
            }
        except Exception as exc:
            return {
                "ok": False,
                "owner_id": owner_id,
                "status_code": "SWEEP_ERROR",
                "error": str(exc),
                "balance_micros": pre_balance,
                "transport": "direct_in_memory",
            }

    outcome: Dict[str, Any]
    if local_key:
        outcome = _call_direct(local_key)
    elif not is_us_cloud_host() and allow_ssh_helper and seat_key_path is None:
        # Execute zero-echo sweep strictly inside RackNerd process memory so key never crosses SSH stdout
        remote_worker = (
            "import json,sys,urllib.request,urllib.error\n"
            "from pathlib import Path\n"
            "cfg=json.loads(sys.stdin.read())\n"
            "kp=Path(cfg['key_path'])\n"
            "if not kp.is_file():\n"
            "  print(json.dumps({'ok':False,'status_code':'SEAT_KEY_MISSING'})); sys.exit(0)\n"
            "k=kp.read_text(encoding='utf-8').strip()\n"
            "base=cfg['base'].rstrip('/')\n"
            "hdrs={'Authorization':f'Bearer {k}','X-API-Key':k,'Content-Type':'application/json','User-Agent':'ZeroBoxGovSweeper/2.0'}\n"
            "try:\n"
            "  with urllib.request.urlopen(urllib.request.Request(base+'/whoami',headers=hdrs,method='GET'),timeout=cfg['timeout']) as r:\n"
            "    w=json.loads(r.read(16384).decode('utf-8','replace'))\n"
            "except Exception as e:\n"
            "  print(json.dumps({'ok':False,'status_code':'WHOAMI_ERROR','error':str(e)})); sys.exit(0)\n"
            "owner=str(w.get('owner_id') or cfg['seller_id'])\n"
            "pre_bal=int(w['balance_micros']) if w.get('balance_micros') is not None else None\n"
            "infl=int(w['inflight_reserved_micros']) if w.get('inflight_reserved_micros') is not None else None\n"
            "try:\n"
            "  with urllib.request.urlopen(urllib.request.Request(base+'/api/wallet/sweep-earnings',data=b'{}',headers=hdrs,method='POST'),timeout=cfg['timeout']) as r:\n"
            "    s=json.loads(r.read(16384).decode('utf-8','replace'))\n"
            "    sm=int(s.get('swept_micros') or 0)\n"
            "    out={'ok':bool(s.get('ok',True)),'owner_id':owner,'status_code':'SWEPT' if sm>0 else 'NO_DELTA','topup_id':str(s.get('topup_id') or ''),'swept_micros':sm,'earned_total_micros':s.get('earned_total_micros'),'earned_swept_micros':s.get('earned_swept_micros'),'earned_unswept_micros':s.get('earned_unswept_micros',0),'balance_micros':s.get('balance_micros',pre_bal),'inflight_reserved_micros':infl,'transport':'racknerd_in_memory_helper'}\n"
            "    print(json.dumps(out))\n"
            "except urllib.error.HTTPError as e:\n"
            "  raw=e.read(4096).decode('utf-8','replace')\n"
            "  try: eo=json.loads(raw)\n"
            "  except Exception: eo={}\n"
            "  if e.code==400 and eo.get('code')=='nothing_to_sweep':\n"
            "    print(json.dumps({'ok':True,'owner_id':owner,'status_code':'NOTHING_TO_SWEEP','topup_id':'','swept_micros':0,'earned_total_micros':None,'earned_swept_micros':None,'earned_unswept_micros':0,'balance_micros':pre_bal,'inflight_reserved_micros':infl,'transport':'racknerd_in_memory_helper'}))\n"
            "  else:\n"
            "    print(json.dumps({'ok':False,'owner_id':owner,'status_code':f'SWEEP_HTTP_{e.code}','error':str(eo.get('code') or e.code),'balance_micros':pre_bal,'transport':'racknerd_in_memory_helper'}))\n"
            "except Exception as e:\n"
            "  print(json.dumps({'ok':False,'owner_id':owner,'status_code':'SWEEP_ERROR','error':str(e),'balance_micros':pre_bal,'transport':'racknerd_in_memory_helper'}))\n"
        )
        outcome = _racknerd_py(
            remote_worker,
            {
                "key_path": str(DEFAULT_BRIDGE_SEAT_KEY_PATH),
                "base": base,
                "seller_id": seller_id,
                "timeout": timeout_s,
            },
            timeout_s=timeout_s + 12,
        )
    else:
        outcome = {
            "ok": False,
            "owner_id": seller_id,
            "status_code": "SEAT_KEY_UNAVAILABLE",
            "swept_micros": None,
            "balance_micros": None,
            "transport": "none",
        }

    outcome["checked_at_utc"] = ts
    if outcome.get("swept_micros") is not None:
        outcome["swept_usd"] = _micros_to_usd_float(int(outcome["swept_micros"]))
    else:
        outcome["swept_usd"] = None
    if outcome.get("balance_micros") is not None:
        outcome["balance_usd"] = _micros_to_usd_float(int(outcome["balance_micros"]))
    else:
        outcome["balance_usd"] = None

    if outcome.get("ok") and outcome.get("balance_micros") is not None:
        record_bazaar_sweep_to_ledger(
            seller_id=str(outcome.get("owner_id") or seller_id),
            topup_id=str(outcome.get("topup_id") or ""),
            swept_micros=int(outcome.get("swept_micros") or 0),
            earned_total_micros=(
                int(outcome["earned_total_micros"]) if outcome.get("earned_total_micros") is not None else None
            ),
            earned_swept_micros=(
                int(outcome["earned_swept_micros"]) if outcome.get("earned_swept_micros") is not None else None
            ),
            earned_unswept_micros=(
                int(outcome["earned_unswept_micros"]) if outcome.get("earned_unswept_micros") is not None else None
            ),
            balance_micros=int(outcome["balance_micros"]),
            status_code=str(outcome.get("status_code") or "OBSERVED"),
            ledger_db_path=ledger_db_path,
        )
    return outcome


def poll_bazaar_seller_earnings(
    *,
    seller_id: str = DEFAULT_BAZAAR_SELLER_ID,
    card_ids: Optional[Sequence[str]] = None,
    ledger_db_path: Path = DEFAULT_BAZAAR_LEDGER_DB,
    store_base_url: str = BAZAAR_STORE_URL,
    wallet: str = TREASURY_WALLET,
    query_live_api: bool = True,
    timeout_s: int = 12,
) -> Dict[str, Any]:
    """Poll LIVE Causal Bazaar seller earnings for `p2p_9c0d3f3e50ff` via Store API + SQLite WAL ledger.

    Emits `None` for API metrics if the live Store API is unreachable; never fabricates constants.
    """
    ts = _utc_now()
    cards_to_check = list(card_ids) if card_ids is not None else _discover_seller_card_ids()
    live_cards: List[Dict[str, Any]] = []
    api_errors: List[str] = []
    api_success_count = 0
    x402_credit_micros: Optional[int] = None

    if query_live_api:
        for cid in cards_to_check:
            url = f"{store_base_url}/card/{cid}"
            try:
                rec = fetch_json_with_receipt(url, timeout_s=timeout_s, max_bytes=512_000)
                payload = rec.get("json") or {}
                card_obj = payload.get("card") if isinstance(payload.get("card"), dict) else payload
                if not isinstance(card_obj, dict) or not card_obj.get("card_id"):
                    api_errors.append(f"{cid}:missing_card_body")
                    continue
                owner = str(card_obj.get("owner_id") or "")
                api_success_count += 1
                receipts = card_obj.get("recent_receipts") if isinstance(card_obj.get("recent_receipts"), list) else []
                verified_paid_micros = 0
                verified_paid_runs = 0
                for r in receipts:
                    if not isinstance(r, dict):
                        continue
                    rid = str(r.get("run_id") or "").strip()
                    outcome = str(r.get("outcome") or "")
                    caller_kind = str(r.get("caller_kind") or "")
                    paid_m = int(r.get("paid_micros") or 0)
                    sig = str(r.get("receipt_sig") or "")
                    created = str(r.get("created_at") or "")
                    if rid and owner == seller_id:
                        record_bazaar_receipt_to_ledger(
                            run_id=rid,
                            seller_id=owner,
                            card_id=cid,
                            outcome=outcome,
                            caller_kind=caller_kind,
                            paid_micros=paid_m,
                            receipt_sig=sig,
                            created_at=created,
                            ledger_db_path=ledger_db_path,
                        )
                    if outcome == "ok" and paid_m > 0 and owner == seller_id:
                        verified_paid_micros += paid_m
                        verified_paid_runs += 1
                live_cards.append(
                    {
                        "card_id": cid,
                        "owner_id": owner,
                        "owner_matches": owner == seller_id,
                        "presence_state": str(card_obj.get("presence_state") or ""),
                        "status_tag": str(card_obj.get("status_tag") or ""),
                        "price_micros": int(card_obj.get("price_micros") or 0),
                        "external_paid_ok_count": int(card_obj.get("external_paid_ok_count") or 0),
                        "ok_count": int(card_obj.get("ok_count") or 0),
                        "fail_count": int(card_obj.get("fail_count") or 0),
                        "recent_verified_paid_micros": verified_paid_micros,
                        "recent_verified_paid_runs": verified_paid_runs,
                        "http_sha256": rec["raw_http_sha256"],
                    }
                )
            except Exception as exc:
                api_errors.append(f"{cid}:{exc}")

        try:
            x402_url = f"{store_base_url}/x402/credit?wallet={wallet}"
            x402_rec = fetch_json_with_receipt(x402_url, timeout_s=timeout_s, max_bytes=128_000)
            x402_data = x402_rec.get("json") or {}
            if isinstance(x402_data, dict) and x402_data.get("ok"):
                x402_credit_micros = int(x402_data.get("credit_micros") or 0)
        except Exception as exc:
            api_errors.append(f"x402_credit:{exc}")

    # Summarize durable SQLite WAL ledger + wallet sweeps for seller_id
    ledger_available = ledger_db_path.is_file()
    ledger_total_micros: Optional[int] = None
    ledger_external_micros: Optional[int] = None
    ledger_paid_runs: Optional[int] = None
    if ledger_available:
        conn = _init_bazaar_ledger_db(ledger_db_path)
        try:
            row = conn.execute(
                """
                SELECT
                    COALESCE(SUM(CASE WHEN outcome='ok' THEN paid_micros ELSE 0 END), 0),
                    COALESCE(SUM(CASE WHEN outcome='ok' AND caller_kind='external' THEN paid_micros ELSE 0 END), 0),
                    COALESCE(SUM(CASE WHEN outcome='ok' AND paid_micros > 0 THEN 1 ELSE 0 END), 0)
                FROM bazaar_seller_receipts
                WHERE seller_id = ?
                """,
                (seller_id,),
            ).fetchone()
            ledger_total_micros = int(row[0])
            ledger_external_micros = int(row[1])
            ledger_paid_runs = int(row[2])
        finally:
            conn.close()

    sweep_summary = summarize_bazaar_wallet_sweeps(ledger_db_path, seller_id=seller_id)
    wallet_balance_micros = sweep_summary.get("latest_balance_micros")
    max_earned_micros = sweep_summary.get("max_earned_total_micros")

    api_ok = api_success_count > 0
    candidate_micros: List[int] = []
    if ledger_total_micros is not None:
        candidate_micros.append(ledger_total_micros)
    elif api_ok:
        candidate_micros.append(sum(c["recent_verified_paid_micros"] for c in live_cards))
    if wallet_balance_micros is not None:
        candidate_micros.append(int(wallet_balance_micros))
    if max_earned_micros is not None:
        candidate_micros.append(int(max_earned_micros))

    best_micros = max(candidate_micros) if candidate_micros else None
    return {
        "ok": api_ok or ledger_available,
        "api_ok": api_ok,
        "ledger_available": ledger_available,
        "checked_at_utc": ts,
        "seller_id": seller_id,
        "cards_polled": len(live_cards),
        "cards": live_cards,
        "verified_earnings_micros": best_micros,
        "verified_earnings_usd": _micros_to_usd_float(best_micros),
        "receipt_ledger_micros": ledger_total_micros,
        "wallet_balance_micros": wallet_balance_micros,
        "wallet_balance_usd": _micros_to_usd_float(wallet_balance_micros),
        "total_swept_micros": sweep_summary.get("total_swept_micros"),
        "total_swept_usd": _micros_to_usd_float(sweep_summary.get("total_swept_micros")),
        "last_sweep_topup_id": sweep_summary.get("last_topup_id"),
        "external_caller_earnings_micros": ledger_external_micros,
        "external_caller_earnings_usd": _micros_to_usd_float(ledger_external_micros),
        "verified_paid_runs": ledger_paid_runs,
        "x402_wallet_credit_micros": x402_credit_micros,
        "x402_wallet_credit_usd": _micros_to_usd_float(x402_credit_micros),
        "errors": api_errors,
    }


def poll_creem_verified_orders(state_dir: Path = DEFAULT_STATE_DIR) -> Dict[str, Any]:
    """Read LIVE verified PAID Creem & Base USDC checkout orders from Engine 3 SQLite WAL."""
    ts = _utc_now()
    found_dbs: List[str] = []
    seen_orders: Dict[str, Tuple[str, int]] = {}
    for fname in CREEM_ORDER_DB_CANDIDATES:
        db_path = state_dir / fname
        if not db_path.is_file():
            continue
        conn = sqlite3.connect(str(db_path), timeout=10.0)
        try:
            tbl = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='checkout_orders'"
            ).fetchone()
            if not tbl:
                continue
            found_dbs.append(str(db_path))
            rows = conn.execute(
                "SELECT order_id, rail, amount_micros FROM checkout_orders WHERE status = 'PAID'"
            ).fetchall()
            for oid, rail, amt in rows:
                seen_orders[str(oid)] = (str(rail or "").lower(), int(amt or 0))
        finally:
            conn.close()

    if not found_dbs:
        return {
            "available": False,
            "checked_at_utc": ts,
            "db_paths": [],
            "creem_paid_orders_count": None,
            "creem_verified_micros": None,
            "creem_verified_usd": None,
            "usdc_paid_orders_count": None,
            "usdc_verified_micros": None,
            "total_paid_orders_count": None,
            "total_paid_micros": None,
            "total_paid_usd": None,
        }

    creem_cnt = 0
    creem_micros = 0
    usdc_cnt = 0
    usdc_micros = 0
    total_micros = 0
    for rail, amt in seen_orders.values():
        total_micros += amt
        if "creem" in rail:
            creem_cnt += 1
            creem_micros += amt
        elif "usdc" in rail or "base" in rail:
            usdc_cnt += 1
            usdc_micros += amt

    return {
        "available": True,
        "checked_at_utc": ts,
        "db_paths": found_dbs,
        "creem_paid_orders_count": creem_cnt,
        "creem_verified_micros": creem_micros,
        "creem_verified_usd": _micros_to_usd_float(creem_micros),
        "usdc_paid_orders_count": usdc_cnt,
        "usdc_verified_micros": usdc_micros,
        "total_paid_orders_count": len(seen_orders),
        "total_paid_micros": total_micros,
        "total_paid_usd": _micros_to_usd_float(total_micros),
    }


def poll_engine3_species_roas(roas_db_path: Path = DEFAULT_ROAS_DB) -> Dict[str, Any]:
    """Read live Engine 3 `species_roas.sqlite3`. Emits None totals when DB/table is absent."""
    ts = _utc_now()
    if not roas_db_path.is_file():
        return {
            "available": False,
            "checked_at_utc": ts,
            "db_path": str(roas_db_path),
            "species_count": 0,
            "total_spend_micros": None,
            "total_revenue_micros": None,
            "total_net_profit_micros": None,
            "total_revenue_usd": None,
            "total_spend_usd": None,
            "paid_conversions": None,
            "aggregate_roas": None,
            "species": [],
        }
    conn = sqlite3.connect(str(roas_db_path), timeout=10.0)
    try:
        tbl = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='species_metrics'"
        ).fetchone()
        if not tbl:
            return {
                "available": False,
                "checked_at_utc": ts,
                "db_path": str(roas_db_path),
                "species_count": 0,
                "total_spend_micros": None,
                "total_revenue_micros": None,
                "total_net_profit_micros": None,
                "total_revenue_usd": None,
                "total_spend_usd": None,
                "paid_conversions": None,
                "aggregate_roas": None,
                "species": [],
            }
        rows = conn.execute(
            """
            SELECT slug, launched_at_epoch, status, spend_micros, revenue_micros,
                   clicks, paid_conversions, cloned_locales_count, updated_at_utc
            FROM species_metrics
            ORDER BY revenue_micros DESC, clicks DESC, slug ASC
            """
        ).fetchall()
    finally:
        conn.close()

    total_spend = 0
    total_rev = 0
    total_convs = 0
    total_clicks = 0
    scaling_cnt = 0
    killed_cnt = 0
    items: List[Dict[str, Any]] = []
    for slug, launched, status, spend_m, rev_m, clicks, convs, cloned, upd in rows:
        s_m = int(spend_m)
        r_m = int(rev_m)
        total_spend += s_m
        total_rev += r_m
        total_convs += int(convs)
        total_clicks += int(clicks)
        if status == "SCALE_NEGATIVE_CAC":
            scaling_cnt += 1
        elif status == "KILLED":
            killed_cnt += 1
        roas_val: Optional[float] = round(float(Fraction(r_m, s_m)), 4) if s_m > 0 else None
        items.append(
            {
                "slug": str(slug),
                "status": str(status),
                "launched_at_epoch": int(launched),
                "spend_micros": s_m,
                "revenue_micros": r_m,
                "spend_usd": _micros_to_usd_float(s_m),
                "revenue_usd": _micros_to_usd_float(r_m),
                "roas": roas_val,
                "clicks": int(clicks),
                "paid_conversions": int(convs),
                "cloned_locales_count": int(cloned),
                "updated_at_utc": str(upd),
            }
        )

    agg_roas = round(float(Fraction(total_rev, total_spend)), 4) if total_spend > 0 else None
    net_profit = total_rev - total_spend
    return {
        "available": True,
        "checked_at_utc": ts,
        "db_path": str(roas_db_path),
        "species_count": len(items),
        "scaling_count": scaling_cnt,
        "killed_count": killed_cnt,
        "total_spend_micros": total_spend,
        "total_revenue_micros": total_rev,
        "total_net_profit_micros": net_profit,
        "total_spend_usd": _micros_to_usd_float(total_spend),
        "total_revenue_usd": _micros_to_usd_float(total_rev),
        "total_net_profit_usd": _micros_to_usd_float(net_profit),
        "total_clicks": total_clicks,
        "paid_conversions": total_convs,
        "aggregate_roas": agg_roas,
        "species": items,
    }


def poll_engine4_capital_bank(bank_db_path: Path = DEFAULT_BANK_DB) -> Dict[str, Any]:
    """Read live Engine 4 `agent_capital_bank.sqlite3`. Emits None totals when absent."""
    ts = _utc_now()
    if not bank_db_path.is_file():
        return {
            "available": False,
            "checked_at_utc": ts,
            "db_path": str(bank_db_path),
            "accounts_count": 0,
            "outstanding_advances_micros": None,
            "treasury_royalty_micros": None,
            "unclaimed_creator_float_micros": None,
            "gross_cleared_micros": None,
            "treasury_royalties_usd": None,
            "outstanding_advances_usd": None,
            "unclaimed_creator_float_usd": None,
            "total_gross_cleared_usd": None,
            "ledger_entries_count": 0,
        }
    conn = sqlite3.connect(str(bank_db_path), timeout=10.0)
    try:
        tbl = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='agent_accounts'"
        ).fetchone()
        if not tbl:
            return {
                "available": False,
                "checked_at_utc": ts,
                "db_path": str(bank_db_path),
                "accounts_count": 0,
                "outstanding_advances_micros": None,
                "treasury_royalty_micros": None,
                "unclaimed_creator_float_micros": None,
                "gross_cleared_micros": None,
                "treasury_royalties_usd": None,
                "outstanding_advances_usd": None,
                "unclaimed_creator_float_usd": None,
                "total_gross_cleared_usd": None,
                "ledger_entries_count": 0,
            }
        row = conn.execute(
            """
            SELECT
                COUNT(*),
                COALESCE(SUM(advance_balance_micros), 0),
                COALESCE(SUM(treasury_royalty_micros), 0),
                COALESCE(SUM(creator_claimable_micros), 0),
                COALESCE(SUM(gross_cleared_micros), 0)
            FROM agent_accounts
            """
        ).fetchone()
        has_ledger = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='bank_ledger'"
        ).fetchone()
        ledger_cnt = int(conn.execute("SELECT COUNT(*) FROM bank_ledger").fetchone()[0]) if has_ledger else 0
    finally:
        conn.close()

    cnt, adv_m, treas_m, creat_m, gross_m = [int(x) for x in row]
    return {
        "available": True,
        "checked_at_utc": ts,
        "db_path": str(bank_db_path),
        "accounts_count": cnt,
        "outstanding_advances_micros": adv_m,
        "treasury_royalty_micros": treas_m,
        "unclaimed_creator_float_micros": creat_m,
        "gross_cleared_micros": gross_m,
        "outstanding_advances_usd": _micros_to_usd_float(adv_m),
        "treasury_royalties_usd": _micros_to_usd_float(treas_m),
        "unclaimed_creator_float_usd": _micros_to_usd_float(creat_m),
        "total_gross_cleared_usd": _micros_to_usd_float(gross_m),
        "ledger_entries_count": ledger_cnt,
    }


def poll_engine1_factoring_ledger(factoring_db_path: Path = DEFAULT_FACTORING_DB) -> Dict[str, Any]:
    """Read live Engine 1 `factoring_clearing.sqlite3` deal intake & settlement ledger."""
    ts = _utc_now()
    if not factoring_db_path.is_file():
        return {
            "available": False,
            "checked_at_utc": ts,
            "db_path": str(factoring_db_path),
            "deals_count": 0,
            "total_face_micros": None,
            "total_buyout_micros": None,
            "total_settled_micros": None,
            "realized_profit_micros": None,
            "total_face_usd": None,
            "total_buyout_usd": None,
            "total_settled_usd": None,
            "realized_profit_usd": None,
        }
    conn = sqlite3.connect(str(factoring_db_path), timeout=10.0)
    try:
        tbl = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='factoring_deals'"
        ).fetchone()
        if not tbl:
            return {
                "available": False,
                "checked_at_utc": ts,
                "db_path": str(factoring_db_path),
                "deals_count": 0,
                "total_face_micros": None,
                "total_buyout_micros": None,
                "total_settled_micros": None,
                "realized_profit_micros": None,
                "total_face_usd": None,
                "total_buyout_usd": None,
                "total_settled_usd": None,
                "realized_profit_usd": None,
            }
        row = conn.execute(
            """
            SELECT
                COUNT(*),
                COALESCE(SUM(face_value_micros), 0),
                COALESCE(SUM(buyout_cost_micros), 0),
                COALESCE(SUM(settled_micros), 0),
                COALESCE(SUM(CASE WHEN settled_micros > buyout_cost_micros THEN settled_micros - buyout_cost_micros ELSE 0 END), 0)
            FROM factoring_deals
            """
        ).fetchone()
    finally:
        conn.close()

    cnt, face_m, buy_m, sett_m, prof_m = [int(x) for x in row]
    return {
        "available": True,
        "checked_at_utc": ts,
        "db_path": str(factoring_db_path),
        "deals_count": cnt,
        "total_face_micros": face_m,
        "total_buyout_micros": buy_m,
        "total_settled_micros": sett_m,
        "realized_profit_micros": prof_m,
        "total_face_usd": _micros_to_usd_float(face_m),
        "total_buyout_usd": _micros_to_usd_float(buy_m),
        "total_settled_usd": _micros_to_usd_float(sett_m),
        "realized_profit_usd": _micros_to_usd_float(prof_m),
    }


def poll_live_treasury_signals(
    *,
    state_dir: Path = DEFAULT_STATE_DIR,
    wallet: str = TREASURY_WALLET,
    seller_id: str = DEFAULT_BAZAAR_SELLER_ID,
    rpc_url: str = BASE_RPC_URL,
    store_base_url: str = BAZAAR_STORE_URL,
    query_network: bool = True,
    sweep_bazaar: bool = False,
    seat_key_path: Optional[Path] = None,
    allow_ssh_helper: bool = True,
) -> Dict[str, Any]:
    """Poll all live Engine 1 treasury signals across on-chain Base, Bazaar, Creem, Engine 3, Engine 4, and Factoring."""
    base_bal = (
        poll_base_usdc_balance(wallet=wallet, rpc_url=rpc_url)
        if query_network
        else {
            "ok": False,
            "checked_at_utc": _utc_now(),
            "wallet": wallet,
            "usdc_micros": None,
            "usdc_usd": None,
            "eth_balance": None,
            "error": "network_poll_skipped",
        }
    )
    aave_hurdle = (
        poll_base_aave_v3_hurdle(rpc_url=rpc_url)
        if query_network
        else {
            "ok": False,
            "checked_at_utc": _utc_now(),
            "supply_apy_pct": None,
            "supply_apr_pct": None,
            "error": "network_poll_skipped",
        }
    )
    bazaar_sweep: Optional[Dict[str, Any]] = None
    if sweep_bazaar:
        bazaar_sweep = sweep_bazaar_seller_earnings(
            seller_id=seller_id,
            store_base_url=store_base_url,
            ledger_db_path=state_dir / "bazaar_cash_ledger.sqlite3",
            seat_key_path=seat_key_path,
            allow_ssh_helper=allow_ssh_helper,
        )
    bazaar_earn = poll_bazaar_seller_earnings(
        seller_id=seller_id,
        ledger_db_path=state_dir / "bazaar_cash_ledger.sqlite3",
        store_base_url=store_base_url,
        wallet=wallet,
        query_live_api=query_network,
    )
    creem_orders = poll_creem_verified_orders(state_dir)
    engine3 = poll_engine3_species_roas(state_dir / "species_roas.sqlite3")
    engine4 = poll_engine4_capital_bank(state_dir / "agent_capital_bank.sqlite3")
    factoring = poll_engine1_factoring_ledger(state_dir / "factoring_clearing.sqlite3")

    # Exact Fraction aggregation across strictly verified observed balances (None omitted, never fabricated)
    total_micros = 0
    observed_sources: List[str] = []
    if base_bal.get("usdc_micros") is not None:
        total_micros += int(base_bal["usdc_micros"])
        observed_sources.append("base_mainnet_usdc")
    if bazaar_earn.get("verified_earnings_micros") is not None:
        total_micros += int(bazaar_earn["verified_earnings_micros"])
        observed_sources.append("bazaar_seller_earnings")
    e3_rev_m = int(engine3["total_revenue_micros"]) if engine3.get("total_revenue_micros") is not None else None
    creem_m = int(creem_orders["creem_verified_micros"]) if creem_orders.get("creem_verified_micros") is not None else None
    if e3_rev_m is not None:
        total_micros += e3_rev_m
        observed_sources.append("engine3_species_roas")
    if creem_m is not None:
        # Avoid double-counting Creem orders already booked in Engine 3 species_metrics
        unbooked_creem = creem_m if e3_rev_m is None else max(0, creem_m - e3_rev_m)
        total_micros += unbooked_creem
        observed_sources.append("creem_verified_orders")
    if engine4.get("treasury_royalty_micros") is not None:
        total_micros += int(engine4["treasury_royalty_micros"])
        observed_sources.append("engine4_bank_royalties")
    if factoring.get("realized_profit_micros") is not None:
        total_micros += int(factoring["realized_profit_micros"])
        observed_sources.append("engine1_factoring_realized")

    total_frac = Fraction(total_micros, 1_000_000) if observed_sources else None
    return {
        "polled_at_utc": _utc_now(),
        "observed_sources": observed_sources,
        "aggregate_treasury_micros": total_micros if observed_sources else None,
        "aggregate_treasury_exact": (
            f"{total_frac.numerator}/{total_frac.denominator}" if total_frac is not None else None
        ),
        "aggregate_treasury_usd": round(float(total_frac), 6) if total_frac is not None else None,
        "base_usdc": base_bal,
        "aave_v3_hurdle": aave_hurdle,
        "bazaar_sweep": bazaar_sweep,
        "bazaar_seller": bazaar_earn,
        "creem_orders": creem_orders,
        "engine3_species": engine3,
        "engine4_bank": engine4,
        "engine1_factoring": factoring,
    }


def probe_omega_cp_status(
    *,
    omega_cp_bin: str = "omega-cp",
    timeout_s: int = 5,
) -> Dict[str, Any]:
    """Read live `omega-cp status --json` and pending queue count safely with zero secret echo."""
    ts = _utc_now()
    resolved = shutil.which(omega_cp_bin)
    if not resolved:
        return {
            "available": False,
            "checked_at_utc": ts,
            "reason": "omega_cp_binary_not_on_host",
            "host_load_avg": None,
            "active_gemini_5h_pct": None,
            "pending_jobs_count": None,
        }
    try:
        proc = subprocess.run(
            [resolved, "status", "--json"],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return {
                "available": False,
                "checked_at_utc": ts,
                "reason": f"status_rc_{proc.returncode}",
                "host_load_avg": None,
                "active_gemini_5h_pct": None,
                "pending_jobs_count": None,
            }
        data = json.loads(proc.stdout)
        host = data.get("host") if isinstance(data.get("host"), dict) else {}
        app_usage = host.get("active_app_usage") if isinstance(host.get("active_app_usage"), dict) else {}
        queue_summary = data.get("queue") if isinstance(data.get("queue"), dict) else {}

        pending_cnt = queue_summary.get("pending")
        if pending_cnt is None:
            lproc = subprocess.run(
                [resolved, "list", "--status", "pending", "--limit", "50"],
                capture_output=True,
                text=True,
                timeout=timeout_s,
                check=False,
            )
            if lproc.returncode == 0:
                lines = [ln for ln in lproc.stdout.splitlines() if ln.strip() and not ln.startswith(("ID", "---", "No "))]
                pending_cnt = len(lines)

        return {
            "available": True,
            "checked_at_utc": ts,
            "schema_version": str(data.get("schema_version") or ""),
            "status_updated_at": str(data.get("updated_at") or ""),
            "platform": str(host.get("platform") or ""),
            "host_load_avg": host.get("load_avg"),
            "active_gemini_5h_pct": app_usage.get("gemini_5h_pct"),
            "active_claude_5h_pct": app_usage.get("claude_5h_pct"),
            "pending_jobs_count": int(pending_cnt) if pending_cnt is not None else None,
        }
    except Exception as exc:
        return {
            "available": False,
            "checked_at_utc": ts,
            "reason": str(exc),
            "host_load_avg": None,
            "active_gemini_5h_pct": None,
            "pending_jobs_count": None,
        }


def sync_dispatch_to_omega_cp(
    dispatch_manifest: Mapping[str, Any],
    *,
    omega_cp_bin: str = "omega-cp",
    allow_meta_sync: bool = False,
    meta_key: str = "zero_box_governor_80_20",
    timeout_s: int = 5,
) -> Dict[str, Any]:
    """Publish 80/20 allocation weights to `omega-cp set-meta` without spawning LLM loops."""
    if not allow_meta_sync:
        return {"synced": False, "reason": "meta_sync_not_armed"}
    resolved = shutil.which(omega_cp_bin)
    if not resolved:
        return {"synced": False, "reason": "omega_cp_binary_not_on_host"}
    compact = {
        "rebalanced_at_utc": dispatch_manifest.get("rebalanced_at_utc"),
        "treasury_usd": dispatch_manifest.get("treasury_available_usd"),
        "priorities": [
            {
                "track": p.get("track_id"),
                "compute_pct": p.get("compute_pct"),
                "capital_pct": p.get("capital_pct"),
                "priority": p.get("omega_cp_priority"),
            }
            for p in (dispatch_manifest.get("omega_submit_priorities") or [])
        ],
    }
    proc = subprocess.run(
        [resolved, "set-meta", meta_key, json.dumps(compact, separators=(",", ":"))],
        capture_output=True,
        text=True,
        timeout=timeout_s,
        check=False,
    )
    return {
        "synced": proc.returncode == 0,
        "meta_key": meta_key,
        "returncode": proc.returncode,
    }


def queue_winner_omega_submit_job(
    track_id: str,
    prompt: str,
    *,
    cwd: Path = REPO_ROOT,
    priority: int = 2,
    engine: str = "auto",
    job_id: Optional[str] = None,
    allow_submit: bool = False,
    omega_submit_bin: str = "omega-submit",
    timeout_s: int = 10,
) -> Dict[str, Any]:
    """Explicitly armed, priority-ranked `omega-submit` dispatcher (never auto-spawns rogue loops)."""
    if not (1 <= int(priority) <= 9):
        raise ValueError("omega-submit priority must be between 1 (highest) and 9 (lowest)")
    clean_prompt = str(prompt or "").strip()
    if not clean_prompt:
        raise ValueError("prompt must be non-empty")
    if not allow_submit:
        return {
            "submitted": False,
            "track_id": track_id,
            "priority": int(priority),
            "engine": engine,
            "job_id": job_id,
            "reason": "SUBMIT_REQUIRES_EXPLICIT_ARM",
        }
    resolved = shutil.which(omega_submit_bin)
    if not resolved:
        return {
            "submitted": False,
            "track_id": track_id,
            "priority": int(priority),
            "engine": engine,
            "job_id": job_id,
            "reason": "omega_submit_binary_not_on_host",
        }
    cmd = [
        resolved,
        "--cwd",
        str(cwd),
        "--priority",
        str(int(priority)),
        "--engine",
        str(engine),
        "--tags",
        f"zero-box-governor,{track_id}",
    ]
    if job_id:
        cmd.extend(["--job-id", str(job_id)])
    cmd.extend(["--prompt", clean_prompt])
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
    return {
        "submitted": proc.returncode == 0,
        "track_id": track_id,
        "priority": int(priority),
        "engine": engine,
        "job_id": job_id,
        "returncode": proc.returncode,
        "stdout": (proc.stdout or "").strip()[:300],
    }


def dispatch_winner_omega_submit(
    dispatch_manifest: Mapping[str, Any],
    *,
    db_path: Path = DEFAULT_GOV_DB,
    now_epoch: Optional[int] = None,
    arm_omega_submit: bool = False,
    omega_cp_bin: str = "omega-cp",
    omega_submit_bin: str = "omega-submit",
    cwd: Path = REPO_ROOT,
    window_seconds: int = 21_600,
) -> Dict[str, Any]:
    """Idempotently dispatch the #1 cash-velocity WINNER_80 track via `omega-submit` (1 job per 6h window)."""
    if not arm_omega_submit:
        return {"armed": False, "dispatched": False, "deduplicated": False, "reason": "SUBMIT_NOT_ARMED"}

    priorities = list(dispatch_manifest.get("omega_submit_priorities") or [])
    winners = [p for p in priorities if p.get("bucket") == "WINNER_80"]
    if not winners:
        return {"armed": True, "dispatched": False, "deduplicated": False, "reason": "NO_ACTIVE_WINNER_TRACK"}

    top = winners[0]
    track_id = str(top.get("track_id") or "")
    vel = float(top.get("cash_velocity") or 0.0)
    proofs = int(top.get("external_proofs_count") or 0)
    if vel <= 0.0 and proofs <= 0:
        return {
            "armed": True,
            "dispatched": False,
            "deduplicated": False,
            "track_id": track_id,
            "reason": "NO_POSITIVE_VELOCITY_OR_EXTERNAL_PROOF",
        }

    ts_epoch = int(now_epoch if now_epoch is not None else datetime.now(timezone.utc).timestamp())
    window_id = f"w{ts_epoch // max(60, int(window_seconds))}"
    dedup_key = f"{track_id}:{window_id}"
    job_id = "zb-gov-" + hashlib.sha256(dedup_key.encode("utf-8")).hexdigest()[:10]
    priority = int(top.get("omega_cp_priority") or 1)

    conn = _init_governor_db(db_path)
    try:
        existing = conn.execute(
            "SELECT job_id, submitted, created_at_utc FROM governor_submit_dedup WHERE dedup_key = ?",
            (dedup_key,),
        ).fetchone()
        if existing:
            return {
                "armed": True,
                "dispatched": False,
                "deduplicated": True,
                "track_id": track_id,
                "window_id": window_id,
                "job_id": str(existing[0]),
                "previous_submitted": bool(existing[1]),
                "previous_at_utc": str(existing[2]),
                "reason": "ALREADY_DISPATCHED_IN_6H_WINDOW",
            }
    finally:
        conn.close()

    # Check live omega-cp pending queue to avoid duplicating across hosts/restarts
    cp_resolved = shutil.which(omega_cp_bin)
    if cp_resolved:
        try:
            lproc = subprocess.run(
                [cp_resolved, "list", "--status", "pending", "--limit", "50"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if lproc.returncode == 0 and (job_id in lproc.stdout or f"zero-box-governor,{track_id}" in lproc.stdout):
                return {
                    "armed": True,
                    "dispatched": False,
                    "deduplicated": True,
                    "track_id": track_id,
                    "window_id": window_id,
                    "job_id": job_id,
                    "reason": "ALREADY_PENDING_IN_OMEGA_CP",
                }
        except Exception:
            pass

    prompt = (
        f"[Engine 1 Governor 80/20 Priority Shift] Allocate {top.get('compute_pct')}% compute & "
        f"{top.get('capital_pct')}% capital (${top.get('capital_usd')}) to champion track `{track_id}` "
        f"(engine={top.get('engine_name')}, cash_velocity={top.get('cash_velocity')} $/day/$, "
        f"settleable=${top.get('settleable_usd')}, ext_proofs={proofs}, window={window_id}). "
        "Execute next irreversible external cash/settlement action cleanly and persist proof."
    )
    sub = queue_winner_omega_submit_job(
        track_id=track_id,
        prompt=prompt,
        cwd=cwd,
        priority=priority,
        engine="auto",
        job_id=job_id,
        allow_submit=True,
        omega_submit_bin=omega_submit_bin,
    )
    # Record attempt in dedup table when actually submitted (or binary present) to guarantee idempotency
    if sub.get("submitted"):
        conn = _init_governor_db(db_path)
        try:
            conn.execute(
                """
                INSERT OR REPLACE INTO governor_submit_dedup
                (dedup_key, job_id, track_id, priority, window_id, submitted, returncode, stdout_snippet, created_at_utc)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dedup_key,
                    job_id,
                    track_id,
                    priority,
                    window_id,
                    1,
                    sub.get("returncode"),
                    str(sub.get("stdout") or "")[:300],
                    _utc_now(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    return {
        "armed": True,
        "dispatched": bool(sub.get("submitted")),
        "deduplicated": False,
        "track_id": track_id,
        "window_id": window_id,
        "job_id": job_id,
        "priority": priority,
        "returncode": sub.get("returncode"),
        "reason": "DISPATCHED" if sub.get("submitted") else str(sub.get("reason") or "SUBMIT_FAILED"),
        "stdout": sub.get("stdout", ""),
    }


def upsert_governor_track(
    track_id: str,
    engine_name: str,
    *,
    settleable_usd: str | int | float | Fraction,
    p_clear: str | int | float | Fraction,
    days_to_cash: str | int | float | Fraction,
    compute_cost_usd: str | int | float | Fraction,
    capital_locked_usd: str | int | float | Fraction,
    external_proofs_count: int = 0,
    started_at_epoch: Optional[int] = None,
    db_path: Path = DEFAULT_GOV_DB,
) -> Dict[str, Any]:
    """Persist track economics and exact-Fraction Cash Velocity into SQLite WAL."""
    ts = int(started_at_epoch if started_at_epoch is not None else datetime.now(timezone.utc).timestamp())
    s_usd = _to_fraction(settleable_usd)
    p_cl = min(Fraction(1), max(Fraction(0), _to_fraction(p_clear)))
    days = _to_fraction(days_to_cash)
    comp = max(Fraction(0), _to_fraction(compute_cost_usd))
    cap = max(Fraction(0), _to_fraction(capital_locked_usd))
    vel = compute_exact_cash_velocity(s_usd, p_cl, days, comp, cap)

    conn = _init_governor_db(db_path)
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
                f"{s_usd.numerator}/{s_usd.denominator}",
                f"{p_cl.numerator}/{p_cl.denominator}",
                f"{days.numerator}/{days.denominator}",
                f"{comp.numerator}/{comp.denominator}",
                f"{cap.numerator}/{cap.denominator}",
                int(external_proofs_count),
                round(float(vel), 6),
                _utc_now(),
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "track_id": track_id,
        "engine_name": engine_name,
        "cash_velocity_exact": f"{vel.numerator}/{vel.denominator}",
        "cash_velocity": round(float(vel), 6),
    }


def _allocate_exact_80_20_shares(active_rows: List[Dict[str, Any]]) -> None:
    """Assign exact integer percentages summing to 100% with top 1-2 receiving 80%."""
    n = len(active_rows)
    if n == 0:
        return
    winners = active_rows[: min(2, n)]
    explorers = active_rows[min(2, n) :]
    win_pool = 80 if explorers else 100
    exp_pool = 100 - win_pool

    if len(winners) == 1:
        winners[0]["allocated_compute_pct"] = win_pool
        winners[0]["allocated_capital_pct"] = win_pool
    elif len(winners) == 2:
        v0 = winners[0]["velocity_fraction"]
        v1 = winners[1]["velocity_fraction"]
        if v0 > 0 and v1 >= 0 and v0 > v1:
            # Exact Fraction proportional split within winner pool, clamped to [55%, 75%] of win_pool
            raw_share0 = int((Fraction(win_pool) * v0) / (v0 + v1))
            min_w0 = int(Fraction(win_pool * 55, 100))
            max_w0 = int(Fraction(win_pool * 75, 100))
            s0 = min(max_w0, max(min_w0, raw_share0))
            s1 = win_pool - s0
        else:
            s0 = win_pool // 2 + (win_pool % 2)
            s1 = win_pool - s0
        winners[0]["allocated_compute_pct"] = s0
        winners[0]["allocated_capital_pct"] = s0
        winners[1]["allocated_compute_pct"] = s1
        winners[1]["allocated_capital_pct"] = s1

    if explorers:
        base_exp = exp_pool // len(explorers)
        rem_exp = exp_pool % len(explorers)
        for i, ex in enumerate(explorers):
            share = base_exp + (1 if i < rem_exp else 0)
            ex["allocated_compute_pct"] = share
            ex["allocated_capital_pct"] = share


def execute_80_20_allocation(
    *,
    treasury_available_usd: str | int | float | Fraction = 0,
    db_path: Path = DEFAULT_GOV_DB,
    dispatch_path: Path = DEFAULT_DISPATCH_PATH,
    scar_log_path: Path = DEFAULT_SCAR_LOG,
    now_epoch: Optional[int] = None,
    omega_cp_status: Optional[Mapping[str, Any]] = None,
    allow_meta_sync: bool = False,
    omega_cp_bin: str = "omega-cp",
) -> Dict[str, Any]:
    """Run exact-Fraction 80/20 allocation, enforce 48h kill switch -> scar ledger, write dispatch."""
    ts_epoch = int(now_epoch if now_epoch is not None else datetime.now(timezone.utc).timestamp())
    now_iso = _utc_now()
    treasury_frac = max(Fraction(0), _to_fraction(treasury_available_usd))

    conn = _init_governor_db(db_path)
    killed_scars: List[Dict[str, Any]] = []
    active_rows: List[Dict[str, Any]] = []

    try:
        rows = conn.execute(
            """
            SELECT track_id, engine_name, status, started_at_epoch, settleable_usd, p_clear,
                   days_to_cash, compute_cost_usd, capital_locked_usd, external_proofs_count,
                   allocated_compute_pct
            FROM governor_tracks
            """
        ).fetchall()

        for (
            tid,
            eng,
            st,
            started,
            sett_s,
            p_clear_s,
            days_s,
            comp_s,
            cap_s,
            proofs_cnt,
            prev_comp_pct,
        ) in rows:
            age_h = max(0.0, (ts_epoch - int(started)) / 3600.0)
            sett_frac = _to_fraction(sett_s)
            p_frac = _to_fraction(p_clear_s)
            days_frac = _to_fraction(days_s)
            comp_frac = _to_fraction(comp_s)
            cap_frac = _to_fraction(cap_s)
            vel_frac = compute_exact_cash_velocity(sett_frac, p_frac, days_frac, comp_frac, cap_frac)

            if st != "KILLED" and age_h >= 48.0 and sett_frac <= 0 and int(proofs_cnt) == 0:
                conn.execute(
                    """
                    UPDATE governor_tracks
                    SET status='KILLED', cash_velocity=0.0, allocated_compute_pct=0,
                        allocated_capital_pct=0, updated_at_utc=?
                    WHERE track_id=?
                    """,
                    (now_iso, tid),
                )
                scar_seed = f"{tid}|{ts_epoch}|48H_ZERO_EXTERNAL_PROGRESS_KILL"
                scar_rec = {
                    "ts_utc": now_iso,
                    "scar_id": "scar_" + hashlib.sha256(scar_seed.encode("utf-8")).hexdigest()[:12],
                    "track_id": str(tid),
                    "engine_name": str(eng),
                    "reason": "48H_ZERO_EXTERNAL_PROGRESS_KILL",
                    "age_hours": round(age_h, 2),
                    "settleable_usd": round(float(sett_frac), 6),
                    "compute_cost_usd": round(float(comp_frac), 6),
                    "capital_locked_usd": round(float(cap_frac), 6),
                    "external_proofs_count": int(proofs_cnt),
                    "reclaimed_compute_pct": int(prev_comp_pct),
                    "postmortem_action": "RECLAIM_COMPUTE_TO_TOP_VELOCITY_TRACKS",
                }
                killed_scars.append(scar_rec)
                scar_log_path.parent.mkdir(parents=True, exist_ok=True)
                with scar_log_path.open("a", encoding="utf-8") as sf:
                    sf.write(json.dumps(scar_rec, ensure_ascii=False) + "\n")
            elif st != "KILLED":
                active_rows.append(
                    {
                        "track_id": str(tid),
                        "engine_name": str(eng),
                        "status": "ACTIVE",
                        "age_hours": round(age_h, 2),
                        "velocity_fraction": vel_frac,
                        "cash_velocity_exact": f"{vel_frac.numerator}/{vel_frac.denominator}",
                        "cash_velocity": round(float(vel_frac), 6),
                        "settleable_fraction": sett_frac,
                        "settleable_usd": round(float(sett_frac), 6),
                        "compute_cost_usd": round(float(comp_frac), 6),
                        "capital_locked_usd": round(float(cap_frac), 6),
                        "external_proofs_count": int(proofs_cnt),
                    }
                )

        active_rows.sort(
            key=lambda x: (
                x["velocity_fraction"],
                x["external_proofs_count"],
                x["settleable_fraction"],
                x["track_id"],
            ),
            reverse=True,
        )
        _allocate_exact_80_20_shares(active_rows)

        for rank, item in enumerate(active_rows, start=1):
            item["rank"] = rank
            item["bucket"] = "WINNER_80" if rank <= 2 else "EXPLORER_20"
            item["omega_cp_priority"] = rank if rank <= 2 else min(9, rank + 3)
            cap_alloc = treasury_frac * Fraction(item["allocated_capital_pct"], 100)
            item["capital_usd_exact"] = f"{cap_alloc.numerator}/{cap_alloc.denominator}"
            item["capital_usd"] = round(float(cap_alloc), 2)
            conn.execute(
                """
                UPDATE governor_tracks
                SET cash_velocity=?, allocated_compute_pct=?, allocated_capital_pct=?, updated_at_utc=?
                WHERE track_id=?
                """,
                (
                    item["cash_velocity"],
                    item["allocated_compute_pct"],
                    item["allocated_capital_pct"],
                    now_iso,
                    item["track_id"],
                ),
            )

        g00_ready = treasury_frac >= Fraction(100)
        priorities = [
            {
                "rank": r["rank"],
                "bucket": r["bucket"],
                "track_id": r["track_id"],
                "engine_name": r["engine_name"],
                "age_hours": r["age_hours"],
                "compute_pct": r["allocated_compute_pct"],
                "capital_pct": r["allocated_capital_pct"],
                "omega_cp_priority": r["omega_cp_priority"],
                "cash_velocity": r["cash_velocity"],
                "cash_velocity_exact": r["cash_velocity_exact"],
                "settleable_usd": r["settleable_usd"],
                "external_proofs_count": r["external_proofs_count"],
                "capital_usd": r["capital_usd"],
                "capital_usd_exact": r["capital_usd_exact"],
            }
            for r in active_rows
        ]

        dispatch_manifest: Dict[str, Any] = {
            "schema_version": "zero-box-governor-dispatch/2.0",
            "rebalanced_at_utc": now_iso,
            "rule": "80_20_cash_velocity_winner_take_most",
            "treasury_available_usd": round(float(treasury_frac), 6),
            "treasury_available_exact": f"{treasury_frac.numerator}/{treasury_frac.denominator}",
            "r0_g00_self_unlock_100usd_ready": g00_ready,
            "r0_g00_action": (
                "SUBMIT_ALCH02_HARVEST_29K_EV" if g00_ready else "ACCUMULATING_FIRST_100_USD"
            ),
            "killed_48h_tracks": [s["track_id"] for s in killed_scars],
            "killed_48h_scars": killed_scars,
            "allocation_sum_pct": sum(p["compute_pct"] for p in priorities),
            "omega_cp_status": dict(omega_cp_status) if omega_cp_status is not None else None,
            "omega_submit_priorities": priorities,
        }

        sync_res = sync_dispatch_to_omega_cp(
            dispatch_manifest,
            omega_cp_bin=omega_cp_bin,
            allow_meta_sync=allow_meta_sync,
        )
        dispatch_manifest["omega_cp_meta_sync"] = sync_res

        dispatch_sha = hashlib.sha256(
            json.dumps(dispatch_manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        dispatch_manifest["dispatch_sha256"] = dispatch_sha

        conn.execute(
            """
            INSERT INTO governor_rebalance_history
            (rebalanced_at_utc, treasury_available_usd, active_tracks_count, killed_tracks_json,
             dispatch_sha256, omega_cp_synced)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                now_iso,
                f"{treasury_frac.numerator}/{treasury_frac.denominator}",
                len(priorities),
                json.dumps([s["track_id"] for s in killed_scars]),
                dispatch_sha,
                1 if sync_res.get("synced") else 0,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    dispatch_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = dispatch_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(dispatch_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(dispatch_path)
    return dispatch_manifest


def read_recent_scars(scar_log_path: Path = DEFAULT_SCAR_LOG, limit: int = 20) -> List[Dict[str, Any]]:
    """Read most recent structured kill-switch scars from `state/scar_ledger.jsonl`."""
    if not scar_log_path.is_file():
        return []
    out: List[Dict[str, Any]] = []
    for ln in scar_log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not ln.strip():
            continue
        try:
            obj = json.loads(ln)
            if isinstance(obj, dict):
                out.append(obj)
        except ValueError:
            continue
    return out[-max(1, int(limit)) :][::-1]


def _load_l0_bounty_signal(state_dir: Path) -> Dict[str, Any]:
    path = state_dir / "l0_bounty_strikes.json"
    if not path.is_file():
        return {"available": False, "submitted_prs_count": 0, "top_ev_usd": Fraction(0), "candidates_count": 0}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"available": False, "submitted_prs_count": 0, "top_ev_usd": Fraction(0), "candidates_count": 0}
    strikes = doc.get("submitted_strikes") or []
    submitted_prs = [s for s in strikes if isinstance(s, dict) and s.get("pr_url")]
    cands = doc.get("ranked_candidates") or []
    ev_sum = sum(Fraction(str(s.get("ev_usd") or 0)) for s in submitted_prs)
    return {
        "available": True,
        "submitted_prs_count": len(submitted_prs),
        "top_ev_usd": ev_sum,
        "candidates_count": len(cands),
    }


def run_live_governor_cycle(
    state_dir: Path | str = DEFAULT_STATE_DIR,
    arm_omega_submit: bool = True,
    *,
    wallet: str = TREASURY_WALLET,
    seller_id: str = DEFAULT_BAZAAR_SELLER_ID,
    query_network: bool = True,
    probe_cp: bool = True,
    allow_meta_sync: Optional[bool] = None,
    sweep_bazaar: Optional[bool] = None,
    seat_key_path: Optional[Path] = None,
    allow_ssh_helper: bool = True,
    omega_cp_bin: str = "omega-cp",
    omega_submit_bin: str = "omega-submit",
    now_epoch: Optional[int] = None,
) -> Dict[str, Any]:
    """Execute full Engine 1 live sweep + telemetry poll + 80/20 allocation + omega-submit + 48h kill switch."""
    sdir = Path(state_dir)
    sdir.mkdir(parents=True, exist_ok=True)
    gov_db = sdir / "free_energy_governor.sqlite3"
    dispatch_path = sdir / "omega_submit_dispatch.json"
    scar_log_path = sdir / "scar_ledger.jsonl"
    live_out_path = sdir / "engine1_governor_live.json"

    do_sweep = query_network if sweep_bazaar is None else bool(sweep_bazaar)
    do_meta_sync = bool(arm_omega_submit) if allow_meta_sync is None else bool(allow_meta_sync)

    signals = poll_live_treasury_signals(
        state_dir=sdir,
        wallet=wallet,
        seller_id=seller_id,
        query_network=query_network,
        sweep_bazaar=do_sweep,
        seat_key_path=seat_key_path,
        allow_ssh_helper=allow_ssh_helper,
    )
    cp_status = probe_omega_cp_status(omega_cp_bin=omega_cp_bin) if probe_cp else None

    # Derive live per-engine track telemetry strictly from polled SQLite/API state (zero synthetic fills)
    bazaar = signals["bazaar_seller"]
    creem = signals["creem_orders"]
    eng3 = signals["engine3_species"]
    eng4 = signals["engine4_bank"]
    fact = signals["engine1_factoring"]
    l0_sig = _load_l0_bounty_signal(sdir)

    bazaar_usd = (
        Fraction(int(bazaar["verified_earnings_micros"]), 1_000_000)
        if bazaar.get("verified_earnings_micros") is not None
        else Fraction(0)
    )
    bazaar_runs = int(bazaar.get("verified_paid_runs") or 0) + (
        1 if (bazaar.get("wallet_balance_micros") or 0) > 0 else 0
    )

    e3_rev = (
        Fraction(int(eng3["total_revenue_micros"]), 1_000_000)
        if eng3.get("total_revenue_micros") is not None
        else Fraction(0)
    )
    creem_rev = (
        Fraction(int(creem["creem_verified_micros"]), 1_000_000)
        if creem.get("creem_verified_micros") is not None
        else Fraction(0)
    )
    e3_total_rev = max(e3_rev, creem_rev)
    e3_spend = (
        Fraction(int(eng3["total_spend_micros"]), 1_000_000)
        if eng3.get("total_spend_micros") is not None
        else Fraction(0)
    )
    e3_convs = max(int(eng3.get("paid_conversions") or 0), int(creem.get("total_paid_orders_count") or 0))

    e4_royalty = (
        Fraction(int(eng4["treasury_royalty_micros"]), 1_000_000)
        if eng4.get("treasury_royalty_micros") is not None
        else Fraction(0)
    )
    e4_adv = (
        Fraction(int(eng4["outstanding_advances_micros"]), 1_000_000)
        if eng4.get("outstanding_advances_micros") is not None
        else Fraction(0)
    )
    e4_accts = int(eng4.get("accounts_count") or 0)

    f_profit = (
        Fraction(int(fact["realized_profit_micros"]), 1_000_000)
        if fact.get("realized_profit_micros") is not None
        else Fraction(0)
    )
    f_locked = (
        Fraction(int(fact["total_buyout_micros"]), 1_000_000)
        if fact.get("total_buyout_micros") is not None
        else Fraction(0)
    )
    f_deals = int(fact.get("deals_count") or 0)

    # Check Engine 2 verified capsules if DB exists
    e2_proofs = 0
    cap_db = sdir / "precog_capsules.sqlite3"
    if cap_db.is_file():
        c2 = sqlite3.connect(str(cap_db), timeout=10.0)
        try:
            row2 = c2.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='precog_capsules'").fetchone()
            if row2:
                e2_proofs = int(c2.execute("SELECT COUNT(*) FROM precog_capsules").fetchone()[0])
        finally:
            c2.close()

    # Upsert tracks from live observed telemetry and operational schedule profiles
    p_e2 = TRACK_SCHEDULE_PROFILES["engine2_precog_cannon"]
    upsert_governor_track(
        "engine2_precog_cannon",
        p_e2["engine_name"],
        settleable_usd=bazaar_usd,
        p_clear=Fraction(1, 1) if bazaar_usd > 0 else p_e2["baseline_p_clear"],
        days_to_cash=p_e2["days_to_cash"],
        compute_cost_usd=p_e2["compute_cost"],
        capital_locked_usd=Fraction(0),
        external_proofs_count=e2_proofs + bazaar_runs,
        started_at_epoch=now_epoch,
        db_path=gov_db,
    )
    p_e3 = TRACK_SCHEDULE_PROFILES["engine3_c_end_viral_factory"]
    upsert_governor_track(
        "engine3_c_end_viral_factory",
        p_e3["engine_name"],
        settleable_usd=e3_total_rev,
        p_clear=p_e3["baseline_p_clear"],
        days_to_cash=p_e3["days_to_cash"],
        compute_cost_usd=p_e3["compute_cost"],
        capital_locked_usd=e3_spend,
        external_proofs_count=e3_convs,
        started_at_epoch=now_epoch,
        db_path=gov_db,
    )
    p_e4 = TRACK_SCHEDULE_PROFILES["engine4_agent_capital_bank"]
    upsert_governor_track(
        "engine4_agent_capital_bank",
        p_e4["engine_name"],
        settleable_usd=e4_royalty,
        p_clear=p_e4["baseline_p_clear"],
        days_to_cash=p_e4["days_to_cash"],
        compute_cost_usd=p_e4["compute_cost"],
        capital_locked_usd=e4_adv,
        external_proofs_count=e4_accts,
        started_at_epoch=now_epoch,
        db_path=gov_db,
    )
    p_e1 = TRACK_SCHEDULE_PROFILES["engine1_receivables_factoring"]
    upsert_governor_track(
        "engine1_receivables_factoring",
        p_e1["engine_name"],
        settleable_usd=f_profit,
        p_clear=p_e1["baseline_p_clear"],
        days_to_cash=p_e1["days_to_cash"],
        compute_cost_usd=p_e1["compute_cost"],
        capital_locked_usd=f_locked,
        external_proofs_count=f_deals,
        started_at_epoch=now_epoch,
        db_path=gov_db,
    )
    if l0_sig["available"] and l0_sig["submitted_prs_count"] > 0:
        p_l0 = TRACK_SCHEDULE_PROFILES["l0_bounty_seed_ignition"]
        upsert_governor_track(
            "l0_bounty_seed_ignition",
            p_l0["engine_name"],
            settleable_usd=l0_sig["top_ev_usd"],
            p_clear=p_l0["baseline_p_clear"],
            days_to_cash=p_l0["days_to_cash"],
            compute_cost_usd=p_l0["compute_cost"],
            capital_locked_usd=Fraction(0),
            external_proofs_count=l0_sig["submitted_prs_count"],
            started_at_epoch=now_epoch,
            db_path=gov_db,
        )

    treasury_usd_frac = (
        Fraction(int(signals["aggregate_treasury_micros"]), 1_000_000)
        if signals.get("aggregate_treasury_micros") is not None
        else Fraction(0)
    )
    dispatch = execute_80_20_allocation(
        treasury_available_usd=treasury_usd_frac,
        db_path=gov_db,
        dispatch_path=dispatch_path,
        scar_log_path=scar_log_path,
        now_epoch=now_epoch,
        omega_cp_status=cp_status,
        allow_meta_sync=do_meta_sync,
        omega_cp_bin=omega_cp_bin,
    )
    omega_submit_result = dispatch_winner_omega_submit(
        dispatch,
        db_path=gov_db,
        now_epoch=now_epoch,
        arm_omega_submit=arm_omega_submit,
        omega_cp_bin=omega_cp_bin,
        omega_submit_bin=omega_submit_bin,
    )
    dispatch["omega_submit_execution"] = omega_submit_result

    # Persist updated dispatch including omega_submit execution receipt
    tmp_d = dispatch_path.with_suffix(".tmp")
    tmp_d.write_text(json.dumps(dispatch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp_d.replace(dispatch_path)

    result = {
        "ok": True,
        "cycled_at_utc": _utc_now(),
        "signals": signals,
        "omega_cp": cp_status,
        "omega_submit_execution": omega_submit_result,
        "dispatch": dispatch,
        "recent_scars": read_recent_scars(scar_log_path, limit=10),
    }
    tmp = live_out_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(live_out_path)
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description="Engine 1 Live Free-Energy Capital Governor Executor")
    ap.add_argument("--state-dir", default=str(DEFAULT_STATE_DIR))
    ap.add_argument("--no-network", action="store_true")
    ap.add_argument("--no-sweep", action="store_true")
    ap.add_argument("--arm-omega-submit", action="store_true", default=False)
    ap.add_argument("--sync-omega-cp", action="store_true")
    args = ap.parse_args()

    out = run_live_governor_cycle(
        Path(args.state_dir),
        arm_omega_submit=args.arm_omega_submit,
        query_network=not args.no_network,
        sweep_bazaar=not (args.no_network or args.no_sweep),
        probe_cp=True,
        allow_meta_sync=True if args.sync_omega_cp else args.arm_omega_submit,
    )
    print(
        json.dumps(
            {
                "ok": out["ok"],
                "cycled_at_utc": out["cycled_at_utc"],
                "aggregate_treasury_usd": out["signals"]["aggregate_treasury_usd"],
                "base_usdc_usd": out["signals"]["base_usdc"]["usdc_usd"],
                "aave_v3_apy_pct": out["signals"]["aave_v3_hurdle"]["supply_apy_pct"],
                "bazaar_verified_usd": out["signals"]["bazaar_seller"]["verified_earnings_usd"],
                "bazaar_wallet_balance_usd": out["signals"]["bazaar_seller"]["wallet_balance_usd"],
                "bazaar_sweep_status": (out["signals"].get("bazaar_sweep") or {}).get("status_code"),
                "creem_verified_usd": out["signals"]["creem_orders"]["creem_verified_usd"],
                "omega_cp_available": (out["omega_cp"] or {}).get("available"),
                "omega_submit_reason": (out["omega_submit_execution"] or {}).get("reason"),
                "allocation_sum_pct": out["dispatch"]["allocation_sum_pct"],
                "killed_48h_tracks": out["dispatch"]["killed_48h_tracks"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
