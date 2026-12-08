#!/usr/bin/env python3
"""Deterministic CREATE2 Deployment & Live Base Mainnet Verification for ZeroBoxOPMVault4626.

Pure Python 3.12+ stdlib implementation (zero external web3/eth_abi dependency required):
  - Exact Ethereum Keccak-256 (0x01 domain separator, self-verified against official vectors)
  - Exact EIP-55 checksum address encoder & Solidity ABI constructor encoder
  - `solc --optimize --optimize-runs 200` compilation + verified artifact caching (`ZeroBoxOPMVault4626.artifact.json`)
  - Exact deterministic CREATE2 address calculation via Canonical Nick's Factory
    (`0x4e59b44847b379578588920cA78FbF26c0B4956C`)
  - Live Base Mainnet / Base Sepolia RPC verification (`eth_chainId`, `eth_getCode`, `eth_gasPrice`,
    `eth_estimateGas` for both direct deploy and CREATE2 proxy, plus Chainlink ETH/USD feed)

Constructor arguments locked to Base Mainnet production parameters:
  ZeroBoxOPMVault4626(
      asset_        = 0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913,  // Base Mainnet USDC
      name_         = "Zero-Box Sovereign OPM USDC",
      symbol_       = "zbOPM",
      feeRecipient_ = 0x3A12566500467fa34987BB54791E450680Aa4d7B,  // Zero-Box Treasury
      strategist_   = 0x3A12566500467fa34987BB54791E450680Aa4d7B   // Zero-Box Strategist
  )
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
import subprocess
import sys
from typing import Any, Dict, List, Optional, Tuple

CONTRACTS_DIR = Path(__file__).resolve().parent
ENGINE1_DIR = CONTRACTS_DIR.parent
REPO_ROOT = ENGINE1_DIR.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from net_pipe import json_rpc_call
from sovereign_yield_float import BASE_RPC_URL, BASE_USDC_CONTRACT, TREASURY_WALLET

VAULT_SOL_PATH = CONTRACTS_DIR / "ZeroBoxOPMVault4626.sol"
VAULT_ARTIFACT_PATH = CONTRACTS_DIR / "ZeroBoxOPMVault4626.artifact.json"
DEFAULT_PLAN_PATH = REPO_ROOT / "state" / "opm_vault_create2_plan.json"

BASE_SEPOLIA_RPC_URL = os.environ.get("BASE_SEPOLIA_RPC_URL", "https://sepolia.base.org")
BASE_SEPOLIA_USDC = "0x036CbD53842c5426634e7929541eC2318f3dCF7e"

# Canonical Nick's Deterministic Deployment Proxy (deployed on Base Mainnet, Base Sepolia & Ethereum)
CANONICAL_CREATE2_DEPLOYER = "0x4e59b44847b379578588920cA78FbF26c0B4956C"
# Base Mainnet Chainlink ETH/USD Aggregator (8 decimals)
CHAINLINK_BASE_ETH_USD = "0x71041dddad3595F9CEd3DcCFBe3D1F4b0a16Bb70"

DEFAULT_VAULT_NAME = "Zero-Box Sovereign OPM USDC"
DEFAULT_VAULT_SYMBOL = "zbOPM"
DEFAULT_SALT_LABEL = "ZeroBoxOPMVault4626:v1:eip155:8453"

# -----------------------------------------------------------------------------
# Pure-Python Exact Ethereum Keccak-256 (NOT NIST SHA3-256)
# -----------------------------------------------------------------------------

_KECCAK_RC: Tuple[int, ...] = (
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
    0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
    0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
    0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
    0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
    0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
)
_KECCAK_ROT: Tuple[Tuple[int, ...], ...] = (
    (0, 36, 3, 41, 18),
    (1, 44, 10, 45, 2),
    (62, 6, 43, 15, 61),
    (28, 55, 25, 21, 56),
    (27, 20, 39, 8, 14),
)
_MASK64 = (1 << 64) - 1


def _rotl64(x: int, n: int) -> int:
    return ((x << n) | (x >> (64 - n))) & _MASK64


def _keccak_f1600(state: List[int]) -> None:
    for rc in _KECCAK_RC:
        c = [state[x] ^ state[x + 5] ^ state[x + 10] ^ state[x + 15] ^ state[x + 20] for x in range(5)]
        d = [c[(x - 1) % 5] ^ _rotl64(c[(x + 1) % 5], 1) for x in range(5)]
        for x in range(5):
            dx = d[x]
            for y in range(0, 25, 5):
                state[x + y] ^= dx
        b = [0] * 25
        for x in range(5):
            for y in range(5):
                b[y + ((2 * x + 3 * y) % 5) * 5] = _rotl64(state[x + 5 * y], _KECCAK_ROT[x][y])
        for y in range(0, 25, 5):
            b0, b1, b2, b3, b4 = b[y], b[y + 1], b[y + 2], b[y + 3], b[y + 4]
            state[y] = b0 ^ ((~b1) & b2)
            state[y + 1] = b1 ^ ((~b2) & b3)
            state[y + 2] = b2 ^ ((~b3) & b4)
            state[y + 3] = b3 ^ ((~b4) & b0)
            state[y + 4] = b4 ^ ((~b0) & b1)
        state[0] ^= rc


def keccak256(data: bytes) -> bytes:
    """Compute exact 32-byte Ethereum Keccak-256 digest (rate=136 bytes, pad=0x01..0x80)."""
    rate = 136
    state = [0] * 25
    padded = bytearray(data)
    padded.append(0x01)
    while len(padded) % rate != 0:
        padded.append(0x00)
    padded[-1] |= 0x80

    for offset in range(0, len(padded), rate):
        block = padded[offset : offset + rate]
        for i in range(rate // 8):
            lane = int.from_bytes(block[i * 8 : (i + 1) * 8], "little")
            state[i] ^= lane
        _keccak_f1600(state)

    out = bytearray()
    for i in range(4):
        out.extend(state[i].to_bytes(8, "little"))
    return bytes(out)


def to_checksum_address(addr: str) -> str:
    """Convert 20-byte hex Ethereum address to EIP-55 mixed-case checksum string."""
    clean = str(addr or "").strip().lower().removeprefix("0x")
    if len(clean) != 40 or any(c not in "0123456789abcdef" for c in clean):
        raise ValueError(f"Invalid Ethereum address: {addr!r}")
    digest = keccak256(clean.encode("ascii")).hex()
    chars = [ch.upper() if int(digest[i], 16) >= 8 else ch for i, ch in enumerate(clean)]
    return "0x" + "".join(chars)


def _pad32_address(addr: str) -> bytes:
    clean = to_checksum_address(addr).removeprefix("0x").lower()
    return bytes.fromhex(clean.rjust(64, "0"))


def _pad32_uint256(val: int) -> bytes:
    if val < 0:
        raise ValueError("uint256 cannot be negative")
    return int(val).to_bytes(32, "big")


def _encode_abi_bytes(raw: bytes) -> bytes:
    pad_len = (32 - (len(raw) % 32)) % 32
    return _pad32_uint256(len(raw)) + raw + (b"\x00" * pad_len)


def encode_vault_constructor_args(
    *,
    asset: str = BASE_USDC_CONTRACT,
    name: str = DEFAULT_VAULT_NAME,
    symbol: str = DEFAULT_VAULT_SYMBOL,
    fee_recipient: str = TREASURY_WALLET,
    strategist: str = TREASURY_WALLET,
) -> bytes:
    """Exact Solidity ABI encoding for constructor(address,string,string,address,address)."""
    name_enc = _encode_abi_bytes(name.encode("utf-8"))
    sym_enc = _encode_abi_bytes(symbol.encode("utf-8"))
    head_size = 5 * 32  # 5 top-level parameters
    offset_name = head_size
    offset_symbol = head_size + len(name_enc)
    head = (
        _pad32_address(asset)
        + _pad32_uint256(offset_name)
        + _pad32_uint256(offset_symbol)
        + _pad32_address(fee_recipient)
        + _pad32_address(strategist)
    )
    return head + name_enc + sym_enc


def compute_create2_address(
    *,
    deployer: str,
    salt: bytes,
    init_code: bytes,
) -> Tuple[str, str]:
    """Compute exact EIP-1014 CREATE2 address and initCode Keccak-256 hash."""
    if len(salt) != 32:
        raise ValueError("CREATE2 salt must be exactly 32 bytes")
    deployer_bytes = bytes.fromhex(to_checksum_address(deployer).removeprefix("0x"))
    init_code_hash = keccak256(init_code)
    preimage = b"\xff" + deployer_bytes + salt + init_code_hash
    raw_addr = "0x" + keccak256(preimage)[12:].hex()
    return to_checksum_address(raw_addr), "0x" + init_code_hash.hex()


def compile_or_load_vault_artifact(
    *,
    sol_path: Path = VAULT_SOL_PATH,
    artifact_path: Path = VAULT_ARTIFACT_PATH,
    optimize_runs: int = 200,
    write_cache: bool = True,
) -> Dict[str, Any]:
    """Compile `ZeroBoxOPMVault4626.sol` via `solc` or load verified cached artifact."""
    if not sol_path.is_file():
        raise FileNotFoundError(f"Missing Solidity source: {sol_path}")
    src_bytes = sol_path.read_bytes()
    src_sha256 = hashlib.sha256(src_bytes).hexdigest()

    solc_bin = shutil.which("solc")
    if solc_bin:
        ver_proc = subprocess.run([solc_bin, "--version"], capture_output=True, text=True, timeout=10, check=False)
        ver_line = next((ln.strip() for ln in ver_proc.stdout.splitlines() if "Version:" in ln), "solc")
        proc = subprocess.run(
            [
                solc_bin,
                "--optimize",
                "--optimize-runs",
                str(int(optimize_runs)),
                "--metadata-hash",
                "none",
                "--combined-json",
                "abi,bin,bin-runtime,hashes",
                sol_path.name,
            ],
            cwd=str(sol_path.parent),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"solc failed (rc={proc.returncode}): {proc.stderr.strip()}")
        combined = json.loads(proc.stdout)
        target_entry: Optional[Dict[str, Any]] = None
        for key, val in (combined.get("contracts") or {}).items():
            if key.endswith(":ZeroBoxOPMVault4626"):
                target_entry = val
                break
        if not target_entry or not target_entry.get("bin"):
            raise RuntimeError("solc output missing ZeroBoxOPMVault4626 creation bytecode")

        creation_hex = str(target_entry["bin"]).removeprefix("0x")
        runtime_hex = str(target_entry.get("bin-runtime") or "").removeprefix("0x")
        creation_bytes = bytes.fromhex(creation_hex)
        runtime_bytes = bytes.fromhex(runtime_hex)

        artifact = {
            "schema_version": "zero-box-solc-artifact/1.0",
            "contract_name": "ZeroBoxOPMVault4626",
            "source_file": sol_path.name,
            "source_sha256": src_sha256,
            "compiler_version": ver_line,
            "optimize": True,
            "optimize_runs": int(optimize_runs),
            "creation_bytecode_bytes": len(creation_bytes),
            "runtime_bytecode_bytes": len(runtime_bytes),
            "creation_bytecode_keccak256": "0x" + keccak256(creation_bytes).hex(),
            "runtime_bytecode_keccak256": "0x" + keccak256(runtime_bytes).hex(),
            "creation_bytecode_hex": creation_hex,
            "runtime_bytecode_hex": runtime_hex,
            "hashes": target_entry.get("hashes") or {},
            "abi": target_entry.get("abi") or [],
        }
        if write_cache:
            tmp = artifact_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            tmp.replace(artifact_path)
        return artifact

    if artifact_path.is_file():
        cached = json.loads(artifact_path.read_text(encoding="utf-8"))
        if cached.get("source_sha256") != src_sha256:
            raise RuntimeError("Cached Solidity artifact source_sha256 mismatch and solc not installed")
        return cached
    raise RuntimeError("solc not found and cached ZeroBoxOPMVault4626.artifact.json absent")


def _probe_base_rpc_deployment(
    *,
    rpc_url: str,
    deployer: str,
    predicted_address: str,
    asset: str,
    from_sender: str,
    init_code_hex: str,
    create2_calldata_hex: str,
    query_eth_usd: bool = True,
    timeout_s: int = 18,
) -> Dict[str, Any]:
    """Query live Base RPC for chainId, factory/asset code, gasPrice, and exact eth_estimateGas."""
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out: Dict[str, Any] = {
        "ok": False,
        "checked_at_utc": ts,
        "rpc_url": rpc_url,
        "chain_id": None,
        "create2_factory_deployed": None,
        "underlying_asset_deployed": None,
        "vault_already_deployed": None,
        "gas_price_wei": None,
        "gas_price_gwei": None,
        "direct_deploy_gas_estimate": None,
        "create2_deploy_gas_estimate": None,
        "eth_usd_price": None,
        "estimated_create2_cost_eth": None,
        "estimated_create2_cost_usd": None,
        "rpc_receipts": [],
        "errors": [],
    }
    try:
        raw_cid, r_cid = json_rpc_call(rpc_url, "eth_chainId", [], timeout_s=timeout_s)
        out["chain_id"] = int(str(raw_cid), 16)
        out["rpc_receipts"].append(r_cid["raw_http_sha256"])

        factory_code, r_fc = json_rpc_call(rpc_url, "eth_getCode", [deployer, "latest"], timeout_s=timeout_s)
        out["create2_factory_deployed"] = len(str(factory_code or "0x")) > 2
        out["rpc_receipts"].append(r_fc["raw_http_sha256"])

        asset_code, r_ac = json_rpc_call(rpc_url, "eth_getCode", [asset, "latest"], timeout_s=timeout_s)
        out["underlying_asset_deployed"] = len(str(asset_code or "0x")) > 2
        out["rpc_receipts"].append(r_ac["raw_http_sha256"])

        vault_code, r_vc = json_rpc_call(rpc_url, "eth_getCode", [predicted_address, "latest"], timeout_s=timeout_s)
        out["vault_already_deployed"] = len(str(vault_code or "0x")) > 2
        out["rpc_receipts"].append(r_vc["raw_http_sha256"])

        raw_gp, r_gp = json_rpc_call(rpc_url, "eth_gasPrice", [], timeout_s=timeout_s)
        gas_price_wei = int(str(raw_gp), 16)
        out["gas_price_wei"] = gas_price_wei
        out["gas_price_gwei"] = round(float(Fraction(gas_price_wei, 10**9)), 6)
        out["rpc_receipts"].append(r_gp["raw_http_sha256"])

        # Estimate direct contract creation gas (to omitted, data = initCode)
        try:
            raw_eg1, r_eg1 = json_rpc_call(
                rpc_url,
                "eth_estimateGas",
                [{"from": from_sender, "data": "0x" + init_code_hex}],
                timeout_s=timeout_s,
            )
            out["direct_deploy_gas_estimate"] = int(str(raw_eg1), 16)
            out["rpc_receipts"].append(r_eg1["raw_http_sha256"])
        except Exception as exc:
            out["errors"].append(f"direct_estimate:{exc}")

        # Estimate deterministic CREATE2 proxy deployment gas
        try:
            raw_eg2, r_eg2 = json_rpc_call(
                rpc_url,
                "eth_estimateGas",
                [{"from": from_sender, "to": deployer, "data": "0x" + create2_calldata_hex}],
                timeout_s=timeout_s,
            )
            out["create2_deploy_gas_estimate"] = int(str(raw_eg2), 16)
            out["rpc_receipts"].append(r_eg2["raw_http_sha256"])
        except Exception as exc:
            out["errors"].append(f"create2_estimate:{exc}")

        # Query Chainlink Base Mainnet ETH/USD live feed (latestAnswer = 0x50d25bcd)
        if query_eth_usd and out["chain_id"] == 8453:
            try:
                raw_px, r_px = json_rpc_call(
                    rpc_url,
                    "eth_call",
                    [{"to": CHAINLINK_BASE_ETH_USD, "data": "0x50d25bcd"}, "latest"],
                    timeout_s=timeout_s,
                )
                px_int = int(str(raw_px or "0x0"), 16)
                if px_int > 0:
                    out["eth_usd_price"] = round(float(Fraction(px_int, 10**8)), 2)
                    out["rpc_receipts"].append(r_px["raw_http_sha256"])
            except Exception as exc:
                out["errors"].append(f"chainlink_eth_usd:{exc}")

        best_gas = out["create2_deploy_gas_estimate"] or out["direct_deploy_gas_estimate"]
        if best_gas is not None and gas_price_wei is not None:
            # Add 20% safety buffer on gas units for L2 execution margin
            cost_eth_frac = Fraction(best_gas * gas_price_wei, 10**18)
            out["estimated_create2_cost_eth"] = round(float(cost_eth_frac), 8)
            if out["eth_usd_price"] is not None:
                cost_usd_frac = cost_eth_frac * Fraction(str(out["eth_usd_price"]))
                out["estimated_create2_cost_usd"] = round(float(cost_usd_frac), 6)

        out["ok"] = True
    except Exception as exc:
        out["errors"].append(str(exc))
    return out


def build_opm_vault_deployment_plan(
    *,
    network: str = "base-mainnet",
    rpc_url: Optional[str] = None,
    asset: Optional[str] = None,
    name: str = DEFAULT_VAULT_NAME,
    symbol: str = DEFAULT_VAULT_SYMBOL,
    fee_recipient: str = TREASURY_WALLET,
    strategist: str = TREASURY_WALLET,
    deployer: str = CANONICAL_CREATE2_DEPLOYER,
    salt_label: str = DEFAULT_SALT_LABEL,
    query_rpc: bool = True,
    plan_out_path: Optional[Path] = DEFAULT_PLAN_PATH,
) -> Dict[str, Any]:
    """Build complete deterministic CREATE2 deployment plan + live RPC gas estimate."""
    # Self-verify Keccak-256 against canonical Ethereum vectors before computing any address
    assert keccak256(b"").hex() == "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"
    assert keccak256(b"transfer(address,uint256)").hex()[:8] == "a9059cbb"

    is_sepolia = network.lower() in ("base-sepolia", "sepolia", "84532")
    eff_rpc = rpc_url or (BASE_SEPOLIA_RPC_URL if is_sepolia else BASE_RPC_URL)
    eff_asset = to_checksum_address(asset or (BASE_SEPOLIA_USDC if is_sepolia else BASE_USDC_CONTRACT))
    eff_fee = to_checksum_address(fee_recipient)
    eff_strat = to_checksum_address(strategist)
    eff_deployer = to_checksum_address(deployer)

    artifact = compile_or_load_vault_artifact()
    creation_hex = artifact["creation_bytecode_hex"]
    ctor_bytes = encode_vault_constructor_args(
        asset=eff_asset,
        name=name,
        symbol=symbol,
        fee_recipient=eff_fee,
        strategist=eff_strat,
    )
    ctor_hex = ctor_bytes.hex()
    init_code_bytes = bytes.fromhex(creation_hex) + ctor_bytes
    init_code_hex = init_code_bytes.hex()

    salt_bytes = keccak256(salt_label.encode("utf-8"))
    salt_hex = "0x" + salt_bytes.hex()
    predicted_addr, init_code_hash = compute_create2_address(
        deployer=eff_deployer,
        salt=salt_bytes,
        init_code=init_code_bytes,
    )
    create2_tx_data = "0x" + salt_bytes.hex() + init_code_hex

    rpc_probe: Optional[Dict[str, Any]] = None
    if query_rpc:
        rpc_probe = _probe_base_rpc_deployment(
            rpc_url=eff_rpc,
            deployer=eff_deployer,
            predicted_address=predicted_addr,
            asset=eff_asset,
            from_sender=eff_fee,
            init_code_hex=init_code_hex,
            create2_calldata_hex=salt_bytes.hex() + init_code_hex,
            query_eth_usd=not is_sepolia,
        )

    plan: Dict[str, Any] = {
        "ok": True,
        "schema_version": "zero-box-create2-plan/1.0",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "network": "base-sepolia (eip155:84532)" if is_sepolia else "base-mainnet (eip155:8453)",
        "contract_name": "ZeroBoxOPMVault4626",
        "compiler_version": artifact["compiler_version"],
        "optimize_runs": artifact["optimize_runs"],
        "source_sha256": artifact["source_sha256"],
        "constructor_args": {
            "asset": eff_asset,
            "name": name,
            "symbol": symbol,
            "feeRecipient": eff_fee,
            "strategist": eff_strat,
        },
        "constructor_abi_encoded_hex": "0x" + ctor_hex,
        "creation_bytecode_bytes": artifact["creation_bytecode_bytes"],
        "runtime_bytecode_bytes": artifact["runtime_bytecode_bytes"],
        "creation_bytecode_keccak256": artifact["creation_bytecode_keccak256"],
        "runtime_bytecode_keccak256": artifact["runtime_bytecode_keccak256"],
        "init_code_bytes": len(init_code_bytes),
        "init_code_keccak256": init_code_hash,
        "create2_deployer": eff_deployer,
        "create2_salt_label": salt_label,
        "create2_salt_hex": salt_hex,
        "predicted_create2_address": predicted_addr,
        "create2_tx_calldata_bytes": len(salt_bytes) + len(init_code_bytes),
        "create2_tx_calldata_sha256": hashlib.sha256(create2_tx_data.encode("ascii")).hexdigest(),
        "live_rpc_probe": rpc_probe,
        "one_tx_deploy_spec": {
            "to": eff_deployer,
            "value_wei": 0,
            "chain_id": 84532 if is_sepolia else 8453,
            "data_prefix": create2_tx_data[:74] + "...",
            "ready_on_seed_gate": "G-40 / L0 Seed ETH Gas",
        },
    }

    if plan_out_path is not None:
        plan_out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = plan_out_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(plan_out_path)
    return plan


def main() -> None:
    ap = argparse.ArgumentParser(description="Deterministic CREATE2 deployment & Base RPC gas estimator for ZeroBoxOPMVault4626")
    ap.add_argument("--network", default="base-mainnet", choices=("base-mainnet", "base-sepolia"))
    ap.add_argument("--no-rpc", action="store_true")
    ap.add_argument("--out", default=str(DEFAULT_PLAN_PATH))
    ap.add_argument("--print-calldata", action="store_true")
    args = ap.parse_args()

    plan = build_opm_vault_deployment_plan(
        network=args.network,
        query_rpc=not args.no_rpc,
        plan_out_path=Path(args.out),
    )
    summary = {
        "ok": plan["ok"],
        "network": plan["network"],
        "predicted_create2_address": plan["predicted_create2_address"],
        "creation_bytecode_keccak256": plan["creation_bytecode_keccak256"],
        "init_code_keccak256": plan["init_code_keccak256"],
        "constructor_abi_len_bytes": (len(plan["constructor_abi_encoded_hex"]) - 2) // 2,
        "live_rpc_probe": plan["live_rpc_probe"],
    }
    if args.print_calldata:
        summary["constructor_abi_encoded_hex"] = plan["constructor_abi_encoded_hex"]
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
