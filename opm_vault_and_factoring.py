#!/usr/bin/env python3
"""Engine 1B: 1:100 OPM Performance Vault & Mispriced Receivables Factoring (`opm_vault_and_factoring.py`).

Two infinite-leverage external capital multipliers:
  1. Permissionless On-Chain Performance Vaults (Hyperliquid Vault / Base ERC-4626):
     benchmarks live Hyperliquid vaults via `/info` and specifies our 20%-30%
     performance-fee vault terms attracting external AUM at 1:100 capital leverage.
  2. Deterministic 40%-60% Mispriced Receivables & Statutory Claims Factoring:
     exact-Fraction underwriting & buyout pricer for US Customs Duty Drawback
     (19 U.S.C. § 1313), US Healthcare NSA IDR claim batches, and Engine 4
     verified-ROAS agent advance receivables.
"""
from __future__ import annotations

from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
import sys
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from net_pipe import decode_json_array_prefix, fetch_url_with_receipt

HYPERLIQUID_VAULTS_URL = "https://stats-data.hyperliquid.xyz/Mainnet/vaults"


def fetch_hyperliquid_vault_benchmarks(limit: int = 8) -> Dict[str, Any]:
    """Query live Hyperliquid Mainnet Vault stats over US-direct pipe for OPM benchmarking."""
    try:
        rec = fetch_url_with_receipt(HYPERLIQUID_VAULTS_URL, timeout_s=20, max_bytes=1_500_000)
        rows = decode_json_array_prefix(rec["raw_bytes"], start_marker="[")
        parsed: List[Dict[str, Any]] = []
        total_tvl = 0.0
        for item in rows:
            if not isinstance(item, dict):
                continue
            summary = item.get("summary") if isinstance(item.get("summary"), dict) else item
            if summary.get("isClosed"):
                continue
            tvl = float(summary.get("tvl") or 0.0)
            total_tvl += tvl
            if tvl < 100_000.0:
                continue
            parsed.append({
                "name": str(summary.get("name") or "")[:64],
                "vault_address": str(summary.get("vaultAddress") or ""),
                "tvl_usd": round(tvl, 2),
                "apr_pct": round(float(item.get("apr") or summary.get("apr") or 0.0) * 100.0, 2),
            })
        parsed.sort(key=lambda x: x["tvl_usd"], reverse=True)
        return {
            "ok": True,
            "live_vaults_count": len(rows),
            "total_ecosystem_tvl_usd": round(total_tvl, 2),
            "top_vaults": parsed[:limit],
            "target_sovereign_vault_spec": {
                "rails": ["Hyperliquid Protocol Vault (10%+ fee share)", "Base ERC-4626 Strategy Vault (20% performance fee)"],
                "leverage_target": "1:100 external OPM per $1 sovereign seed",
            },
            "source_sha256": rec["raw_http_sha256"],
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc), "top_vaults": []}


def price_mispriced_receivable_buyout(
    claim_type: str,
    face_value_usd: str | int | float | Fraction,
    *,
    discount_pct: int = 50,
    expected_settlement_days: int = 45,
    deterministic_win_prob: str | float | Fraction = "0.88",
) -> Dict[str, Any]:
    """Exact-Fraction factoring pricer for 40%-60% mispriced statutory/agent receivables."""
    if not (35 <= int(discount_pct) <= 75):
        raise ValueError("discount_pct out of factoring bounds 35..75")
    face = Fraction(str(face_value_usd))
    if face <= 0:
        raise ValueError("face_value_usd must be positive")
    p_win = Fraction(str(deterministic_win_prob))
    purchase_price = (face * int(discount_pct)) / 100
    expected_collection = face * p_win
    expected_net_profit = expected_collection - purchase_price
    roi_per_turn = expected_net_profit / purchase_price
    turns_per_year = Fraction(365, max(7, int(expected_settlement_days)))
    annualized_unlevered_irr = roi_per_turn * turns_per_year

    return {
        "claim_type": claim_type,
        "face_value_usd": round(float(face), 2),
        "buyout_advance_pct": discount_pct,
        "buyout_cost_usd": round(float(purchase_price), 2),
        "deterministic_win_prob": float(p_win),
        "expected_gross_recovery_usd": round(float(expected_collection), 2),
        "expected_net_profit_usd": round(float(expected_net_profit), 2),
        "roi_per_turn_pct": round(float(roi_per_turn) * 100.0, 2),
        "turns_per_year": round(float(turns_per_year), 2),
        "annualized_irr_pct": round(float(annualized_unlevered_irr) * 100.0, 2),
        "positive_ev": expected_net_profit > 0,
    }


def default_factoring_pipeline_snapshot() -> Dict[str, Any]:
    """Deterministic pricing snapshot across 3 mispriced receivable pools."""
    batches = [
        price_mispriced_receivable_buyout("us_customs_duty_drawback_19usc1313", 120_000, discount_pct=55, expected_settlement_days=60, deterministic_win_prob="0.95"),
        price_mispriced_receivable_buyout("us_healthcare_nsa_idr_50item_batch", 85_000, discount_pct=50, expected_settlement_days=45, deterministic_win_prob="0.82"),
        price_mispriced_receivable_buyout("engine4_verified_roas_agent_advance", 25_000, discount_pct=60, expected_settlement_days=14, deterministic_win_prob="0.90"),
    ]
    return {
        "checked_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "batches": batches,
        "total_face_usd": sum(b["face_value_usd"] for b in batches),
        "total_expected_profit_usd": round(sum(b["expected_net_profit_usd"] for b in batches), 2),
    }
