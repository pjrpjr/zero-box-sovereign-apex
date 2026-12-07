#!/usr/bin/env python3
"""Engine 4C: Day-1 Permissionless Base Mainnet Yield Float (`sovereign_yield_float.py`).

Queries LIVE Aave V3 Base Mainnet Pool (`0xA238Dd80C259a72e81d7e4664a9801593F98d1c5`)
on-chain `getReserveData(USDC)` to extract real current Supply APY (RAY 1e27),
queries live treasury USDC balance, encodes exact `approve` + `supply` calldata,
and computes projected daily risk-free float yield across escrow & royalty reserves.
"""
from __future__ import annotations

from datetime import datetime, timezone
from fractions import Fraction
import os
from pathlib import Path
import sys
from typing import Any, Dict

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from net_pipe import json_rpc_call

BASE_RPC_URL = os.environ.get("BASE_RPC_URL", "https://base-rpc.publicnode.com")
BASE_USDC_CONTRACT = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
AAVE_V3_BASE_POOL = "0xA238Dd80C259a72e81d7e4664a9801593F98d1c5"
TREASURY_WALLET = os.environ.get("APEX_EXEC_WALLET", "0x3A12566500467fa34987BB54791E450680Aa4d7B")
RAY = 10**27


def _pad32_addr(addr: str) -> str:
    return addr.lower().removeprefix("0x").rjust(64, "0")


def _pad32_uint(val: int) -> str:
    return hex(int(val))[2:].rjust(64, "0")


def encode_usdc_approve_calldata(spender: str, amount_micros: int) -> str:
    """ABI calldata for ERC20 `approve(address,uint256)` (`0x095ea7b3`)."""
    return "0x095ea7b3" + _pad32_addr(spender) + _pad32_uint(amount_micros)


def encode_aave_v3_supply_calldata(asset: str, amount_micros: int, on_behalf_of: str, referral_code: int = 0) -> str:
    """ABI calldata for Aave V3 `supply(address,uint256,address,uint16)` (`0x617ba037`)."""
    return "0x617ba037" + _pad32_addr(asset) + _pad32_uint(amount_micros) + _pad32_addr(on_behalf_of) + _pad32_uint(referral_code)


def decode_aave_v3_liquidity_rate_apy(raw_hex: str) -> Dict[str, Any]:
    """Decode `currentLiquidityRate` from Aave V3 Pool `getReserveData` ABI return."""
    clean = str(raw_hex or "").removeprefix("0x")
    words = [clean[i : i + 64] for i in range(0, len(clean), 64)]
    if len(words) < 3:
        raise RuntimeError(f"Unexpected getReserveData words length: {len(words)}")
    # Word 2 in Aave V3 ReserveData struct is uint128 currentLiquidityRate (RAY = 1e27)
    liq_rate_ray = int(words[2], 16)
    apr_frac = Fraction(liq_rate_ray, RAY)
    apr_float = float(apr_frac)
    # Continuous/daily compounding APY approximation in pure Python
    apy_float = ((1.0 + apr_float / 365.0) ** 365) - 1.0
    return {
        "liquidity_rate_ray": str(liq_rate_ray),
        "supply_apr_pct": round(apr_float * 100.0, 4),
        "supply_apy_pct": round(apy_float * 100.0, 4),
    }


def query_live_base_aave_float_yield(
    *,
    pooled_float_usd: float = 0.0,
    wallet: str = TREASURY_WALLET,
) -> Dict[str, Any]:
    """Query LIVE Aave V3 Base USDC APY and treasury USDC balance via Base RPC."""
    # getReserveData(address) selector = 0x35ea6a75
    reserve_call = "0x35ea6a75" + _pad32_addr(BASE_USDC_CONTRACT)
    raw_res, rpc_rec1 = json_rpc_call(
        BASE_RPC_URL,
        "eth_call",
        [{"to": AAVE_V3_BASE_POOL, "data": reserve_call}, "latest"],
    )
    decoded = decode_aave_v3_liquidity_rate_apy(str(raw_res))

    bal_call = "0x70a08231" + _pad32_addr(wallet)
    raw_bal, rpc_rec2 = json_rpc_call(
        BASE_RPC_URL,
        "eth_call",
        [{"to": BASE_USDC_CONTRACT, "data": bal_call}, "latest"],
    )
    onchain_usdc = int(str(raw_bal or "0x0"), 16) / 1e6
    effective_float = max(float(pooled_float_usd), onchain_usdc)
    daily_yield_usd = effective_float * (decoded["supply_apy_pct"] / 100.0) / 365.0
    sample_deposit_micros = int(max(1_000_000, round(effective_float * 1e6)))

    return {
        "ok": True,
        "checked_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "protocol": "Aave V3 Base Mainnet",
        "pool_address": AAVE_V3_BASE_POOL,
        "asset_address": BASE_USDC_CONTRACT,
        "wallet": wallet,
        "onchain_wallet_usdc": round(onchain_usdc, 6),
        "tracked_float_usd": round(effective_float, 6),
        **decoded,
        "projected_daily_float_yield_usd": round(daily_yield_usd, 6),
        "ready_calldata": {
            "step1_approve_to": BASE_USDC_CONTRACT,
            "step1_approve_data": encode_usdc_approve_calldata(AAVE_V3_BASE_POOL, sample_deposit_micros),
            "step2_supply_to": AAVE_V3_BASE_POOL,
            "step2_supply_data": encode_aave_v3_supply_calldata(BASE_USDC_CONTRACT, sample_deposit_micros, wallet),
        },
        "rpc_receipts": [rpc_rec1["raw_http_sha256"], rpc_rec2["raw_http_sha256"]],
    }
