#!/usr/bin/env python3
"""Live Creem Direct One-Time Checkout + Base Mainnet USDC Settlement & Delivery Unlock Rail (`creem_usdc_rail.py`).

Implements the verified production checkout & reconciliation contract:
  - Direct Creem Live API `POST https://api.creem.io/v1/checkouts` using dedicated
    pure-C-end ONE-TIME tax-inclusive product IDs (`SPECIES_CREEM_PRODUCT_IDS`) with
    `x-api-key` loaded strictly server-side from:
      `CREEM_API_KEY` env -> `/etc/fastmesh/apex_wave3.env` -> `/etc/fastmesh/.env`
      -> `/etc/fastmesh/zerobox_creem_live.env` -> `/root/.causal-store-v2/creem_bazaar_live.env`
      -> `~/.causal-store-v2/creem_bazaar_live.env`
    NEVER falls back to B2B API-credit proxies and NEVER exposes any key in HTML/JS/logs.
  - Non-colliding `zb_order_id` return parameter + live Creem checkout/transaction reconciliation
    (`fetch_creem_checkout_status`, `reconcile_pending_creem_orders`) so buyers unlock immediately
    even if webhook delivery lags.
  - Creem Webhook HMAC-SHA256 verification (`creem-signature`, stripping optional `sha256=` prefix,
    verifying against all configured candidate webhook secrets).
  - Live Base Mainnet USDC (`eip155:8453`, USDC `0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913`)
    on-chain `Transfer` log verification via Base RPC `eth_getTransactionReceipt`.
  - Durable SQLite WAL `checkout_orders` + HMAC-signed unlock token issuance & paid whale alert dispatch.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple
import urllib.parse

CARD_ROOT = Path(__file__).resolve().parents[2]
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from net_pipe import fetch_json_with_receipt, fetch_url_with_receipt, json_rpc_call, ssrf_validate_url
from roas_compounder_50lang import DEFAULT_ROAS_DB, ensure_species_registered, record_attribution_event

PUBLIC_BASE_URL = os.environ.get("APEX_PUBLIC_BASE_URL", "https://zerobox.fastmesh.dev").rstrip("/")
CREEM_DIRECT_API_BASE = os.environ.get("CREEM_DIRECT_API_BASE", "https://api.creem.io").rstrip("/")
CREEM_CHECKOUT_API = os.environ.get(
    "CREEM_CHECKOUT_API",
    "https://bazaar.fastmesh.dev/api/wallet/creem/checkout",
)
BASE_RPC_URL = os.environ.get("BASE_RPC_URL", "https://base-rpc.publicnode.com")
BASE_CHAIN_ID = 8453
BASE_USDC_CONTRACT = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
BASE_PAY_TO = "0x3A12566500467fa34987BB54791E450680Aa4d7B"
ERC20_TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
CREEM_SKU_CATALOG_PATH = Path(__file__).resolve().parent / "creem_sku_catalog.json"

# Dedicated 21 Pure-C-End ONE-TIME tax-inclusive Creem Live product IDs (Gen-2 $4 impulse + $9/$19/$49)
SPECIES_CREEM_PRODUCT_IDS: Dict[str, Dict[int, str]] = {
    "ai-glow-remix": {
        4: "prod_MBGLnSCFgq42nDCucPgtx",
        9: "prod_5PKmo0H0NOeQBCZUVNGrPx",
        19: "prod_6S1B7kAG20Jp2mkHNpbncn",
        49: "prod_7bAFzcztSmOIx3Y4bgUoZr",
    },
    "sub-bleed-killer": {
        4: "prod_5FYAek4LebiW7B79pcE2gS",
        9: "prod_Ud2BeujTLTPThxTvLzQ0u",
        19: "prod_2gikQeLYjV5q5tciuQq54F",
        49: "prod_6ZMjUF6AgQe8hgmjf0OAov",
    },
    "whale-copy-radar": {
        4: "prod_6ByYxnZws9DvPImnJCzvgq",
        9: "prod_7PozPqGxNnxnt0J6Uhnj8S",
        19: "prod_1qjMg8R3wJlu5y1qcpZNhn",
        49: "prod_5VW2pdjCZiJF5omlyuHOtm",
    },
    "pulse-arena-pool": {
        9: "prod_4nOquDK6S2xr8tuT7QnfXD",
        19: "prod_7jLkhvtEODc153dcXuM8BW",
        49: "prod_4svKEf7l4nfxoXVFkrgrXk",
    },
    "yield-card-arb": {
        9: "prod_6VsB04x8DbyTdlaY86I6Rm",
        19: "prod_3kUlXsPht3dxtIsETHmFUP",
        49: "prod_1gli2vSFzMJGKwvFUGWDlO",
    },
    "twist-drama-unlock": {
        9: "prod_690e4y8ZDYZi0IQGMa9mkZ",
        19: "prod_4H7pagKKcQplcS9QsH9tZf",
        49: "prod_34HKme0gndHx3qegSA38Le",
    },
}

C_END_PRODUCT_ID_TO_SPECIES: Dict[str, Tuple[str, int]] = {
    pid: (sp_slug, int(tier_val))
    for sp_slug, tier_map in SPECIES_CREEM_PRODUCT_IDS.items()
    for tier_val, pid in tier_map.items()
}

# Fallback tier product IDs (including institutional tiers; zero recurring SKUs)
CREEM_LIVE_PRODUCT_IDS: Dict[int, str] = {
    4: "prod_MBGLnSCFgq42nDCucPgtx",
    9: "prod_3665NE2okUH6rkDTn0mUTH",
    19: "prod_6QBeW1OKpeivBZbpHYfu7A",
    49: "prod_18PoBnr4jLzalZV9gFe3RX",
    249: "prod_7lWpJvc8UV6lsD9F2d54Ep",
    1495: "prod_6B8Zr9xwGi9FuVs2cXtUXp",
    2500: "prod_3NDlmm6XuWvgrSF8TeJLJz",
    4950: "prod_120wg1X9G82DgGdGs4oZ38",
}

ALLOWED_SPECIES_TIERS_USD = (4, 9, 19, 49)

_RECONCILE_THROTTLE_LOCK = threading.Lock()
_ORDER_RECONCILE_LAST_TS: Dict[str, float] = {}
_ORDER_RECONCILE_MIN_INTERVAL_SEC = 3.0


def _load_sku_catalog() -> Dict[str, Any]:
    try:
        if CREEM_SKU_CATALOG_PATH.is_file():
            return json.loads(CREEM_SKU_CATALOG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return {}


def resolve_creem_product(slug: str, tier_usd: int) -> Dict[str, Any]:
    """Resolve dedicated one-time Creem product metadata for (slug, tier_usd)."""
    tier_int = int(tier_usd)
    cat = _load_sku_catalog()
    by_slug = cat.get("by_slug_tier") if isinstance(cat.get("by_slug_tier"), dict) else {}
    by_def = cat.get("by_tier_default") if isinstance(cat.get("by_tier_default"), dict) else {}
    tkey = str(tier_int)

    # Dedicated 18 pure-C-end tax-inclusive one-time SKUs take strict priority
    dedicated_pid = SPECIES_CREEM_PRODUCT_IDS.get(slug, {}).get(tier_int)
    if dedicated_pid:
        cat_name = ""
        if slug and isinstance(by_slug.get(slug), dict) and isinstance(by_slug[slug].get(tkey), dict):
            cat_name = str(by_slug[slug][tkey].get("name") or "")
        return {
            "product_id": dedicated_pid,
            "name": cat_name or f"{slug} One-Time Pass (${tier_int})",
            "price_usd": tier_int,
            "billing_type": "onetime",
            "billing_period": "once",
            "tax_inclusive": True,
            "product_url": f"https://www.creem.io/product/{dedicated_pid}",
        }

    entry = None
    if slug and isinstance(by_slug.get(slug), dict) and isinstance(by_slug[slug].get(tkey), dict):
        entry = by_slug[slug][tkey]
    elif isinstance(by_def.get(tkey), dict):
        entry = by_def[tkey]
    if isinstance(entry, dict) and entry.get("product_id"):
        return dict(entry)
    pid = CREEM_LIVE_PRODUCT_IDS.get(tier_int) or CREEM_LIVE_PRODUCT_IDS[9]
    return {
        "product_id": pid,
        "name": f"Zero-Box One-Time Pass (${tier_int})",
        "price_usd": tier_int,
        "billing_type": "onetime",
        "billing_period": "once",
        "product_url": f"https://www.creem.io/product/{pid}",
    }


def _creem_env_search_paths() -> Tuple[Path, ...]:
    paths: List[Path] = [
        Path("/etc/fastmesh/apex_wave3.env"),
        Path("/etc/fastmesh/.env"),
        Path("/etc/fastmesh/zerobox_creem_live.env"),
        Path("/root/.causal-store-v2/creem_bazaar_live.env"),
        Path.home() / ".causal-store-v2" / "creem_bazaar_live.env",
    ]
    dedup: List[Path] = []
    seen: set[str] = set()
    for p in paths:
        s = str(p)
        if s not in seen:
            seen.add(s)
            dedup.append(p)
    return tuple(dedup)


def _load_creem_api_key() -> str:
    env_val = os.environ.get("CREEM_API_KEY", "").strip()
    if env_val:
        return env_val
    for path in _creem_env_search_paths():
        val = _read_env_file_key(path, "CREEM_API_KEY")
        if val:
            return val
    return ""


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_buyer_key() -> str:
    env_tok = os.environ.get("BAZAAR_BUYER_KEY", "").strip()
    if env_tok:
        return env_tok
    for path in (
        Path("/etc/fastmesh/bazaar_buyer_key"),
        Path.home() / ".causal-store-v2" / "buyer_key",
    ):
        try:
            if path.is_file():
                val = path.read_text(encoding="utf-8").strip()
                if val:
                    return val
        except OSError:
            continue
    return ""


def _read_env_file_key(env_path: Path, key_name: str) -> str:
    try:
        if not env_path.is_file():
            return ""
        for raw_line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == key_name:
                return v.strip().strip('"').strip("'")
    except OSError:
        return ""
    return ""


def _load_creem_webhook_secrets() -> List[str]:
    """Collect all unique candidate Creem webhook secrets from env & server env files."""
    candidates: List[str] = []
    seen: set[str] = set()
    env_val = os.environ.get("CREEM_WEBHOOK_SECRET", "").strip()
    if env_val:
        candidates.append(env_val)
        seen.add(env_val)
    for path in _creem_env_search_paths():
        val = _read_env_file_key(path, "CREEM_WEBHOOK_SECRET")
        if val and val not in seen:
            candidates.append(val)
            seen.add(val)
    return candidates


def _load_creem_webhook_secret() -> str:
    secrets_list = _load_creem_webhook_secrets()
    return secrets_list[0] if secrets_list else ""


def _load_unlock_signing_secret(db_path: Path) -> bytes:
    """Derive or load server-side HMAC signing key for unlock delivery tokens."""
    secret = _load_creem_webhook_secret() or _load_buyer_key()
    if secret:
        return hashlib.sha256(f"zero-box-species-unlock-v1:{secret}".encode("utf-8")).digest()
    key_file = db_path.parent / ".species_unlock_hmac.key"
    try:
        if key_file.is_file():
            raw = key_file.read_text(encoding="utf-8").strip()
            if raw:
                return bytes.fromhex(raw)
        key_file.parent.mkdir(parents=True, exist_ok=True)
        generated = secrets.token_bytes(32)
        key_file.write_text(generated.hex(), encoding="utf-8")
        try:
            os.chmod(key_file, 0o600)
        except OSError:
            pass
        return generated
    except OSError:
        return hashlib.sha256(str(db_path.resolve()).encode("utf-8")).digest()


def _init_orders_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS checkout_orders (
            order_id TEXT PRIMARY KEY,
            slug TEXT NOT NULL,
            tier_usd INTEGER NOT NULL,
            amount_micros INTEGER NOT NULL,
            rail TEXT NOT NULL,
            provider_checkout_id TEXT NOT NULL,
            provider_topup_id TEXT NOT NULL,
            checkout_url TEXT NOT NULL,
            status TEXT NOT NULL,
            tx_hash TEXT NOT NULL,
            unlock_token TEXT NOT NULL,
            source_channel TEXT NOT NULL,
            buyer_hint TEXT NOT NULL,
            created_at_utc TEXT NOT NULL,
            settled_at_utc TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS whale_alert_subscriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id TEXT NOT NULL,
            unlock_token TEXT NOT NULL,
            wallet_filter TEXT NOT NULL,
            min_position_usd REAL NOT NULL,
            destination_channel TEXT NOT NULL,
            destination_target TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS whale_alert_dispatch_state (
            subscription_id INTEGER PRIMARY KEY,
            last_snapshot_hash TEXT NOT NULL,
            last_sent_at_utc TEXT NOT NULL,
            dispatches_count INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.commit()
    return conn


def _issue_unlock_token(order_id: str, slug: str, tier_usd: int, db_path: Path) -> str:
    msg = f"{order_id}:{slug}:{int(tier_usd)}".encode("utf-8")
    sig = hmac.new(_load_unlock_signing_secret(db_path), msg, hashlib.sha256).hexdigest()[:32]
    return f"zb_{order_id}_{sig}"


def verify_unlock_token(
    unlock_token: str,
    *,
    slug: str,
    db_path: Path = DEFAULT_ROAS_DB,
) -> Dict[str, Any]:
    """Validate a paid unlock token against SQLite WAL order state and HMAC."""
    tok = str(unlock_token or "").strip()
    if not tok:
        return {"valid": False, "reason": "missing_unlock_token"}
    conn = _init_orders_db(db_path)
    try:
        row = conn.execute(
            """
            SELECT order_id, slug, tier_usd, amount_micros, rail, status, tx_hash, settled_at_utc
            FROM checkout_orders
            WHERE unlock_token = ?
            """,
            (tok,),
        ).fetchone()
    finally:
        conn.close()
    if not row:
        return {"valid": False, "reason": "unknown_unlock_token"}
    order_id, db_slug, tier_usd, amount_micros, rail, status, tx_hash, settled_at = row
    if db_slug != slug:
        return {"valid": False, "reason": "slug_mismatch"}
    if status != "PAID":
        return {"valid": False, "reason": f"order_status_{status}"}
    expected = _issue_unlock_token(order_id, db_slug, int(tier_usd), db_path)
    if not hmac.compare_digest(tok, expected):
        return {"valid": False, "reason": "hmac_mismatch"}
    return {
        "valid": True,
        "order_id": order_id,
        "slug": db_slug,
        "tier_usd": int(tier_usd),
        "amount_micros": int(amount_micros),
        "rail": rail,
        "tx_hash": tx_hash,
        "settled_at_utc": settled_at,
    }


def build_base_usdc_payment_instructions(
    *,
    order_id: str,
    slug: str,
    tier_usd: int,
) -> Dict[str, Any]:
    """Build exact Base Mainnet (eip155:8453) USDC payment instructions & EIP-681 URI."""
    amount_micros = int(tier_usd) * 1_000_000
    eip681 = (
        f"ethereum:{BASE_USDC_CONTRACT}@{BASE_CHAIN_ID}/transfer"
        f"?address={BASE_PAY_TO}&uint256={amount_micros}"
    )
    return {
        "network": "base-mainnet",
        "caip2": f"eip155:{BASE_CHAIN_ID}",
        "chain_id": BASE_CHAIN_ID,
        "token_symbol": "USDC",
        "token_contract": BASE_USDC_CONTRACT,
        "pay_to": BASE_PAY_TO,
        "amount_usd": int(tier_usd),
        "amount_micros": amount_micros,
        "order_id": order_id,
        "slug": slug,
        "eip681_uri": eip681,
    }


def create_live_checkout(
    *,
    slug: str,
    tier_usd: int,
    rail: str = "creem",
    source_channel: str = "organic",
    locale: str = "en",
    buyer_hint: str = "",
    db_path: Path = DEFAULT_ROAS_DB,
    public_base_url: str = PUBLIC_BASE_URL,
) -> Dict[str, Any]:
    """Create a live direct Creem one-time checkout session or Base USDC order.

    NEVER fabricates mock checkout URLs and NEVER falls back to Bazaar B2B API-credit proxy.
    When `rail='creem'`:
      1. Selects dedicated one-time product ID from `SPECIES_CREEM_PRODUCT_IDS` (or tier default).
      2. Calls `POST https://api.creem.io/v1/checkouts` directly with `x-api-key` and non-colliding
         `zb_order_id={order_id}` in `success_url`.
      3. Only if `CREEM_API_KEY` is unavailable, falls back to `https://www.creem.io/product/{prod_id}`.
    """
    tier = int(tier_usd)
    if tier not in CREEM_LIVE_PRODUCT_IDS:
        raise ValueError(f"Unsupported tier_usd={tier}; allowed={sorted(CREEM_LIVE_PRODUCT_IDS)}")
    amount_micros = tier * 1_000_000
    order_id = f"ord_{slug[:10].replace('-', '')}_{secrets.token_hex(6)}"
    rail_clean = str(rail or "creem").strip().lower()
    if rail_clean not in ("creem", "base_usdc"):
        raise ValueError(f"Unsupported rail={rail_clean}")

    base = public_base_url.rstrip("/")
    app_url = f"{base}/app/{urllib.parse.quote(slug, safe='')}"
    success_url = f"{app_url}?checkout_status=success&zb_order_id={order_id}&tier={tier}&lang={urllib.parse.quote(locale, safe='')}"
    cancel_url = f"{app_url}?checkout_status=cancelled&zb_order_id={order_id}"

    ensure_species_registered([slug], db_path=db_path)

    provider_checkout_id = ""
    provider_topup_id = ""
    checkout_url = ""
    session_source = ""
    creem_mode = "live"
    creem_error = ""

    sku_info = resolve_creem_product(slug, tier)
    prod_id = (
        SPECIES_CREEM_PRODUCT_IDS.get(slug, {}).get(tier)
        or str(sku_info.get("product_id") or "")
        or CREEM_LIVE_PRODUCT_IDS[tier]
    )

    if rail_clean == "creem":
        creem_key = _load_creem_api_key()
        if creem_key:
            try:
                rec = fetch_json_with_receipt(
                    f"{CREEM_DIRECT_API_BASE}/v1/checkouts",
                    method="POST",
                    headers={
                        "x-api-key": creem_key,
                        "Accept": "application/json",
                        "Content-Type": "application/json",
                        "User-Agent": "ZeroBoxCreem/2.0",
                    },
                    json_body={
                        "product_id": prod_id,
                        "request_id": order_id,
                        "success_url": success_url,
                        "metadata": {
                            "order_id": order_id,
                            "slug": slug,
                            "source_channel": source_channel,
                            "tier_usd": str(tier),
                            "service": "zerobox",
                        },
                    },
                    timeout_s=20,
                )
                resp = rec["json"] if isinstance(rec["json"], dict) else {}
                live_url = str(resp.get("checkout_url") or "").strip()
                if live_url.startswith("https://"):
                    checkout_url = live_url
                    provider_checkout_id = str(resp.get("id") or "")
                    session_source = "creem_direct_onetime_api"
                    creem_mode = str(resp.get("mode") or "live")
                else:
                    creem_error = str(resp.get("message") or resp.get("error") or "creem_direct_checkout_url_missing")
            except Exception as exc:
                creem_error = str(exc)[:200]

        if not checkout_url:
            checkout_url = f"https://www.creem.io/product/{prod_id}"
            session_source = "creem_onetime_product_link"

    usdc_info = build_base_usdc_payment_instructions(order_id=order_id, slug=slug, tier_usd=tier)

    conn = _init_orders_db(db_path)
    try:
        conn.execute(
            """
            INSERT INTO checkout_orders (
                order_id, slug, tier_usd, amount_micros, rail,
                provider_checkout_id, provider_topup_id, checkout_url,
                status, tx_hash, unlock_token, source_channel, buyer_hint,
                created_at_utc, settled_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', '', '', ?, ?, ?, '')
            """,
            (
                order_id,
                slug,
                tier,
                amount_micros,
                rail_clean,
                provider_checkout_id,
                provider_topup_id,
                checkout_url,
                source_channel,
                buyer_hint[:120],
                _utc_now(),
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "ok": True,
        "order_id": order_id,
        "slug": slug,
        "tier_usd": tier,
        "amount_micros": amount_micros,
        "rail": rail_clean,
        "mode": creem_mode,
        "session_source": session_source or "base_usdc_direct",
        "checkout_id": provider_checkout_id,
        "topup_id": provider_topup_id,
        "checkout_url": checkout_url,
        "product_id": prod_id,
        "product_name": sku_info.get("name"),
        "billing_type": "onetime",
        "success_url": success_url,
        "cancel_url": cancel_url,
        "base_usdc": usdc_info,
        "creem_api_note": creem_error or None,
    }


def parse_usdc_transfer_receipt(
    receipt: Mapping[str, Any],
    *,
    expected_pay_to: str = BASE_PAY_TO,
    min_amount_micros: int = 1,
    usdc_contract: str = BASE_USDC_CONTRACT,
) -> Dict[str, Any]:
    """Deterministically verify an EVM receipt contains a confirmed Base USDC Transfer >= min_amount."""
    if not isinstance(receipt, Mapping):
        return {"verified": False, "reason": "empty_receipt"}
    status_hex = str(receipt.get("status") or "").lower()
    if status_hex not in ("0x1", "1"):
        return {"verified": False, "reason": f"tx_reverted_or_pending:{status_hex}"}

    target_contract = usdc_contract.lower()
    target_to = expected_pay_to.lower().removeprefix("0x").rjust(64, "0")
    matched_micros = 0
    payer_addr = ""

    for log in receipt.get("logs") or []:
        if not isinstance(log, Mapping):
            continue
        if str(log.get("address") or "").lower() != target_contract:
            continue
        topics = log.get("topics") or []
        if len(topics) < 3:
            continue
        if str(topics[0] or "").lower() != ERC20_TRANSFER_TOPIC:
            continue
        to_topic = str(topics[2] or "").lower().removeprefix("0x").rjust(64, "0")
        if to_topic != target_to:
            continue
        raw_val = str(log.get("data") or "0x0")
        try:
            amt = int(raw_val, 16)
        except ValueError:
            continue
        if amt > 0:
            matched_micros += amt
            from_topic = str(topics[1] or "").lower().removeprefix("0x")
            if len(from_topic) >= 40:
                payer_addr = "0x" + from_topic[-40:]

    if matched_micros < int(min_amount_micros):
        return {
            "verified": False,
            "reason": f"insufficient_usdc_transfer:{matched_micros}<{min_amount_micros}",
            "matched_micros": matched_micros,
        }

    return {
        "verified": True,
        "matched_micros": matched_micros,
        "matched_usd": round(matched_micros / 1_000_000, 6),
        "payer_address": payer_addr,
        "block_number": str(receipt.get("blockNumber") or ""),
        "tx_hash": str(receipt.get("transactionHash") or ""),
    }


def _settle_order_and_issue_token(
    *,
    order_id: str,
    slug: str,
    tier_usd: int,
    amount_micros: int,
    rail: str,
    tx_hash: str,
    source_channel: str,
    db_path: Path,
) -> Dict[str, Any]:
    """Idempotently mark an order PAID, issue HMAC unlock token, and credit species_roas.sqlite3."""
    conn = _init_orders_db(db_path)
    already_paid = False
    try:
        row = conn.execute(
            "SELECT status, unlock_token, slug, tier_usd, amount_micros, source_channel FROM checkout_orders WHERE order_id = ?",
            (order_id,),
        ).fetchone()
        if row:
            cur_status, cur_tok, db_slug, db_tier, db_amt, db_chan = row
            slug = db_slug
            tier_usd = int(db_tier)
            amount_micros = max(int(amount_micros), int(db_amt))
            source_channel = db_chan or source_channel
            if cur_status == "PAID" and cur_tok:
                already_paid = True
                unlock_token = cur_tok
            else:
                unlock_token = _issue_unlock_token(order_id, slug, tier_usd, db_path)
                conn.execute(
                    """
                    UPDATE checkout_orders
                    SET status = 'PAID', tx_hash = ?, unlock_token = ?, settled_at_utc = ?
                    WHERE order_id = ?
                    """,
                    (tx_hash, unlock_token, _utc_now(), order_id),
                )
                conn.commit()
        else:
            unlock_token = _issue_unlock_token(order_id, slug, tier_usd, db_path)
            conn.execute(
                """
                INSERT INTO checkout_orders (
                    order_id, slug, tier_usd, amount_micros, rail,
                    provider_checkout_id, provider_topup_id, checkout_url,
                    status, tx_hash, unlock_token, source_channel, buyer_hint,
                    created_at_utc, settled_at_utc
                ) VALUES (?, ?, ?, ?, ?, '', '', '', 'PAID', ?, ?, ?, '', ?, ?)
                """,
                (
                    order_id,
                    slug,
                    tier_usd,
                    amount_micros,
                    rail,
                    tx_hash,
                    unlock_token,
                    source_channel,
                    _utc_now(),
                    _utc_now(),
                ),
            )
            conn.commit()
    finally:
        conn.close()

    roas_state: Optional[Dict[str, Any]] = None
    if not already_paid:
        roas_state = record_attribution_event(
            slug=slug,
            event_type="verified_revenue",
            amount_micros=int(amount_micros),
            source_channel=source_channel or rail,
            external_ref=tx_hash or order_id,
            db_path=db_path,
        )

    return {
        "ok": True,
        "already_settled": already_paid,
        "order_id": order_id,
        "slug": slug,
        "tier_usd": tier_usd,
        "amount_micros": int(amount_micros),
        "rail": rail,
        "tx_hash": tx_hash,
        "unlock_token": unlock_token,
        "roas_state": roas_state,
    }


def verify_base_usdc_tx_and_unlock(
    *,
    tx_hash: str,
    slug: str,
    tier_usd: int = 9,
    order_id: str = "",
    source_channel: str = "base_usdc",
    db_path: Path = DEFAULT_ROAS_DB,
    rpc_url: str = BASE_RPC_URL,
    receipt_override: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Verify a live Base Mainnet USDC transaction via RPC and issue a paid delivery unlock token."""
    clean_tx = str(tx_hash or "").strip()
    if not clean_tx.startswith("0x") or len(clean_tx) != 66:
        return {"ok": False, "error": "invalid_tx_hash_format"}

    # Prevent replay of the same tx_hash across different orders/slugs
    conn = _init_orders_db(db_path)
    try:
        existing = conn.execute(
            "SELECT order_id, slug, tier_usd, unlock_token FROM checkout_orders WHERE tx_hash = ? AND status = 'PAID'",
            (clean_tx,),
        ).fetchone()
    finally:
        conn.close()
    if existing:
        ex_oid, ex_slug, ex_tier, ex_tok = existing
        if ex_slug == slug:
            return {
                "ok": True,
                "already_settled": True,
                "order_id": ex_oid,
                "slug": ex_slug,
                "tier_usd": int(ex_tier),
                "tx_hash": clean_tx,
                "unlock_token": ex_tok,
            }
        return {"ok": False, "error": "tx_hash_already_redeemed_for_other_species"}

    min_micros = int(tier_usd) * 1_000_000
    if receipt_override is not None:
        receipt = receipt_override
        rpc_sha = "receipt_override"
    else:
        try:
            receipt, rpc_rec = json_rpc_call(rpc_url, "eth_getTransactionReceipt", [clean_tx], timeout_s=15)
            rpc_sha = rpc_rec["raw_http_sha256"]
        except Exception as exc:
            return {"ok": False, "error": f"base_rpc_error:{exc}"}

    if not receipt:
        return {"ok": False, "error": "tx_receipt_not_found_or_unconfirmed"}

    parsed = parse_usdc_transfer_receipt(
        receipt,
        expected_pay_to=BASE_PAY_TO,
        min_amount_micros=min_micros,
        usdc_contract=BASE_USDC_CONTRACT,
    )
    if not parsed.get("verified"):
        return {"ok": False, "error": parsed.get("reason", "usdc_verification_failed"), "details": parsed}

    oid = order_id.strip() or f"usdc_{slug[:10].replace('-', '')}_{clean_tx[2:14]}"
    settled = _settle_order_and_issue_token(
        order_id=oid,
        slug=slug,
        tier_usd=int(tier_usd),
        amount_micros=int(parsed["matched_micros"]),
        rail="base_usdc",
        tx_hash=clean_tx,
        source_channel=source_channel,
        db_path=db_path,
    )
    settled["onchain_verification"] = {
        "payer_address": parsed.get("payer_address"),
        "block_number": parsed.get("block_number"),
        "rpc_sha256": rpc_sha,
    }
    return settled


def verify_creem_webhook_signature(
    raw_body: bytes,
    signature_header: str,
    *,
    secret: Optional[str] = None,
) -> Tuple[bool, str]:
    """Verify `creem-signature` hex HMAC-SHA256 over raw webhook body (supports optional `sha256=` prefix & multi-secret rotation)."""
    if secret is not None:
        candidates = [secret.strip()] if secret.strip() else []
    else:
        candidates = _load_creem_webhook_secrets()
    if not candidates:
        return False, "creem_webhook_secret_unconfigured"
    sig = str(signature_header or "").strip().lower()
    if sig.startswith("sha256="):
        sig = sig[7:].strip()
    if not sig:
        return False, "missing_creem_signature_header"
    for sec in candidates:
        expected = hmac.new(sec.encode("utf-8"), raw_body, hashlib.sha256).hexdigest().lower()
        if hmac.compare_digest(sig, expected):
            return True, "ok"
    return False, "invalid_creem_signature"


def process_creem_webhook(
    raw_body: bytes,
    headers: Mapping[str, str],
    *,
    db_path: Path = DEFAULT_ROAS_DB,
    secret_override: Optional[str] = None,
) -> Dict[str, Any]:
    """Verify Creem HMAC webhook, settle order, issue unlock token, and update ROAS ledger."""
    norm_headers = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    sig_hdr = norm_headers.get("creem-signature") or norm_headers.get("x-creem-signature") or ""
    ok_sig, reason = verify_creem_webhook_signature(raw_body, sig_hdr, secret=secret_override)
    if not ok_sig:
        return {"ok": False, "http_status": 401, "error": reason}

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        return {"ok": False, "http_status": 400, "error": f"invalid_json:{exc}"}

    event_type = str(payload.get("eventType") or payload.get("type") or payload.get("event") or "").lower()
    obj = payload.get("object") if isinstance(payload.get("object"), dict) else payload
    order_obj = obj.get("order") if isinstance(obj.get("order"), dict) else {}
    meta = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}

    checkout_id = str(obj.get("id") or obj.get("checkout_id") or payload.get("checkout_id") or "").strip()
    topup_id = str(meta.get("topup_id") or payload.get("topup_id") or "").strip()
    order_id = str(meta.get("order_id") or obj.get("request_id") or payload.get("order_id") or "").strip()
    slug = str(meta.get("slug") or payload.get("slug") or "").strip()
    source_channel = str(meta.get("source_channel") or "creem_live").strip()

    # Lookup existing order by order_id, checkout_id, or topup_id
    conn = _init_orders_db(db_path)
    try:
        row = None
        if order_id:
            row = conn.execute(
                "SELECT order_id, slug, tier_usd, amount_micros, source_channel FROM checkout_orders WHERE order_id = ?",
                (order_id,),
            ).fetchone()
        if not row and checkout_id:
            row = conn.execute(
                "SELECT order_id, slug, tier_usd, amount_micros, source_channel FROM checkout_orders WHERE provider_checkout_id = ?",
                (checkout_id,),
            ).fetchone()
        if not row and topup_id:
            row = conn.execute(
                "SELECT order_id, slug, tier_usd, amount_micros, source_channel FROM checkout_orders WHERE provider_topup_id = ?",
                (topup_id,),
            ).fetchone()
    finally:
        conn.close()

    if row:
        order_id, slug, tier_usd, amount_micros, source_channel = row[0], row[1], int(row[2]), int(row[3]), row[4]
    else:
        raw_prod = (
            obj.get("product")
            if isinstance(obj.get("product"), str)
            else ((obj.get("product") or {}).get("id") if isinstance(obj.get("product"), dict) else "")
        ) or str(order_obj.get("product") or obj.get("product_id") or payload.get("product_id") or "")
        if not slug and raw_prod and raw_prod in C_END_PRODUCT_ID_TO_SPECIES:
            slug, inferred_tier = C_END_PRODUCT_ID_TO_SPECIES[raw_prod]
            tier_usd = inferred_tier
            amount_micros = inferred_tier * 1_000_000
        else:
            raw_amount = order_obj.get("amount") or obj.get("amount") or payload.get("amount_cents") or 0
            raw_micros = payload.get("amount_micros")
            if raw_micros is not None:
                amount_micros = int(raw_micros)
            else:
                # Creem amounts are integer cents (e.g. 900 -> $9 -> 9_000_000 micros)
                amount_micros = int(raw_amount) * 10_000 if int(raw_amount) >= 100 else int(raw_amount) * 1_000_000
            tier_usd = max(1, int(round(amount_micros / 1_000_000)))
        if not order_id:
            order_id = str(obj.get("request_id") or checkout_id or f"creem_{secrets.token_hex(6)}")

    completed_events = (
        "checkout.completed",
        "order.paid",
        "subscription.paid",
        "subscription.active",
        "payment.succeeded",
    )
    if event_type and not any(tok in event_type for tok in completed_events):
        return {
            "ok": True,
            "http_status": 200,
            "ignored": True,
            "event_type": event_type,
            "order_id": order_id,
        }

    if not slug:
        return {"ok": False, "http_status": 400, "error": "missing_species_slug_for_creem_event"}
    if amount_micros <= 0:
        return {"ok": False, "http_status": 400, "error": "invalid_settlement_amount"}

    settled = _settle_order_and_issue_token(
        order_id=order_id,
        slug=slug,
        tier_usd=tier_usd,
        amount_micros=amount_micros,
        rail="creem",
        tx_hash=checkout_id or str(order_obj.get("id") or order_id),
        source_channel=source_channel or "creem_live",
        db_path=db_path,
    )
    settled["http_status"] = 200
    settled["event_type"] = event_type or "checkout.completed"
    return settled


def _extract_product_id(obj: Mapping[str, Any]) -> str:
    prod = obj.get("product")
    if isinstance(prod, str) and prod.strip():
        return prod.strip()
    if isinstance(prod, Mapping):
        pid = str(prod.get("id") or "").strip()
        if pid:
            return pid
    pid = str(obj.get("product_id") or "").strip()
    if pid:
        return pid
    order_obj = obj.get("order")
    if isinstance(order_obj, Mapping):
        op = order_obj.get("product")
        if isinstance(op, str) and op.strip():
            return op.strip()
        if isinstance(op, Mapping):
            pid2 = str(op.get("id") or "").strip()
            if pid2:
                return pid2
        pid3 = str(order_obj.get("product_id") or "").strip()
        if pid3:
            return pid3
    return ""


def _parse_iso_utc(ts: str) -> Optional[datetime]:
    s = str(ts or "").strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def fetch_creem_checkout_status(
    checkout_id: str,
    *,
    db_path: Path = DEFAULT_ROAS_DB,
    api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Query Creem Live `GET /v1/checkouts?checkout_id=...`, settling PAID or marking EXPIRED in SQLite."""
    cid = str(checkout_id or "").strip()
    if not cid:
        return {"ok": False, "error": "missing_checkout_id"}
    creem_key = (api_key if api_key is not None else _load_creem_api_key()).strip()
    if not creem_key:
        return {"ok": False, "error": "creem_api_key_missing", "checkout_id": cid}

    try:
        rec = fetch_json_with_receipt(
            f"{CREEM_DIRECT_API_BASE}/v1/checkouts?checkout_id={urllib.parse.quote(cid, safe='')}",
            method="GET",
            headers={
                "x-api-key": creem_key,
                "Accept": "application/json",
                "User-Agent": "ZeroBoxCreem/2.0",
            },
            timeout_s=12,
        )
    except Exception as exc:
        return {"ok": False, "error": f"creem_api_error:{str(exc)[:180]}", "checkout_id": cid}

    cobj = rec["json"] if isinstance(rec.get("json"), dict) else {}
    cstatus = str(cobj.get("status") or "").strip().lower()
    order_obj = cobj.get("order") if isinstance(cobj.get("order"), dict) else {}
    ostatus = str(order_obj.get("status") or "").strip().lower()
    meta = cobj.get("metadata") if isinstance(cobj.get("metadata"), dict) else {}
    meta_oid = str(meta.get("order_id") or cobj.get("request_id") or "").strip()

    conn = _init_orders_db(db_path)
    try:
        row = conn.execute(
            """
            SELECT order_id, slug, tier_usd, amount_micros, status, source_channel
            FROM checkout_orders
            WHERE provider_checkout_id = ?
            """,
            (cid,),
        ).fetchone()
        if not row and meta_oid:
            row = conn.execute(
                """
                SELECT order_id, slug, tier_usd, amount_micros, status, source_channel
                FROM checkout_orders
                WHERE order_id = ?
                """,
                (meta_oid,),
            ).fetchone()
    finally:
        conn.close()

    if cstatus in ("completed", "paid") or ostatus in ("paid", "completed"):
        if row:
            oid_db, slug_db, tier_db, amt_db, _, chan_db = row
        else:
            pid = _extract_product_id(cobj)
            mapped = C_END_PRODUCT_ID_TO_SPECIES.get(pid)
            slug_db = str(meta.get("slug") or (mapped[0] if mapped else "")).strip()
            if not slug_db:
                return {
                    "ok": False,
                    "error": "unable_to_resolve_species_slug",
                    "checkout_id": cid,
                    "creem_status": cstatus,
                    "order_status": ostatus,
                }
            tier_db = int(meta.get("tier_usd") or (mapped[1] if mapped else 9))
            raw_amt = order_obj.get("amount") or cobj.get("amount") or 0
            if raw_amt:
                amt_db = int(raw_amt) * 10_000 if int(raw_amt) >= 100 else int(raw_amt) * 1_000_000
            else:
                amt_db = tier_db * 1_000_000
            oid_db = meta_oid or cid
            chan_db = str(meta.get("source_channel") or "creem_live_reconciled").strip()

        settled = _settle_order_and_issue_token(
            order_id=oid_db,
            slug=slug_db,
            tier_usd=int(tier_db),
            amount_micros=int(amt_db),
            rail="creem",
            tx_hash=str(order_obj.get("id") or cid),
            source_channel=chan_db or "creem_live_reconciled",
            db_path=db_path,
        )
        return {
            **settled,
            "settled": True,
            "status": "PAID",
            "checkout_id": cid,
            "creem_status": cstatus,
            "order_status": ostatus,
        }

    if cstatus in ("expired", "canceled", "cancelled") or ostatus in ("expired", "canceled", "cancelled"):
        oid_local = row[0] if row else meta_oid
        if oid_local:
            conn = _init_orders_db(db_path)
            try:
                conn.execute(
                    "UPDATE checkout_orders SET status = 'EXPIRED' WHERE order_id = ? AND status = 'PENDING'",
                    (oid_local,),
                )
                conn.commit()
            finally:
                conn.close()
        return {
            "ok": True,
            "settled": False,
            "status": "EXPIRED",
            "order_id": oid_local,
            "checkout_id": cid,
            "creem_status": cstatus,
            "order_status": ostatus,
        }

    return {
        "ok": True,
        "settled": False,
        "status": row[4] if row else "PENDING",
        "order_id": row[0] if row else meta_oid,
        "checkout_id": cid,
        "creem_status": cstatus,
        "order_status": ostatus,
    }


def check_order_status(
    order_id: str,
    *,
    db_path: Path = DEFAULT_ROAS_DB,
    reconcile_live: bool = True,
) -> Dict[str, Any]:
    """Query status of an existing checkout order (returns unlock_token only once PAID).

    When `reconcile_live=True` and the local row is `PENDING` on `rail='creem'` with a
    `provider_checkout_id`, queries Creem Live API (throttled per order_id to >=3s in-memory)
    so returning buyers unlock immediately even without webhooks.
    """
    oid = str(order_id or "").strip()
    if not oid:
        return {"ok": False, "error": "missing_order_id"}
    conn = _init_orders_db(db_path)
    try:
        row = conn.execute(
            """
            SELECT order_id, slug, tier_usd, amount_micros, rail, status,
                   provider_checkout_id, checkout_url, unlock_token, settled_at_utc
            FROM checkout_orders WHERE order_id = ?
            """,
            (oid,),
        ).fetchone()
    finally:
        conn.close()
    if not row:
        return {"ok": False, "error": "order_not_found"}
    order_id_db, slug_db, tier_db, amt_micros_db, rail_db, status_db, chk_id_db, chk_url_db, tok_db, settled_db = row

    if reconcile_live and status_db == "PENDING" and rail_db == "creem" and chk_id_db:
        now = time.monotonic()
        should_check = False
        with _RECONCILE_THROTTLE_LOCK:
            last_ts = _ORDER_RECONCILE_LAST_TS.get(oid, 0.0)
            if (now - last_ts) >= _ORDER_RECONCILE_MIN_INTERVAL_SEC:
                _ORDER_RECONCILE_LAST_TS[oid] = now
                if len(_ORDER_RECONCILE_LAST_TS) > 2048:
                    cutoff = now - 300.0
                    stale = [k for k, v in _ORDER_RECONCILE_LAST_TS.items() if v < cutoff]
                    for k in stale:
                        _ORDER_RECONCILE_LAST_TS.pop(k, None)
                should_check = True
        if should_check:
            live_res = fetch_creem_checkout_status(chk_id_db, db_path=db_path)
            if live_res.get("ok"):
                if live_res.get("status") == "PAID" and live_res.get("unlock_token"):
                    status_db = "PAID"
                    tok_db = str(live_res.get("unlock_token") or "")
                    settled_db = _utc_now()
                elif live_res.get("status") == "EXPIRED":
                    status_db = "EXPIRED"

    out = {
        "ok": True,
        "order_id": order_id_db,
        "slug": slug_db,
        "tier_usd": int(tier_db),
        "amount_micros": int(amt_micros_db),
        "rail": rail_db,
        "status": status_db,
        "checkout_id": chk_id_db,
        "checkout_url": chk_url_db,
        "settled_at_utc": settled_db,
    }
    if status_db == "PAID" and tok_db:
        out["unlock_token"] = tok_db
    return out


def reconcile_pending_creem_orders(
    db_path: Path = DEFAULT_ROAS_DB,
    *,
    max_age_hours: int = 72,
    max_checks: int = 20,
    scan_transactions: bool = True,
    api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Reconcile recent PENDING Creem orders and scan `/v1/transactions/search` for paid C-end SKUs."""
    creem_key = (api_key if api_key is not None else _load_creem_api_key()).strip()
    if not creem_key:
        return {
            "ok": False,
            "skipped": True,
            "reason": "creem_api_key_missing",
            "checked": 0,
            "settled": 0,
            "expired": 0,
            "transactions_scanned": 0,
            "transactions_settled": 0,
        }

    cutoff = datetime.now(timezone.utc) - timedelta(hours=max(1, int(max_age_hours)))
    conn = _init_orders_db(db_path)
    try:
        pending_rows = conn.execute(
            """
            SELECT order_id, provider_checkout_id, created_at_utc
            FROM checkout_orders
            WHERE status = 'PENDING' AND LOWER(rail) = 'creem' AND provider_checkout_id != ''
            ORDER BY created_at_utc DESC
            LIMIT ?
            """,
            (max(1, int(max_checks) * 2),),
        ).fetchall()
    finally:
        conn.close()

    checked = 0
    settled_cnt = 0
    expired_cnt = 0
    errors: List[str] = []

    for oid, cid, created_at in pending_rows:
        if checked >= int(max_checks):
            break
        dt = _parse_iso_utc(created_at)
        if dt is not None and dt < cutoff:
            continue
        checked += 1
        res = fetch_creem_checkout_status(str(cid), db_path=db_path, api_key=creem_key)
        if not res.get("ok"):
            errors.append(f"{oid}:{res.get('error')}")
            continue
        if res.get("status") == "PAID" and not res.get("already_settled"):
            settled_cnt += 1
        elif res.get("status") == "EXPIRED":
            expired_cnt += 1

    tx_scanned = 0
    tx_settled = 0
    if scan_transactions:
        try:
            rec = fetch_json_with_receipt(
                f"{CREEM_DIRECT_API_BASE}/v1/transactions/search?page_size=50",
                method="GET",
                headers={
                    "x-api-key": creem_key,
                    "Accept": "application/json",
                    "User-Agent": "ZeroBoxCreem/2.0",
                },
                timeout_s=15,
            )
            payload = rec.get("json")
            if isinstance(payload, list):
                items = payload
            elif isinstance(payload, dict):
                items = payload.get("items") or payload.get("data") or payload.get("transactions") or []
            else:
                items = []
            for tx in items:
                if not isinstance(tx, Mapping):
                    continue
                tx_scanned += 1
                st = str(tx.get("status") or "").strip().lower()
                if st not in ("paid", "completed", "succeeded"):
                    continue
                if tx.get("refunded_amount") and float(tx.get("refunded_amount") or 0) > 0:
                    continue
                pid = _extract_product_id(tx)
                mapped = C_END_PRODUCT_ID_TO_SPECIES.get(pid)
                if not mapped:
                    continue
                slug, tier_usd = mapped
                meta = tx.get("metadata") if isinstance(tx.get("metadata"), Mapping) else {}
                raw_order_ref = tx.get("order")
                creem_order_id = (
                    raw_order_ref.strip()
                    if isinstance(raw_order_ref, str)
                    else str((raw_order_ref or {}).get("id") or "") if isinstance(raw_order_ref, Mapping) else ""
                )
                tx_id = str(tx.get("id") or creem_order_id or "").strip()
                chk_id = str(tx.get("checkout_id") or "").strip()
                meta_oid = str(meta.get("order_id") or "").strip()

                conn = _init_orders_db(db_path)
                try:
                    existing = None
                    if meta_oid:
                        existing = conn.execute(
                            "SELECT order_id, status FROM checkout_orders WHERE order_id = ?",
                            (meta_oid,),
                        ).fetchone()
                    if not existing and chk_id:
                        existing = conn.execute(
                            "SELECT order_id, status FROM checkout_orders WHERE provider_checkout_id = ?",
                            (chk_id,),
                        ).fetchone()
                    if not existing and tx_id:
                        existing = conn.execute(
                            "SELECT order_id, status FROM checkout_orders WHERE tx_hash = ? OR order_id = ?",
                            (tx_id, tx_id),
                        ).fetchone()
                finally:
                    conn.close()

                if existing and existing[1] == "PAID":
                    continue

                raw_amt = tx.get("amount_paid") or tx.get("amount") or 0
                try:
                    amt_num = int(raw_amt)
                except (TypeError, ValueError):
                    amt_num = 0
                amount_micros = (
                    amt_num * 10_000
                    if amt_num >= 100
                    else (amt_num * 1_000_000 if amt_num > 0 else tier_usd * 1_000_000)
                )
                target_oid = (existing[0] if existing else "") or meta_oid or creem_order_id or tx_id or f"creem_{secrets.token_hex(6)}"
                settled = _settle_order_and_issue_token(
                    order_id=target_oid,
                    slug=slug,
                    tier_usd=tier_usd,
                    amount_micros=amount_micros,
                    rail="creem",
                    tx_hash=tx_id or creem_order_id or target_oid,
                    source_channel=str(meta.get("source_channel") or "creem_tx_reconciled"),
                    db_path=db_path,
                )
                if settled.get("ok") and not settled.get("already_settled"):
                    tx_settled += 1
        except Exception as exc:
            errors.append(f"tx_scan:{str(exc)[:180]}")

    return {
        "ok": True,
        "checked": checked,
        "settled": settled_cnt,
        "expired": expired_cnt,
        "transactions_scanned": tx_scanned,
        "transactions_settled": tx_settled,
        "errors": errors[:10],
    }


def _load_resend_api_key_for_alerts() -> str:
    env_key = os.environ.get("RESEND_API_KEY", "").strip()
    if env_key:
        return env_key
    for path in (
        Path("/etc/fastmesh/apex_wave3.env"),
        Path("/etc/fastmesh/.env"),
        Path("/etc/fastmesh/resend_api_key"),
    ):
        if path.name == "resend_api_key":
            try:
                if path.is_file():
                    val = path.read_text(encoding="utf-8").strip()
                    if val:
                        return val
            except OSError:
                pass
        else:
            val = _read_env_file_key(path, "RESEND_API_KEY")
            if val:
                return val
    return ""


def dispatch_paid_whale_alerts(
    live_bundle: Mapping[str, Any] | None,
    *,
    db_path: Path = DEFAULT_ROAS_DB,
    mailer: Optional[Callable[..., Dict[str, Any]]] = None,
    webhook_sender: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Dispatch real Hyperliquid position-change alerts to active PAID Email/Discord/Webhook subscribers.

    Deduplicates strictly by canonical position snapshot hash in SQLite `whale_alert_dispatch_state`
    so subscribers never receive repeated spam when positions have not changed.
    """
    bundle = live_bundle if isinstance(live_bundle, Mapping) else {}
    whales_feed = bundle.get("whales_feed") if isinstance(bundle.get("whales_feed"), Mapping) else {}
    whales = [w for w in (whales_feed.get("whales") or []) if isinstance(w, Mapping)][:25]
    if not whales:
        return {
            "ok": True,
            "subscriptions_checked": 0,
            "sent": 0,
            "deduplicated": 0,
            "skipped": 0,
            "errors": [],
        }

    conn = _init_orders_db(db_path)
    try:
        subs = conn.execute(
            """
            SELECT s.id, s.order_id, s.wallet_filter, s.min_position_usd,
                   s.destination_channel, s.destination_target
            FROM whale_alert_subscriptions s
            INNER JOIN checkout_orders o ON o.order_id = s.order_id
            WHERE o.slug = 'whale-copy-radar'
              AND UPPER(o.status) = 'PAID'
              AND LOWER(s.destination_channel) IN ('email', 'discord', 'webhook')
            ORDER BY s.id ASC
            """
        ).fetchall()
    finally:
        conn.close()

    sent = 0
    deduplicated = 0
    skipped = 0
    errors: List[str] = []
    resend_key = "" if mailer is not None else _load_resend_api_key_for_alerts()

    for sub_id, order_id, wallet_filter, min_pos_usd, channel, target in subs:
        chan = str(channel or "").strip().lower()
        dest = str(target or "").strip()
        wf = str(wallet_filter or "").strip().lower()
        min_pos = float(min_pos_usd or 0.0)
        is_specific_wallet = wf.startswith("0x") and len(wf) >= 6

        matched_lines: List[str] = []
        canon_parts: List[str] = []
        matched_items: List[Dict[str, Any]] = []

        for w in whales:
            trader = str(w.get("trader") or "").strip()
            disp = str(w.get("display_name") or "").strip() or (
                f"{trader[:6]}...{trader[-4:]}" if len(trader) >= 10 else "Whale"
            )
            if is_specific_wallet and not trader.lower().startswith(wf):
                continue
            for p in (w.get("open_positions") or []):
                if not isinstance(p, Mapping):
                    continue
                pos_val = float(p.get("position_value_usd") or 0.0)
                if pos_val < min_pos:
                    continue
                coin = str(p.get("coin") or "").strip().upper()
                side = str(p.get("side") or "").strip().upper()
                entry_px = float(p.get("entry_px") or 0.0)
                upnl = float(p.get("unrealized_pnl_usd") or 0.0)
                lev = p.get("leverage_x")
                lev_txt = f" {lev:g}x" if isinstance(lev, (int, float)) else ""
                bucket_k = int(round(pos_val / 1000.0))
                canon_parts.append(f"{trader.lower()}:{coin}:{side}:{bucket_k}")
                matched_items.append({
                    "trader": trader,
                    "display_name": disp,
                    "coin": coin,
                    "side": side,
                    "position_value_usd": round(pos_val, 2),
                    "entry_px": entry_px,
                    "unrealized_pnl_usd": round(upnl, 2),
                    "leverage_x": lev,
                })
                upnl_s = f"+${upnl:,.0f}" if upnl >= 0 else f"-${abs(upnl):,.0f}"
                matched_lines.append(
                    f"- {disp} ({trader[:6]}..{trader[-4:]}): {side} {coin}{lev_txt} "
                    f"${pos_val:,.0f} @ ${entry_px:,.4g} (uPnL {upnl_s})"
                )

        if not canon_parts:
            skipped += 1
            continue

        canon_parts.sort()
        snap_hash = hashlib.sha256("|".join(canon_parts).encode("utf-8")).hexdigest()[:24]

        conn = _init_orders_db(db_path)
        try:
            prev = conn.execute(
                "SELECT last_snapshot_hash, dispatches_count FROM whale_alert_dispatch_state WHERE subscription_id = ?",
                (sub_id,),
            ).fetchone()
        finally:
            conn.close()

        if prev and str(prev[0]) == snap_hash:
            deduplicated += 1
            continue

        subject = f"Whale Radar Alert: {len(matched_lines)} live Hyperliquid position(s) >= ${min_pos:,.0f}"
        digest = (
            f"Hyperliquid Whale Radar — Live Position Update ({_utc_now()})\n"
            f"Filter: {wallet_filter} · Min size: ${min_pos:,.0f}\n\n"
            + "\n".join(matched_lines[:12])
            + f"\n\nInspect live positions: {PUBLIC_BASE_URL}/app/whale-copy-radar\n"
        )

        dispatched_ok = False
        try:
            if chan == "email":
                if mailer is not None:
                    res = mailer(to_email=dest, subject=subject, body_text=digest)
                    dispatched_ok = bool(res.get("ok"))
                else:
                    if not resend_key:
                        skipped += 1
                        continue
                    rec = fetch_json_with_receipt(
                        "https://api.resend.com/emails",
                        method="POST",
                        headers={
                            "Authorization": f"Bearer {resend_key}",
                            "Content-Type": "application/json",
                            "Accept": "application/json",
                        },
                        json_body={
                            "from": "Whale Radar Alerts <notices@fastmesh.dev>",
                            "to": [dest],
                            "subject": subject[:180],
                            "text": digest,
                        },
                        timeout_s=15,
                    )
                    dispatched_ok = 200 <= int(rec.get("http_status") or 0) < 300
            elif chan in ("discord", "webhook"):
                if not dest.startswith("https://"):
                    skipped += 1
                    continue
                ok_ssrf, ssrf_reason = ssrf_validate_url(dest)
                if not ok_ssrf:
                    errors.append(f"sub_{sub_id}:{ssrf_reason}")
                    continue
                body_obj = (
                    {"content": digest[:1950]}
                    if chan == "discord"
                    else {
                        "event": "whale_position_alert",
                        "subscription_id": int(sub_id),
                        "snapshot_hash": snap_hash,
                        "sent_at_utc": _utc_now(),
                        "text": digest,
                        "matches": matched_items[:15],
                    }
                )
                if webhook_sender is not None:
                    res = webhook_sender(url=dest, payload=body_obj, channel=chan)
                    dispatched_ok = bool(res.get("ok"))
                else:
                    rec = fetch_url_with_receipt(
                        dest,
                        method="POST",
                        headers={
                            "Content-Type": "application/json",
                            "Accept": "application/json",
                            "User-Agent": "WhaleRadarAlerts/1.0",
                        },
                        body=json.dumps(body_obj, separators=(",", ":")).encode("utf-8"),
                        timeout_s=15,
                    )
                    dispatched_ok = 200 <= int(rec.get("http_status") or 0) < 300
        except Exception as exc:
            errors.append(f"sub_{sub_id}:{str(exc)[:140]}")
            dispatched_ok = False

        if dispatched_ok:
            sent += 1
            prev_cnt = int(prev[1]) if prev else 0
            conn = _init_orders_db(db_path)
            try:
                conn.execute(
                    """
                    INSERT INTO whale_alert_dispatch_state (
                        subscription_id, last_snapshot_hash, last_sent_at_utc, dispatches_count
                    ) VALUES (?, ?, ?, ?)
                    ON CONFLICT(subscription_id) DO UPDATE SET
                        last_snapshot_hash = excluded.last_snapshot_hash,
                        last_sent_at_utc = excluded.last_sent_at_utc,
                        dispatches_count = excluded.dispatches_count
                    """,
                    (int(sub_id), snap_hash, _utc_now(), prev_cnt + 1),
                )
                conn.commit()
            finally:
                conn.close()

    return {
        "ok": True,
        "subscriptions_checked": len(subs),
        "sent": sent,
        "deduplicated": deduplicated,
        "skipped": skipped,
        "errors": errors[:10],
    }


def register_whale_alert_subscription(
    *,
    unlock_token: str,
    wallet_filter: str,
    min_position_usd: float,
    destination_channel: str,
    destination_target: str,
    db_path: Path = DEFAULT_ROAS_DB,
) -> Dict[str, Any]:
    """Persist a paid real-time Hyperliquid whale alert subscription in SQLite WAL."""
    ver = verify_unlock_token(unlock_token, slug="whale-copy-radar", db_path=db_path)
    if not ver.get("valid"):
        return {"ok": False, "error": f"unlock_required:{ver.get('reason')}"}
    chan = str(destination_channel or "webhook").strip().lower()
    if chan not in ("webhook", "telegram", "discord", "email"):
        return {"ok": False, "error": "invalid_destination_channel"}
    target = str(destination_target or "").strip()
    if not target or len(target) > 256:
        return {"ok": False, "error": "invalid_destination_target"}
    conn = _init_orders_db(db_path)
    try:
        cur = conn.execute(
            """
            INSERT INTO whale_alert_subscriptions (
                order_id, unlock_token, wallet_filter, min_position_usd,
                destination_channel, destination_target, created_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ver["order_id"],
                unlock_token,
                str(wallet_filter or "TOP_25")[:128],
                max(1000.0, float(min_position_usd or 50_000.0)),
                chan,
                target,
                _utc_now(),
            ),
        )
        conn.commit()
        sub_id = int(cur.lastrowid or 0)
    finally:
        conn.close()
    return {
        "ok": True,
        "subscription_id": sub_id,
        "order_id": ver["order_id"],
        "wallet_filter": str(wallet_filter or "TOP_25")[:128],
        "min_position_usd": max(1000.0, float(min_position_usd or 50_000.0)),
        "destination_channel": chan,
        "status": "ACTIVE",
    }
