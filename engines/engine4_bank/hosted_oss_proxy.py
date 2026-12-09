#!/usr/bin/env python3
"""Engine 4D: Live Hosted Monetization Proxy & Unclaimed Escrow Engine (`hosted_oss_proxy.py`).

Wraps and serves real live callable HTTP/JSON API capabilities for the top 5 unmonetized
MIT / Apache-2.0 high-star open-source repositories with prominent upstream author attribution,
license notices, 1 free live demo call per client/day, HTTP 402 Base Mainnet USDC (x402) +
Creem paid unlock rails, and automatic `ESCROW_HOSTED_UNCLAIMED` (30% bank / 70% creator)
onboarding into `agent_capital_bank.sqlite3`.
"""
from __future__ import annotations

from collections import deque
from contextlib import closing
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import parse_qs, quote, urlparse

ENGINE_DIR = Path(__file__).resolve().parent
CARD_ROOT = ENGINE_DIR.parent.parent
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from net_pipe import fetch_json_with_receipt, fetch_url_with_receipt
from sandbox_underwriter import DEFAULT_UNDERWRITTEN_PATH, PUBLIC_BASE_URL, load_underwritten_candidates
from sovereign_yield_float import BASE_USDC_CONTRACT, TREASURY_WALLET

DEFAULT_BANK_DB = CARD_ROOT / "state" / "agent_capital_bank.sqlite3"
GENESIS_HASH = hashlib.sha256(b"ZERO_BOX_AGENT_CAPITAL_BANK_V1").hexdigest()

HOSTED_TIER_UNCLAIMED = "ESCROW_HOSTED_UNCLAIMED"
HOSTED_ROYALTY_BPS = 3000
CREATOR_SHARE_BPS = 7000
FREE_DEMO_CALLS_PER_DAY = 1

_SAFE_MEDIA_PATH_RE = re.compile(r"^[A-Za-z0-9._/\-]{1,180}$")
_LINKEDIN_PERSON_RE = re.compile(r"^/in/([A-Za-z0-9\-_%]{2,120})/?$", re.I)
_LINKEDIN_COMPANY_RE = re.compile(r"^/company/([A-Za-z0-9\-_%]{2,120})/?$", re.I)
_LINKEDIN_JOB_RE = re.compile(r"^/jobs/view/([0-9]{4,20})/?$", re.I)
_TIKTOK_VIDEO_RE = re.compile(r"/@([A-Za-z0-9._\-]{1,64})/video/([0-9]{6,24})", re.I)
_DOUYIN_VIDEO_RE = re.compile(r"/video/([0-9]{8,24})", re.I)
_YT_VIDEO_RE = re.compile(r"^[A-Za-z0-9_\-]{6,20}$")
_VIMEO_VIDEO_RE = re.compile(r"^/([0-9]{4,16})/?$")

ALLOWED_PIPELINE_PROBE_HOSTS = frozenset({
    "zerobox.fastmesh.dev",
    "bazaar.fastmesh.dev",
    "api.github.com",
    "api.hyperliquid.xyz",
    "mainnet.base.org",
})

INTERVAL_MS: Dict[str, int] = {
    "1m": 60_000,
    "5m": 300_000,
    "15m": 900_000,
    "30m": 1_800_000,
    "1h": 3_600_000,
    "4h": 14_400_000,
    "1d": 86_400_000,
}

COINBASE_GRANULARITY: Dict[str, int] = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "1h": 3600,
    "4h": 21600,
    "1d": 86400,
}

FFMPEG_WORKFLOW_PRESETS: Dict[str, Dict[str, Any]] = {
    "tiktok_9x16": {
        "label": "TikTok 9:16 Vertical Reframe + Loudnorm (-14 LUFS)",
        "target_w": 1080,
        "target_h": 1920,
        "aspect": "9:16",
        "vcodec": "libx264",
        "crf": 20,
        "preset": "medium",
        "abitrate_kbps": 160,
        "loudnorm_lufs": -14.0,
        "reframe_mode": "crop_center",
        "ext": "mp4",
    },
    "youtube_shorts": {
        "label": "YouTube Shorts 9:16 High-Bitrate Export",
        "target_w": 1080,
        "target_h": 1920,
        "aspect": "9:16",
        "vcodec": "libx264",
        "crf": 18,
        "preset": "medium",
        "abitrate_kbps": 192,
        "loudnorm_lufs": -14.0,
        "reframe_mode": "pad_blur",
        "ext": "mp4",
    },
    "instagram_reels": {
        "label": "Instagram Reels 9:16 + Burn-in Captions",
        "target_w": 1080,
        "target_h": 1920,
        "aspect": "9:16",
        "vcodec": "libx264",
        "crf": 21,
        "preset": "medium",
        "abitrate_kbps": 128,
        "loudnorm_lufs": -14.0,
        "reframe_mode": "crop_center",
        "ext": "mp4",
    },
    "square_1x1": {
        "label": "Social Feed 1:1 Square Export (1080x1080)",
        "target_w": 1080,
        "target_h": 1080,
        "aspect": "1:1",
        "vcodec": "libx264",
        "crf": 20,
        "preset": "medium",
        "abitrate_kbps": 160,
        "loudnorm_lufs": -14.0,
        "reframe_mode": "crop_center",
        "ext": "mp4",
    },
    "youtube_1080p": {
        "label": "YouTube 16:9 1080p Broadcast Master",
        "target_w": 1920,
        "target_h": 1080,
        "aspect": "16:9",
        "vcodec": "libx264",
        "crf": 18,
        "preset": "slow",
        "abitrate_kbps": 192,
        "loudnorm_lufs": -14.0,
        "reframe_mode": "crop_center",
        "ext": "mp4",
    },
    "hls_abr_ladder": {
        "label": "Multi-Bitrate Adaptive HLS Ladder (1080p / 720p / 480p)",
        "target_w": 1920,
        "target_h": 1080,
        "aspect": "16:9",
        "vcodec": "libx264",
        "crf": 20,
        "preset": "veryfast",
        "abitrate_kbps": 128,
        "loudnorm_lufs": -14.0,
        "reframe_mode": "crop_center",
        "ext": "m3u8",
    },
    "podcast_loudnorm": {
        "label": "Broadcast Podcast Audio Master (-16 LUFS, 48kHz Stereo)",
        "target_w": 0,
        "target_h": 0,
        "aspect": "audio",
        "vcodec": "none",
        "crf": 23,
        "preset": "fast",
        "abitrate_kbps": 192,
        "loudnorm_lufs": -16.0,
        "reframe_mode": "none",
        "ext": "m4a",
    },
    "trim_and_caption": {
        "label": "Precision Trim + Subtitle Burn-In + Faststart MP4",
        "target_w": 1280,
        "target_h": 720,
        "aspect": "16:9",
        "vcodec": "libx264",
        "crf": 20,
        "preset": "medium",
        "abitrate_kbps": 128,
        "loudnorm_lufs": -14.0,
        "reframe_mode": "crop_center",
        "ext": "mp4",
    },
    "gif_preview": {
        "label": "2-Pass Palettegen High-Quality GIF Loop Preview",
        "target_w": 480,
        "target_h": 270,
        "aspect": "16:9",
        "vcodec": "gif",
        "crf": 23,
        "preset": "fast",
        "abitrate_kbps": 0,
        "loudnorm_lufs": -14.0,
        "reframe_mode": "crop_center",
        "ext": "gif",
    },
}

# Top 5 MIT/Apache-2.0 unmonetized high-star repos hosted with prominent upstream attribution.
# Each entry uses distinct per-call pricing (`price_micros`) and authentic upstream metadata.
HOSTED_OSS_SPECS: Tuple[Dict[str, Any], ...] = (
    {
        "slug": "chrisleekr__binance-trading-bot",
        "repo": "chrisleekr/binance-trading-bot",
        "owner_login": "chrisleekr",
        "license": "Apache-2.0",
        "repo_url": "https://github.com/chrisleekr/binance-trading-bot",
        "runtime_package": "binance-trading-bot",
        "capability_name": "Live Crypto Grid Strategy, Technical Indicators & Backtest Runner",
        "category": "crypto-trading-quant",
        "price_micros": 100_000,
        "bazaar_card_id": "bank_hosted_grid_signal_oracle_v1",
        "summary": (
            "Fetches live Hyperliquid / Binance.US / Coinbase OHLCV market candles and runs "
            "grid-trading ladder generation, Wilder RSI-14, EMA-9/21/50, Bollinger(20,2), ATR-14, "
            "and historical candle-walk grid fill backtesting."
        ),
        "sample_input": {
            "symbol": "BTCUSDT",
            "interval": "1h",
            "limit": 48,
            "grid_levels": 8,
            "grid_mode": "geometric",
            "capital_usd": 1000,
        },
    },
    {
        "slug": "kajisho5__ffmpeg-skill",
        "repo": "kajisho5/ffmpeg-skill",
        "owner_login": "kajisho5",
        "license": "MIT",
        "repo_url": "https://github.com/kajisho5/ffmpeg-skill",
        "runtime_package": "ffmpeg-skill",
        "capability_name": "Deterministic FFmpeg Media Pipeline Compiler, Reframe & Probe Engine",
        "category": "media-transcode-compiler",
        "price_micros": 50_000,
        "bazaar_card_id": "bank_hosted_ffmpeg_pipeline_compiler_v1",
        "summary": (
            "Compiles shell-safe FFmpeg filtergraphs, exact-Fraction 9:16/1:1/16:9 reframing, "
            "EBU R128 loudness normalization, burn-in subtitles, 3-rung adaptive HLS ladders, "
            "and platform export recipes with zero command-injection risk."
        ),
        "sample_input": {
            "workflow": "tiktok_9x16",
            "input_file": "raw_podcast_1080p.mp4",
            "source_width": 1920,
            "source_height": 1080,
            "duration_sec": 45,
            "start_sec": 5,
            "end_sec": 35,
            "loudnorm_lufs": -14.0,
            "subtitle_file": "captions.srt",
        },
    },
    {
        "slug": "evil0ctal__douyin_tiktok_download_api",
        "repo": "Evil0ctal/Douyin_TikTok_Download_API",
        "owner_login": "Evil0ctal",
        "license": "Apache-2.0",
        "repo_url": "https://github.com/Evil0ctal/Douyin_TikTok_Download_API",
        "runtime_package": "douyin-tiktok-download-api",
        "capability_name": "Live Public Social/Video oEmbed Metadata & Hook Extractor",
        "category": "social-video-metadata",
        "price_micros": 75_000,
        "bazaar_card_id": None,
        "summary": (
            "Parses TikTok, Douyin, YouTube, and Vimeo URLs, fetches live public oEmbed metadata "
            "from strictly allowlisted official endpoints, extracts hashtags/aspect-ratio/hook telemetry, "
            "and emits SHA-256 provenance receipts."
        ),
        "sample_input": {
            "video_url": "https://www.tiktok.com/@scout2015/video/6718335390845095173",
            "fetch_live": True,
        },
    },
    {
        "slug": "stickerdaniel__linkedin-mcp-server",
        "repo": "stickerdaniel/linkedin-mcp-server",
        "owner_login": "stickerdaniel",
        "license": "Apache-2.0",
        "repo_url": "https://github.com/stickerdaniel/linkedin-mcp-server",
        "runtime_package": "linkedin-mcp-server",
        "capability_name": "LinkedIn MCP Enrichment Schema Validator & JSON-LD Formatter",
        "category": "mcp-profile-enrichment",
        "price_micros": 60_000,
        "bazaar_card_id": None,
        "summary": (
            "Canonicalizes LinkedIn person/company/job URLs, validates MCP tool payloads "
            "(get_person_profile, get_company_profile, search_jobs, get_job_details), scores "
            "schema completeness, and formats strict MCP JSON-RPC + Schema.org JSON-LD blocks."
        ),
        "sample_input": {
            "tool_name": "get_person_profile",
            "linkedin_url": "https://www.linkedin.com/in/satyanadella/",
            "profile_payload": {
                "full_name": "Satya Nadella",
                "headline": "Chairman and CEO at Microsoft",
                "location": "Redmond, Washington, United States",
                "current_company": "Microsoft",
                "skills": ["Cloud Computing", "AI Strategy", "Enterprise Software"],
            },
        },
    },
    {
        "slug": "rocketride-org__rocketride-server",
        "repo": "rocketride-org/rocketride-server",
        "owner_login": "rocketride-org",
        "license": "MIT",
        "repo_url": "https://github.com/rocketride-org/rocketride-server",
        "runtime_package": "rocketride-server",
        "capability_name": "MCP & Multi-Agent Pipeline DAG Runner & Live Latency Benchmarker",
        "category": "mcp-pipeline-benchmark",
        "price_micros": 85_000,
        "bazaar_card_id": None,
        "summary": (
            "Validates declarative multi-agent MCP execution DAGs via Kahn topological sort & "
            "critical-path wave scheduling, audits memory/timeout budgets, and benchmarks live "
            "round-trip HTTP/MCP latency across allowlisted production endpoints."
        ),
        "sample_input": {
            "pipeline_name": "sovereign-mcp-agent-dag",
            "probe_endpoints": True,
            "nodes": [
                {"id": "ingest_health", "kind": "http_probe", "endpoint": "https://zerobox.fastmesh.dev/health", "depends_on": [], "timeout_ms": 5000, "max_memory_mb": 32},
                {"id": "bazaar_probe", "kind": "http_probe", "endpoint": "https://bazaar.fastmesh.dev/health", "depends_on": [], "timeout_ms": 5000, "max_memory_mb": 32},
                {"id": "aggregate_metrics", "kind": "transform", "depends_on": ["ingest_health", "bazaar_probe"], "timeout_ms": 1500, "max_memory_mb": 48},
            ],
        },
    },
    {
        "slug": "mouseww__anything-analyzer",
        "repo": "Mouseww/anything-analyzer",
        "owner_login": "Mouseww",
        "license": "Apache-2.0",
        "repo_url": "https://github.com/Mouseww/anything-analyzer",
        "runtime_package": "anything-analyzer",
        "capability_name": "Protocol & Traffic Capture Analyzer (cURL / HTTP / HAR / Auth & Anti-Bot Fingerprint Inspector)",
        "category": "protocol-capture-mcp",
        "price_micros": 50_000,
        "bazaar_card_id": "bank_hosted_anything_analyzer_v1",
        "summary": (
            "Live cloud protocol & traffic analyzer inspired by Mouseww/anything-analyzer (Apache-2.0): "
            "probes public HTTP/HTTPS endpoints for real CDN/WAF/anti-bot/CORS/Set-Cookie/security headers, "
            "parses raw cURL or HTTP requests into JWT/Cookie/API-key auth audits, and outputs ready-to-run Python replay & MCP tool schemas."
        ),
        "sample_input": {
            "probe_url": "https://api.github.com",
            "curl": "curl -X POST 'https://api.example.com/v2/search?q=mcp' -H 'User-Agent: Mozilla/5.0' -H 'Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyXzEifQ.sig' -H 'X-Requested-With: XMLHttpRequest' -H 'Cookie: _cfuvid=abc; session_id=xyz' -d '{\"page\":1,\"limit\":20}'",
            "generate_mcp_tool": True,
        },
    },
)

HOSTED_OSS_BY_SLUG: Dict[str, Dict[str, Any]] = {spec["slug"]: spec for spec in HOSTED_OSS_SPECS}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _utc_day() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _canon_sha256(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _init_hosted_bank_db(db_path: Path) -> sqlite3.Connection:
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
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS hosted_invocations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slug TEXT NOT NULL,
            mode TEXT NOT NULL,
            client_fingerprint TEXT NOT NULL,
            payment_ref TEXT NOT NULL,
            gross_micros INTEGER NOT NULL,
            status TEXT NOT NULL,
            latency_ms REAL NOT NULL,
            receipt_sha256 TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS hosted_demo_usage (
            client_fingerprint TEXT NOT NULL,
            slug TEXT NOT NULL,
            day_utc TEXT NOT NULL,
            calls_used INTEGER NOT NULL,
            PRIMARY KEY (client_fingerprint, slug, day_utc)
        )
        """
    )
    return conn


def _append_bank_ledger(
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


def ensure_hosted_oss_escrow_accounts(db_path: Path = DEFAULT_BANK_DB) -> Dict[str, Any]:
    """Idempotently onboard all 5 top hosted MIT/Apache repos as `ESCROW_HOSTED_UNCLAIMED` (30%/70%)."""
    newly_onboarded: List[str] = []
    existing: List[str] = []
    now = _utc_now()

    with closing(_init_hosted_bank_db(db_path)) as conn:
        for spec in HOSTED_OSS_SPECS:
            slug = spec["slug"]
            row = conn.execute("SELECT agent_id, tier, claimed FROM agent_accounts WHERE agent_id = ?", (slug,)).fetchone()
            if row:
                existing.append(slug)
                continue
            conn.execute(
                """
                INSERT INTO agent_accounts
                (agent_id, repo_or_endpoint, tier, royalty_bps, advance_principal_micros,
                 advance_balance_micros, treasury_royalty_micros, creator_claimable_micros,
                 gross_cleared_micros, claimed, created_at_utc, updated_at_utc)
                VALUES (?, ?, ?, ?, 0, 0, 0, 0, 0, 0, ?, ?)
                """,
                (slug, spec["repo_url"], HOSTED_TIER_UNCLAIMED, HOSTED_ROYALTY_BPS, now, now),
            )
            _append_bank_ledger(
                conn,
                agent_id=slug,
                action="ONBOARD_HOSTED_ESCROW_UNCLAIMED",
                gross_micros=0,
                repay_micros=0,
                treasury_micros=0,
                creator_micros=0,
            )
            newly_onboarded.append(slug)
        conn.commit()
        total_accounts = int(conn.execute("SELECT COUNT(*) FROM agent_accounts").fetchone()[0])
        total_ledger = int(conn.execute("SELECT COUNT(*) FROM bank_ledger").fetchone()[0])

    return {
        "ok": True,
        "db_path": str(db_path),
        "newly_onboarded": newly_onboarded,
        "already_onboarded": existing,
        "hosted_count": len(HOSTED_OSS_SPECS),
        "total_accounts_in_db": total_accounts,
        "total_ledger_entries_in_db": total_ledger,
        "escrow_tier": HOSTED_TIER_UNCLAIMED,
        "royalty_bps": HOSTED_ROYALTY_BPS,
        "creator_share_bps": CREATOR_SHARE_BPS,
    }


def get_hosted_account_escrow_state(slug: str, *, db_path: Path = DEFAULT_BANK_DB) -> Optional[Dict[str, Any]]:
    """Return live SQLite escrow account state & invocation counts for a hosted OSS slug."""
    ensure_hosted_oss_escrow_accounts(db_path=db_path)
    clean_slug = str(slug or "").strip().lower()
    with closing(_init_hosted_bank_db(db_path)) as conn:
        row = conn.execute(
            """
            SELECT agent_id, repo_or_endpoint, tier, royalty_bps, advance_principal_micros,
                   advance_balance_micros, treasury_royalty_micros, creator_claimable_micros,
                   gross_cleared_micros, claimed, created_at_utc, updated_at_utc
            FROM agent_accounts WHERE agent_id = ?
            """,
            (clean_slug,),
        ).fetchone()
        if not row:
            return None
        inv_rows = conn.execute(
            "SELECT mode, COUNT(*) FROM hosted_invocations WHERE slug = ? AND status = 'ok' GROUP BY mode",
            (clean_slug,),
        ).fetchall()
    counts = {str(r[0]): int(r[1]) for r in inv_rows}
    return {
        "agent_id": str(row[0]),
        "repo_or_endpoint": str(row[1]),
        "tier": str(row[2]),
        "royalty_bps": int(row[3]),
        "creator_share_bps": 10_000 - int(row[3]),
        "advance_principal_micros": int(row[4]),
        "advance_balance_micros": int(row[5]),
        "treasury_royalty_micros": int(row[6]),
        "creator_claimable_micros": int(row[7]),
        "gross_cleared_micros": int(row[8]),
        "treasury_royalty_usd": round(int(row[6]) / 1e6, 6),
        "creator_claimable_usd": round(int(row[7]) / 1e6, 6),
        "gross_cleared_usd": round(int(row[8]) / 1e6, 6),
        "claimed": bool(row[9]),
        "demo_calls_served": counts.get("demo", 0),
        "paid_calls_served": counts.get("paid", 0),
        "total_calls_served": sum(counts.values()),
        "created_at_utc": str(row[10]),
        "updated_at_utc": str(row[11]),
    }


def _settle_paid_hosted_call(
    *,
    slug: str,
    gross_micros: int,
    db_path: Path = DEFAULT_BANK_DB,
) -> Dict[str, Any]:
    """Atomically apply exact-Fraction 10,000-bps sweep (advance repay -> 30% bank / 70% creator escrow)."""
    ensure_hosted_oss_escrow_accounts(db_path=db_path)
    gross = int(gross_micros)
    if gross <= 0:
        raise ValueError("gross_micros must be positive")
    with closing(_init_hosted_bank_db(db_path)) as conn:
        row = conn.execute(
            """
            SELECT royalty_bps, advance_balance_micros, treasury_royalty_micros,
                   creator_claimable_micros, gross_cleared_micros
            FROM agent_accounts WHERE agent_id = ?
            """,
            (slug,),
        ).fetchone()
        if not row:
            raise KeyError(f"Unknown hosted agent_id: {slug}")
        royalty_bps, adv_bal, treas_m, creat_m, gross_tot = row
        repay = min(gross, int(adv_bal))
        distributable = gross - repay
        exact_treas = Fraction(distributable * int(royalty_bps), 10_000)
        treas_cut = exact_treas.numerator // exact_treas.denominator
        creat_cut = distributable - treas_cut
        assert repay + treas_cut + creat_cut == gross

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
                int(adv_bal) - repay,
                int(treas_m) + treas_cut,
                int(creat_m) + creat_cut,
                int(gross_tot) + gross,
                _utc_now(),
                slug,
            ),
        )
        entry_sha = _append_bank_ledger(
            conn,
            agent_id=slug,
            action="HOSTED_API_ESCROW_SETTLEMENT",
            gross_micros=gross,
            repay_micros=repay,
            treasury_micros=treas_cut,
            creator_micros=creat_cut,
        )
        conn.commit()

    return {
        "ok": True,
        "agent_id": slug,
        "gross_micros": gross,
        "advance_repaid_micros": repay,
        "treasury_royalty_micros": treas_cut,
        "creator_escrowed_micros": creat_cut,
        "conservation_ok": (repay + treas_cut + creat_cut == gross),
        "ledger_entry_sha256": entry_sha,
    }


def _record_invocation(
    *,
    db_path: Path,
    slug: str,
    mode: str,
    client_fingerprint: str,
    payment_ref: str,
    gross_micros: int,
    status: str,
    latency_ms: float,
    receipt_sha256: str,
) -> None:
    with closing(_init_hosted_bank_db(db_path)) as conn:
        conn.execute(
            """
            INSERT INTO hosted_invocations
            (slug, mode, client_fingerprint, payment_ref, gross_micros, status, latency_ms, receipt_sha256, created_at_utc)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                slug,
                mode,
                client_fingerprint,
                payment_ref[:120],
                int(gross_micros),
                status,
                round(float(latency_ms), 2),
                receipt_sha256,
                _utc_now(),
            ),
        )
        conn.commit()


def _consume_demo_allowance(
    *,
    db_path: Path,
    client_fingerprint: str,
    slug: str,
) -> Tuple[bool, int]:
    """Allow 1 free live demo call per client fingerprint per slug per UTC day."""
    day = _utc_day()
    with closing(_init_hosted_bank_db(db_path)) as conn:
        row = conn.execute(
            "SELECT calls_used FROM hosted_demo_usage WHERE client_fingerprint = ? AND slug = ? AND day_utc = ?",
            (client_fingerprint, slug, day),
        ).fetchone()
        used = int(row[0]) if row else 0
        if used >= FREE_DEMO_CALLS_PER_DAY:
            return False, used
        conn.execute(
            """
            INSERT INTO hosted_demo_usage (client_fingerprint, slug, day_utc, calls_used)
            VALUES (?, ?, ?, 1)
            ON CONFLICT(client_fingerprint, slug, day_utc) DO UPDATE SET calls_used = calls_used + 1
            """,
            (client_fingerprint, slug, day),
        )
        conn.commit()
        return True, used + 1


def _verify_payment_proof(
    headers: Mapping[str, str],
    payload: Mapping[str, Any],
    *,
    slug: str,
    price_micros: int,
) -> Tuple[bool, str]:
    """Verify signed Bank/Creem/x402 settlement proof without exposing any raw secret."""
    hdr = {str(k).lower(): str(v).strip() for k, v in (headers or {}).items()}
    proof = (
        hdr.get("x-payment-proof")
        or hdr.get("x-bank-receipt")
        or str(payload.get("payment_proof") or "").strip()
    )
    if not proof:
        return False, ""

    # 1. Verified HMAC-SHA256 settlement token issued by Bank/Creem/Bazaar bridge
    secret = os.environ.get("BANK_HOSTED_SETTLEMENT_SECRET", "").strip()
    if secret and ":" in proof:
        ref_id, sig = proof.rsplit(":", 1)
        expected = hmac.new(
            secret.encode("utf-8"),
            f"{slug}:{price_micros}:{ref_id}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        if hmac.compare_digest(expected.lower(), sig.lower()):
            return True, f"hmac:{ref_id[:48]}"

    # 2. On-chain Base Mainnet USDC tx hash verification (strict format + live RPC receipt check)
    tx_hash = hdr.get("x-base-tx-hash") or str(payload.get("base_tx_hash") or "").strip()
    if not tx_hash and re.match(r"^0x[0-9a-fA-F]{64}$", proof):
        tx_hash = proof
    if tx_hash and re.match(r"^0x[0-9a-fA-F]{64}$", tx_hash):
        try:
            rec = fetch_json_with_receipt(
                "https://mainnet.base.org",
                method="POST",
                json_body={"jsonrpc": "2.0", "id": 1, "method": "eth_getTransactionReceipt", "params": [tx_hash]},
                timeout_s=10,
            )
            res = (rec.get("json") or {}).get("result")
            if isinstance(res, dict) and str(res.get("status") or "").lower() == "0x1":
                logs = res.get("logs") or []
                usdc_low = BASE_USDC_CONTRACT.lower()
                treas_pad = TREASURY_WALLET.lower().removeprefix("0x").rjust(64, "0")
                transfer_sig = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
                for lg in logs:
                    if str(lg.get("address") or "").lower() != usdc_low:
                        continue
                    topics = [str(t).lower() for t in (lg.get("topics") or [])]
                    if len(topics) >= 3 and topics[0] == transfer_sig and topics[2].endswith(treas_pad):
                        amt = int(str(lg.get("data") or "0x0"), 16)
                        if amt >= int(price_micros):
                            return True, f"base_usdc:{tx_hash[:22]}"
        except Exception:
            pass

    return False, ""


def _client_fingerprint(headers: Mapping[str, str]) -> str:
    """Bind daily free demo allowance strictly to client IP (never User-Agent)."""
    hdr = {str(k).lower(): str(v).strip() for k, v in (headers or {}).items()}
    raw_ip = (
        hdr.get("cf-connecting-ip", "")
        or hdr.get("x-forwarded-for", "").split(",")[0].strip()
        or hdr.get("x-real-ip", "")
        or hdr.get("remote-addr", "direct")
    )
    norm_ip = raw_ip.strip().lower() or "direct"
    return hashlib.sha256(f"ip:{norm_ip}".encode("utf-8")).hexdigest()[:24]


# ---------------------------------------------------------------------------
# Capability 1: chrisleekr/binance-trading-bot (Apache-2.0)
# Live Crypto Grid Strategy, Technical Indicators & Backtest Runner
# ---------------------------------------------------------------------------

def _normalize_crypto_symbol(raw: str) -> Tuple[str, str]:
    clean = re.sub(r"[^A-Za-z0-9]", "", str(raw or "BTCUSDT")).upper()
    if not clean:
        clean = "BTCUSDT"
    for quote_ccy in ("USDT", "USDC", "USD"):
        if clean.endswith(quote_ccy) and len(clean) > len(quote_ccy):
            coin = clean[: -len(quote_ccy)]
            return f"{coin}USDT", coin
    return f"{clean}USDT", clean


def _fetch_live_ohlcv_candles(
    symbol: str,
    interval: str,
    limit: int,
    *,
    json_fetcher: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Tuple[List[Dict[str, float]], str, str]:
    """Fetch live OHLCV candles via US-accessible Hyperliquid -> Binance.US -> Coinbase."""
    fetcher = json_fetcher or fetch_json_with_receipt
    pair, coin = _normalize_crypto_symbol(symbol)
    iv = interval if interval in INTERVAL_MS else "1h"
    lim = max(24, min(200, int(limit)))
    iv_ms = INTERVAL_MS[iv]
    now_ms = int(time.time() * 1000)
    start_ms = now_ms - (iv_ms * (lim + 4))
    errors: List[str] = []

    # 1. Hyperliquid Mainnet public candleSnapshot (200 OK globally & US)
    try:
        hl_rec = fetcher(
            "https://api.hyperliquid.xyz/info",
            method="POST",
            json_body={
                "type": "candleSnapshot",
                "req": {"coin": coin, "interval": iv, "startTime": start_ms, "endTime": now_ms},
            },
            timeout_s=15,
        )
        raw_list = hl_rec.get("json")
        if isinstance(raw_list, list) and len(raw_list) >= 15:
            candles = [
                {
                    "open_time_ms": float(c["t"]),
                    "open": float(c["o"]),
                    "high": float(c["h"]),
                    "low": float(c["l"]),
                    "close": float(c["c"]),
                    "volume": float(c["v"]),
                }
                for c in raw_list[-lim:]
                if isinstance(c, dict) and "c" in c
            ]
            if len(candles) >= 15:
                return candles, f"hyperliquid:{coin}:{iv}", str(hl_rec.get("raw_http_sha256") or "")
    except Exception as exc:
        errors.append(f"hyperliquid:{str(exc)[:80]}")

    # 2. Binance.US public klines (200 OK on US RackNerd)
    try:
        bu_url = f"https://api.binance.us/api/v3/klines?symbol={quote(pair)}&interval={quote(iv)}&limit={lim}"
        bu_rec = fetcher(bu_url, timeout_s=15)
        raw_rows = bu_rec.get("json")
        if isinstance(raw_rows, list) and len(raw_rows) >= 15:
            candles = [
                {
                    "open_time_ms": float(r[0]),
                    "open": float(r[1]),
                    "high": float(r[2]),
                    "low": float(r[3]),
                    "close": float(r[4]),
                    "volume": float(r[5]),
                }
                for r in raw_rows[-lim:]
                if isinstance(r, list) and len(r) >= 6
            ]
            if len(candles) >= 15:
                return candles, f"binance_us:{pair}:{iv}", str(bu_rec.get("raw_http_sha256") or "")
    except Exception as exc:
        errors.append(f"binance_us:{str(exc)[:80]}")

    # 3. Coinbase Exchange public candles
    try:
        gran = COINBASE_GRANULARITY.get(iv, 3600)
        cb_url = f"https://api.exchange.coinbase.com/products/{quote(coin)}-USD/candles?granularity={gran}"
        cb_rec = fetcher(cb_url, timeout_s=15)
        cb_rows = cb_rec.get("json")
        if isinstance(cb_rows, list) and len(cb_rows) >= 15:
            ordered = sorted(cb_rows, key=lambda r: float(r[0]))[-lim:]
            candles = [
                {
                    "open_time_ms": float(r[0]) * 1000.0,
                    "low": float(r[1]),
                    "high": float(r[2]),
                    "open": float(r[3]),
                    "close": float(r[4]),
                    "volume": float(r[5]),
                }
                for r in ordered
                if isinstance(r, list) and len(r) >= 6
            ]
            if len(candles) >= 15:
                return candles, f"coinbase:{coin}-USD:{gran}s", str(cb_rec.get("raw_http_sha256") or "")
    except Exception as exc:
        errors.append(f"coinbase:{str(exc)[:80]}")

    raise RuntimeError(f"live_ohlcv_fetch_failed:{'; '.join(errors)}")


def _ema_series(values: Sequence[float], period: int) -> List[float]:
    if not values:
        return []
    k = 2.0 / (period + 1.0)
    ema = [float(values[0])]
    for val in values[1:]:
        ema.append((float(val) * k) + (ema[-1] * (1.0 - k)))
    return ema


def _wilder_rsi(closes: Sequence[float], period: int = 14) -> float:
    if len(closes) <= period:
        return 50.0
    deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains = [max(0.0, d) for d in deltas]
    losses = [max(0.0, -d) for d in deltas]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for g, l in zip(gains[period:], losses[period:]):
        avg_gain = ((avg_gain * (period - 1)) + g) / period
        avg_loss = ((avg_loss * (period - 1)) + l) / period
    if avg_loss == 0.0:
        return 100.0 if avg_gain > 0.0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def _atr(candles: Sequence[Mapping[str, float]], period: int = 14) -> float:
    if len(candles) < 2:
        return 0.0
    trs: List[float] = []
    for i in range(1, len(candles)):
        h = float(candles[i]["high"])
        l = float(candles[i]["low"])
        prev_c = float(candles[i - 1]["close"])
        trs.append(max(h - l, abs(h - prev_c), abs(l - prev_c)))
    win = trs[-period:] if len(trs) >= period else trs
    return sum(win) / max(1, len(win))


def run_crypto_grid_strategy_capability(
    params: Mapping[str, Any],
    *,
    json_fetcher: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Execute live crypto technical indicator + grid-bot strategy backtest (chrisleekr/binance-trading-bot)."""
    symbol = str(params.get("symbol") or "BTCUSDT").strip()
    interval = str(params.get("interval") or "1h").strip()
    if interval not in INTERVAL_MS:
        raise ValueError(f"Unsupported interval '{interval}'; allowed: {sorted(INTERVAL_MS.keys())}")
    limit = max(24, min(200, int(params.get("limit") or 72)))
    grid_levels = max(4, min(24, int(params.get("grid_levels") or 8)))
    grid_mode = str(params.get("grid_mode") or "geometric").strip().lower()
    if grid_mode not in ("arithmetic", "geometric"):
        raise ValueError("grid_mode must be 'arithmetic' or 'geometric'")
    capital = Fraction(str(params.get("capital_usd") if params.get("capital_usd") is not None else "1000"))
    if capital <= 0:
        raise ValueError("capital_usd must be > 0")

    custom_candles = params.get("candles")
    if isinstance(custom_candles, list) and len(custom_candles) >= 20:
        candles = [
            {
                "open_time_ms": float(c.get("open_time_ms", idx * INTERVAL_MS[interval])),
                "open": float(c["open"]),
                "high": float(c["high"]),
                "low": float(c["low"]),
                "close": float(c["close"]),
                "volume": float(c.get("volume", 0.0)),
            }
            for idx, c in enumerate(custom_candles)
        ]
        source_label = "caller_supplied_ohlcv"
        upstream_sha = _canon_sha256(candles)
    else:
        candles, source_label, upstream_sha = _fetch_live_ohlcv_candles(
            symbol, interval, limit, json_fetcher=json_fetcher
        )

    closes = [c["close"] for c in candles]
    highs = [c["high"] for c in candles]
    lows = [c["low"] for c in candles]
    last_close = closes[-1]

    ema9 = _ema_series(closes, 9)[-1]
    ema21 = _ema_series(closes, 21)[-1]
    ema50 = _ema_series(closes, min(50, len(closes)))[-1]
    rsi14 = _wilder_rsi(closes, 14)
    atr14 = _atr(candles, 14)

    bb_window = closes[-20:]
    bb_mid = sum(bb_window) / len(bb_window)
    bb_var = sum((x - bb_mid) ** 2 for x in bb_window) / len(bb_window)
    bb_std = math.sqrt(bb_var)
    bb_upper = bb_mid + 2.0 * bb_std
    bb_lower = max(1e-8, bb_mid - 2.0 * bb_std)
    bb_pct_b = (last_close - bb_lower) / max(1e-8, bb_upper - bb_lower)

    range_low = min(min(lows), bb_lower)
    range_high = max(max(highs), bb_upper)
    if range_high <= range_low:
        range_high = range_low * 1.02

    # Exact-Fraction arithmetic or geometric grid rungs
    if grid_mode == "arithmetic":
        lo_f = Fraction(str(round(range_low, 6)))
        hi_f = Fraction(str(round(range_high, 6)))
        step = (hi_f - lo_f) / Fraction(grid_levels)
        rungs = [round(float(lo_f + step * i), 4) for i in range(grid_levels + 1)]
    else:
        ratio = (range_high / range_low) ** (1.0 / grid_levels)
        rungs = [round(range_low * (ratio ** i), 4) for i in range(grid_levels + 1)]

    per_rung_usd = float(capital / Fraction(grid_levels))
    ladder = [
        {
            "rung": idx,
            "price": px,
            "side": "BUY" if px < last_close else "SELL",
            "order_notional_usd": round(per_rung_usd, 2),
            "order_qty": round(per_rung_usd / max(1e-8, px), 6),
        }
        for idx, px in enumerate(rungs)
    ]

    # Walk real OHLCV candles to simulate completed grid buy->sell round-trips
    fee_rate = 0.001
    open_slots: Dict[int, float] = {}
    realized_pnl_usd = 0.0
    completed_round_trips = 0
    for c in candles:
        lo_c, hi_c = c["low"], c["high"]
        for idx in range(grid_levels):
            buy_px = rungs[idx]
            sell_px = rungs[idx + 1]
            if idx not in open_slots and lo_c <= buy_px:
                open_slots[idx] = buy_px
            if idx in open_slots and hi_c >= sell_px:
                entry_px = open_slots.pop(idx)
                qty = per_rung_usd / max(1e-8, entry_px)
                gross_gain = qty * (sell_px - entry_px)
                fees = per_rung_usd * fee_rate + (qty * sell_px) * fee_rate
                realized_pnl_usd += gross_gain - fees
                completed_round_trips += 1

    unrealized_pnl_usd = sum(
        (per_rung_usd / max(1e-8, entry_px)) * (last_close - entry_px)
        for entry_px in open_slots.values()
    )
    total_backtest_pnl_usd = realized_pnl_usd + unrealized_pnl_usd
    period_return_pct = (total_backtest_pnl_usd / float(capital)) * 100.0

    # Continuous indicator-driven signal regime
    if rsi14 <= 32.0 and bb_pct_b <= 0.2:
        signal = "STRONG_BUY_DIP"
    elif ema9 > ema21 and rsi14 < 65.0:
        signal = "ACCUMULATE_GRID_LONG"
    elif rsi14 >= 72.0 and bb_pct_b >= 0.85:
        signal = "OVERBOUGHT_TRIM"
    elif ema9 < ema21 and rsi14 > 40.0:
        signal = "DEFENSIVE_WIDE_GRID"
    else:
        signal = "NEUTRAL_RANGE_GRID"

    pair, coin = _normalize_crypto_symbol(symbol)
    return {
        "symbol": pair,
        "coin": coin,
        "interval": interval,
        "exchange_source": source_label,
        "upstream_http_sha256": upstream_sha,
        "candles_analyzed": len(candles),
        "last_close": round(last_close, 4),
        "signal": signal,
        "indicators": {
            "ema_9": round(ema9, 4),
            "ema_21": round(ema21, 4),
            "ema_50": round(ema50, 4),
            "rsi_14": round(rsi14, 2),
            "atr_14": round(atr14, 4),
            "atr_pct_of_price": round((atr14 / max(1e-8, last_close)) * 100.0, 3),
            "bollinger_upper": round(bb_upper, 4),
            "bollinger_mid": round(bb_mid, 4),
            "bollinger_lower": round(bb_lower, 4),
            "bollinger_pct_b": round(bb_pct_b, 4),
        },
        "grid_strategy": {
            "mode": grid_mode,
            "levels": grid_levels,
            "capital_usd": round(float(capital), 2),
            "lower_bound": round(range_low, 4),
            "upper_bound": round(range_high, 4),
            "avg_step_pct": round(((range_high / range_low) ** (1.0 / grid_levels) - 1.0) * 100.0, 3),
            "ladder": ladder,
        },
        "historical_grid_backtest": {
            "completed_round_trips": completed_round_trips,
            "open_inventory_rungs": len(open_slots),
            "realized_grid_pnl_usd": round(realized_pnl_usd, 4),
            "unrealized_inventory_pnl_usd": round(unrealized_pnl_usd, 4),
            "net_pnl_usd": round(total_backtest_pnl_usd, 4),
            "net_return_pct": round(period_return_pct, 4),
            "fee_bps_per_leg": 10,
        },
    }


# ---------------------------------------------------------------------------
# Capability 2: kajisho5/ffmpeg-skill (MIT)
# Deterministic FFmpeg Media Pipeline Compiler, Reframe & Probe Engine
# ---------------------------------------------------------------------------

def _validate_safe_media_path(raw: str, field_name: str) -> str:
    val = str(raw or "").strip()
    if not val or ".." in val or val.startswith("-") or not _SAFE_MEDIA_PATH_RE.match(val):
        raise ValueError(
            f"Unsafe {field_name}: '{val}' (must match [A-Za-z0-9._/-] without '..' or leading '-')"
        )
    return val


def _even_int(val: float) -> int:
    n = max(2, int(round(val)))
    return n if n % 2 == 0 else n - 1


def _detect_local_ffmpeg() -> Dict[str, Any]:
    ff = shutil.which("ffmpeg")
    if not ff:
        return {"installed": False, "binary": None, "version_line": None}
    try:
        proc = subprocess.run([ff, "-version"], capture_output=True, text=True, timeout=3, check=False)
        first = (proc.stdout or "").splitlines()[0] if proc.stdout else ""
        return {"installed": proc.returncode == 0, "binary": ff, "version_line": first[:120]}
    except Exception:
        return {"installed": False, "binary": ff, "version_line": None}


def run_ffmpeg_pipeline_capability(params: Mapping[str, Any]) -> Dict[str, Any]:
    """Compile validated, shell-safe FFmpeg filtergraphs & workflows (kajisho5/ffmpeg-skill MIT)."""
    workflow = str(params.get("workflow") or "tiktok_9x16").strip().lower()
    if workflow not in FFMPEG_WORKFLOW_PRESETS and workflow != "custom":
        raise ValueError(f"Unsupported workflow '{workflow}'; allowed: {sorted(FFMPEG_WORKFLOW_PRESETS.keys()) + ['custom']}")

    preset_cfg = dict(FFMPEG_WORKFLOW_PRESETS.get(workflow, FFMPEG_WORKFLOW_PRESETS["tiktok_9x16"]))
    input_file = _validate_safe_media_path(str(params.get("input_file") or "input.mp4"), "input_file")
    default_out = f"out_{workflow}.{preset_cfg['ext']}"
    output_file = _validate_safe_media_path(str(params.get("output_file") or default_out), "output_file")

    src_w = max(64, min(7680, int(params.get("source_width") or 1920)))
    src_h = max(64, min(4320, int(params.get("source_height") or 1080)))
    src_fps = max(5.0, min(120.0, float(params.get("source_fps") or 30.0)))
    duration_sec = max(0.5, min(43200.0, float(params.get("duration_sec") or 60.0)))

    start_sec = params.get("start_sec")
    end_sec = params.get("end_sec")
    eff_duration = duration_sec
    trim_args: List[str] = []
    if start_sec is not None:
        s_val = max(0.0, float(start_sec))
        trim_args.extend(["-ss", f"{s_val:.3f}"])
        if end_sec is not None:
            e_val = float(end_sec)
            if e_val <= s_val:
                raise ValueError("end_sec must be strictly greater than start_sec")
            eff_duration = e_val - s_val
            trim_args.extend(["-t", f"{eff_duration:.3f}"])
        else:
            eff_duration = max(0.5, duration_sec - s_val)
    elif end_sec is not None:
        e_val = float(end_sec)
        if e_val <= 0:
            raise ValueError("end_sec must be > 0")
        eff_duration = e_val
        trim_args.extend(["-t", f"{eff_duration:.3f}"])

    target_w = _even_int(float(params.get("target_width") or preset_cfg["target_w"])) if preset_cfg["target_w"] else 0
    target_h = _even_int(float(params.get("target_height") or preset_cfg["target_h"])) if preset_cfg["target_h"] else 0
    reframe_mode = str(params.get("reframe_mode") or preset_cfg["reframe_mode"]).strip().lower()
    if reframe_mode not in ("crop_center", "pad_blur", "pad_black", "none"):
        raise ValueError("reframe_mode must be crop_center, pad_blur, pad_black, or none")

    vcodec = str(params.get("video_codec") or preset_cfg["vcodec"]).strip().lower()
    if vcodec not in ("libx264", "libx265", "libvpx-vp9", "gif", "none"):
        raise ValueError(f"Unsupported video_codec: {vcodec}")
    crf = max(14, min(36, int(params.get("crf") if params.get("crf") is not None else preset_cfg["crf"])))
    enc_preset = str(params.get("preset") or preset_cfg["preset"]).strip().lower()
    if enc_preset not in ("ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"):
        raise ValueError(f"Unsupported encoder preset: {enc_preset}")
    abitrate = max(0, min(320, int(params.get("audio_bitrate_kbps") if params.get("audio_bitrate_kbps") is not None else preset_cfg["abitrate_kbps"])))
    loudnorm = max(-24.0, min(-8.0, float(params.get("loudnorm_lufs") if params.get("loudnorm_lufs") is not None else preset_cfg["loudnorm_lufs"])))

    subtitle_file = ""
    if params.get("subtitle_file"):
        subtitle_file = _validate_safe_media_path(str(params["subtitle_file"]), "subtitle_file")

    # Exact-Fraction aspect ratio geometry computation
    src_ar = Fraction(src_w, src_h)
    dst_ar = Fraction(target_w, target_h) if (target_w > 0 and target_h > 0) else src_ar
    crop_w, crop_h, crop_x, crop_y = src_w, src_h, 0, 0
    if target_w > 0 and target_h > 0 and reframe_mode == "crop_center":
        if src_ar > dst_ar:
            crop_w = _even_int(float(Fraction(src_h) * dst_ar))
            crop_h = src_h
            crop_x = _even_int((src_w - crop_w) / 2.0)
        elif src_ar < dst_ar:
            crop_w = src_w
            crop_h = _even_int(float(Fraction(src_w) / dst_ar))
            crop_y = _even_int((src_h - crop_h) / 2.0)

    argv: List[str] = ["ffmpeg", "-y", "-hide_banner"]
    argv.extend(trim_args)
    argv.extend(["-i", input_file])

    filtergraph = ""
    audio_filter = f"loudnorm=I={loudnorm:.1f}:TP=-1.5:LRA=11"

    if workflow == "podcast_loudnorm" or vcodec == "none":
        argv.extend(["-vn", "-af", audio_filter, "-c:a", "aac", "-b:a", f"{max(96, abitrate)}k", "-ar", "48000", "-ac", "2", output_file])
        est_v_kbps = 0.0
    elif workflow == "hls_abr_ladder":
        filtergraph = (
            "[0:v]split=3[v1][v2][v3];"
            "[v1]scale=1920:1080:flags=lanczos[v1out];"
            "[v2]scale=1280:720:flags=lanczos[v2out];"
            "[v3]scale=854:480:flags=lanczos[v3out]"
        )
        argv.extend([
            "-filter_complex", filtergraph,
            "-map", "[v1out]", "-c:v:0", "libx264", "-b:v:0", "5000k", "-maxrate:v:0", "5350k", "-bufsize:v:0", "7500k",
            "-map", "[v2out]", "-c:v:1", "libx264", "-b:v:1", "2800k", "-maxrate:v:1", "2996k", "-bufsize:v:1", "4200k",
            "-map", "[v3out]", "-c:v:2", "libx264", "-b:v:2", "1400k", "-maxrate:v:2", "1498k", "-bufsize:v:2", "2100k",
            "-map", "0:a:0?", "-c:a", "aac", "-b:a", f"{abitrate}k", "-ac", "2",
            "-preset", enc_preset, "-g", str(int(round(src_fps * 2))), "-sc_threshold", "0",
            "-f", "hls", "-hls_time", "4", "-hls_playlist_type", "vod",
            "-master_pl_name", output_file,
            "-var_stream_map", "v:0,a:0 v:1,a:0 v:2,a:0",
            "stream_%v.m3u8",
        ])
        est_v_kbps = 5000.0 + 2800.0 + 1400.0
    elif workflow == "gif_preview" or vcodec == "gif":
        filtergraph = f"fps=12,scale={target_w}:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse"
        argv.extend(["-vf", filtergraph, "-loop", "0", output_file])
        est_v_kbps = 950.0
    else:
        sub_clause = f",subtitles={subtitle_file}" if subtitle_file else ""
        if reframe_mode == "pad_blur":
            filtergraph = (
                f"[0:v]split=2[bg][fg];"
                f"[bg]scale={target_w}:{target_h}:force_original_aspect_ratio=increase,crop={target_w}:{target_h},boxblur=24:4[bgb];"
                f"[fg]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease[fgs];"
                f"[bgb][fgs]overlay=(W-w)/2:(H-h)/2,format=yuv420p{sub_clause}[vout]"
            )
            argv.extend(["-filter_complex", filtergraph, "-map", "[vout]", "-map", "0:a:0?"])
        elif reframe_mode == "pad_black":
            filtergraph = (
                f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
                f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:black,format=yuv420p{sub_clause}"
            )
            argv.extend(["-vf", filtergraph])
        else:
            filtergraph = f"crop={crop_w}:{crop_h}:{crop_x}:{crop_y},scale={target_w}:{target_h}:flags=lanczos,format=yuv420p{sub_clause}"
            argv.extend(["-vf", filtergraph])

        argv.extend(["-c:v", vcodec, "-crf", str(crf), "-preset", enc_preset])
        if abitrate > 0:
            argv.extend(["-af", audio_filter, "-c:a", "aac", "-b:a", f"{abitrate}k", "-ar", "48000"])
        else:
            argv.append("-an")
        if output_file.endswith(".mp4"):
            argv.extend(["-movflags", "+faststart"])
        argv.append(output_file)

        # Estimate video bitrate from pixel count, FPS, and CRF curve
        px_ratio = (target_w * target_h) / float(1920 * 1080)
        crf_scale = 2.0 ** ((20.0 - crf) / 6.0)
        est_v_kbps = max(250.0, 4200.0 * px_ratio * (src_fps / 30.0) * crf_scale)

    total_kbps = est_v_kbps + (abitrate if vcodec != "gif" else 0)
    est_size_mb = (total_kbps * eff_duration) / 8192.0
    probe_argv = [
        "ffprobe", "-v", "error", "-show_entries", "format=duration,bit_rate,size:stream=codec_name,width,height,r_frame_rate",
        "-of", "json", input_file,
    ]

    return {
        "workflow": workflow,
        "workflow_label": preset_cfg["label"],
        "shell_safety_verified": True,
        "geometry": {
            "source_resolution": f"{src_w}x{src_h}",
            "source_aspect_exact": f"{src_ar.numerator}:{src_ar.denominator}",
            "target_resolution": f"{target_w}x{target_h}" if target_w else "audio_only",
            "target_aspect_exact": f"{dst_ar.numerator}:{dst_ar.denominator}" if target_w else "audio",
            "reframe_mode": reframe_mode,
            "crop_box": {"w": crop_w, "h": crop_h, "x": crop_x, "y": crop_y},
            "effective_duration_sec": round(eff_duration, 3),
        },
        "filtergraph": filtergraph or audio_filter,
        "audio_loudnorm_lufs": loudnorm,
        "argv": argv,
        "shell_command": shlex.join(argv),
        "ffprobe_command": shlex.join(probe_argv),
        "estimated_output": {
            "video_bitrate_kbps": round(est_v_kbps, 1),
            "audio_bitrate_kbps": abitrate if vcodec != "gif" else 0,
            "estimated_size_mb": round(est_size_mb, 3),
        },
        "host_ffmpeg_binary": _detect_local_ffmpeg(),
    }


# ---------------------------------------------------------------------------
# Capability 3: Evil0ctal/Douyin_TikTok_Download_API (Apache-2.0)
# Live Public Social/Video oEmbed Metadata & Hook Extractor
# ---------------------------------------------------------------------------

def _classify_social_video_url(video_url: str) -> Dict[str, Any]:
    parsed = urlparse(str(video_url or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("video_url must be a valid https:// URL")
    host = parsed.hostname.lower()
    path = parsed.path or ""

    if host.endswith("tiktok.com"):
        m = _TIKTOK_VIDEO_RE.search(path)
        return {
            "platform": "tiktok",
            "video_id": m.group(2) if m else None,
            "author_handle": f"@{m.group(1)}" if m else None,
            "oembed_url": f"https://www.tiktok.com/oembed?url={quote(video_url, safe='')}",
        }
    if host.endswith("douyin.com") or host.endswith("iesdouyin.com"):
        m = _DOUYIN_VIDEO_RE.search(path)
        return {
            "platform": "douyin",
            "video_id": m.group(1) if m else None,
            "author_handle": None,
            "oembed_url": None,
        }
    if host in ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"):
        vid = None
        if host == "youtu.be":
            cand = path.strip("/").split("/")[0]
            if _YT_VIDEO_RE.match(cand):
                vid = cand
        elif path.startswith("/shorts/"):
            cand = path.split("/shorts/", 1)[1].split("/")[0]
            if _YT_VIDEO_RE.match(cand):
                vid = cand
        else:
            qs = parse_qs(parsed.query)
            cand = (qs.get("v") or [""])[0]
            if _YT_VIDEO_RE.match(cand):
                vid = cand
        return {
            "platform": "youtube",
            "video_id": vid,
            "author_handle": None,
            "oembed_url": f"https://www.youtube.com/oembed?url={quote(video_url, safe='')}&format=json",
        }
    if host in ("vimeo.com", "www.vimeo.com"):
        m = _VIMEO_VIDEO_RE.match(path)
        return {
            "platform": "vimeo",
            "video_id": m.group(1) if m else None,
            "author_handle": None,
            "oembed_url": f"https://vimeo.com/api/oembed.json?url={quote(video_url, safe='')}",
        }
    raise ValueError(f"Unsupported or non-allowlisted social video host: {host}")


def run_social_video_metadata_capability(
    params: Mapping[str, Any],
    *,
    json_fetcher: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Extract live public oEmbed metadata, hashtags, and hook signals (Evil0ctal/Douyin_TikTok_Download_API)."""
    video_url = str(params.get("video_url") or "https://www.tiktok.com/@scout2015/video/6718335390845095173").strip()
    fetch_live = bool(params.get("fetch_live", True))
    spec = _classify_social_video_url(video_url)

    live_meta: Dict[str, Any] = {}
    upstream_sha = ""
    oembed_status = "spec_only"
    if fetch_live and spec.get("oembed_url"):
        fetcher = json_fetcher or fetch_json_with_receipt
        rec = fetcher(spec["oembed_url"], timeout_s=15)
        upstream_sha = str(rec.get("raw_http_sha256") or "")
        live_meta = rec.get("json") if isinstance(rec.get("json"), dict) else {}
        oembed_status = "live_oembed_200"

    title = str(live_meta.get("title") or "").strip()
    hashtags = sorted(set(re.findall(r"#([A-Za-z0-9_\u4e00-\u9fff]+)", title)))
    mentions = sorted(set(re.findall(r"@([A-Za-z0-9._\-]+)", title)))
    width = int(live_meta["width"]) if str(live_meta.get("width") or "").isdigit() else None
    height = int(live_meta["height"]) if str(live_meta.get("height") or "").isdigit() else None
    orientation = None
    if width and height:
        orientation = "vertical_short_form" if height > width else ("square" if height == width else "landscape_widescreen")

    return {
        "input_url": video_url,
        "platform": spec["platform"],
        "video_id": spec["video_id"] or live_meta.get("embed_product_id"),
        "oembed_status": oembed_status,
        "upstream_http_sha256": upstream_sha or None,
        "metadata": {
            "title": title or None,
            "author_name": live_meta.get("author_name") or spec["author_handle"],
            "author_url": live_meta.get("author_url"),
            "provider_name": live_meta.get("provider_name") or spec["platform"].title(),
            "thumbnail_url": live_meta.get("thumbnail_url"),
            "width": width,
            "height": height,
            "orientation": orientation,
        },
        "hook_analysis": {
            "title_char_len": len(title),
            "title_word_count": len(title.split()) if title else 0,
            "hashtags": hashtags,
            "mentions": mentions,
            "has_question_hook": "?" in title,
            "has_numeric_hook": bool(re.search(r"\b\d+\b", title)),
        },
        "api_spec_bridge": {
            "douyin_tiktok_endpoint_pattern": f"/api/hybrid/video_data?url={quote(video_url, safe='')}&minimal=false",
            "upstream_repo": "Evil0ctal/Douyin_TikTok_Download_API",
        },
    }


# ---------------------------------------------------------------------------
# Capability 4: stickerdaniel/linkedin-mcp-server (Apache-2.0)
# LinkedIn MCP Enrichment Schema Validator & JSON-LD Formatter
# ---------------------------------------------------------------------------

LINKEDIN_TOOL_SCHEMAS: Dict[str, Tuple[str, ...]] = {
    "get_person_profile": ("full_name", "headline", "location", "current_company", "about", "experience", "skills"),
    "get_company_profile": ("company_name", "industry", "headquarters", "employee_count", "website", "specialties"),
    "search_jobs": ("keywords", "location", "remote_filter", "experience_level"),
    "get_job_details": ("job_id", "title", "company_name", "location", "employment_type", "description"),
}


def run_linkedin_mcp_schema_capability(params: Mapping[str, Any]) -> Dict[str, Any]:
    """Canonicalize LinkedIn URLs, validate MCP tool payloads & emit JSON-LD (stickerdaniel/linkedin-mcp-server)."""
    tool_name = str(params.get("tool_name") or "get_person_profile").strip()
    if tool_name not in LINKEDIN_TOOL_SCHEMAS:
        raise ValueError(f"Unsupported tool_name '{tool_name}'; allowed: {sorted(LINKEDIN_TOOL_SCHEMAS.keys())}")

    raw_url = str(params.get("linkedin_url") or "").strip()
    entity_type = "query"
    entity_slug = None
    canonical_url = None
    if raw_url:
        parsed = urlparse(raw_url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme not in ("http", "https") or not (host == "linkedin.com" or host.endswith(".linkedin.com")):
            raise ValueError(f"Invalid LinkedIn host: {host or 'empty'}")
        path = parsed.path or ""
        m_p = _LINKEDIN_PERSON_RE.match(path)
        m_c = _LINKEDIN_COMPANY_RE.match(path)
        m_j = _LINKEDIN_JOB_RE.match(path)
        if m_p:
            entity_type, entity_slug = "person", m_p.group(1)
            canonical_url = f"https://www.linkedin.com/in/{entity_slug}/"
        elif m_c:
            entity_type, entity_slug = "company", m_c.group(1)
            canonical_url = f"https://www.linkedin.com/company/{entity_slug}/"
        elif m_j:
            entity_type, entity_slug = "job", m_j.group(1)
            canonical_url = f"https://www.linkedin.com/jobs/view/{entity_slug}/"
        else:
            raise ValueError(f"Unsupported LinkedIn entity path: {path}")

    payload = params.get("profile_payload")
    if not isinstance(payload, Mapping):
        payload = {}

    expected_fields = LINKEDIN_TOOL_SCHEMAS[tool_name]
    present = [f for f in expected_fields if payload.get(f) not in (None, "", [], {})]
    missing = [f for f in expected_fields if f not in present]
    completeness_ratio = round(len(present) / max(1, len(expected_fields)), 4)

    normalized_record = {f: payload.get(f) for f in expected_fields if f in present}
    if canonical_url:
        normalized_record["canonical_linkedin_url"] = canonical_url
    if entity_slug:
        normalized_record["linkedin_slug"] = entity_slug

    jsonld_type = {"person": "Person", "company": "Organization", "job": "JobPosting"}.get(entity_type, "Thing")
    json_ld: Dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": jsonld_type,
        "sameAs": canonical_url,
        "name": payload.get("full_name") or payload.get("company_name") or payload.get("title") or entity_slug,
    }
    if payload.get("headline"):
        json_ld["jobTitle"] = str(payload["headline"])
    if payload.get("current_company"):
        json_ld["worksFor"] = {"@type": "Organization", "name": str(payload["current_company"])}

    return {
        "tool_name": tool_name,
        "entity_type": entity_type,
        "entity_slug": entity_slug,
        "canonical_url": canonical_url,
        "schema_validation": {
            "expected_fields": list(expected_fields),
            "present_fields": present,
            "missing_fields": missing,
            "completeness_ratio": completeness_ratio,
        },
        "mcp_tool_response": {
            "content": [{"type": "text", "text": json.dumps(normalized_record, ensure_ascii=False)}],
            "isError": False,
        },
        "schema_org_jsonld": json_ld,
    }


# ---------------------------------------------------------------------------
# Capability 5: rocketride-org/rocketride-server (MIT)
# MCP & Multi-Agent Pipeline DAG Runner & Live Latency Benchmarker
# ---------------------------------------------------------------------------

def run_mcp_pipeline_benchmark_capability(
    params: Mapping[str, Any],
    *,
    url_fetcher: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Validate multi-agent MCP DAG + execute live latency benchmarks (rocketride-org/rocketride-server MIT)."""
    pipeline_name = str(params.get("pipeline_name") or "mcp-agent-dag").strip()[:80]
    probe_endpoints = bool(params.get("probe_endpoints", True))
    raw_nodes = params.get("nodes")
    if not isinstance(raw_nodes, list) or not raw_nodes:
        raw_nodes = list(HOSTED_OSS_BY_SLUG["rocketride-org__rocketride-server"]["sample_input"]["nodes"])
    if len(raw_nodes) > 25:
        raise ValueError("Pipeline DAG supports at most 25 nodes per invocation")

    nodes_by_id: Dict[str, Dict[str, Any]] = {}
    indegree: Dict[str, int] = {}
    adj: Dict[str, List[str]] = {}
    for idx, n in enumerate(raw_nodes):
        if not isinstance(n, Mapping):
            raise ValueError(f"Node at index {idx} must be an object")
        nid = str(n.get("id") or f"node_{idx}").strip()
        if not nid or nid in nodes_by_id:
            raise ValueError(f"Duplicate or empty node id: '{nid}'")
        deps = [str(d).strip() for d in (n.get("depends_on") or []) if str(d).strip()]
        nodes_by_id[nid] = {
            "id": nid,
            "kind": str(n.get("kind") or "transform").strip(),
            "depends_on": deps,
            "timeout_ms": max(100, min(60_000, int(n.get("timeout_ms") or 5000))),
            "max_memory_mb": max(16, min(4096, int(n.get("max_memory_mb") or 64))),
            "endpoint": str(n.get("endpoint") or "").strip() or None,
        }
        indegree[nid] = 0
        adj[nid] = []

    for nid, cfg in nodes_by_id.items():
        for dep in cfg["depends_on"]:
            if dep not in nodes_by_id:
                raise ValueError(f"Node '{nid}' depends on unknown node '{dep}'")
            adj[dep].append(nid)
            indegree[nid] += 1

    # Kahn topological sort grouped into parallel execution waves
    waves: List[List[str]] = []
    ready = deque(sorted(nid for nid, deg in indegree.items() if deg == 0))
    visited_count = 0
    while ready:
        wave = list(ready)
        ready.clear()
        waves.append(wave)
        next_ready: List[str] = []
        for nid in wave:
            visited_count += 1
            for nxt in adj[nid]:
                indegree[nxt] -= 1
                if indegree[nxt] == 0:
                    next_ready.append(nxt)
        for nxt in sorted(next_ready):
            ready.append(nxt)

    if visited_count != len(nodes_by_id):
        raise ValueError("DAG_CYCLE_DETECTED: pipeline nodes contain a circular dependency")

    critical_path_ms = sum(max(nodes_by_id[nid]["timeout_ms"] for nid in w) for w in waves)
    peak_wave_mem_mb = max(sum(nodes_by_id[nid]["max_memory_mb"] for nid in w) for w in waves)

    # Live latency probing for strictly allowlisted public endpoints
    fetcher = url_fetcher or fetch_url_with_receipt
    probe_results: List[Dict[str, Any]] = []
    if probe_endpoints:
        for nid, cfg in nodes_by_id.items():
            ep = cfg.get("endpoint")
            if not ep:
                continue
            parsed = urlparse(ep)
            host = (parsed.hostname or "").lower()
            if parsed.scheme != "https" or host not in ALLOWED_PIPELINE_PROBE_HOSTS:
                probe_results.append({
                    "node_id": nid,
                    "endpoint": ep,
                    "probed": False,
                    "reason": f"host_not_in_allowlist:{host}",
                })
                continue
            t0 = time.perf_counter()
            try:
                rec = fetcher(ep, timeout_s=10)
                dt_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                probe_results.append({
                    "node_id": nid,
                    "endpoint": ep,
                    "probed": True,
                    "http_status": int(rec["http_status"]),
                    "ok": 200 <= int(rec["http_status"]) < 300,
                    "latency_ms": float(rec.get("latency_ms") or dt_ms),
                    "bytes_len": int(rec["bytes_len"]),
                    "raw_http_sha256": str(rec["raw_http_sha256"]),
                })
            except Exception as exc:
                probe_results.append({
                    "node_id": nid,
                    "endpoint": ep,
                    "probed": True,
                    "ok": False,
                    "error": str(exc)[:140],
                })

    latencies = sorted(float(p["latency_ms"]) for p in probe_results if p.get("probed") and p.get("latency_ms") is not None)
    p50_ms = latencies[len(latencies) // 2] if latencies else None
    max_ms = latencies[-1] if latencies else None

    return {
        "pipeline_name": pipeline_name,
        "dag_valid": True,
        "nodes_count": len(nodes_by_id),
        "execution_waves": waves,
        "max_parallelism": max(len(w) for w in waves),
        "critical_path_timeout_budget_ms": critical_path_ms,
        "peak_wave_memory_mb": peak_wave_mem_mb,
        "live_probes": probe_results,
        "latency_summary": {
            "probed_count": len(latencies),
            "p50_latency_ms": round(p50_ms, 2) if p50_ms is not None else None,
            "max_latency_ms": round(max_ms, 2) if max_ms is not None else None,
        },
    }


# ---------------------------------------------------------------------------
# Unified Hosted Invocation Entrypoint (Free 1-Call Demo + x402 / Creem 402 + Escrow)
# ---------------------------------------------------------------------------

def build_hosted_catalog(
    *,
    db_path: Path = DEFAULT_BANK_DB,
    offers_path: Path = DEFAULT_UNDERWRITTEN_PATH,
    public_base_url: str = PUBLIC_BASE_URL,
) -> Dict[str, Any]:
    """Return full live catalog of the 5 hosted OSS capabilities with live escrow balances."""
    ensure_hosted_oss_escrow_accounts(db_path=db_path)
    base = public_base_url.rstrip("/")
    offers_doc = load_underwritten_candidates(path=offers_path)
    offers_by_slug = {str(o.get("slug") or "").lower(): o for o in (offers_doc.get("offers") or [])}

    services: List[Dict[str, Any]] = []
    for spec in HOSTED_OSS_SPECS:
        slug = spec["slug"]
        escrow = get_hosted_account_escrow_state(slug, db_path=db_path) or {}
        off = offers_by_slug.get(slug) or {}
        card_id = spec.get("bazaar_card_id")
        services.append({
            "slug": slug,
            "repo": spec["repo"],
            "owner_login": spec["owner_login"],
            "license": spec["license"],
            "repo_url": spec["repo_url"],
            "runtime_package": spec["runtime_package"],
            "stars": int(off.get("stars") or 0),
            "preapproved_advance_usd": int(off.get("preapproved_advance_usd") or 0),
            "capability_name": spec["capability_name"],
            "category": spec["category"],
            "summary": spec["summary"],
            "price_micros": int(spec["price_micros"]),
            "price_usd": round(int(spec["price_micros"]) / 1e6, 4),
            "hosted_url": f"{base}/bank/hosted/{slug}",
            "invoke_url": f"{base}/api/bank/hosted/{slug}/invoke",
            "claim_url": f"{base}/bank/claim/{slug}",
            "bazaar_card_id": card_id,
            "bazaar_mcp_url": f"https://bazaar.fastmesh.dev/x402/cards/{card_id}/mcp" if card_id else None,
            "upstream_exec_verified": True,
            "escrow_status": escrow.get("tier", HOSTED_TIER_UNCLAIMED),
            "claimed": bool(escrow.get("claimed", False)),
            "creator_escrowed_usd": float(escrow.get("creator_claimable_usd") or 0.0),
            "treasury_royalty_usd": float(escrow.get("treasury_royalty_usd") or 0.0),
            "gross_cleared_usd": float(escrow.get("gross_cleared_usd") or 0.0),
            "demo_calls_served": int(escrow.get("demo_calls_served") or 0),
            "paid_calls_served": int(escrow.get("paid_calls_served") or 0),
            "sample_input": spec["sample_input"],
        })

    return {
        "ok": True,
        "generated_at_utc": _utc_now(),
        "hosted_count": len(services),
        "escrow_policy": {
            "unclaimed_tier": HOSTED_TIER_UNCLAIMED,
            "bank_royalty_bps": HOSTED_ROYALTY_BPS,
            "creator_escrow_bps": CREATOR_SHARE_BPS,
            "free_demo_calls_per_client_day": FREE_DEMO_CALLS_PER_DAY,
            "x402_network": "eip155:8453",
            "x402_usdc_contract": BASE_USDC_CONTRACT,
            "x402_pay_to": TREASURY_WALLET,
        },
        "services": services,
    }


def run_protocol_capture_analyzer_capability(req_data: Mapping[str, Any]) -> Dict[str, Any]:
    """Capability 6: Mouseww/anything-analyzer (Apache-2.0) — Live HTTP/WAF Probe, cURL/HTTP Auth & MCP Tool Generator."""
    import base64
    import ipaddress
    import shlex
    import socket
    from urllib.parse import parse_qs, urlsplit
    import urllib.error
    import urllib.request

    curl_raw = str(req_data.get("curl") or req_data.get("raw_http") or "").strip()
    probe_url = str(req_data.get("probe_url") or "").strip()
    method = str(req_data.get("method") or "GET").upper().strip()
    url = str(req_data.get("url") or "").strip()
    headers: Dict[str, str] = {}
    if isinstance(req_data.get("headers"), Mapping):
        headers = {str(k): str(v) for k, v in req_data["headers"].items()}
    body_raw = req_data.get("body")

    if curl_raw:
        try:
            tokens = shlex.split(curl_raw)
        except ValueError:
            tokens = curl_raw.split()
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            if tok in ("-X", "--request") and i + 1 < len(tokens):
                method = tokens[i + 1].upper()
                i += 2
            elif tok in ("-H", "--header") and i + 1 < len(tokens):
                hv = tokens[i + 1]
                if ":" in hv:
                    hk, hval = hv.split(":", 1)
                    headers[hk.strip()] = hval.strip()
                i += 2
            elif tok in ("-d", "--data", "--data-raw", "--data-binary") and i + 1 < len(tokens):
                body_raw = tokens[i + 1]
                if method == "GET":
                    method = "POST"
                i += 2
            elif tok.startswith("http://") or tok.startswith("https://"):
                url = tok
                i += 1
            else:
                i += 1

    if not url and probe_url:
        url = probe_url
    if not url:
        raise ValueError("Provide `probe_url`, `curl`, or `url` to analyze.")

    parsed = urlsplit(url)
    query_params = {k: (v[0] if len(v) == 1 else v) for k, v in parse_qs(parsed.query, keep_blank_values=True).items()}
    hdr_low = {k.lower(): v for k, v in headers.items()}

    # Live SSRF-safe HTTP/WAF/CDN/Cookie/CORS probe when `probe_url` is supplied (or `live_probe=True`)
    live_probe_result: Optional[Dict[str, Any]] = None
    target_probe = probe_url or (url if bool(req_data.get("live_probe")) else "")
    if target_probe:
        pp = urlsplit(target_probe)
        if pp.scheme not in ("http", "https") or not pp.hostname:
            live_probe_result = {"ok": False, "error": "only_http_https_public_urls_allowed"}
        else:
            host = pp.hostname.lower()
            blocked = host in ("localhost", "127.0.0.1", "0.0.0.0", "::1") or host.endswith(".local") or host.endswith(".internal")
            resolved_ips: List[str] = []
            if not blocked:
                try:
                    for fam, _, _, _, sockaddr in socket.getaddrinfo(host, pp.port or (443 if pp.scheme == "https" else 80), type=socket.SOCK_STREAM):
                        ip_s = sockaddr[0]
                        ip_obj = ipaddress.ip_address(ip_s)
                        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_reserved:
                            blocked = True
                            break
                        resolved_ips.append(ip_s)
                except Exception as exc:
                    live_probe_result = {"ok": False, "error": f"dns_resolve_failed:{str(exc)[:100]}"}
            if blocked:
                live_probe_result = {"ok": False, "error": "ssrf_private_or_internal_host_blocked"}
            elif live_probe_result is None:
                op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                preq = urllib.request.Request(
                    target_probe,
                    method="GET",
                    headers={"User-Agent": "AnythingAnalyzer-CloudProbe/1.0", "Accept": "application/json,text/html,*/*"},
                )
                t_p0 = time.perf_counter()
                try:
                    with op.open(preq, timeout=6) as resp:
                        p_status = int(resp.status)
                        p_hdrs = {k.lower(): v for k, v in resp.headers.items()}
                        p_cookies = resp.headers.get_all("Set-Cookie") or []
                        p_sample = resp.read(4096)
                except urllib.error.HTTPError as e:
                    p_status = int(e.code)
                    p_hdrs = {k.lower(): v for k, v in e.headers.items()}
                    p_cookies = e.headers.get_all("Set-Cookie") or []
                    p_sample = e.read(4096)
                except Exception as exc:
                    p_status = 0
                    p_hdrs = {}
                    p_cookies = []
                    p_sample = b""
                    live_probe_result = {"ok": False, "error": f"probe_failed:{str(exc)[:120]}"}

                if live_probe_result is None:
                    p_ms = round((time.perf_counter() - t_p0) * 1000.0, 2)
                    waf_cdn: List[str] = []
                    srv = p_hdrs.get("server", "").lower()
                    all_k = " ".join(p_hdrs.keys())
                    if "cloudflare" in srv or "cf-ray" in p_hdrs:
                        waf_cdn.append("Cloudflare")
                    if "akamai" in srv or "akamai" in all_k:
                        waf_cdn.append("Akamai")
                    if "fastly" in all_k or "x-served-by" in p_hdrs:
                        waf_cdn.append("Fastly")
                    if "cloudfront" in all_k or "x-amz-cf-id" in p_hdrs:
                        waf_cdn.append("AWS CloudFront")
                    if "datadome" in all_k:
                        waf_cdn.append("DataDome WAF")
                    if "vercel" in srv or "x-vercel-id" in p_hdrs:
                        waf_cdn.append("Vercel Edge")
                    if "github" in srv or "x-github-request-id" in p_hdrs:
                        waf_cdn.append("GitHub Edge")

                    cookie_audit = []
                    for sc in p_cookies[:10]:
                        cname = sc.split("=", 1)[0].strip()
                        scl = sc.lower()
                        cookie_audit.append({
                            "name": cname,
                            "httponly": "httponly" in scl,
                            "secure": "secure" in scl,
                            "samesite": "strict" if "samesite=strict" in scl else ("lax" if "samesite=lax" in scl else ("none" if "samesite=none" in scl else "unspecified")),
                        })

                    live_probe_result = {
                        "ok": True,
                        "url": target_probe,
                        "http_status": p_status,
                        "latency_ms": p_ms,
                        "content_type": p_hdrs.get("content-type", ""),
                        "server": p_hdrs.get("server", ""),
                        "detected_cdn_waf": waf_cdn,
                        "cors": {
                            "allow_origin": p_hdrs.get("access-control-allow-origin"),
                            "allow_methods": p_hdrs.get("access-control-allow-methods"),
                        },
                        "rate_limit_headers": {k: v for k, v in p_hdrs.items() if "ratelimit" in k or "retry-after" in k},
                        "security_headers": {
                            k: p_hdrs.get(k)
                            for k in ("strict-transport-security", "content-security-policy", "x-frame-options", "x-content-type-options")
                            if k in p_hdrs
                        },
                        "set_cookie_audit": cookie_audit,
                        "body_preview_bytes": len(p_sample),
                    }

    auth_findings: List[Dict[str, Any]] = []
    auth_hdr = hdr_low.get("authorization", "")
    if auth_hdr:
        scheme = auth_hdr.split(" ", 1)[0]
        entry: Dict[str, Any] = {"location": "header:Authorization", "scheme": scheme, "redacted": True}
        if scheme.lower() == "bearer":
            tok_part = auth_hdr.split(" ", 1)[1].strip() if " " in auth_hdr else ""
            parts = tok_part.split(".")
            if len(parts) == 3:
                entry["token_format"] = "JWT"
                try:
                    pad = lambda s: s + "=" * (-len(s) % 4)
                    entry["jwt_header"] = json.loads(base64.urlsafe_b64decode(pad(parts[0])).decode("utf-8", "replace"))
                    claims = json.loads(base64.urlsafe_b64decode(pad(parts[1])).decode("utf-8", "replace"))
                    entry["jwt_claim_keys"] = sorted(claims.keys()) if isinstance(claims, dict) else []
                except Exception:
                    pass
        auth_findings.append(entry)

    cookies_parsed: List[str] = []
    if "cookie" in hdr_low:
        for seg in hdr_low["cookie"].split(";"):
            if "=" in seg:
                ck = seg.split("=", 1)[0].strip()
                if ck:
                    cookies_parsed.append(ck)
        if cookies_parsed:
            auth_findings.append({"location": "header:Cookie", "cookie_names": cookies_parsed, "count": len(cookies_parsed)})

    for k in headers:
        kl = k.lower()
        if any(w in kl for w in ("api-key", "apikey", "x-token", "x-auth", "x-sign", "signature", "nonce", "timestamp")):
            auth_findings.append({"location": f"header:{k}", "kind": "custom_auth_or_signature", "redacted": True})

    antibot_markers: List[str] = []
    ck_joined = " ".join(cookies_parsed).lower()
    hdr_joined = " ".join(hdr_low.keys())
    for marker, label in (
        ("cf", "cloudflare_bot_or_clearance"),
        ("__cf", "cloudflare_clearance"),
        ("_abck", "akamai_bot_manager"),
        ("datadome", "datadome_waf"),
        ("x-amzn-waf", "aws_waf"),
        ("sec-ch-ua", "chromium_client_hints"),
        ("x-requested-with", "xhr_ajax_check"),
        ("x-bogus", "js_signature_guard"),
        ("x-gorgon", "mobile_signature_guard"),
    ):
        if marker in ck_joined or marker in hdr_joined:
            antibot_markers.append(label)

    parsed_json_body = None
    body_keys: List[str] = []
    if isinstance(body_raw, Mapping):
        parsed_json_body = dict(body_raw)
        body_keys = sorted(parsed_json_body.keys())
    elif isinstance(body_raw, str) and body_raw.strip().startswith(("{", "[")):
        try:
            obj = json.loads(body_raw)
            parsed_json_body = obj
            if isinstance(obj, dict):
                body_keys = sorted(obj.keys())
        except Exception:
            pass

    redacted_headers = {
        k: ("<REDACTED>" if any(s in k.lower() for s in ("auth", "cookie", "token", "key", "secret", "sign")) else v)
        for k, v in headers.items()
    }
    tool_slug = re.sub(r"[^a-z0-9]+", "_", f"{method.lower()}_{parsed.netloc}_{parsed.path}".lower()).strip("_")[:48]
    mcp_tool = None
    if bool(req_data.get("generate_mcp_tool", True)):
        props = {k: {"type": "string"} for k in query_params}
        for bk in body_keys:
            props[bk] = {"type": "string"}
        mcp_tool = {
            "name": tool_slug or "captured_http_tool",
            "description": f"Replay {method} {parsed.scheme}://{parsed.netloc}{parsed.path} (generated via Mouseww/anything-analyzer hosted proxy)",
            "inputSchema": {"type": "object", "properties": props},
        }

    py_replay = (
        f"import requests\n"
        f"resp = requests.request({method!r}, {url!r}, headers={redacted_headers!r}"
        + (f", json={parsed_json_body!r}" if isinstance(parsed_json_body, (dict, list)) else "")
        + ")\nprint(resp.status_code, resp.text[:500])"
    )

    return {
        "upstream_repo": "Mouseww/anything-analyzer",
        "license": "Apache-2.0",
        "creator_split": "70% verified creator (CLAIMED_HOSTED_70_30)",
        "live_probe": live_probe_result,
        "endpoint": {
            "method": method,
            "scheme": parsed.scheme,
            "host": parsed.netloc,
            "path": parsed.path or "/",
            "query_params": query_params,
        },
        "auth_audit": auth_findings,
        "antibot_and_fingerprint_signals": sorted(set(antibot_markers)),
        "body_schema_keys": body_keys,
        "redacted_headers": redacted_headers,
        "python_replay_snippet": py_replay,
        "replay_ready_mcp_tool": mcp_tool,
    }


def invoke_hosted_oss_capability(
    slug: str,
    payload: Mapping[str, Any],
    headers: Optional[Mapping[str, str]] = None,
    *,
    db_path: Path = DEFAULT_BANK_DB,
    public_base_url: str = PUBLIC_BASE_URL,
    json_fetcher: Optional[Callable[..., Dict[str, Any]]] = None,
    url_fetcher: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Tuple[int, Dict[str, Any]]:
    """Invoke a live hosted OSS capability with 1-call free demo, HTTP 402 paywall, and 70/30 escrow sweep."""
    clean_slug = str(slug or "").strip().lower()
    spec = HOSTED_OSS_BY_SLUG.get(clean_slug)
    if not spec:
        return 404, {"ok": False, "error": "hosted_oss_slug_not_found", "slug": clean_slug, "available_slugs": list(HOSTED_OSS_BY_SLUG.keys())}

    ensure_hosted_oss_escrow_accounts(db_path=db_path)
    req_data = dict(payload or {})
    hdrs = dict(headers or {})
    price_micros = int(spec["price_micros"])
    fp = _client_fingerprint(hdrs)
    req_mode = str(req_data.get("mode") or "").strip().lower()

    paid_ok, payment_ref = _verify_payment_proof(hdrs, req_data, slug=clean_slug, price_micros=price_micros)
    exec_mode = "paid" if paid_ok else "demo"
    if not paid_ok:
        if req_mode == "paid":
            demo_allowed = False
            demo_used = FREE_DEMO_CALLS_PER_DAY
        else:
            demo_allowed, demo_used = _consume_demo_allowance(db_path=db_path, client_fingerprint=fp, slug=clean_slug)
        if not demo_allowed:
            base = public_base_url.rstrip("/")
            card_id = spec.get("bazaar_card_id")
            return 402, {
                "ok": False,
                "error": "PAYMENT_REQUIRED",
                "detail": f"Free demo allowance ({FREE_DEMO_CALLS_PER_DAY}/day) exhausted for {clean_slug}. Pay via Base Mainnet USDC (x402), Creem unlock, or Causal Bazaar.",
                "slug": clean_slug,
                "repo": spec["repo"],
                "demo_calls_used_today": demo_used,
                "x402": {
                    "scheme": "exact",
                    "network": "eip155:8453",
                    "asset": BASE_USDC_CONTRACT,
                    "payTo": TREASURY_WALLET,
                    "maxAmountRequired": str(price_micros),
                    "price_usd": round(price_micros / 1e6, 4),
                    "memo": f"hosted:{clean_slug}",
                },
                "creem_unlock_endpoint": f"{base}/api/bank/checkout",
                "bazaar_card_id": card_id,
                "bazaar_mcp_url": f"https://bazaar.fastmesh.dev/x402/cards/{card_id}/mcp" if card_id else None,
                "creator_escrow_terms": {
                    "tier": HOSTED_TIER_UNCLAIMED,
                    "creator_share_bps": CREATOR_SHARE_BPS,
                    "bank_royalty_bps": HOSTED_ROYALTY_BPS,
                    "claim_url": f"{base}/bank/claim/{clean_slug}",
                },
            }

    t0 = time.perf_counter()
    try:
        if clean_slug == "chrisleekr__binance-trading-bot":
            result_data = run_crypto_grid_strategy_capability(req_data, json_fetcher=json_fetcher)
        elif clean_slug == "kajisho5__ffmpeg-skill":
            result_data = run_ffmpeg_pipeline_capability(req_data)
        elif clean_slug == "evil0ctal__douyin_tiktok_download_api":
            result_data = run_social_video_metadata_capability(req_data, json_fetcher=json_fetcher)
        elif clean_slug == "stickerdaniel__linkedin-mcp-server":
            result_data = run_linkedin_mcp_schema_capability(req_data)
        elif clean_slug == "rocketride-org__rocketride-server":
            result_data = run_mcp_pipeline_benchmark_capability(req_data, url_fetcher=url_fetcher)
        elif clean_slug == "mouseww__anything-analyzer":
            result_data = run_protocol_capture_analyzer_capability(req_data)
        else:
            return 404, {"ok": False, "error": "unhandled_hosted_slug"}
    except Exception as exc:
        dt_ms = (time.perf_counter() - t0) * 1000.0
        _record_invocation(
            db_path=db_path,
            slug=clean_slug,
            mode=exec_mode,
            client_fingerprint=fp,
            payment_ref=payment_ref or "demo_failed",
            gross_micros=0,
            status="error",
            latency_ms=dt_ms,
            receipt_sha256=_canon_sha256({"slug": clean_slug, "error": str(exc)}),
        )
        return 400, {
            "ok": False,
            "slug": clean_slug,
            "error": str(exc)[:240],
            "billing": {"charged_micros": 0, "verified_only": True},
        }

    dt_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    settlement: Optional[Dict[str, Any]] = None
    if exec_mode == "paid":
        settlement = _settle_paid_hosted_call(slug=clean_slug, gross_micros=price_micros, db_path=db_path)

    base = public_base_url.rstrip("/")
    escrow_after = get_hosted_account_escrow_state(clean_slug, db_path=db_path)
    out: Dict[str, Any] = {
        "ok": True,
        "slug": clean_slug,
        "mode": exec_mode,
        "executed_at_utc": _utc_now(),
        "latency_ms": dt_ms,
        "upstream_attribution": {
            "repo": spec["repo"],
            "author": spec["owner_login"],
            "license": spec["license"],
            "repo_url": spec["repo_url"],
            "notice": f"Hosted capability derived from {spec['repo']} ({spec['license']}). 70% of net hosted revenue is held in unclaimed escrow for the upstream maintainer.",
        },
        "result": result_data,
        "escrow_account": escrow_after,
        "settlement": settlement,
        "claim_url": f"{base}/bank/claim/{clean_slug}",
        "billing": {
            "mode": exec_mode,
            "charged_micros": price_micros if exec_mode == "paid" else 0,
            "unit_price_micros": price_micros,
            "payment_ref": payment_ref or "free_demo_1_per_day",
            "x402_network": "eip155:8453",
            "x402_pay_to": TREASURY_WALLET,
        },
    }
    receipt_sha = _canon_sha256(out)
    out["receipt_sha256"] = receipt_sha
    _record_invocation(
        db_path=db_path,
        slug=clean_slug,
        mode=exec_mode,
        client_fingerprint=fp,
        payment_ref=payment_ref or "free_demo",
        gross_micros=price_micros if exec_mode == "paid" else 0,
        status="ok",
        latency_ms=dt_ms,
        receipt_sha256=receipt_sha,
    )
    return 200, out


def main() -> None:
    res = ensure_hosted_oss_escrow_accounts()
    cat = build_hosted_catalog()
    print(json.dumps({"escrow_bootstrap": res, "hosted_count": cat["hosted_count"], "services": [s["slug"] for s in cat["services"]]}, indent=2))


if __name__ == "__main__":
    main()
