#!/usr/bin/env python3
"""Engine 2B: Live Cryptographic EIP-712 Signers, US Options Broker Adapters & Base Flash-Arb Verifier.

Zero paper-trading excuses, zero external dependencies (100% Python 3.12+ stdlib):
  1. Pure-Python Keccak-256 (Ethereum 0x01 pad) + secp256k1 RFC-6979 deterministic ECDSA + EIP-2 low-S + recovery
  2. Full EIP-712 structured typed-data encoder & signer
  3. Hyperliquid Mainnet L1 Action msgpack + EIP-712 Agent signer & live `POST /exchange` adapter
  4. Polymarket CLOB Mainnet (Polygon chainId 137) CTF Exchange EIP-712 Order signer & live `POST /order` adapter
  5. US Equity OTM Options live broker submission adapters (Alpaca Live / Tradier Live / IBKR Client Portal Live)
     strictly rejecting paper/sandbox URLs and failing closed referencing Gate `G-40` when unfunded
  6. Base Mainnet Aave V3 `ZeroBoxFlashArb.sol` bytecode verification & live `FLASHLOAN_PREMIUM_TOTAL()` query
"""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
from fractions import Fraction
import hashlib
import hmac
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

ENGINE_DIR = Path(__file__).resolve().parent
REPO_ROOT = ENGINE_DIR.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from net_pipe import fetch_json_with_receipt, json_rpc_call  # noqa: E402

BASE_RPC_URL = os.environ.get("BASE_RPC_URL", "https://base-rpc.publicnode.com")
BASE_USDC_CONTRACT = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
BASE_AAVE_V3_POOL = "0xA238Dd80C259a72e81d7e4664a9801593F98d1c5"
TREASURY_WALLET = os.environ.get("APEX_EXEC_WALLET", "0x3A12566500467fa34987BB54791E450680Aa4d7B")

HYPERLIQUID_INFO_URL = "https://api.hyperliquid.xyz/info"
HYPERLIQUID_EXCHANGE_URL = "https://api.hyperliquid.xyz/exchange"
POLYMARKET_CLOB_URL = "https://clob.polymarket.com"
POLYMARKET_CTF_EXCHANGE = "0x4bFb41d5B3570DeFd03C39a9A4D8dE6Bd8B8982E"
POLYMARKET_NEGRISK_EXCHANGE = "0xC5d563A36AE78145C45a50134d48A1215220f80a"

ALPACA_LIVE_ORDERS_URL = "https://api.alpaca.markets/v2/orders"
ALPACA_LIVE_ACCOUNT_URL = "https://api.alpaca.markets/v2/account"
TRADIER_LIVE_BASE_URL = "https://api.tradier.com/v1"

FLASH_ARB_CONTRACT_PATH = ENGINE_DIR / "contracts" / "ZeroBoxFlashArb.sol"
GATE_CAPITAL_AND_BROKER = "G-40"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# 1. Pure-Python Keccak-256 (Ethereum 0x01 domain separator, NOT NIST SHA3)
# ---------------------------------------------------------------------------

_KECCAK_RC: Tuple[int, ...] = (
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
    0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
    0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
    0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
    0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
    0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
)

_KECCAK_ROTL: Tuple[Tuple[int, ...], ...] = (
    (0, 36, 3, 41, 18),
    (1, 44, 10, 45, 2),
    (62, 6, 43, 15, 61),
    (28, 55, 25, 21, 56),
    (27, 20, 39, 8, 14),
)

_MASK64 = (1 << 64) - 1


def _rotl64(val: int, shift: int) -> int:
    if shift == 0:
        return val
    return ((val << shift) | (val >> (64 - shift))) & _MASK64


def _keccak_f1600(state: List[int]) -> None:
    for rc in _KECCAK_RC:
        c = [
            state[x] ^ state[x + 5] ^ state[x + 10] ^ state[x + 15] ^ state[x + 20]
            for x in range(5)
        ]
        d = [c[(x - 1) % 5] ^ _rotl64(c[(x + 1) % 5], 1) for x in range(5)]
        for x in range(5):
            dx = d[x]
            for y in range(0, 25, 5):
                state[x + y] ^= dx

        b = [0] * 25
        for x in range(5):
            for y in range(5):
                b[y + 5 * ((2 * x + 3 * y) % 5)] = _rotl64(state[x + 5 * y], _KECCAK_ROTL[x][y])

        for y in range(0, 25, 5):
            b0, b1, b2, b3, b4 = b[y], b[y + 1], b[y + 2], b[y + 3], b[y + 4]
            state[y] = b0 ^ ((~b1 & _MASK64) & b2)
            state[y + 1] = b1 ^ ((~b2 & _MASK64) & b3)
            state[y + 2] = b2 ^ ((~b3 & _MASK64) & b4)
            state[y + 3] = b3 ^ ((~b4 & _MASK64) & b0)
            state[y + 4] = b4 ^ ((~b0 & _MASK64) & b1)

        state[0] ^= rc


def keccak256(data: bytes) -> bytes:
    """Compute Ethereum-standard Keccak-256 digest (rate=136 bytes, 0x01 pad)."""
    rate = 136
    state = [0] * 25
    buf = bytearray(data)
    buf.append(0x01)
    while len(buf) % rate != 0:
        buf.append(0x00)
    buf[-1] |= 0x80

    mv = memoryview(buf)
    for offset in range(0, len(buf), rate):
        block = mv[offset : offset + rate]
        for lane in range(rate // 8):
            state[lane] ^= int.from_bytes(block[lane * 8 : (lane + 1) * 8], "little")
        _keccak_f1600(state)

    out = bytearray()
    for lane in range(4):
        out.extend(state[lane].to_bytes(8, "little"))
    return bytes(out)


# ---------------------------------------------------------------------------
# 2. Pure-Python secp256k1 + RFC-6979 Deterministic ECDSA + Recovery
# ---------------------------------------------------------------------------

_SECP_P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
_SECP_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
_SECP_HALF_N = _SECP_N // 2
_SECP_GX = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
_SECP_GY = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8
_SECP_G = (_SECP_GX, _SECP_GY)


def _point_add(p1: Optional[Tuple[int, int]], p2: Optional[Tuple[int, int]]) -> Optional[Tuple[int, int]]:
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2:
        if (y1 + y2) % _SECP_P == 0:
            return None
        lam = (3 * x1 * x1) * pow(2 * y1, _SECP_P - 2, _SECP_P) % _SECP_P
    else:
        lam = (y2 - y1) * pow((x2 - x1) % _SECP_P, _SECP_P - 2, _SECP_P) % _SECP_P
    x3 = (lam * lam - x1 - x2) % _SECP_P
    y3 = (lam * (x1 - x3) - y1) % _SECP_P
    return (x3, y3)


def _point_mul(k: int, point: Tuple[int, int] = _SECP_G) -> Optional[Tuple[int, int]]:
    k %= _SECP_N
    if k == 0:
        return None
    result: Optional[Tuple[int, int]] = None
    addend: Optional[Tuple[int, int]] = point
    while k:
        if k & 1:
            result = _point_add(result, addend)
        addend = _point_add(addend, addend)
        k >>= 1
    return result


def to_checksum_address(addr: str) -> str:
    """Convert hex address to EIP-55 checksummed format."""
    raw = addr.strip().lower().removeprefix("0x")
    if len(raw) != 40:
        raise ValueError(f"Invalid Ethereum address length: {addr}")
    h = keccak256(raw.encode("ascii")).hex()
    return "0x" + "".join(c.upper() if int(h[i], 16) >= 8 else c for i, c in enumerate(raw))


def private_key_to_public_key(privkey_bytes: bytes) -> bytes:
    """Return 64-byte uncompressed secp256k1 public key (X || Y)."""
    if len(privkey_bytes) != 32:
        raise ValueError("secp256k1 private key must be exactly 32 bytes")
    d = int.from_bytes(privkey_bytes, "big")
    if not (1 <= d < _SECP_N):
        raise ValueError("secp256k1 private key scalar out of range")
    pt = _point_mul(d, _SECP_G)
    if pt is None:
        raise ValueError("Degenerate public key")
    return pt[0].to_bytes(32, "big") + pt[1].to_bytes(32, "big")


def private_key_to_address(privkey_bytes: bytes) -> str:
    """Derive EIP-55 checksummed Ethereum address from 32-byte private key."""
    pub = private_key_to_public_key(privkey_bytes)
    return to_checksum_address(keccak256(pub)[-20:].hex())


def _rfc6979_generate_k(privkey_int: int, digest32: bytes) -> int:
    """Deterministic RFC-6979 nonce generator using HMAC-SHA256."""
    x_bytes = privkey_int.to_bytes(32, "big")
    h1_int = int.from_bytes(digest32, "big") % _SECP_N
    h1_bytes = h1_int.to_bytes(32, "big")
    v = b"\x01" * 32
    k = b"\x00" * 32
    k = hmac.new(k, v + b"\x00" + x_bytes + h1_bytes, hashlib.sha256).digest()
    v = hmac.new(k, v, hashlib.sha256).digest()
    k = hmac.new(k, v + b"\x01" + x_bytes + h1_bytes, hashlib.sha256).digest()
    v = hmac.new(k, v, hashlib.sha256).digest()
    while True:
        v = hmac.new(k, v, hashlib.sha256).digest()
        cand = int.from_bytes(v, "big")
        if 1 <= cand < _SECP_N:
            return cand
        k = hmac.new(k, v + b"\x00", hashlib.sha256).digest()
        v = hmac.new(k, v, hashlib.sha256).digest()


def ecdsa_sign_digest(digest32: bytes, privkey_bytes: bytes) -> Tuple[int, int, int]:
    """Sign 32-byte digest with RFC-6979 secp256k1 ECDSA, EIP-2 low-S, returning (r, s, v in {27, 28})."""
    if len(digest32) != 32:
        raise ValueError("Digest must be exactly 32 bytes")
    if len(privkey_bytes) != 32:
        raise ValueError("Private key must be exactly 32 bytes")
    d = int.from_bytes(privkey_bytes, "big")
    if not (1 <= d < _SECP_N):
        raise ValueError("Private key out of curve order")
    z = int.from_bytes(digest32, "big")
    k = _rfc6979_generate_k(d, digest32)
    pt = _point_mul(k, _SECP_G)
    if pt is None:
        raise RuntimeError("Invalid ephemeral point")
    rx, ry = pt
    r = rx % _SECP_N
    if r == 0:
        raise RuntimeError("Degenerate r == 0")
    s = (pow(k, _SECP_N - 2, _SECP_N) * (z + r * d)) % _SECP_N
    if s == 0:
        raise RuntimeError("Degenerate s == 0")
    rec_id = (ry & 1) | (2 if rx >= _SECP_N else 0)
    if s > _SECP_HALF_N:
        s = _SECP_N - s
        rec_id ^= 1
    v = 27 + rec_id
    return r, s, v


def ecdsa_recover_address(digest32: bytes, r: int, s: int, v: int) -> str:
    """Recover EIP-55 Ethereum signer address from (digest32, r, s, v)."""
    if len(digest32) != 32:
        raise ValueError("Digest must be 32 bytes")
    rec_id = v - 27 if v >= 27 else v
    if rec_id not in (0, 1, 2, 3):
        raise ValueError(f"Unsupported recovery id: {v}")
    x = r + (rec_id // 2) * _SECP_N
    if x >= _SECP_P:
        raise ValueError("Recovered x >= P")
    y_sq = (pow(x, 3, _SECP_P) + 7) % _SECP_P
    y = pow(y_sq, (_SECP_P + 1) // 4, _SECP_P)
    if (y & 1) != (rec_id & 1):
        y = _SECP_P - y
    r_pt = (x, y)
    z = int.from_bytes(digest32, "big")
    r_inv = pow(r, _SECP_N - 2, _SECP_N)
    u1 = (-z * r_inv) % _SECP_N
    u2 = (s * r_inv) % _SECP_N
    pub_pt = _point_add(_point_mul(u1, _SECP_G), _point_mul(u2, r_pt))
    if pub_pt is None:
        raise ValueError("Recovered point at infinity")
    pub_bytes = pub_pt[0].to_bytes(32, "big") + pub_pt[1].to_bytes(32, "big")
    return to_checksum_address(keccak256(pub_bytes)[-20:].hex())


# ---------------------------------------------------------------------------
# 3. Full EIP-712 Structured Data Encoder & Signer
# ---------------------------------------------------------------------------

class EIP712Signer:
    """Standards-compliant EIP-712 typed-data encoder, hasher, signer & verifier."""

    @staticmethod
    def _find_dependencies(
        primary_type: str,
        types: Mapping[str, Sequence[Mapping[str, str]]],
        found: Optional[set[str]] = None,
    ) -> set[str]:
        if found is None:
            found = set()
        if primary_type in found or primary_type not in types:
            return found
        found.add(primary_type)
        for field in types[primary_type]:
            base = field["type"].split("[", 1)[0]
            if base in types and base not in found:
                EIP712Signer._find_dependencies(base, types, found)
        return found

    @classmethod
    def encode_type(cls, primary_type: str, types: Mapping[str, Sequence[Mapping[str, str]]]) -> str:
        deps = cls._find_dependencies(primary_type, types)
        deps.discard(primary_type)
        ordered = [primary_type] + sorted(deps)
        parts: List[str] = []
        for tname in ordered:
            fields = ",".join(f"{f['type']} {f['name']}" for f in types[tname])
            parts.append(f"{tname}({fields})")
        return "".join(parts)

    @classmethod
    def type_hash(cls, primary_type: str, types: Mapping[str, Sequence[Mapping[str, str]]]) -> bytes:
        return keccak256(cls.encode_type(primary_type, types).encode("utf-8"))

    @staticmethod
    def _to_bytes(val: Any) -> bytes:
        if isinstance(val, (bytes, bytearray)):
            return bytes(val)
        if isinstance(val, str):
            s = val.strip()
            if s.startswith("0x") or s.startswith("0X"):
                hx = s[2:]
                if len(hx) % 2 == 1:
                    hx = "0" + hx
                return bytes.fromhex(hx)
            return s.encode("utf-8")
        raise TypeError(f"Cannot convert {type(val).__name__} to bytes")

    @classmethod
    def encode_value(
        cls,
        field_type: str,
        value: Any,
        types: Mapping[str, Sequence[Mapping[str, str]]],
    ) -> bytes:
        if field_type.endswith("]"):
            base_type = field_type[: field_type.rfind("[")]
            chunks = [cls.encode_value(base_type, item, types) for item in value]
            return keccak256(b"".join(chunks))
        if field_type in types:
            return cls.hash_struct(field_type, value, types)
        if field_type == "string":
            raw = value.encode("utf-8") if isinstance(value, str) else bytes(value)
            return keccak256(raw)
        if field_type == "bytes":
            return keccak256(cls._to_bytes(value))
        if field_type == "address":
            addr_hex = str(value).strip().lower().removeprefix("0x")
            if len(addr_hex) != 40:
                raise ValueError(f"Invalid EIP-712 address: {value}")
            return b"\x00" * 12 + bytes.fromhex(addr_hex)
        if field_type == "bool":
            return (1 if bool(value) else 0).to_bytes(32, "big")
        if field_type.startswith("uint"):
            iv = int(value, 16) if isinstance(value, str) and value.startswith("0x") else int(value)
            if iv < 0:
                raise ValueError(f"Negative value for {field_type}: {iv}")
            return iv.to_bytes(32, "big")
        if field_type.startswith("int"):
            iv = int(value, 16) if isinstance(value, str) and value.startswith("0x") else int(value)
            return iv.to_bytes(32, "big", signed=True)
        if field_type.startswith("bytes"):
            n = int(field_type[5:])
            raw = cls._to_bytes(value)
            if len(raw) > n:
                raise ValueError(f"{field_type} overflow: got {len(raw)} bytes")
            return raw.ljust(32, b"\x00")
        raise ValueError(f"Unsupported EIP-712 type: {field_type}")

    @classmethod
    def hash_struct(
        cls,
        primary_type: str,
        data: Mapping[str, Any],
        types: Mapping[str, Sequence[Mapping[str, str]]],
    ) -> bytes:
        encoded = [cls.type_hash(primary_type, types)]
        for field in types[primary_type]:
            encoded.append(cls.encode_value(field["type"], data[field["name"]], types))
        return keccak256(b"".join(encoded))

    @classmethod
    def eip712_digest(cls, typed_data: Mapping[str, Any]) -> Tuple[bytes, bytes, bytes]:
        types = typed_data["types"]
        primary_type = typed_data["primaryType"]
        domain = typed_data["domain"]
        message = typed_data["message"]
        if "EIP712Domain" not in types:
            domain_fields = []
            for key, ftype in (
                ("name", "string"),
                ("version", "string"),
                ("chainId", "uint256"),
                ("verifyingContract", "address"),
                ("salt", "bytes32"),
            ):
                if key in domain:
                    domain_fields.append({"name": key, "type": ftype})
            types = dict(types)
            types["EIP712Domain"] = domain_fields
        dom_sep = cls.hash_struct("EIP712Domain", domain, types)
        struct_hash = cls.hash_struct(primary_type, message, types)
        digest = keccak256(b"\x19\x01" + dom_sep + struct_hash)
        return digest, dom_sep, struct_hash

    @classmethod
    def sign_typed_data(cls, typed_data: Mapping[str, Any], privkey_bytes: bytes) -> Dict[str, Any]:
        digest, dom_sep, struct_hash = cls.eip712_digest(typed_data)
        r, s, v = ecdsa_sign_digest(digest, privkey_bytes)
        sig_bytes = r.to_bytes(32, "big") + s.to_bytes(32, "big") + bytes([v])
        signer_addr = ecdsa_recover_address(digest, r, s, v)
        return {
            "digest": "0x" + digest.hex(),
            "domain_separator": "0x" + dom_sep.hex(),
            "struct_hash": "0x" + struct_hash.hex(),
            "r": "0x" + r.to_bytes(32, "big").hex(),
            "s": "0x" + s.to_bytes(32, "big").hex(),
            "v": v,
            "signature": "0x" + sig_bytes.hex(),
            "signer": signer_addr,
        }


# ---------------------------------------------------------------------------
# 4. Minimal Canonical MessagePack Encoder (for Hyperliquid L1 Actions)
# ---------------------------------------------------------------------------

def msgpack_encode(obj: Any) -> bytes:
    """Deterministic MessagePack serializer matching Hyperliquid SDK L1 action encoding."""
    if obj is None:
        return b"\xc0"
    if isinstance(obj, bool):
        return b"\xc3" if obj else b"\xc2"
    if isinstance(obj, int):
        if 0 <= obj <= 0x7F:
            return bytes([obj])
        if -32 <= obj < 0:
            return struct.pack("b", obj)
        if 0 <= obj <= 0xFF:
            return b"\xcc" + bytes([obj])
        if 0 <= obj <= 0xFFFF:
            return b"\xcd" + struct.pack(">H", obj)
        if 0 <= obj <= 0xFFFFFFFF:
            return b"\xce" + struct.pack(">I", obj)
        if 0 <= obj <= 0xFFFFFFFFFFFFFFFF:
            return b"\xcf" + struct.pack(">Q", obj)
        return b"\xd3" + struct.pack(">q", obj)
    if isinstance(obj, float):
        return b"\xcb" + struct.pack(">d", obj)
    if isinstance(obj, str):
        raw = obj.encode("utf-8")
        n = len(raw)
        if n <= 31:
            return bytes([0xA0 | n]) + raw
        if n <= 0xFF:
            return b"\xd9" + bytes([n]) + raw
        if n <= 0xFFFF:
            return b"\xda" + struct.pack(">H", n) + raw
        return b"\xdb" + struct.pack(">I", n) + raw
    if isinstance(obj, (bytes, bytearray)):
        raw = bytes(obj)
        n = len(raw)
        if n <= 0xFF:
            return b"\xc4" + bytes([n]) + raw
        if n <= 0xFFFF:
            return b"\xc5" + struct.pack(">H", n) + raw
        return b"\xc6" + struct.pack(">I", n) + raw
    if isinstance(obj, (list, tuple)):
        n = len(obj)
        head = bytes([0x90 | n]) if n <= 15 else (b"\xdc" + struct.pack(">H", n) if n <= 0xFFFF else b"\xdd" + struct.pack(">I", n))
        return head + b"".join(msgpack_encode(el) for el in obj)
    if isinstance(obj, Mapping):
        n = len(obj)
        head = bytes([0x80 | n]) if n <= 15 else (b"\xde" + struct.pack(">H", n) if n <= 0xFFFF else b"\xdf" + struct.pack(">I", n))
        parts = [head]
        for k, v in obj.items():
            parts.append(msgpack_encode(k))
            parts.append(msgpack_encode(v))
        return b"".join(parts)
    raise TypeError(f"Unsupported msgpack type: {type(obj).__name__}")


def _load_hex_privkey_from_env(env_file_var: str, env_hex_var: str = "") -> Optional[bytes]:
    """Load 32-byte EVM signing key from keyfile or env without ever echoing it."""
    path_raw = os.environ.get(env_file_var, "").strip()
    raw_hex = ""
    if path_raw and Path(path_raw).is_file():
        raw_hex = Path(path_raw).read_text(encoding="utf-8").strip()
    elif env_hex_var and os.environ.get(env_hex_var, "").strip():
        raw_hex = os.environ.get(env_hex_var, "").strip()
    if not raw_hex:
        return None
    clean = raw_hex.removeprefix("0x").removeprefix("0X").strip()
    if len(clean) != 64:
        return None
    try:
        return bytes.fromhex(clean)
    except ValueError:
        return None


def _fmt_hl_decimal(val: float) -> str:
    """Format Hyperliquid wire price/size stripping trailing zeros (required by L1 action hash)."""
    s = f"{float(val):.8f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


# ---------------------------------------------------------------------------
# 5. Hyperliquid Mainnet Live L1 Order Signer & Adapter
# ---------------------------------------------------------------------------

class HyperliquidLiveAdapter:
    """Live Hyperliquid Mainnet EIP-712 L1 order signer and `POST /exchange` executor."""

    EIP712_DOMAIN: Dict[str, Any] = {
        "name": "Exchange",
        "version": "1",
        "chainId": 1337,
        "verifyingContract": "0x0000000000000000000000000000000000000000",
    }
    AGENT_TYPES: Dict[str, List[Dict[str, str]]] = {
        "EIP712Domain": [
            {"name": "name", "type": "string"},
            {"name": "version", "type": "string"},
            {"name": "chainId", "type": "uint256"},
            {"name": "verifyingContract", "type": "address"},
        ],
        "Agent": [
            {"name": "source", "type": "string"},
            {"name": "connectionId", "type": "bytes32"},
        ],
    }

    @classmethod
    def build_limit_order_action(
        cls,
        *,
        asset_index: int,
        is_buy: bool,
        limit_px: float,
        size: float,
        reduce_only: bool = False,
        tif: str = "Gtc",
        cloid: Optional[str] = None,
    ) -> Dict[str, Any]:
        order_wire: Dict[str, Any] = {
            "a": int(asset_index),
            "b": bool(is_buy),
            "p": _fmt_hl_decimal(limit_px),
            "s": _fmt_hl_decimal(size),
            "r": bool(reduce_only),
            "t": {"limit": {"tif": tif}},
        }
        if cloid:
            order_wire["c"] = cloid
        return {
            "type": "order",
            "orders": [order_wire],
            "grouping": "na",
        }

    @classmethod
    def compute_action_hash(
        cls,
        action: Mapping[str, Any],
        nonce_ms: int,
        vault_address: Optional[str] = None,
    ) -> bytes:
        payload = msgpack_encode(action) + int(nonce_ms).to_bytes(8, "big")
        if vault_address:
            vhex = vault_address.strip().lower().removeprefix("0x")
            payload += b"\x01" + bytes.fromhex(vhex)
        else:
            payload += b"\x00"
        return keccak256(payload)

    @classmethod
    def sign_l1_action(
        cls,
        action: Mapping[str, Any],
        *,
        nonce_ms: int,
        privkey_bytes: bytes,
        vault_address: Optional[str] = None,
        is_mainnet: bool = True,
    ) -> Dict[str, Any]:
        conn_id = cls.compute_action_hash(action, nonce_ms, vault_address=vault_address)
        typed_data = {
            "types": cls.AGENT_TYPES,
            "primaryType": "Agent",
            "domain": cls.EIP712_DOMAIN,
            "message": {
                "source": "a" if is_mainnet else "b",
                "connectionId": "0x" + conn_id.hex(),
            },
        }
        sig = EIP712Signer.sign_typed_data(typed_data, privkey_bytes)
        wire_payload: Dict[str, Any] = {
            "action": dict(action),
            "nonce": int(nonce_ms),
            "signature": {"r": sig["r"], "s": sig["s"], "v": sig["v"]},
        }
        if vault_address:
            wire_payload["vaultAddress"] = vault_address
        return {
            "venue": "hyperliquid_mainnet",
            "endpoint": HYPERLIQUID_EXCHANGE_URL,
            "connection_id": "0x" + conn_id.hex(),
            "signer": sig["signer"],
            "eip712_digest": sig["digest"],
            "wire_payload": wire_payload,
        }

    @classmethod
    def query_account_equity_usd(cls, wallet: str = TREASURY_WALLET) -> Optional[float]:
        try:
            rec = fetch_json_with_receipt(
                HYPERLIQUID_INFO_URL,
                method="POST",
                json_body={"type": "clearinghouseState", "user": wallet},
                timeout_s=15,
            )
            ms = (rec.get("json") or {}).get("marginSummary") or {}
            raw_val = ms.get("accountValue")
            return float(raw_val) if raw_val is not None else None
        except Exception:
            return None

    @classmethod
    def submit_live_order(
        cls,
        *,
        asset_index: int,
        coin: str,
        is_buy: bool,
        limit_px: float,
        size: float,
        reduce_only: bool = False,
        tif: str = "Gtc",
        vault_address: Optional[str] = None,
        privkey_bytes: Optional[bytes] = None,
    ) -> Dict[str, Any]:
        """Sign and submit live Hyperliquid Mainnet order; fails closed with Gate G-40 if unfunded."""
        action = cls.build_limit_order_action(
            asset_index=asset_index,
            is_buy=is_buy,
            limit_px=limit_px,
            size=size,
            reduce_only=reduce_only,
            tif=tif,
        )
        nonce_ms = int(time.time() * 1000)
        key = privkey_bytes or _load_hex_privkey_from_env("HYPERLIQUID_PRIVATE_KEY_FILE", "HYPERLIQUID_PRIVATE_KEY")
        if key is None:
            return {
                "ok": False,
                "status": "BLOCKED_BY_HARD_GATE",
                "gate_id": GATE_CAPITAL_AND_BROKER,
                "paper_trading_forbidden": True,
                "venue": "hyperliquid_mainnet",
                "coin": coin,
                "reason": "MISSING_HYPERLIQUID_PRIVATE_KEY_FILE (Gate G-40 live signing key + funded collateral required)",
                "staged_action": action,
                "nonce_ms": nonce_ms,
                "connection_id": "0x" + cls.compute_action_hash(action, nonce_ms, vault_address=vault_address).hex(),
            }

        signed = cls.sign_l1_action(action, nonce_ms=nonce_ms, privkey_bytes=key, vault_address=vault_address)
        equity = cls.query_account_equity_usd(signed["signer"])
        if equity is None or equity <= 0.0:
            return {
                "ok": False,
                "status": "BLOCKED_BY_HARD_GATE",
                "gate_id": GATE_CAPITAL_AND_BROKER,
                "paper_trading_forbidden": True,
                "venue": "hyperliquid_mainnet",
                "coin": coin,
                "signer": signed["signer"],
                "live_account_equity_usd": equity,
                "reason": "UNFUNDED_HYPERLIQUID_MARGIN (Gate G-40 live USDC collateral required; zero paper fallback)",
                "signed_wire_payload": signed["wire_payload"],
                "eip712_digest": signed["eip712_digest"],
            }

        req = urllib.request.Request(
            HYPERLIQUID_EXCHANGE_URL,
            data=json.dumps(signed["wire_payload"], separators=(",", ":")).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                body = json.loads(resp.read(131_072).decode("utf-8", "replace"))
                return {
                    "ok": resp.status == 200 and body.get("status") == "ok",
                    "venue": "hyperliquid_mainnet",
                    "coin": coin,
                    "http_status": resp.status,
                    "signer": signed["signer"],
                    "response": body,
                }
        except urllib.error.HTTPError as exc:
            return {
                "ok": False,
                "venue": "hyperliquid_mainnet",
                "http_status": exc.code,
                "error": exc.read(4096).decode("utf-8", "replace"),
            }


# ---------------------------------------------------------------------------
# 6. Polymarket CLOB Mainnet Live EIP-712 Order Signer & Adapter
# ---------------------------------------------------------------------------

class PolymarketCLOBAdapter:
    """Live Polymarket CLOB (Polygon chainId 137) EIP-712 CTF Exchange order signer & executor."""

    ORDER_TYPES: Dict[str, List[Dict[str, str]]] = {
        "EIP712Domain": [
            {"name": "name", "type": "string"},
            {"name": "version", "type": "string"},
            {"name": "chainId", "type": "uint256"},
            {"name": "verifyingContract", "type": "address"},
        ],
        "Order": [
            {"name": "salt", "type": "uint256"},
            {"name": "maker", "type": "address"},
            {"name": "signer", "type": "address"},
            {"name": "taker", "type": "address"},
            {"name": "tokenId", "type": "uint256"},
            {"name": "makerAmount", "type": "uint256"},
            {"name": "takerAmount", "type": "uint256"},
            {"name": "expiration", "type": "uint256"},
            {"name": "nonce", "type": "uint256"},
            {"name": "feeRateBps", "type": "uint256"},
            {"name": "side", "type": "uint8"},
            {"name": "signatureType", "type": "uint8"},
        ],
    }

    @classmethod
    def build_and_sign_order(
        cls,
        *,
        token_id: int,
        maker_amount: int,
        taker_amount: int,
        side: int,  # 0 = BUY, 1 = SELL
        privkey_bytes: bytes,
        fee_rate_bps: int = 0,
        expiration: int = 0,
        nonce: int = 0,
        salt: Optional[int] = None,
        neg_risk: bool = False,
        signature_type: int = 0,
    ) -> Dict[str, Any]:
        signer_addr = private_key_to_address(privkey_bytes)
        order_salt = int(salt if salt is not None else int(time.time() * 1_000_000))
        order_msg = {
            "salt": order_salt,
            "maker": signer_addr,
            "signer": signer_addr,
            "taker": "0x0000000000000000000000000000000000000000",
            "tokenId": int(token_id),
            "makerAmount": int(maker_amount),
            "takerAmount": int(taker_amount),
            "expiration": int(expiration),
            "nonce": int(nonce),
            "feeRateBps": int(fee_rate_bps),
            "side": int(side),
            "signatureType": int(signature_type),
        }
        domain = {
            "name": "Polymarket CTF Exchange",
            "version": "1",
            "chainId": 137,
            "verifyingContract": POLYMARKET_NEGRISK_EXCHANGE if neg_risk else POLYMARKET_CTF_EXCHANGE,
        }
        typed_data = {
            "types": cls.ORDER_TYPES,
            "primaryType": "Order",
            "domain": domain,
            "message": order_msg,
        }
        sig = EIP712Signer.sign_typed_data(typed_data, privkey_bytes)
        return {
            "venue": "polymarket_clob",
            "endpoint": f"{POLYMARKET_CLOB_URL}/order",
            "domain": domain,
            "order": {
                **{k: str(v) if isinstance(v, int) and k in ("salt", "tokenId", "makerAmount", "takerAmount", "expiration", "nonce", "feeRateBps") else v for k, v in order_msg.items()},
                "side": "BUY" if int(side) == 0 else "SELL",
                "signature": sig["signature"],
            },
            "eip712_digest": sig["digest"],
            "signer": sig["signer"],
        }

    @classmethod
    def submit_live_order(
        cls,
        *,
        token_id: int,
        maker_amount: int,
        taker_amount: int,
        side: int,
        order_type: str = "GTC",
        neg_risk: bool = False,
        privkey_bytes: Optional[bytes] = None,
    ) -> Dict[str, Any]:
        """Sign and POST live Polymarket CLOB order; fails closed referencing Gate G-40 if credentials/funds absent."""
        key = privkey_bytes or _load_hex_privkey_from_env("POLYMARKET_PRIVATE_KEY_FILE", "POLYMARKET_PRIVATE_KEY")
        api_key = os.environ.get("POLYMARKET_API_KEY", "").strip()
        api_secret = os.environ.get("POLYMARKET_API_SECRET", "").strip()
        passphrase = os.environ.get("POLYMARKET_API_PASSPHRASE", "").strip()

        if key is None or not (api_key and api_secret and passphrase):
            return {
                "ok": False,
                "status": "BLOCKED_BY_HARD_GATE",
                "gate_id": GATE_CAPITAL_AND_BROKER,
                "paper_trading_forbidden": True,
                "venue": "polymarket_clob",
                "reason": "MISSING_POLYMARKET_SIGNING_OR_CLOB_CREDS (Gate G-40 live Polygon USDC + CLOB credentials required)",
                "staged_order_spec": {
                    "token_id": str(token_id),
                    "maker_amount": str(maker_amount),
                    "taker_amount": str(taker_amount),
                    "side": "BUY" if int(side) == 0 else "SELL",
                    "order_type": order_type,
                    "neg_risk": neg_risk,
                },
            }

        signed = cls.build_and_sign_order(
            token_id=token_id,
            maker_amount=maker_amount,
            taker_amount=taker_amount,
            side=side,
            privkey_bytes=key,
            neg_risk=neg_risk,
        )
        body_obj = {"order": signed["order"], "owner": api_key, "orderType": order_type}
        body_str = json.dumps(body_obj, separators=(",", ":"))
        ts = str(int(time.time()))
        msg = f"{ts}POST/order{body_str}".encode("utf-8")
        secret_bytes = base64.urlsafe_b64decode(api_secret + "=" * (-len(api_secret) % 4))
        hmac_sig = base64.urlsafe_b64encode(hmac.new(secret_bytes, msg, hashlib.sha256).digest()).decode("ascii")

        req = urllib.request.Request(
            f"{POLYMARKET_CLOB_URL}/order",
            data=body_str.encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "POLY_ADDRESS": signed["signer"],
                "POLY_SIGNATURE": hmac_sig,
                "POLY_TIMESTAMP": ts,
                "POLY_API_KEY": api_key,
                "POLY_PASSPHRASE": passphrase,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                res = json.loads(resp.read(131_072).decode("utf-8", "replace"))
                return {
                    "ok": 200 <= resp.status < 300,
                    "venue": "polymarket_clob",
                    "http_status": resp.status,
                    "order_id": res.get("orderID") or res.get("id"),
                    "response": res,
                }
        except urllib.error.HTTPError as exc:
            return {
                "ok": False,
                "venue": "polymarket_clob",
                "http_status": exc.code,
                "error": exc.read(4096).decode("utf-8", "replace"),
            }


# ---------------------------------------------------------------------------
# 7. US Equity OTM Options Live Broker Adapters (Alpaca / Tradier / IBKR)
# ---------------------------------------------------------------------------

def format_occ_option_symbol(ticker: str, expiry_yyyymmdd: str, put_or_call: str, strike_usd: float) -> str:
    """Build standard 21-char OCC US equity option symbol (e.g., SMCI260417P00030000)."""
    clean_t = "".join(ch for ch in ticker.strip().upper() if ch.isalnum())[:6]
    digits = expiry_yyyymmdd.strip().replace("-", "")
    if len(digits) == 8:
        yy_mm_dd = digits[2:8]
    elif len(digits) == 6:
        yy_mm_dd = digits
    else:
        raise ValueError(f"Invalid OCC expiry date: {expiry_yyyymmdd}")
    side = "P" if put_or_call.strip().upper().startswith("P") else "C"
    strike_mills = int(round(float(strike_usd) * 1000))
    if strike_mills <= 0:
        raise ValueError("Strike price must be positive")
    return f"{clean_t}{yy_mm_dd}{side}{strike_mills:08d}"


def kelly_capped_allocation(
    bankroll_usd: Fraction,
    win_prob: Fraction,
    payoff_multiple: Fraction,
    *,
    max_risk_fraction: Fraction = Fraction(1, 20),
) -> Dict[str, Any]:
    """Exact-Fraction half-Kelly sizing with strict single-trade premium-only ruin cap."""
    if payoff_multiple <= 0 or win_prob <= 0 or win_prob >= 1 or bankroll_usd <= 0:
        return {
            "kelly_fraction": "0.000000",
            "stake_usd": "0.00",
            "max_loss_usd": "0.00",
            "target_payoff_usd": "0.00",
            "convexity_multiple": "0.00x",
        }
    q = Fraction(1) - win_prob
    full_k = (win_prob * payoff_multiple - q) / payoff_multiple
    half_k = max(Fraction(0), full_k / 2)
    capped = min(half_k, max_risk_fraction)
    stake = bankroll_usd * capped
    return {
        "kelly_fraction": f"{float(capped):.6f}",
        "stake_usd": f"{float(stake):.2f}",
        "max_loss_usd": f"{float(stake):.2f}",
        "target_payoff_usd": f"{float(stake * payoff_multiple):.2f}",
        "convexity_multiple": f"{float(payoff_multiple):.2f}x",
    }


class USOptionsBrokerAdapter:
    """Live US OCC Options submission adapters (Alpaca Live / Tradier Live / IBKR Live).

    Explicitly rejects paper-trading or sandbox endpoints and fails closed referencing Gate G-40.
    """

    @staticmethod
    def _reject_paper_endpoint(url: str) -> None:
        low = (url or "").lower()
        if any(tok in low for tok in ("paper-api", "sandbox.tradier", "paper.", "demo.")):
            raise ValueError(f"PAPER_TRADING_FORBIDDEN: live execution rail refuses sandbox endpoint ({url})")

    @classmethod
    def build_alpaca_live_payload(
        cls,
        *,
        occ_symbol: str,
        qty_contracts: int,
        limit_price_usd: float,
        side: str = "buy",
        time_in_force: str = "day",
    ) -> Dict[str, Any]:
        return {
            "symbol": occ_symbol,
            "qty": str(int(qty_contracts)),
            "side": side.lower(),
            "type": "limit",
            "time_in_force": time_in_force.lower(),
            "limit_price": f"{float(limit_price_usd):.2f}",
            "order_class": "simple",
        }

    @classmethod
    def build_tradier_live_payload(
        cls,
        *,
        underlying: str,
        occ_symbol: str,
        qty_contracts: int,
        limit_price_usd: float,
        side: str = "buy_to_open",
        duration: str = "day",
    ) -> Dict[str, str]:
        return {
            "class": "option",
            "symbol": underlying.upper(),
            "option_symbol": occ_symbol,
            "side": side,
            "quantity": str(int(qty_contracts)),
            "type": "limit",
            "duration": duration,
            "price": f"{float(limit_price_usd):.2f}",
        }

    @classmethod
    def build_ibkr_live_payload(
        cls,
        *,
        conid: int,
        qty_contracts: int,
        limit_price_usd: float,
        side: str = "BUY",
        tif: str = "DAY",
    ) -> Dict[str, Any]:
        return {
            "orders": [
                {
                    "conid": int(conid),
                    "orderType": "LMT",
                    "price": round(float(limit_price_usd), 2),
                    "side": side.upper(),
                    "tif": tif.upper(),
                    "quantity": int(qty_contracts),
                }
            ]
        }

    @classmethod
    def submit_occ_option_order(
        cls,
        *,
        broker: str,
        underlying: str,
        occ_symbol: str,
        qty_contracts: int,
        limit_price_usd: float,
        ibkr_conid: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Submit live OCC option limit order; fails closed with Gate G-40 when creds/capital missing."""
        b = broker.strip().lower()
        if b == "alpaca":
            url = os.environ.get("ALPACA_LIVE_ORDERS_URL", ALPACA_LIVE_ORDERS_URL).strip()
            cls._reject_paper_endpoint(url)
            api_key = os.environ.get("ALPACA_API_KEY", "").strip()
            api_sec = os.environ.get("ALPACA_SECRET_KEY", "").strip()
            payload = cls.build_alpaca_live_payload(
                occ_symbol=occ_symbol, qty_contracts=qty_contracts, limit_price_usd=limit_price_usd
            )
            if not (api_key and api_sec):
                return {
                    "ok": False,
                    "status": "BLOCKED_BY_HARD_GATE",
                    "gate_id": GATE_CAPITAL_AND_BROKER,
                    "paper_trading_forbidden": True,
                    "broker": "alpaca_live",
                    "endpoint": url,
                    "reason": "MISSING_ALPACA_LIVE_KEYS (Gate G-40 US Options brokerage API + funded cash required)",
                    "staged_payload": payload,
                }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "APCA-API-KEY-ID": api_key,
                    "APCA-API-SECRET-KEY": api_sec,
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    res = json.loads(resp.read(65_536).decode("utf-8", "replace"))
                    return {
                        "ok": 200 <= resp.status < 300,
                        "broker": "alpaca_live",
                        "http_status": resp.status,
                        "broker_order_id": res.get("id"),
                        "response": res,
                    }
            except urllib.error.HTTPError as exc:
                return {
                    "ok": False,
                    "broker": "alpaca_live",
                    "http_status": exc.code,
                    "error": exc.read(4096).decode("utf-8", "replace"),
                }

        if b == "tradier":
            base = os.environ.get("TRADIER_LIVE_BASE_URL", TRADIER_LIVE_BASE_URL).strip().rstrip("/")
            cls._reject_paper_endpoint(base)
            tok = os.environ.get("TRADIER_TOKEN", "").strip()
            acct = os.environ.get("TRADIER_ACCOUNT_ID", "").strip()
            payload = cls.build_tradier_live_payload(
                underlying=underlying,
                occ_symbol=occ_symbol,
                qty_contracts=qty_contracts,
                limit_price_usd=limit_price_usd,
            )
            if not (tok and acct):
                return {
                    "ok": False,
                    "status": "BLOCKED_BY_HARD_GATE",
                    "gate_id": GATE_CAPITAL_AND_BROKER,
                    "paper_trading_forbidden": True,
                    "broker": "tradier_live",
                    "endpoint": f"{base}/accounts/{{account_id}}/orders",
                    "reason": "MISSING_TRADIER_LIVE_TOKEN (Gate G-40 US Options brokerage API + funded cash required)",
                    "staged_payload": payload,
                }
            url = f"{base}/accounts/{acct}/orders"
            req = urllib.request.Request(
                url,
                data=urllib.parse.urlencode(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {tok}",
                    "Accept": "application/json",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    res = json.loads(resp.read(65_536).decode("utf-8", "replace"))
                    order_obj = res.get("order") or {}
                    return {
                        "ok": 200 <= resp.status < 300,
                        "broker": "tradier_live",
                        "http_status": resp.status,
                        "broker_order_id": str(order_obj.get("id") or ""),
                        "response": res,
                    }
            except urllib.error.HTTPError as exc:
                return {
                    "ok": False,
                    "broker": "tradier_live",
                    "http_status": exc.code,
                    "error": exc.read(4096).decode("utf-8", "replace"),
                }

        if b == "ibkr":
            base = os.environ.get("IBKR_CP_BASE_URL", "").strip().rstrip("/")
            acct = os.environ.get("IBKR_ACCOUNT_ID", "").strip()
            payload = cls.build_ibkr_live_payload(
                conid=int(ibkr_conid or 0), qty_contracts=qty_contracts, limit_price_usd=limit_price_usd
            )
            if not (base and acct and ibkr_conid):
                return {
                    "ok": False,
                    "status": "BLOCKED_BY_HARD_GATE",
                    "gate_id": GATE_CAPITAL_AND_BROKER,
                    "paper_trading_forbidden": True,
                    "broker": "ibkr_client_portal_live",
                    "reason": "MISSING_IBKR_CP_CREDS_OR_CONID (Gate G-40 live IBKR Client Portal session required)",
                    "staged_payload": payload,
                }
            cls._reject_paper_endpoint(base)
            url = f"{base}/v1/api/iserver/account/{acct}/orders"
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    res = json.loads(resp.read(65_536).decode("utf-8", "replace"))
                    first = res[0] if isinstance(res, list) and res else (res if isinstance(res, dict) else {})
                    return {
                        "ok": 200 <= resp.status < 300,
                        "broker": "ibkr_client_portal_live",
                        "http_status": resp.status,
                        "broker_order_id": str(first.get("order_id") or first.get("id") or ""),
                        "response": res,
                    }
            except urllib.error.HTTPError as exc:
                return {
                    "ok": False,
                    "broker": "ibkr_client_portal_live",
                    "http_status": exc.code,
                    "error": exc.read(4096).decode("utf-8", "replace"),
                }

        raise ValueError(f"Unsupported US Options broker adapter: {broker}")


# ---------------------------------------------------------------------------
# 8. Base Mainnet Flash-Arb Contract Verification & Live Readiness Audit
# ---------------------------------------------------------------------------

def verify_flash_arb_contract(sol_path: Path = FLASH_ARB_CONTRACT_PATH) -> Dict[str, Any]:
    """Verify `ZeroBoxFlashArb.sol` exists, hash source, and compile via `solc` if available."""
    if not sol_path.is_file():
        return {"ok": False, "reason": "missing_contract_source", "path": str(sol_path)}
    src = sol_path.read_bytes()
    src_sha = hashlib.sha256(src).hexdigest()
    solc_bin = shutil.which("solc")
    if not solc_bin:
        return {
            "ok": True,
            "compiled_locally": False,
            "compiler": "not_installed_on_host",
            "contract_name": "ZeroBoxFlashArb",
            "path": str(sol_path),
            "source_sha256": src_sha,
            "base_aave_v3_pool": BASE_AAVE_V3_POOL,
        }
    proc = subprocess.run(
        [solc_bin, "--optimize", "--optimize-runs", "200", "--combined-json", "abi,bin", str(sol_path)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if proc.returncode != 0:
        return {
            "ok": False,
            "compiled_locally": False,
            "path": str(sol_path),
            "source_sha256": src_sha,
            "stderr": (proc.stderr or "")[:1000],
        }
    parsed = json.loads(proc.stdout)
    target_key = next((k for k in (parsed.get("contracts") or {}) if k.endswith(":ZeroBoxFlashArb")), None)
    if not target_key:
        return {"ok": False, "reason": "contract_artifact_missing", "source_sha256": src_sha}
    art = parsed["contracts"][target_key]
    bytecode = str(art.get("bin") or "")
    abi = art.get("abi") or []
    if isinstance(abi, str):
        abi = json.loads(abi)
    fn_names = sorted({item.get("name") for item in abi if item.get("type") == "function" and item.get("name")})
    return {
        "ok": bool(bytecode) and "executeOperation" in fn_names and "executeFlashArb" in fn_names,
        "compiled_locally": True,
        "compiler_version": str(parsed.get("version") or ""),
        "contract_name": "ZeroBoxFlashArb",
        "path": str(sol_path),
        "source_sha256": src_sha,
        "bytecode_bytes": len(bytecode) // 2,
        "bytecode_sha256": hashlib.sha256(bytes.fromhex(bytecode)).hexdigest() if bytecode else "",
        "functions": fn_names,
        "base_aave_v3_pool": BASE_AAVE_V3_POOL,
    }


def query_live_base_aave_flash_params(wallet: str = TREASURY_WALLET) -> Dict[str, Any]:
    """Query live Base Mainnet gas price, Aave V3 FLASHLOAN_PREMIUM_TOTAL(), and wallet balances."""
    addr_hex = wallet.lower().removeprefix("0x").rjust(64, "0")
    eth_hex, r1 = json_rpc_call(BASE_RPC_URL, "eth_getBalance", [wallet, "latest"])
    usdc_hex, r2 = json_rpc_call(
        BASE_RPC_URL, "eth_call", [{"to": BASE_USDC_CONTRACT, "data": "0x70a08231" + addr_hex}, "latest"]
    )
    gas_hex, r3 = json_rpc_call(BASE_RPC_URL, "eth_gasPrice", [])
    # FLASHLOAN_PREMIUM_TOTAL() selector = keccak256("FLASHLOAN_PREMIUM_TOTAL()")[:4]
    prem_sel = "0x" + keccak256(b"FLASHLOAN_PREMIUM_TOTAL()")[:4].hex()
    prem_hex, r4 = json_rpc_call(
        BASE_RPC_URL, "eth_call", [{"to": BASE_AAVE_V3_POOL, "data": prem_sel}, "latest"]
    )
    eth_bal = int(str(eth_hex or "0x0"), 16) / 1e18
    usdc_bal = int(str(usdc_hex or "0x0"), 16) / 1e6
    gas_wei = int(str(gas_hex or "0x0"), 16)
    prem_bps = int(str(prem_hex or "0x0"), 16)
    return {
        "checked_at_utc": _utc_now(),
        "chain": "base_mainnet",
        "chain_id": 8453,
        "wallet": wallet,
        "eth_balance": round(eth_bal, 8),
        "usdc_balance": round(usdc_bal, 6),
        "gas_price_gwei": round(gas_wei / 1e9, 6),
        "aave_v3_flash_premium_bps": prem_bps,
        "rpc_receipts": [r["raw_http_sha256"] for r in (r1, r2, r3, r4)],
    }


def audit_live_execution_rails(wallet: str = TREASURY_WALLET) -> Dict[str, Any]:
    """Fail-closed audit across all 4 live execution rails referencing Gate G-40."""
    try:
        base_info = query_live_base_aave_flash_params(wallet=wallet)
    except Exception as exc:
        base_info = {"wallet": wallet, "eth_balance": None, "usdc_balance": None, "error": str(exc)}

    has_alpaca = bool(os.environ.get("ALPACA_API_KEY") and os.environ.get("ALPACA_SECRET_KEY"))
    has_tradier = bool(os.environ.get("TRADIER_TOKEN") and os.environ.get("TRADIER_ACCOUNT_ID"))
    has_ibkr = bool(os.environ.get("IBKR_CP_BASE_URL") and os.environ.get("IBKR_ACCOUNT_ID"))
    has_hl = _load_hex_privkey_from_env("HYPERLIQUID_PRIVATE_KEY_FILE", "HYPERLIQUID_PRIVATE_KEY") is not None
    has_poly = bool(
        _load_hex_privkey_from_env("POLYMARKET_PRIVATE_KEY_FILE", "POLYMARKET_PRIVATE_KEY") is not None
        and os.environ.get("POLYMARKET_API_KEY")
        and os.environ.get("POLYMARKET_API_SECRET")
    )
    eth_bal = base_info.get("eth_balance")
    usdc_bal = base_info.get("usdc_balance")
    contract_status = verify_flash_arb_contract()

    blockers: List[str] = []
    if not (isinstance(eth_bal, (int, float)) and eth_bal >= 0.001):
        blockers.append("BASE_ETH_GAS_UNFUNDED (G-40)")
    if not (isinstance(usdc_bal, (int, float)) and usdc_bal > 0.0):
        blockers.append("BASE_USDC_COLLATERAL_ZERO (G-40)")
    if not (has_alpaca or has_tradier or has_ibkr):
        blockers.append("US_OPTIONS_LIVE_BROKER_KEYS_MISSING (G-40)")
    if not has_hl:
        blockers.append("HYPERLIQUID_SIGNING_KEY_MISSING (G-40)")
    if not has_poly:
        blockers.append("POLYMARKET_CLOB_CREDS_MISSING (G-40)")

    return {
        "checked_at_utc": _utc_now(),
        "gate_id": GATE_CAPITAL_AND_BROKER,
        "paper_trading_forbidden": True,
        "base_mainnet": base_info,
        "flash_arb_contract": contract_status,
        "rails_ready": {
            "base_aave_v3_flash_arb": bool(contract_status.get("ok") and isinstance(eth_bal, (int, float)) and eth_bal >= 0.001),
            "hyperliquid_eip712_perps": has_hl,
            "polymarket_eip712_clob": has_poly,
            "us_options_live_broker": has_alpaca or has_tradier or has_ibkr,
        },
        "ready_for_live_fill": len(blockers) == 0,
        "missing_hard_gates": blockers,
    }


def stage_live_order_from_anomaly(
    anomaly: Mapping[str, Any],
    *,
    bankroll_usd: Optional[float] = None,
) -> Dict[str, Any]:
    """Assemble concrete live order intent + honest Gate G-40 fail-closed status (zero paper fallback)."""
    domain = str(anomaly.get("domain") or "")
    target = str(anomaly.get("target_id") or "")
    expiry_dt = datetime.now(timezone.utc) + timedelta(days=int(anomaly.get("catalyst_window_days") or 45))
    days_to_fri = (4 - expiry_dt.weekday()) % 7
    expiry_str = (expiry_dt + timedelta(days=days_to_fri)).strftime("%Y-%m-%d")

    effective_bankroll = Fraction(str(bankroll_usd)) if (bankroll_usd is not None and bankroll_usd > 0) else Fraction(0)

    if domain in ("sec_gaap_z3_smt", "sec_ptab_ipr", "clinical_trials_v2"):
        ticker = target if target.isalpha() and len(target) <= 5 else "IBB"
        # Use target's live strike if known, otherwise explicit None (never synthesize fake market strike)
        live_price = anomaly.get("reference_price_usd")
        occ_sym = (
            format_occ_option_symbol(ticker, expiry_str, "P", round(float(live_price) * 0.80, 2))
            if isinstance(live_price, (int, float)) and live_price > 0
            else None
        )
        sizing = kelly_capped_allocation(effective_bankroll, Fraction(30, 100), Fraction(25, 1)) if effective_bankroll > 0 else None
        return {
            "venue": "us_options_live_broker",
            "supported_brokers": ["alpaca_live", "tradier_live", "ibkr_client_portal_live"],
            "status": "BLOCKED_BY_HARD_GATE",
            "gate_id": GATE_CAPITAL_AND_BROKER,
            "paper_trading_forbidden": True,
            "underlying": ticker,
            "expiry_date": expiry_str,
            "occ_symbol": occ_sym,
            "direction": str(anomaly.get("direction") or "SHORT_OTM_PUT"),
            "kelly_sizing": sizing,
            "commitment_sha256": anomaly.get("commitment_sha256") or anomaly.get("source_sha256"),
        }

    if domain == "hyperliquid_funding_dislocation":
        is_short = "SHORT" in str(anomaly.get("direction") or "")
        px = anomaly.get("mark_px")
        limit_px = round(float(px) * (0.998 if is_short else 1.002), 6) if isinstance(px, (int, float)) and px > 0 else None
        sizing = kelly_capped_allocation(effective_bankroll, Fraction(62, 100), Fraction(4, 1)) if effective_bankroll > 0 else None
        return {
            "venue": "hyperliquid_mainnet",
            "endpoint": HYPERLIQUID_EXCHANGE_URL,
            "status": "BLOCKED_BY_HARD_GATE",
            "gate_id": GATE_CAPITAL_AND_BROKER,
            "paper_trading_forbidden": True,
            "coin": target,
            "is_buy": not is_short,
            "limit_px": limit_px,
            "kelly_sizing": sizing,
            "commitment_sha256": anomaly.get("commitment_sha256") or anomaly.get("source_sha256"),
        }

    if domain == "polymarket_polytope":
        sizing = kelly_capped_allocation(effective_bankroll, Fraction(92, 100), Fraction(3, 1)) if effective_bankroll > 0 else None
        return {
            "venue": "polymarket_clob",
            "endpoint": f"{POLYMARKET_CLOB_URL}/order",
            "status": "BLOCKED_BY_HARD_GATE",
            "gate_id": GATE_CAPITAL_AND_BROKER,
            "paper_trading_forbidden": True,
            "market_slug": target,
            "direction": anomaly.get("direction"),
            "edge_bps": anomaly.get("edge_bps"),
            "kelly_sizing": sizing,
            "commitment_sha256": anomaly.get("commitment_sha256") or anomaly.get("source_sha256"),
        }

    return {
        "venue": "base_aave_v3_flash_arb",
        "contract": "ZeroBoxFlashArb.sol",
        "pool": BASE_AAVE_V3_POOL,
        "status": "BLOCKED_BY_HARD_GATE",
        "gate_id": GATE_CAPITAL_AND_BROKER,
        "paper_trading_forbidden": True,
        "target_id": target,
    }
