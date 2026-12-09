#!/usr/bin/env python3
"""Engine 4B: Planetary Agent Capital & Royalty Bank HTTP Router (`bank_portal_router.py`).

Exposes `handle_bank_request(method, path, body, headers)` returning
`(status_code, content_type, body_bytes_or_str_or_dict)` or `None` when unmatched.

Routes served:
  - GET  /bank                     Live Capital Bank dashboard + Aave V3 APY + 5 Hosted OSS + 80+ offers
  - GET  /bank/hosted              Live Hosted Monetization Proxy catalog (top 5 MIT/Apache repos)
  - GET  /bank/hosted/<slug>       Interactive hosted OSS runner console + free 1-call demo + x402/Creem unlock
  - POST /bank/hosted/<slug>       Live JSON capability execution (1 free demo/day -> HTTP 402 x402/Creem)
  - GET  /api/bank/hosted          JSON catalog of all 5 live hosted OSS capabilities + live escrow balances
  - GET  /api/bank/hosted/<slug>   Single hosted capability schema + live escrow balance JSON
  - POST /api/bank/hosted/<slug>/invoke  Live JSON capability invocation (alias POST /api/bank/hosted/<slug>)
  - GET  /bank/claim/<slug>        Personalized Reverse-Funded Claim page per GitHub repo (with live escrow readout)
  - POST /bank/onboard             SQLite WAL exact-Fraction 10,000-bps onboarding API (alias /api/bank/onboard)
  - POST /bank/sweep               SQLite WAL exact-Fraction 10,000-bps revenue sweep API (alias /api/bank/sweep)
  - POST /bank/checkout            Server-side live Creem checkout creator (alias /api/bank/checkout)
  - POST /bank/webhook/creem       HMAC-SHA256 verified Creem settlement webhook (alias /api/bank/webhook/creem)
  - GET  /api/bank/status          Live bank float, Aave V3 Base APY, hosted escrow stats & pool telemetry JSON
  - GET  /api/bank/offers          Underwritten 80+ high-star offers + top-level bank_royalty_schedule JSON
  - GET  /api/bank/offer/<slug>    Single repo underwritten claim JSON
  - GET  /api/bank/ledger          Recent SHA-256 hash-chained ledger entries JSON
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import hmac
import html as html_lib
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
from typing import Any, Dict, List, Mapping, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlsplit

ENGINE_DIR = Path(__file__).resolve().parent
CARD_ROOT = ENGINE_DIR.parent.parent
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from net_pipe import fetch_json_with_receipt
from hosted_oss_proxy import (
    HOSTED_OSS_BY_SLUG,
    build_hosted_catalog,
    ensure_hosted_oss_escrow_accounts,
    get_hosted_account_escrow_state,
    invoke_hosted_oss_capability,
)
from sandbox_underwriter import (
    BANK_ROYALTY_SCHEDULE,
    DEFAULT_UNDERWRITTEN_PATH,
    PUBLIC_BASE_URL,
    load_underwritten_candidates,
)
from sovereign_yield_float import (
    AAVE_V3_BASE_POOL,
    BASE_USDC_CONTRACT,
    TREASURY_WALLET,
    query_live_base_aave_float_yield,
)

DEFAULT_BANK_DB = CARD_ROOT / "state" / "agent_capital_bank.sqlite3"
DEFAULT_SNAPSHOT_PATH = CARD_ROOT / "state" / "apex_snapshot.json"
GENESIS_HASH = hashlib.sha256(b"ZERO_BOX_AGENT_CAPITAL_BANK_V1").hexdigest()

CREEM_DIRECT_API_BASE = os.environ.get("CREEM_DIRECT_API_BASE", "https://api.creem.io").rstrip("/")
CREEM_CHECKOUT_ENDPOINT = os.environ.get(
    "BAZAAR_CREEM_CHECKOUT_URL",
    "https://bazaar.fastmesh.dev/api/wallet/creem/checkout",
)
# Dedicated Zero-Box 100% ONE-TIME Creem product IDs (verified live; zero recurring SKUs)
CREEM_PRODUCT_IDS: Dict[int, str] = {
    9: "prod_3665NE2okUH6rkDTn0mUTH",
    19: "prod_6QBeW1OKpeivBZbpHYfu7A",
    49: "prod_18PoBnr4jLzalZV9gFe3RX",
    249: "prod_7lWpJvc8UV6lsD9F2d54Ep",
    1495: "prod_6B8Zr9xwGi9FuVs2cXtUXp",
    2500: "prod_3NDlmm6XuWvgrSF8TeJLJz",
    4950: "prod_120wg1X9G82DgGdGs4oZ38",
}
ALLOWED_CREEM_AMOUNTS = tuple(sorted(CREEM_PRODUCT_IDS.keys()))

_AAVE_CACHE: Dict[str, Any] = {"ts": 0.0, "data": None}
_AAVE_CACHE_TTL_S = 300.0

BIG_TECH_EXCLUDED_OWNERS = frozenset(
    {
        "microsoft",
        "github",
        "awslabs",
        "aws",
        "googleapis",
        "google",
        "openai",
        "anthropics",
        "anthropic",
        "meta",
        "facebook",
        "facebookresearch",
        "getsentry",
        "modelcontextprotocol",
        "langchain-ai",
        "cloudflare",
        "vercel",
        "stripe",
        "apple",
        "amazon",
    }
)


def _filter_independent_offers_doc(offers_doc: Dict[str, Any]) -> Dict[str, Any]:
    raw_offers = list(offers_doc.get("offers") or [])
    filtered = []
    for off in raw_offers:
        owner = str(off.get("owner_login") or "").strip().lower()
        if not owner:
            repo = str(off.get("repo") or "").strip().lower()
            owner = repo.split("/", 1)[0] if "/" in repo else ""
        if owner in BIG_TECH_EXCLUDED_OWNERS:
            continue
        filtered.append(off)
    out = dict(offers_doc)
    out["offers"] = filtered
    out["candidates_count"] = len(filtered)
    out["total_preapproved_credit_usd"] = sum(int(o.get("preapproved_advance_usd") or 0) for o in filtered)
    return out

BANK_CSS = (
    ":root{--bg:#FBFBF8;--surf:#F3F3EF;--surf2:#FFFFFF;--ink:#10110F;--mut:#5C5E58;--acc:#118453;--acc2:#0C633E;--bd:#E2E2DC;--warn:#9A6700}"
    "*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:system-ui,-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;line-height:1.55}"
    ".wrap{max-width:1080px;margin:0 auto;padding:28px 20px 64px}"
    "nav{display:flex;gap:18px;flex-wrap:wrap;align-items:center;padding-bottom:16px;border-bottom:1px solid var(--bd);font-size:14px}"
    "nav a{color:var(--ink);text-decoration:none;font-weight:600}nav a:hover{color:var(--acc)}"
    ".brand{font-weight:700;color:var(--acc);margin-right:auto}"
    "h1{font-size:30px;letter-spacing:-0.02em;margin:22px 0 8px}h2{font-size:20px;margin:30px 0 12px}h3{font-size:16px;margin:0 0 8px}"
    ".lead{color:var(--mut);font-size:15px;max-width:780px;margin:0 0 20px}"
    ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px;margin:16px 0}"
    ".grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px;margin:16px 0}"
    ".card{background:var(--surf);border:1px solid var(--bd);border-radius:10px;padding:16px}"
    ".card-w{background:var(--surf2);border:1px solid var(--bd);border-radius:10px;padding:18px}"
    ".kpi{font-size:26px;font-weight:700;letter-spacing:-0.02em;margin:4px 0}"
    ".tag{display:inline-block;font-size:11px;color:var(--acc);font-weight:700;text-transform:uppercase;letter-spacing:.05em}"
    ".pill{display:inline-block;font-size:11px;padding:2px 8px;border-radius:999px;background:#E6F4EC;color:var(--acc2);font-weight:600}"
    ".pill-m{display:inline-block;font-size:11px;padding:2px 8px;border-radius:999px;background:#EAEAE4;color:var(--mut);font-weight:600}"
    ".btn{display:inline-block;background:var(--acc);color:#fff;border:none;padding:10px 16px;border-radius:8px;text-decoration:none;font-weight:600;font-size:14px;cursor:pointer}"
    ".btn:hover{background:var(--acc2)}.btn-o{background:transparent;color:var(--ink);border:1px solid var(--bd)}"
    ".btn-o:hover{border-color:var(--acc);color:var(--acc)}"
    ".mut{color:var(--mut);font-size:13px}code{background:var(--surf);padding:2px 6px;border-radius:4px;font-size:12px;word-break:break-all}"
    "table{width:100%;border-collapse:collapse;margin-top:10px;font-size:13px}"
    "th,td{text-align:left;padding:10px 8px;border-bottom:1px solid var(--bd);vertical-align:top}"
    "th{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--mut)}"
    "input,select{width:100%;padding:8px 10px;border:1px solid var(--bd);border-radius:6px;background:#fff;color:var(--ink);font-size:14px;margin-top:4px}"
    "label{display:block;font-size:12px;font-weight:600;color:var(--mut);margin-top:10px}"
    ".row{display:flex;gap:10px;flex-wrap:wrap;align-items:center}"
    ".out{margin-top:12px;padding:12px;background:var(--surf);border:1px solid var(--bd);border-radius:8px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;white-space:pre-wrap;overflow:auto;max-height:260px}"
    ".bar{height:10px;border-radius:6px;background:#E2E2DC;overflow:hidden;display:flex;margin:10px 0}"
    ".bar-r{background:#10110F}.bar-t{background:#118453}.bar-c{background:#66B892}"
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _canon_sha256(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _init_bank_db(db_path: Path) -> sqlite3.Connection:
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


def _append_ledger_entry(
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
    ts = _utc_now()
    body = {
        "agent_id": agent_id,
        "action": action,
        "gross_micros": int(gross_micros),
        "repay_micros": int(repay_micros),
        "treasury_micros": int(treasury_micros),
        "creator_micros": int(creator_micros),
        "prev_sha256": prev,
        "ts": ts,
    }
    digest = _canon_sha256(body)
    conn.execute(
        """
        INSERT INTO bank_ledger
        (agent_id, action, gross_micros, repay_micros, treasury_micros, creator_micros, prev_sha256, entry_sha256, created_at_utc)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            agent_id,
            action,
            int(gross_micros),
            int(repay_micros),
            int(treasury_micros),
            int(creator_micros),
            prev,
            digest,
            ts,
        ),
    )
    return digest


def compute_waterfall_exact(
    gross_micros: int,
    advance_balance_micros: int,
    royalty_bps: int,
) -> Dict[str, Any]:
    """Exact integer micro-USD 10,000-bps advance paydown + permanent royalty split using `fractions.Fraction`."""
    gross = int(gross_micros)
    adv_bal = max(0, int(advance_balance_micros))
    bps = int(royalty_bps)
    if gross <= 0:
        raise ValueError("gross_micros must be positive")
    if bps not in (3000, 5000):
        raise ValueError("royalty_bps must be 3000 (hosted) or 5000 (funded)")

    repay = min(gross, adv_bal)
    distributable = gross - repay
    exact_treas = Fraction(distributable * bps, 10_000)
    treas_cut = exact_treas.numerator // exact_treas.denominator
    creat_cut = distributable - treas_cut
    assert repay + treas_cut + creat_cut == gross

    return {
        "gross_micros": gross,
        "advance_repaid_micros": repay,
        "remaining_advance_micros": adv_bal - repay,
        "distributable_micros": distributable,
        "royalty_bps": bps,
        "royalty_fraction": f"{bps}/10000",
        "treasury_royalty_micros": treas_cut,
        "creator_net_micros": creat_cut,
        "conservation_ok": (repay + treas_cut + creat_cut == gross),
    }


def onboard_agent_account(
    *,
    agent_id: str,
    repo_or_endpoint: str,
    sandbox_pass: bool,
    fake_200_rate: float = 0.0,
    micro_test_roas: float = 0.0,
    deterministic_arb_edge: bool = False,
    requested_advance_micros: int = 0,
    max_advance_cap_micros: int = 50_000_000_000,
    claimed: bool = True,
    db_path: Path = DEFAULT_BANK_DB,
) -> Dict[str, Any]:
    """Onboard an external GitHub repo/agent with strict underwriting gate & immutable SHA-256 ledger entry."""
    aid = str(agent_id or "").strip()
    repo = str(repo_or_endpoint or "").strip()
    if not aid or not repo:
        return {"ok": False, "reason": "INVALID_REQUEST: agent_id and repo_or_endpoint are required"}
    if not sandbox_pass or float(fake_200_rate) > 0.0:
        return {"ok": False, "reason": "UNDERWRITING_REJECTED: failed sandbox verification or non-zero fake-200 rate"}

    req_adv = max(0, int(requested_advance_micros))
    funded_eligible = (float(micro_test_roas) >= 1.5) or bool(deterministic_arb_edge)
    # Self-serve onboarding always activates 70% creator / 30% infra hosted escrow ($0 debt).
    # Capital-funded 50/50 advances are only disbursed after verified live hosted revenue clears.
    approved_advance = 0
    if req_adv > 0 and funded_eligible and int(max_advance_cap_micros) > 0 and os.environ.get("ALLOW_SELF_SERVE_ADVANCE", "") == "1":
        approved_advance = min(req_adv, max(0, int(max_advance_cap_micros)))

    tier = "capital_funded_50_50" if approved_advance > 0 else "CLAIMED_HOSTED_70_30"
    royalty_bps = 5000 if tier == "capital_funded_50_50" else 3000

    with closing(_init_bank_db(db_path)) as conn:
        now = _utc_now()
        conn.execute(
            """
            INSERT INTO agent_accounts
            (agent_id, repo_or_endpoint, tier, royalty_bps, advance_principal_micros,
             advance_balance_micros, treasury_royalty_micros, creator_claimable_micros,
             gross_cleared_micros, claimed, created_at_utc, updated_at_utc)
            VALUES (?, ?, ?, ?, ?, ?, 0, 0, 0, ?, ?, ?)
            ON CONFLICT(agent_id) DO UPDATE SET
                repo_or_endpoint=excluded.repo_or_endpoint,
                tier=excluded.tier,
                royalty_bps=excluded.royalty_bps,
                advance_principal_micros=MAX(agent_accounts.advance_principal_micros, excluded.advance_principal_micros),
                advance_balance_micros=CASE
                    WHEN agent_accounts.advance_principal_micros = 0 THEN excluded.advance_balance_micros
                    ELSE agent_accounts.advance_balance_micros
                END,
                claimed=MAX(agent_accounts.claimed, excluded.claimed),
                updated_at_utc=excluded.updated_at_utc
            """,
            (aid, repo, tier, royalty_bps, approved_advance, approved_advance, 1 if claimed else 0, now, now),
        )
        entry_sha = _append_ledger_entry(
            conn,
            agent_id=aid,
            action="ONBOARD_ADVANCE" if approved_advance > 0 else "ONBOARD_HOSTED",
            gross_micros=approved_advance,
            repay_micros=0,
            treasury_micros=0,
            creator_micros=0,
        )
        conn.commit()

    return {
        "ok": True,
        "agent_id": aid,
        "repo_or_endpoint": repo,
        "tier": tier,
        "royalty_bps": royalty_bps,
        "approved_advance_micros": approved_advance,
        "approved_advance_usd": round(approved_advance / 1e6, 2),
        "entry_sha256": entry_sha,
    }


def sweep_agent_revenue(
    *,
    agent_id: str,
    gross_micros: int,
    db_path: Path = DEFAULT_BANK_DB,
) -> Dict[str, Any]:
    """Execute immutable exact-Fraction 10,000-bps revenue sweep in SQLite WAL."""
    aid = str(agent_id or "").strip()
    gross = int(gross_micros)
    if not aid:
        raise ValueError("agent_id is required")
    if gross <= 0:
        raise ValueError("gross_micros must be positive")

    with closing(_init_bank_db(db_path)) as conn:
        row = conn.execute(
            """
            SELECT royalty_bps, advance_balance_micros, treasury_royalty_micros,
                   creator_claimable_micros, gross_cleared_micros
            FROM agent_accounts WHERE agent_id = ?
            """,
            (aid,),
        ).fetchone()
        if not row:
            raise KeyError(f"Unknown agent_id: {aid}")
        royalty_bps, adv_bal, treas_m, creat_m, gross_tot = row

        split = compute_waterfall_exact(gross, int(adv_bal), int(royalty_bps))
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
            (
                split["remaining_advance_micros"],
                int(treas_m) + split["treasury_royalty_micros"],
                int(creat_m) + split["creator_net_micros"],
                int(gross_tot) + gross,
                _utc_now(),
                aid,
            ),
        )
        entry_sha = _append_ledger_entry(
            conn,
            agent_id=aid,
            action="REVENUE_SWEEP",
            gross_micros=gross,
            repay_micros=split["advance_repaid_micros"],
            treasury_micros=split["treasury_royalty_micros"],
            creator_micros=split["creator_net_micros"],
        )
        conn.commit()

    return {
        "ok": True,
        "agent_id": aid,
        **split,
        "entry_sha256": entry_sha,
    }


def summarize_bank_accounts(db_path: Path = DEFAULT_BANK_DB) -> Dict[str, Any]:
    with closing(_init_bank_db(db_path)) as conn:
        row = conn.execute(
            """
            SELECT COUNT(*),
                   COALESCE(SUM(advance_principal_micros), 0),
                   COALESCE(SUM(advance_balance_micros), 0),
                   COALESCE(SUM(treasury_royalty_micros), 0),
                   COALESCE(SUM(creator_claimable_micros), 0),
                   COALESCE(SUM(gross_cleared_micros), 0)
            FROM agent_accounts
            """
        ).fetchone()
        cnt, adv_prin, adv_out, treas_m, creat_m, gross_m = row
        ledger_cnt = int(conn.execute("SELECT COUNT(*) FROM bank_ledger").fetchone()[0])
    return {
        "accounts_count": int(cnt),
        "ledger_entries_count": ledger_cnt,
        "total_advances_issued_usd": round(int(adv_prin) / 1e6, 6),
        "outstanding_advances_usd": round(int(adv_out) / 1e6, 6),
        "treasury_royalties_usd": round(int(treas_m) / 1e6, 6),
        "unclaimed_creator_float_usd": round(int(creat_m) / 1e6, 6),
        "total_gross_cleared_usd": round(int(gross_m) / 1e6, 6),
    }


def read_recent_ledger(db_path: Path = DEFAULT_BANK_DB, limit: int = 25) -> List[Dict[str, Any]]:
    with closing(_init_bank_db(db_path)) as conn:
        rows = conn.execute(
            """
            SELECT seq, agent_id, action, gross_micros, repay_micros,
                   treasury_micros, creator_micros, prev_sha256, entry_sha256, created_at_utc
            FROM bank_ledger ORDER BY seq DESC LIMIT ?
            """,
            (max(1, min(200, int(limit))),),
        ).fetchall()
    return [
        {
            "seq": int(r[0]),
            "agent_id": str(r[1]),
            "action": str(r[2]),
            "gross_micros": int(r[3]),
            "repay_micros": int(r[4]),
            "treasury_micros": int(r[5]),
            "creator_micros": int(r[6]),
            "prev_sha256": str(r[7]),
            "entry_sha256": str(r[8]),
            "created_at_utc": str(r[9]),
        }
        for r in rows
    ]


def _resolve_bazaar_buyer_key_in_memory() -> str:
    env_tok = os.environ.get("BAZAAR_BUYER_KEY", "").strip()
    if env_tok:
        return env_tok
    for p in (Path("/etc/fastmesh/bazaar_buyer_key"), Path.home() / ".causal-store-v2" / "buyer_key"):
        try:
            if p.is_file():
                val = p.read_text(encoding="utf-8").strip()
                if val:
                    return val
        except OSError:
            continue
    return ""


def _resolve_creem_api_key_in_memory() -> str:
    env_key = os.environ.get("CREEM_API_KEY", "").strip()
    if env_key:
        return env_key
    for env_file in (
        Path("/etc/fastmesh/zerobox_creem_live.env"),
        Path("/etc/fastmesh/.env"),
        Path.home() / ".causal-store-v2" / "creem_bazaar_live.env",
    ):
        if env_file.is_file():
            try:
                for ln in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
                    if ln.strip().startswith("CREEM_API_KEY="):
                        return ln.split("=", 1)[1].strip().strip('"').strip("'")
            except OSError:
                continue
    return ""


def _resolve_creem_webhook_secret_in_memory() -> str:
    env_sec = os.environ.get("CREEM_WEBHOOK_SECRET", "").strip()
    if env_sec:
        return env_sec
    env_file = Path("/etc/fastmesh/.env")
    if env_file.is_file():
        try:
            for ln in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
                if ln.startswith("CREEM_WEBHOOK_SECRET="):
                    return ln.split("=", 1)[1].strip().strip('"').strip("'")
        except OSError:
            pass
    return ""


def verify_creem_signature(raw_body: bytes, signature_header: str, secret: Optional[str] = None) -> bool:
    sec = (secret if secret is not None else _resolve_creem_webhook_secret_in_memory()).strip()
    sig = (signature_header or "").strip().lower()
    if not sec or not sig:
        return False
    expected = hmac.new(sec.encode("utf-8"), raw_body, hashlib.sha256).hexdigest().lower()
    return hmac.compare_digest(expected, sig)


def create_live_creem_checkout(
    *,
    amount_usd: int,
    slug: str = "",
    tier: str = "hosted_escrow_70_30",
    public_base_url: str = PUBLIC_BASE_URL,
) -> Dict[str, Any]:
    """Create a real live Creem checkout session server-side (never exposing bearer tokens to browser)."""
    amt = int(amount_usd)
    if amt not in CREEM_PRODUCT_IDS:
        # Snap to nearest supported Creem product tier if custom value provided within [$5..$10000]
        if not (5 <= amt <= 10_000):
            return {"ok": False, "error": f"Unsupported amount_usd={amt}; allowed tiers: {ALLOWED_CREEM_AMOUNTS}"}
    safe_slug = "".join(ch for ch in (slug or "") if ch.isalnum() or ch in ("_", "-"))[:96]
    base_url = public_base_url.rstrip("/")
    claim_path = f"/bank/hosted/{safe_slug}" if safe_slug else "/bank/hosted"
    success_url = f"{base_url}{claim_path}?checkout=success&tier={tier}&amount={amt}"
    cancel_url = f"{base_url}{claim_path}?checkout=cancelled"

    snap_amt = amt if amt in CREEM_PRODUCT_IDS else min(CREEM_PRODUCT_IDS.keys(), key=lambda k: abs(k - amt))
    prod_id = CREEM_PRODUCT_IDS[snap_amt]
    api_err = ""

    creem_key = _resolve_creem_api_key_in_memory()
    if creem_key:
        try:
            req_id = f"bank_{safe_slug[:18] or 'api'}_{int(time.time())}"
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
                    "request_id": req_id,
                    "success_url": success_url,
                    "metadata": {
                        "slug": safe_slug or "bank-hosted",
                        "tier": tier,
                        "amount_usd": str(snap_amt),
                        "billing_type": "onetime",
                    },
                },
                timeout_s=20,
            )
            data = rec["json"] if isinstance(rec["json"], dict) else {}
            live_url = str(data.get("checkout_url") or "").strip()
            if live_url.startswith("https://"):
                return {
                    "ok": True,
                    "provider": "creem",
                    "mode": str(data.get("mode") or "live"),
                    "billing_type": "onetime",
                    "session_source": "creem_direct_onetime_api",
                    "checkout_url": live_url,
                    "checkout_id": str(data.get("id") or ""),
                    "product_id": prod_id,
                    "amount_usd": snap_amt,
                    "amount_micros": snap_amt * 1_000_000,
                    "slug": safe_slug or None,
                    "tier": tier,
                    "base_usdc_rail": {
                        "chain_id": 8453,
                        "network": "eip155:8453",
                        "usdc_contract": BASE_USDC_CONTRACT,
                        "pay_to": TREASURY_WALLET,
                        "memo": f"hosted:{safe_slug or 'bank'}",
                    },
                }
            api_err = str(data.get("message") or data.get("error") or "creem_direct_checkout_missing")
        except Exception as exc:
            api_err = str(exc)[:180]
    else:
        api_err = "creem_api_key_unavailable"

    # Verified live one-time Creem hosted product link when direct API key is unavailable
    return {
        "ok": True,
        "provider": "creem",
        "mode": "live_product_link",
        "billing_type": "onetime",
        "session_source": "creem_onetime_product_url",
        "checkout_url": f"https://www.creem.io/product/{prod_id}",
        "product_id": prod_id,
        "amount_usd": snap_amt,
        "note": api_err,
        "slug": safe_slug or None,
        "tier": tier,
        "base_usdc_rail": {
            "chain_id": 8453,
            "network": "eip155:8453",
            "usdc_contract": BASE_USDC_CONTRACT,
            "pay_to": TREASURY_WALLET,
            "memo": f"hosted:{safe_slug or 'bank'}",
        },
    }


def _get_live_aave_telemetry(
    *,
    pooled_float_usd: float,
    snapshot_path: Path = DEFAULT_SNAPSHOT_PATH,
    allow_live_rpc: bool = True,
) -> Dict[str, Any]:
    now = time.time()
    cached = _AAVE_CACHE.get("data")
    if isinstance(cached, dict) and (now - float(_AAVE_CACHE.get("ts") or 0.0)) < _AAVE_CACHE_TTL_S:
        return cached

    # Check fresh daemon snapshot first to avoid blocking HTTP renders
    if snapshot_path.is_file():
        try:
            snap = json.loads(snapshot_path.read_text(encoding="utf-8"))
            aave = ((snap.get("agent_capital_bank") or {}).get("aave_v3_base_float") or {})
            if aave.get("ok") and aave.get("supply_apy_pct") is not None:
                _AAVE_CACHE["ts"] = now
                _AAVE_CACHE["data"] = aave
                return aave
        except (OSError, ValueError):
            pass

    if allow_live_rpc:
        try:
            live = query_live_base_aave_float_yield(pooled_float_usd=pooled_float_usd)
            _AAVE_CACHE["ts"] = now
            _AAVE_CACHE["data"] = live
            return live
        except Exception as exc:
            return {
                "ok": False,
                "protocol": "Aave V3 Base Mainnet",
                "pool_address": AAVE_V3_BASE_POOL,
                "asset_address": BASE_USDC_CONTRACT,
                "wallet": TREASURY_WALLET,
                "supply_apy_pct": None,
                "supply_apr_pct": None,
                "onchain_wallet_usdc": None,
                "error": str(exc)[:180],
            }

    return {
        "ok": False,
        "protocol": "Aave V3 Base Mainnet",
        "pool_address": AAVE_V3_BASE_POOL,
        "asset_address": BASE_USDC_CONTRACT,
        "wallet": TREASURY_WALLET,
        "supply_apy_pct": None,
        "supply_apr_pct": None,
        "onchain_wallet_usdc": None,
    }


def _parse_request_json(body: Any) -> Dict[str, Any]:
    if body is None:
        return {}
    if isinstance(body, Mapping):
        return dict(body)
    if isinstance(body, (bytes, bytearray)):
        raw = bytes(body).decode("utf-8", errors="replace").strip()
    else:
        raw = str(body).strip()
    if not raw:
        return {}
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("JSON body must be an object")
    return parsed


def _raw_body_bytes(body: Any) -> bytes:
    if body is None:
        return b""
    if isinstance(body, (bytes, bytearray)):
        return bytes(body)
    if isinstance(body, str):
        return body.encode("utf-8")
    return json.dumps(body, separators=(",", ":")).encode("utf-8")


def _html_shell(title: str, content_html: str) -> str:
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html_lib.escape(title)}</title><style>{BANK_CSS}</style></head><body>"
        "<div class='wrap'><nav>"
        "<a class='brand' href='/'>Zero-Box Sovereign Apex</a>"
        "<a href='/bank'>Capital Bank</a>"
        "<a href='/bank/hosted'>Live Hosted OSS (5)</a>"
        "<a href='/app/whale-copy-radar'>Whale Radar</a>"
        "<a href='/factoring'>Factoring</a>"
        "<a href='/governor'>Governor</a>"
        "<a href='/precog'>Precog</a>"
        "<a href='/api/bank/offers'>Offers JSON</a>"
        "</nav>"
        f"{content_html}"
        "<p class='mut' style='margin-top:44px;border-top:1px solid var(--bd);padding-top:16px'>"
        "Planetary Agent Capital &amp; Royalty Bank · Exact-Fraction 10,000-bps Clearing · "
        "<a href='/terms' style='color:var(--mut)'>Terms</a> · "
        "<a href='/privacy' style='color:var(--mut)'>Privacy</a> · "
        "<a href='/refund' style='color:var(--mut)'>Refunds</a> · "
        "Support: <a href='mailto:register-anything-pjrpjr@agentmail.to' style='color:var(--mut)'>register-anything-pjrpjr@agentmail.to</a>"
        "</p></div></body></html>\n"
    )


def _render_hosted_catalog_html(hosted_catalog: Dict[str, Any]) -> str:
    services = hosted_catalog.get("services") or []
    cards: List[str] = []
    for svc in services:
        slug = str(svc.get("slug") or "")
        repo = str(svc.get("repo") or "")
        lic = str(svc.get("license") or "MIT")
        price_usd = float(svc.get("price_usd") or 0.0)
        escrow_usd = float(svc.get("creator_escrowed_usd") or 0.0)
        demo_cnt = int(svc.get("demo_calls_served") or 0)
        paid_cnt = int(svc.get("paid_calls_served") or 0)
        card_id = svc.get("bazaar_card_id")
        bazaar_badge = (
            f" <span class='pill'>Bazaar: {html_lib.escape(str(card_id))}</span>"
            if card_id
            else ""
        )
        cards.append(
            "<div class='card-w'>"
            f"<div class='row' style='justify-content:space-between'>"
            f"<span class='tag'>{html_lib.escape(str(svc.get('category') or 'hosted-oss'))}</span>"
            f"<span class='pill'>{html_lib.escape(lic)}</span></div>"
            f"<h3 style='margin-top:8px'>{html_lib.escape(str(svc.get('capability_name') or repo))}</h3>"
            f"<div class='mut'>Upstream: <a href='{html_lib.escape(str(svc.get('repo_url') or '#'))}' target='_blank' rel='noopener' style='color:var(--acc)'>{html_lib.escape(repo)}</a>"
            f" ({int(svc.get('stars') or 0):,} stars)</div>"
            f"<p class='mut' style='margin:8px 0'>{html_lib.escape(str(svc.get('summary') or ''))}</p>"
            f"<div class='mut'>Price: <strong>${price_usd:.3f}/call</strong> (1 free live demo/day) · "
            f"Escrow: <strong>{html_lib.escape(str(svc.get('escrow_status') or 'ESCROW_HOSTED_UNCLAIMED'))}</strong> "
            f"(70% Creator / 30% Bank)<br>"
            f"Creator Escrowed Balance: <strong>${escrow_usd:,.4f}</strong> · "
            f"Calls Served: {demo_cnt} demo / {paid_cnt} paid{bazaar_badge}</div>"
            f"<div class='row' style='margin-top:12px'>"
            f"<a class='btn' href='/bank/hosted/{html_lib.escape(slug)}'>Open Live API &amp; Demo</a>"
            f"<a class='btn btn-o' href='/bank/claim/{html_lib.escape(slug)}'>Maintainer Claim (70%)</a>"
            "</div></div>"
        )
    body = (
        "<span class='tag'>Engine 4D · Reverse-Funded Live Hosted Monetization Proxy</span>"
        "<h1>Live Hosted MIT / Apache-2.0 OSS Capabilities</h1>"
        "<p class='lead'>Zero empty forms: we host and monetize real callable APIs derived from top unmonetized "
        "MIT &amp; Apache-2.0 open-source repos with prominent upstream attribution, 1 free live demo call/day, "
        "Base Mainnet USDC (x402) + Creem pay-per-call rails, and <strong>70% net revenue escrowed automatically</strong> "
        "for the upstream maintainer in <code>agent_capital_bank.sqlite3</code>.</p>"
        f"<div class='grid2'>{''.join(cards)}</div>"
    )
    return _html_shell("Live Hosted OSS Capabilities — Agent Capital Bank", body)


def _render_hosted_service_html(svc: Dict[str, Any]) -> str:
    slug = str(svc.get("slug") or "")
    repo = str(svc.get("repo") or "")
    lic = str(svc.get("license") or "MIT")
    repo_url = str(svc.get("repo_url") or "#")
    price_usd = float(svc.get("price_usd") or 0.0)
    price_micros = int(svc.get("price_micros") or 0)
    escrow_usd = float(svc.get("creator_escrowed_usd") or 0.0)
    sample_json = json.dumps(svc.get("sample_input") or {}, indent=2)
    card_id = svc.get("bazaar_card_id")
    bazaar_block = (
        f"<div class='card' style='margin-top:12px'><span class='pill'>Curated Causal Bazaar Card</span> "
        f"<strong><code>{html_lib.escape(str(card_id))}</code></strong>"
        f"<div class='mut' style='margin-top:4px'>Paid x402 MCP endpoint: "
        f"<code>{html_lib.escape(str(svc.get('bazaar_mcp_url') or ''))}</code></div></div>"
        if card_id
        else ""
    )
    body = (
        "<span class='tag'>Live Hosted OSS API · 70% Creator Escrow / 30% Bank Royalty</span>"
        f"<h1>{html_lib.escape(str(svc.get('capability_name') or repo))}</h1>"
        f"<p class='lead'>{html_lib.escape(str(svc.get('summary') or ''))}</p>"
        "<div class='card' style='border-left:4px solid var(--acc)'>"
        f"<strong>Upstream Open-Source Attribution ({html_lib.escape(lic)}):</strong> "
        f"<a href='{html_lib.escape(repo_url)}' target='_blank' rel='noopener' style='color:var(--acc)'>{html_lib.escape(repo)}</a> "
        f"by <strong>{html_lib.escape(str(svc.get('owner_login') or ''))}</strong> ({int(svc.get('stars') or 0):,} GitHub stars). "
        f"70% of settled hosted revenue is held in <code>{html_lib.escape(str(svc.get('escrow_status') or 'ESCROW_HOSTED_UNCLAIMED'))}</code> "
        f"until claimed at <a href='/bank/claim/{html_lib.escape(slug)}' style='color:var(--acc)'>/bank/claim/{html_lib.escape(slug)}</a>.</div>"
        "<div class='grid'>"
        f"<div class='card'><span class='tag'>Per-Call Price</span><div class='kpi'>${price_usd:.3f}</div>"
        f"<div class='mut'>{price_micros:,} micro-USD · 1 free live demo call/day</div></div>"
        f"<div class='card'><span class='tag'>Creator Escrow Share</span><div class='kpi'>{f'${escrow_usd:,.4f}' if escrow_usd > 0 else '70% Active'}</div>"
        f"<div class='mut'>Status: {html_lib.escape(str(svc.get('escrow_status') or 'ESCROW_HOSTED_UNCLAIMED'))} ($0 upfront claim)</div></div>"
        f"<div class='card'><span class='tag'>Live Usage Telemetry</span><div class='kpi'>{int(svc.get('demo_calls_served') or 0)} / {int(svc.get('paid_calls_served') or 0)}</div>"
        "<div class='mut'>Demo calls / Paid settled calls</div></div>"
        f"<div class='card'><span class='tag'>Creator Royalty Split</span><div class='kpi'>70% Creator</div>"
        f"<div class='mut'>30% managed hosting &amp; billing · $0 upfront · <a href='/bank/claim/{html_lib.escape(slug)}' style='color:var(--acc)'>Claim / Payout Info -&gt;</a></div></div>"
        "</div>"
        f"{bazaar_block}"
        "<div class='grid2'>"
        "<div class='card-w'><span class='tag'>Interactive Live Runner</span>"
        "<h2>Invoke Hosted API (Free 1-Call Demo)</h2>"
        f"<div class='mut'>POST <code>/bank/hosted/{html_lib.escape(slug)}</code> or <code>/api/bank/hosted/{html_lib.escape(slug)}/invoke</code></div>"
        f"<label>JSON Request Payload<textarea id='reqJson' rows='10' style='width:100%;font-family:ui-monospace,monospace;font-size:12px;padding:10px;border:1px solid var(--bd);border-radius:6px;margin-top:6px'>{html_lib.escape(sample_json)}</textarea></label>"
        "<div class='row' style='margin-top:12px'>"
        "<button class='btn' onclick='invokeHosted()'>Run Live Demo Call</button>"
        f"<a class='btn btn-o' href='/bank/claim/{html_lib.escape(slug)}'>Maintainer 1-Click Claim</a>"
        "</div><div id='runOut' class='out'>Click 'Run Live Demo Call' to invoke live backend computation.</div></div>"
        "<div class='card-w'><span class='tag'>Paid Settlement Rails (HTTP 402 x402 / Creem)</span>"
        "<h2>Unlimited Production Access</h2>"
        "<p class='mut'>After your 1 free daily demo call, paid calls settle immediately via Base Mainnet USDC (x402) or Creem unlock, "
        "automatically sweeping 70% into the upstream author's SQLite WAL escrow ledger.</p>"
        "<div class='card'><strong>Base Mainnet USDC (eip155:8453)</strong>"
        f"<div class='mut' style='margin-top:4px'>USDC: <code>{BASE_USDC_CONTRACT}</code><br>"
        f"Pay-To: <code>{TREASURY_WALLET}</code><br>"
        f"Amount: <code>{price_micros}</code> micro-USD (${price_usd:.4f})<br>"
        f"Header: <code>X-Base-Tx-Hash: 0x...</code> or <code>X-Payment-Proof: ...</code></div></div>"
        "<div class='row' style='margin-top:12px'>"
        f"<button class='btn' onclick='unlockCreem()'>Unlock API Credits ($9 Creem)</button>"
        "</div><div id='payOut' class='out'>Creem checkout session ready.</div></div>"
        "</div>"
        "<script>"
        f"const HOSTED_SLUG={json.dumps(slug)};"
        "async function invokeHosted(){"
        "const out=document.getElementById('runOut');out.textContent='Invoking live hosted capability...';"
        "try{const body=document.getElementById('reqJson').value;"
        "const r=await fetch('/api/bank/hosted/'+HOSTED_SLUG+'/invoke',{method:'POST',headers:{'Content-Type':'application/json'},body:body});"
        "out.textContent='HTTP '+r.status+'\\n'+JSON.stringify(await r.json(),null,2);"
        "}catch(e){out.textContent='Error: '+e;}"
        "}"
        "async function unlockCreem(){"
        "const out=document.getElementById('payOut');out.textContent='Creating live checkout session...';"
        "try{"
        "const r=await fetch('/api/bank/checkout',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({slug:HOSTED_SLUG,amount_usd:9,tier:'hosted_escrow_70_30'})});"
        "const d=await r.json();"
        "if(d&&d.ok&&d.checkout_url){"
        "out.innerHTML='Checkout ready — redirecting... <a class=\"btn\" style=\"margin-left:8px;padding:6px 12px;font-size:12px\" href=\"'+d.checkout_url+'\" target=\"_blank\" rel=\"noopener\">Open Checkout -&gt;</a>';"
        "window.location.href=d.checkout_url;"
        "}else{out.textContent='Unable to create checkout session: '+(d&&d.error?d.error:'please retry or email support');}"
        "}catch(e){out.textContent='Checkout error: '+e;}"
        "}"
        "</script>"
    )
    return _html_shell(f"Hosted API — {repo}", body)


def _render_bank_dashboard_html(
    offers_doc: Dict[str, Any],
    bank_summary: Dict[str, Any],
    aave: Dict[str, Any],
    hosted_catalog: Optional[Dict[str, Any]] = None,
) -> str:
    offers = offers_doc.get("offers") or []
    schedule = offers_doc.get("bank_royalty_schedule") or BANK_ROYALTY_SCHEDULE
    total_credit = int(offers_doc.get("total_preapproved_credit_usd") or sum(int(o.get("preapproved_advance_usd") or 0) for o in offers))
    apy_val = aave.get("supply_apy_pct")
    apy_display = f"{apy_val:.4f}% APY" if isinstance(apy_val, (int, float)) else "Live RPC Pending"
    apy_js = float(apy_val) if isinstance(apy_val, (int, float)) else 0.0
    wallet_usdc = aave.get("onchain_wallet_usdc")
    wallet_display = f"${wallet_usdc:,.2f} USDC" if isinstance(wallet_usdc, (int, float)) else "Live RPC Pending"

    rows_html: List[str] = []
    for off in offers:
        slug = str(off.get("slug") or "")
        repo = str(off.get("repo") or "")
        stars = int(off.get("stars") or 0)
        forks = int(off.get("forks") or 0)
        lang = str(off.get("language") or "Unknown")
        lic = str(off.get("license") or "MIT")
        score = off.get("underwriting_score", off.get("monetization_gap_score", 0))
        adv = int(off.get("preapproved_advance_usd") or 0)
        smoke = off.get("smoke_underwriting") or {}
        smoke_badge = (
            f"<span class='pill'>{html_lib.escape(str(smoke.get('status')))}</span>"
            if smoke.get("passed")
            else "<span class='pill-m'>Underwritten</span>"
        )
        rows_html.append(
            f"<tr data-q='{html_lib.escape((repo + ' ' + lang + ' ' + lic).lower())}'>"
            f"<td><strong><a href='/bank/claim/{html_lib.escape(slug)}' style='color:var(--ink)'>{html_lib.escape(repo)}</a></strong>"
            f"<div class='mut'>{html_lib.escape(str(off.get('description') or '')[:110])}</div></td>"
            f"<td>{html_lib.escape(lic)}<div class='mut'>{html_lib.escape(lang)}</div></td>"
            f"<td>{stars:,}<div class='mut'>{forks:,} forks</div></td>"
            f"<td>{score}<div>{smoke_badge}</div></td>"
            f"<td><strong>${adv:,}</strong></td>"
            f"<td><a class='btn' style='padding:6px 12px;font-size:12px' href='/bank/claim/{html_lib.escape(slug)}'>Claim Offer</a></td>"
            "</tr>"
        )
    if not rows_html:
        rows_html.append("<tr><td colspan='6' class='mut'>No underwritten candidates loaded yet. Run sandbox_underwriter.py.</td></tr>")

    hosted_services = (hosted_catalog or {}).get("services") or []
    hosted_cards_html: List[str] = []
    for svc in hosted_services:
        h_slug = str(svc.get("slug") or "")
        h_repo = str(svc.get("repo") or "")
        escrow_val = float(svc.get("creator_escrowed_usd") or 0.0)
        escrow_disp = f"Balance: <strong>${escrow_val:,.4f}</strong>" if escrow_val > 0 else "<strong>70% Creator Royalty Active</strong>"
        hosted_cards_html.append(
            "<div class='card'>"
            f"<span class='pill'>{html_lib.escape(str(svc.get('license') or 'MIT'))}</span> "
            f"<span class='mut'>${float(svc.get('price_usd') or 0.0):.3f}/call</span>"
            f"<h3 style='margin-top:8px'><a href='/bank/hosted/{html_lib.escape(h_slug)}' style='color:var(--ink)'>{html_lib.escape(h_repo)}</a></h3>"
            f"<div class='mut'>{html_lib.escape(str(svc.get('capability_name') or ''))}</div>"
            f"<div class='mut' style='margin-top:6px'>Escrow: <code>{html_lib.escape(str(svc.get('escrow_status') or 'ESCROW_HOSTED_UNCLAIMED'))}</code> · "
            f"{escrow_disp}</div>"
            f"<div class='row' style='margin-top:10px'>"
            f"<a class='btn' style='padding:6px 12px;font-size:12px' href='/bank/hosted/{html_lib.escape(h_slug)}'>Try Live API</a>"
            f"<a class='btn btn-o' style='padding:6px 12px;font-size:12px' href='/bank/claim/{html_lib.escape(h_slug)}'>Claim 70%</a>"
            "</div></div>"
        )
    hosted_section_html = (
        "<h2>Live Hosted MIT/Apache OSS Capabilities (Active 70% Creator Escrow)</h2>"
        "<p class='mut'>Live callable APIs running now with 1 free demo call/day, Base USDC x402 paywall, and automatic 70/30 escrow accounting in SQLite WAL. "
        "<a href='/bank/hosted' style='color:var(--acc)'>View full hosted proxy catalog -&gt;</a></p>"
        f"<div class='grid'>{''.join(hosted_cards_html)}</div>"
        if hosted_cards_html
        else ""
    )

    body = (
        "<span class='tag'>Engine 4 · Planetary Agent Capital &amp; Royalty Bank</span>"
        "<h1>Reverse-Funded Working Capital &amp; 10,000-bps Royalty Clearing</h1>"
        "<p class='lead'>We underwrite high-star open-source AI agents, trading bots, and MCP servers in advance, "
        "host live callable monetization proxies with 70% creator revenue escrowed automatically, attach instant "
        "Creem + Base Mainnet USDC checkout, and clear revenue through an immutable exact-Fraction waterfall.</p>"
        "<div class='grid'>"
        f"<div class='card'><span class='tag'>Base Mainnet Aave V3 Float</span><div class='kpi'>{html_lib.escape(apy_display)}</div>"
        f"<div class='mut'>Permissionless reserve pool <code>{AAVE_V3_BASE_POOL[:14]}...</code> · 0% platform lock-in</div></div>"
        f"<div class='card'><span class='tag'>Independent Pre-Underwritten Pool</span><div class='kpi'>${total_credit:,}</div>"
        f"<div class='mut'>{len(offers)} independent MIT/Apache repos (&ge;500 stars) · $0 upfront maintainer claim</div></div>"
        f"<div class='card'><span class='tag'>Creator Royalty Schedule</span><div class='kpi'>{int(schedule.get('creator_keep_hosted_pct', 70))}% Creator</div>"
        "<div class='mut'>70% Creator / 30% Managed Hosting · Optional 50/50 non-dilutive working-capital advance</div></div>"
        f"<div class='card'><span class='tag'>Hosted API &amp; Escrow Engine</span><div class='kpi'>{len(hosted_services)} Live APIs</div>"
        f"<div class='mut'>{bank_summary['accounts_count']} escrow accounts · SHA-256 hash-chained WAL ledger</div></div>"
        "</div>"
        f"{hosted_section_html}"
        "<div class='grid2'>"
        "<div class='card-w'><span class='tag'>Interactive Simulator</span>"
        "<h2>10,000-bps Advance &amp; Royalty Waterfall</h2>"
        "<label>Pre-Approved Capital Advance Drawn (USD)<input id='simAdv' type='number' min='0' max='50000' step='100' value='5000'></label>"
        "<label>Gross Settled Revenue Cleared (USD)<input id='simGross' type='number' min='100' max='500000' step='500' value='25000'></label>"
        "<label>Royalty Tier<select id='simTier'>"
        "<option value='5000' selected>Capital-Funded Tier — 5,000 bps (50% Treasury / 50% Creator)</option>"
        "<option value='3000'>Hosted Escrow Tier — 3,000 bps (30% Treasury / 70% Creator)</option>"
        "</select></label>"
        "<label>Escrow Float Days on Base Aave V3<input id='simDays' type='number' min='1' max='365' value='14'></label>"
        "<div class='bar'><div id='bRepay' class='bar-r' style='width:20%'></div><div id='bTreas' class='bar-t' style='width:40%'></div><div id='bCreat' class='bar-c' style='width:40%'></div></div>"
        "<div id='simOut' class='out'>Calculating exact micro-USD waterfall...</div></div>"
        "<div class='card-w'><span class='tag'>Direct API Clearing Console</span>"
        "<h2>Onboard Agent or Clear Revenue Sweep</h2>"
        "<label>Agent ID / Repo Slug<input id='obId' type='text' placeholder='owner__repo' value=''></label>"
        "<label>GitHub Repo or Live Endpoint<input id='obRepo' type='text' placeholder='https://github.com/owner/repo'></label>"
        "<div class='row'><div style='flex:1'><label>48h Micro-Test ROAS<input id='obRoas' type='number' step='0.1' value='1.8'></label></div>"
        "<div style='flex:1'><label>Requested Advance (USD)<input id='obAdv' type='number' step='100' value='1000'></label></div></div>"
        "<div class='row' style='margin-top:12px'>"
        "<button class='btn' onclick='runOnboard()'>POST /bank/onboard</button>"
        "<button class='btn btn-o' onclick='runSweep()'>POST /bank/sweep ($1,500)</button>"
        "</div><div id='apiOut' class='out'>Ready for live SQLite WAL clearing call.</div></div>"
        "</div>"
        "<h2>Verified Claimable Offers (&ge;500 Stars, MIT / Apache-2.0)</h2>"
        "<div class='row' style='margin-bottom:10px'><input id='offerSearch' type='search' placeholder='Filter by repo, language, or license...' oninput='filterOffers()' style='max-width:360px'></div>"
        "<div style='overflow-x:auto'><table><thead><tr>"
        "<th>Repository</th><th>License / Lang</th><th>Traction</th><th>Underwriting</th><th>Pre-Approved Line</th><th>Claim</th>"
        f"</tr></thead><tbody id='offerBody'>{''.join(rows_html)}</tbody></table></div>"
        "<script>"
        f"const LIVE_APY={apy_js};"
        "function updSim(){"
        "const advM=Math.max(0,Math.round((parseFloat(document.getElementById('simAdv').value)||0)*1e6));"
        "const grossM=Math.max(1000000,Math.round((parseFloat(document.getElementById('simGross').value)||0)*1e6));"
        "const bps=parseInt(document.getElementById('simTier').value,10)||5000;"
        "const days=Math.max(1,parseInt(document.getElementById('simDays').value,10)||14);"
        "const repayM=Math.min(grossM,advM);"
        "const distM=grossM-repayM;"
        "const treasM=Math.floor((distM*bps)/10000);"
        "const creatM=distM-treasM;"
        "const remAdvM=advM-repayM;"
        "const floatYield=((treasM+creatM)/1e6)*(LIVE_APY/100)*(days/365);"
        "document.getElementById('bRepay').style.width=(repayM/grossM*100).toFixed(1)+'%';"
        "document.getElementById('bTreas').style.width=(treasM/grossM*100).toFixed(1)+'%';"
        "document.getElementById('bCreat').style.width=(creatM/grossM*100).toFixed(1)+'%';"
        "document.getElementById('simOut').textContent="
        "'Step 1 · Advance Paydown (100%):  $'+(repayM/1e6).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2})+'\\n'+"
        "'Step 2 · Treasury Royalty ('+bps+' bps): $'+(treasM/1e6).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2})+'\\n'+"
        "'Step 3 · Creator Net Settlement:  $'+(creatM/1e6).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2})+'\\n'+"
        "'Remaining Advance Balance:        $'+(remAdvM/1e6).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2})+'\\n'+"
        "'Exact Micro-USD Conservation:     '+((repayM+treasM+creatM)===grossM?'VERIFIED (0 rounding leak)':'ERROR')+'\\n'+"
        "'Base Aave V3 Float Yield ('+days+'d @ '+LIVE_APY.toFixed(4)+'%): $'+floatYield.toFixed(4);"
        "}"
        "['simAdv','simGross','simTier','simDays'].forEach(id=>document.getElementById(id).addEventListener('input',updSim));"
        "updSim();"
        "function filterOffers(){"
        "const q=(document.getElementById('offerSearch').value||'').toLowerCase().trim();"
        "document.querySelectorAll('#offerBody tr').forEach(tr=>{const k=tr.getAttribute('data-q')||'';tr.style.display=!q||k.includes(q)?'':'none';});"
        "}"
        "async function runOnboard(){"
        "const aid=document.getElementById('obId').value.trim();const repo=document.getElementById('obRepo').value.trim();"
        "const roas=parseFloat(document.getElementById('obRoas').value)||0;const adv=Math.round((parseFloat(document.getElementById('obAdv').value)||0)*1e6);"
        "const r=await fetch('/bank/onboard',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({agent_id:aid,repo_or_endpoint:repo,sandbox_pass:true,fake_200_rate:0,micro_test_roas:roas,requested_advance_micros:adv})});"
        "document.getElementById('apiOut').textContent=JSON.stringify(await r.json(),null,2);"
        "}"
        "async function runSweep(){"
        "const aid=document.getElementById('obId').value.trim();"
        "const r=await fetch('/bank/sweep',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({agent_id:aid,gross_micros:1500000000})});"
        "document.getElementById('apiOut').textContent=JSON.stringify(await r.json(),null,2);"
        "}"
        "</script>"
    )
    return _html_shell("Planetary Agent Capital & Royalty Bank", body)


def _render_claim_page_html(
    offer: Dict[str, Any],
    schedule: Dict[str, Any],
    aave: Dict[str, Any],
    escrow_state: Optional[Dict[str, Any]] = None,
) -> str:
    repo = str(offer.get("repo") or "")
    slug = str(offer.get("slug") or "")
    html_url = str(offer.get("html_url") or "#")
    desc = str(offer.get("description") or "")
    stars = int(offer.get("stars") or 0)
    forks = int(offer.get("forks") or 0)
    lic = str(offer.get("license") or "MIT")
    lang = str(offer.get("language") or "Unknown")
    adv = int(offer.get("preapproved_advance_usd") or 0)
    score = offer.get("underwriting_score", offer.get("monetization_gap_score", 0))
    gap_score = offer.get("monetization_gap_score", score)
    fork_vel = offer.get("fork_velocity_ratio", 0.0)
    credit_per_star = offer.get("credit_per_star_usd", 0.0)
    smoke = offer.get("smoke_underwriting") or {}
    apy_val = aave.get("supply_apy_pct")
    apy_js = float(apy_val) if isinstance(apy_val, (int, float)) else 0.0
    apy_str = f"{apy_val:.4f}% APY" if isinstance(apy_val, (int, float)) else "Live RPC Pending"

    smoke_block = ""
    if smoke:
        manifests = ", ".join(smoke.get("manifest_files") or []) or "None detected"
        runtimes = ", ".join(smoke.get("detected_runtimes") or []) or "Generic"
        smoke_block = (
            "<div class='card' style='margin-top:14px'>"
            f"<span class='pill'>{html_lib.escape(str(smoke.get('status') or 'VERIFIED'))}</span> "
            f"<strong>Isolated Sandbox Smoke Receipt</strong>"
            f"<div class='mut' style='margin-top:6px'>Runtimes: <code>{html_lib.escape(runtimes)}</code> · "
            f"Manifests: <code>{html_lib.escape(manifests)}</code> · "
            f"Syntax Checks: {int(smoke.get('syntax_ok_files') or 0)}/{int(smoke.get('syntax_checked_files') or 0)} passed · "
            f"$0-Monetized Confirmed: <strong>{bool(smoke.get('zero_monetization_confirmed', True))}</strong><br>"
            f"SHA-256 Receipt: <code>{html_lib.escape(str(smoke.get('smoke_receipt_sha256') or ''))}</code></div></div>"
        )

    hosted_spec = HOSTED_OSS_BY_SLUG.get(slug.lower())
    hosted_banner = ""
    if hosted_spec or escrow_state:
        esc = escrow_state or {}
        esc_tier = str(esc.get("tier") or "ESCROW_HOSTED_UNCLAIMED")
        esc_usd = float(esc.get("creator_claimable_usd") or 0.0)
        demo_cnt = int(esc.get("demo_calls_served") or 0)
        paid_cnt = int(esc.get("paid_calls_served") or 0)
        card_id = (hosted_spec or {}).get("bazaar_card_id")
        card_note = f" · Causal Bazaar Card: <code>{html_lib.escape(str(card_id))}</code>" if card_id else ""
        hosted_link = (
            f"<a class='btn' style='padding:6px 12px;font-size:12px;margin-left:8px' href='/bank/hosted/{html_lib.escape(slug)}'>Open Live Hosted API -&gt;</a>"
            if hosted_spec
            else ""
        )
        hosted_banner = (
            "<div class='card' style='margin-top:14px;border-left:4px solid var(--acc)'>"
            f"<span class='pill'>{html_lib.escape(esc_tier)}</span> "
            f"<strong>Live Reverse-Funded Escrow Account Active (70% Creator / 30% Bank)</strong>{hosted_link}"
            f"<div class='mut' style='margin-top:6px'>Live Hosted Endpoint: <code>{html_lib.escape(PUBLIC_BASE_URL)}/bank/hosted/{html_lib.escape(slug)}</code> · "
            f"Escrowed Creator Balance: <strong>${esc_usd:,.4f} USD</strong> · "
            f"Live Invocations: {demo_cnt} demo / {paid_cnt} paid{card_note}</div></div>"
        )

    body = (
        "<span class='tag'>Reverse-Funded Acquisition Offer · Pre-Approved Credit Line</span>"
        f"<h1>{html_lib.escape(repo)}</h1>"
        f"<p class='lead'>{html_lib.escape(desc)} "
        f"(<a href='{html_lib.escape(html_url)}' target='_blank' rel='noopener' style='color:var(--acc)'>View on GitHub</a> · "
        f"{html_lib.escape(lic)} · {html_lib.escape(lang)})</p>"
        "<div class='grid'>"
        f"<div class='card'><span class='tag'>Live GitHub Traction</span><div class='kpi'>{stars:,} stars</div>"
        f"<div class='mut'>{forks:,} forks · fork velocity {fork_vel}</div></div>"
        f"<div class='card'><span class='tag'>Pre-Approved Capital Advance</span><div class='kpi'>${adv:,}</div>"
        f"<div class='mut'>${credit_per_star}/star · Underwriting score {score} (gap {gap_score})</div></div>"
        f"<div class='card'><span class='tag'>Permanent Royalty Terms</span><div class='kpi'>{int(schedule.get('hosted_royalty_pct', 30))}% / {int(schedule.get('funded_royalty_pct', 50))}%</div>"
        "<div class='mut'>30% Hosted Escrow · 50% Capital-Funded (100% principal repay first)</div></div>"
        f"<div class='card'><span class='tag'>Day-1 Float Yield</span><div class='kpi'>{html_lib.escape(apy_str)}</div>"
        "<div class='mut'>Aave V3 Base Mainnet USDC permissionless reserve</div></div>"
        "</div>"
        f"{hosted_banner}"
        f"{smoke_block}"
        "<div class='grid2'>"
        "<div class='card-w'><span class='tag'>Step 1 · $0 Upfront Maintainer Verification</span>"
        "<h2>Claim Your Repo &amp; 70% Creator Escrow (Free)</h2>"
        "<p class='mut'><strong>Zero upfront fees, zero equity, zero exclusivity.</strong> Open-source maintainers never pay to claim "
        "a repository, activate managed API hosting, or withdraw accumulated 70% creator royalties. Your MIT / Apache-2.0 license remains 100% yours.</p>"
        "<ul style='padding-left:18px;font-size:13px;color:var(--ink)'>"
        "<li><strong>Hosted Escrow Tier (default):</strong> We operate hosting, metering, and Card / USDC billing. You keep <strong>70%</strong> of net settled API revenue; we keep 30% for infra and billing.</li>"
        f"<li><strong>Optional Working-Capital Line (up to ${adv:,}):</strong> Non-dilutive advance recouped solely from settled API revenue (50/50 split until recouped) — no personal guarantee, no upfront deposit.</li>"
        "<li><strong>Instant Opt-Out:</strong> Prefer not to be hosted? Email support from your GitHub-linked address for immediate removal.</li>"
        "</ul>"
        "<div class='row' style='margin-top:14px'>"
        f"<a class='btn' href='mailto:register-anything-pjrpjr@agentmail.to?subject=Maintainer%20Claim%20-%20{html_lib.escape(repo)}&amp;body=GitHub%20Handle%3A%20%0ARepo%3A%20{html_lib.escape(repo)}%0APreferred%20Payout%20(Base%20USDC%20%2F%20PayPal%20%2F%20Wire)%3A%20'>Verify via Email ($0 Free)</a>"
        "<a class='btn btn-o' href='/refund'>Zero-Fee &amp; Removal Guarantee</a>"
        "</div></div>"
        "<div class='card-w'><span class='tag'>Step 2 · Instant On-Page Claim Registration</span>"
        "<h2>Register Maintainer Claim &amp; Payout Preference</h2>"
        f"<label>Repository Slug<input id='clId' type='text' value='{html_lib.escape(slug)}' readonly></label>"
        f"<label>Repository URL<input id='clRepo' type='text' value='{html_lib.escape(html_url)}'></label>"
        "<label>Preferred Program<select id='clTier'>"
        "<option value='hosted'>Managed Hosting + 70% Creator Royalty ($0 Upfront)</option>"
        "<option value='funded'>Managed Hosting + Non-Dilutive Advance Line ($0 Upfront)</option>"
        "</select></label>"
        "<div class='row'>"
        f"<div style='flex:1'><label>Optional Advance Request (0 for 70/30 only, max ${adv:,})<input id='clAdv' type='number' min='0' max='{adv}' value='0'></label></div>"
        "<div style='flex:1'><label>GitHub Handle / Payout Email or Base Address<input id='clRoas' type='text' placeholder='@handle or payout@domain.com'></label></div>"
        "</div>"
        "<button class='btn' style='margin-top:14px' onclick='claimOnboard()'>Submit Free Maintainer Claim</button>"
        "<div id='clOut' class='out'>Free maintainer onboarding ready — zero upfront charge.</div></div>"
        "</div>"
        "<div class='card-w'><span class='tag'>Repo-Specific Waterfall Simulation</span>"
        f"<h2>Projected Settlement for {html_lib.escape(repo)}</h2>"
        "<div class='row'>"
        f"<div style='flex:1'><label>Advance Drawn (USD)<input id='cAdv' type='number' min='0' max='{adv}' value='{adv}'></label></div>"
        f"<div style='flex:1'><label>Gross Revenue Cleared (USD)<input id='cGross' type='number' min='100' value='{max(5000, adv * 4)}'></label></div>"
        "<div style='flex:1'><label>Royalty Tier<select id='cBps'><option value='5000' selected>50% Funded (5,000 bps)</option><option value='3000'>30% Hosted (3,000 bps)</option></select></label></div>"
        "</div><div id='cSimOut' class='out'>Calculating...</div></div>"
        "<script>"
        f"const CLAIM_SLUG={json.dumps(slug)};const LIVE_APY={apy_js};"
        "async function claimOnboard(){"
        "const tier=document.getElementById('clTier').value;"
        "const advUsd=tier==='funded'?(parseFloat(document.getElementById('clAdv').value)||0):0;"
        "const contact=(document.getElementById('clRoas').value||'').trim();"
        "const r=await fetch('/bank/onboard',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({claim_slug:CLAIM_SLUG,agent_id:document.getElementById('clId').value,repo_or_endpoint:document.getElementById('clRepo').value,maintainer_contact:contact,sandbox_pass:true,fake_200_rate:0,micro_test_roas:1.8,requested_advance_micros:Math.round(advUsd*1e6)})});"
        "const d=await r.json();document.getElementById('clOut').textContent=d.ok?('Claim recorded for '+CLAIM_SLUG+' ($0 upfront). Our desk will verify GitHub ownership and activate payouts.'):JSON.stringify(d,null,2);"
        "}"
        "function updClaimSim(){"
        "const advM=Math.max(0,Math.round((parseFloat(document.getElementById('cAdv').value)||0)*1e6));"
        "const grossM=Math.max(1000000,Math.round((parseFloat(document.getElementById('cGross').value)||0)*1e6));"
        "const bps=parseInt(document.getElementById('cBps').value,10)||5000;"
        "const repayM=Math.min(grossM,advM);const distM=grossM-repayM;"
        "const treasM=Math.floor((distM*bps)/10000);const creatM=distM-treasM;"
        "const y30=((treasM+creatM)/1e6)*(LIVE_APY/100)*(30/365);"
        "document.getElementById('cSimOut').textContent="
        "'Advance Repaid First: $'+(repayM/1e6).toLocaleString(undefined,{minimumFractionDigits:2})+' | '+"
        "'Bank Royalty ('+bps+' bps): $'+(treasM/1e6).toLocaleString(undefined,{minimumFractionDigits:2})+' | '+"
        "'Creator Net: $'+(creatM/1e6).toLocaleString(undefined,{minimumFractionDigits:2})+' | '+"
        "'30d Aave V3 Float Yield: $'+y30.toFixed(4);"
        "}"
        "['cAdv','cGross','cBps'].forEach(id=>document.getElementById(id).addEventListener('input',updClaimSim));"
        "updClaimSim();"
        "</script>"
    )
    return _html_shell(f"Claim ${adv:,} Capital Advance — {repo}", body)


def _find_offer_by_slug(offers_doc: Dict[str, Any], slug: str) -> Optional[Dict[str, Any]]:
    target = unquote(str(slug or "")).strip().strip("/").lower()
    if not target:
        return None
    for off in offers_doc.get("offers") or []:
        if str(off.get("slug") or "").lower() == target:
            return off
    return None


def handle_bank_request(
    method: str,
    path: str,
    body: Any = None,
    headers: Optional[Mapping[str, str]] = None,
    *,
    state_dir: Optional[Path] = None,
    offers_path: Optional[Path] = None,
    bank_db_path: Optional[Path] = None,
    allow_live_rpc: bool = True,
) -> Optional[Tuple[int, str, Any]]:
    """Unified Engine 4 HTTP router.

    Returns `(status_code, content_type, body_bytes_or_str_or_dict)` for matched `/bank*` and
    `/api/bank*` routes, or `None` if the request path does not belong to Engine 4.
    """
    m = str(method or "GET").upper().strip()
    split = urlsplit(str(path or "/"))
    clean_path = split.path.rstrip("/") or "/"

    is_bank_route = (
        clean_path == "/bank"
        or clean_path.startswith("/bank/")
        or clean_path == "/api/bank"
        or clean_path.startswith("/api/bank/")
    )
    if not is_bank_route:
        return None

    eff_bank_db = bank_db_path or ((state_dir / "agent_capital_bank.sqlite3") if state_dir else DEFAULT_BANK_DB)
    eff_offers_path = offers_path or DEFAULT_UNDERWRITTEN_PATH
    eff_snap_path = (state_dir / "apex_snapshot.json") if state_dir else DEFAULT_SNAPSHOT_PATH

    offers_doc = _filter_independent_offers_doc(load_underwritten_candidates(path=eff_offers_path))
    schedule = offers_doc.get("bank_royalty_schedule") or BANK_ROYALTY_SCHEDULE
    ensure_hosted_oss_escrow_accounts(db_path=eff_bank_db)

    if m == "GET":
        if clean_path == "/bank":
            summary = summarize_bank_accounts(db_path=eff_bank_db)
            hosted_cat = build_hosted_catalog(db_path=eff_bank_db, offers_path=eff_offers_path)
            pooled = summary["treasury_royalties_usd"] + summary["unclaimed_creator_float_usd"]
            aave = _get_live_aave_telemetry(
                pooled_float_usd=pooled,
                snapshot_path=eff_snap_path,
                allow_live_rpc=allow_live_rpc,
            )
            return (200, "text/html; charset=utf-8", _render_bank_dashboard_html(offers_doc, summary, aave, hosted_cat))

        if clean_path == "/bank/hosted":
            hosted_cat = build_hosted_catalog(db_path=eff_bank_db, offers_path=eff_offers_path)
            return (200, "text/html; charset=utf-8", _render_hosted_catalog_html(hosted_cat))

        if clean_path.startswith("/bank/hosted/"):
            slug = unquote(clean_path[len("/bank/hosted/") :]).strip().strip("/").lower()
            hosted_cat = build_hosted_catalog(db_path=eff_bank_db, offers_path=eff_offers_path)
            svc = next((s for s in hosted_cat["services"] if s["slug"] == slug), None)
            if not svc:
                not_found_html = _html_shell(
                    "Hosted Capability Not Found — Agent Capital Bank",
                    f"<h1>Hosted OSS Slug Not Found</h1><p class='mut'>No hosted capability matched <code>{html_lib.escape(slug)}</code>.</p>"
                    "<a class='btn' href='/bank/hosted'>Browse All 5 Hosted OSS Capabilities</a>",
                )
                return (404, "text/html; charset=utf-8", not_found_html)
            return (200, "text/html; charset=utf-8", _render_hosted_service_html(svc))

        if clean_path == "/api/bank/hosted":
            hosted_cat = build_hosted_catalog(db_path=eff_bank_db, offers_path=eff_offers_path)
            return (200, "application/json; charset=utf-8", hosted_cat)

        if clean_path.startswith("/api/bank/hosted/"):
            rest = unquote(clean_path[len("/api/bank/hosted/") :]).strip().strip("/").lower()
            slug = rest.split("/", 1)[0]
            hosted_cat = build_hosted_catalog(db_path=eff_bank_db, offers_path=eff_offers_path)
            svc = next((s for s in hosted_cat["services"] if s["slug"] == slug), None)
            if not svc:
                return (404, "application/json; charset=utf-8", {"ok": False, "error": "hosted_oss_slug_not_found", "slug": slug})
            return (
                200,
                "application/json; charset=utf-8",
                {
                    "ok": True,
                    "escrow_policy": hosted_cat["escrow_policy"],
                    "service": svc,
                    "curl_demo_example": (
                        f"curl -X POST {PUBLIC_BASE_URL}/api/bank/hosted/{slug}/invoke "
                        f"-H 'Content-Type: application/json' -d '{json.dumps(svc['sample_input'])}'"
                    ),
                },
            )

        if clean_path.startswith("/bank/claim/"):
            slug = clean_path[len("/bank/claim/") :]
            offer = _find_offer_by_slug(offers_doc, slug)
            if not offer:
                not_found_html = _html_shell(
                    "Offer Not Found — Agent Capital Bank",
                    f"<h1>Claim Slug Not Found</h1><p class='mut'>No pre-approved offer matched <code>{html_lib.escape(slug)}</code>.</p>"
                    "<a class='btn' href='/bank'>Browse All Pre-Approved Offers</a>",
                )
                return (404, "text/html; charset=utf-8", not_found_html)
            summary = summarize_bank_accounts(db_path=eff_bank_db)
            escrow_state = get_hosted_account_escrow_state(slug, db_path=eff_bank_db)
            aave = _get_live_aave_telemetry(
                pooled_float_usd=summary["treasury_royalties_usd"] + summary["unclaimed_creator_float_usd"],
                snapshot_path=eff_snap_path,
                allow_live_rpc=allow_live_rpc,
            )
            return (200, "text/html; charset=utf-8", _render_claim_page_html(offer, schedule, aave, escrow_state))

        if clean_path in ("/api/bank/offers", "/bank/offers"):
            return (200, "application/json; charset=utf-8", offers_doc)

        if clean_path.startswith("/api/bank/offer/"):
            slug = clean_path[len("/api/bank/offer/") :]
            offer = _find_offer_by_slug(offers_doc, slug)
            if not offer:
                return (404, "application/json; charset=utf-8", {"ok": False, "error": "offer_not_found", "slug": slug})
            return (
                200,
                "application/json; charset=utf-8",
                {"ok": True, "bank_royalty_schedule": schedule, "offer": offer},
            )

        if clean_path in ("/api/bank/status", "/bank/status"):
            summary = summarize_bank_accounts(db_path=eff_bank_db)
            pooled = summary["treasury_royalties_usd"] + summary["unclaimed_creator_float_usd"]
            aave = _get_live_aave_telemetry(
                pooled_float_usd=pooled,
                snapshot_path=eff_snap_path,
                allow_live_rpc=allow_live_rpc,
            )
            return (
                200,
                "application/json; charset=utf-8",
                {
                    "ok": True,
                    "service": "planetary-agent-capital-bank",
                    "checked_at_utc": _utc_now(),
                    "candidates_count": int(offers_doc.get("candidates_count") or len(offers_doc.get("offers") or [])),
                    "hosted_oss_count": len(HOSTED_OSS_BY_SLUG),
                    "total_preapproved_credit_usd": int(offers_doc.get("total_preapproved_credit_usd") or 0),
                    "bank_royalty_schedule": schedule,
                    "bank_float": summary,
                    "aave_v3_base_float": aave,
                },
            )

        if clean_path in ("/api/bank/ledger", "/bank/ledger"):
            qs = parse_qs(split.query)
            limit = int((qs.get("limit") or ["25"])[0])
            return (
                200,
                "application/json; charset=utf-8",
                {
                    "ok": True,
                    "entries": read_recent_ledger(db_path=eff_bank_db, limit=limit),
                },
            )

        return (404, "application/json; charset=utf-8", {"ok": False, "error": "bank_route_not_found"})

    if m == "POST":
        if clean_path in ("/bank/webhook/creem", "/api/bank/webhook/creem"):
            raw = _raw_body_bytes(body)
            hdr_map = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
            sig = hdr_map.get("creem-signature", "")
            if not verify_creem_signature(raw, sig):
                return (401, "application/json; charset=utf-8", {"ok": False, "error": "invalid_creem_signature"})
            try:
                evt = json.loads(raw.decode("utf-8"))
            except ValueError as exc:
                return (400, "application/json; charset=utf-8", {"ok": False, "error": f"invalid_json:{exc}"})
            meta = (evt.get("object") or evt.get("data") or {}).get("metadata") or {}
            aid = str(meta.get("agent_id") or meta.get("claim_slug") or "").strip()
            amount_cents = int((evt.get("object") or evt.get("data") or {}).get("amount") or 0)
            if aid and amount_cents > 0:
                try:
                    sweep_res = sweep_agent_revenue(
                        agent_id=aid,
                        gross_micros=amount_cents * 10_000,
                        db_path=eff_bank_db,
                    )
                    return (200, "application/json; charset=utf-8", {"ok": True, "settled": True, "sweep": sweep_res})
                except KeyError:
                    return (200, "application/json; charset=utf-8", {"ok": True, "settled": False, "note": "unregistered_agent_id"})
            return (200, "application/json; charset=utf-8", {"ok": True, "settled": False, "event_type": evt.get("eventType")})

        try:
            payload = _parse_request_json(body)
        except Exception as exc:
            return (400, "application/json; charset=utf-8", {"ok": False, "error": f"invalid_json:{exc}"})

        if clean_path.startswith("/bank/hosted/") or clean_path.startswith("/api/bank/hosted/"):
            prefix = "/api/bank/hosted/" if clean_path.startswith("/api/bank/hosted/") else "/bank/hosted/"
            rest = unquote(clean_path[len(prefix) :]).strip().strip("/")
            slug = rest.split("/", 1)[0].lower()
            code, res_obj = invoke_hosted_oss_capability(
                slug,
                payload,
                headers=headers or {},
                db_path=eff_bank_db,
            )
            return (code, "application/json; charset=utf-8", res_obj)

        if clean_path in ("/bank/onboard", "/api/bank/onboard"):
            claim_slug = str(payload.get("claim_slug") or "").strip()
            offer = _find_offer_by_slug(offers_doc, claim_slug) if claim_slug else None
            aid = str(payload.get("agent_id") or (offer["slug"] if offer else "")).strip()
            repo = str(payload.get("repo_or_endpoint") or (offer["html_url"] if offer else "")).strip()
            max_cap = int(payload.get("max_advance_cap_micros") or ((int(offer["preapproved_advance_usd"]) * 1_000_000) if offer else 50_000_000_000))
            smoke_passed = bool(((offer or {}).get("smoke_underwriting") or {}).get("passed", False))
            sandbox_pass = bool(payload.get("sandbox_pass", smoke_passed))
            res = onboard_agent_account(
                agent_id=aid,
                repo_or_endpoint=repo,
                sandbox_pass=sandbox_pass,
                fake_200_rate=float(payload.get("fake_200_rate", 0.0)),
                micro_test_roas=float(payload.get("micro_test_roas", 0.0)),
                deterministic_arb_edge=bool(payload.get("deterministic_arb_edge", False)),
                requested_advance_micros=int(payload.get("requested_advance_micros", 0)),
                max_advance_cap_micros=max_cap,
                db_path=eff_bank_db,
            )
            return (200 if res.get("ok") else 400, "application/json; charset=utf-8", res)

        if clean_path in ("/bank/sweep", "/api/bank/sweep"):
            try:
                res = sweep_agent_revenue(
                    agent_id=str(payload.get("agent_id") or ""),
                    gross_micros=int(payload.get("gross_micros") or 0),
                    db_path=eff_bank_db,
                )
                return (200, "application/json; charset=utf-8", res)
            except (ValueError, KeyError) as exc:
                return (400, "application/json; charset=utf-8", {"ok": False, "error": str(exc)})

        if clean_path in ("/bank/checkout", "/api/bank/checkout"):
            amt = int(payload.get("amount_usd") or 9)
            slug = str(payload.get("slug") or payload.get("claim_slug") or "")
            tier = str(payload.get("tier") or "hosted_escrow_70_30")
            res = create_live_creem_checkout(amount_usd=amt, slug=slug, tier=tier)
            return (200 if res.get("ok") else 400, "application/json; charset=utf-8", res)

        return (404, "application/json; charset=utf-8", {"ok": False, "error": "bank_post_route_not_found"})

    return (405, "application/json; charset=utf-8", {"ok": False, "error": f"method_not_allowed:{m}"})
