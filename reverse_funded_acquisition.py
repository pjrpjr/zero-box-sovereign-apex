#!/usr/bin/env python3
"""Engine 4A: Reverse Funded Acquisition Scanner (`reverse_funded_acquisition.py`).

Instead of building a passive signup form and waiting for external authors to show up,
24x7 scans GitHub for high-star ($0-monetized) AI agents, trading bots, and MCP tools,
computes deterministic pre-approved Capital Advance lines & 30%-50% Royalty Claim offers,
and prepares live claim URLs to pitch external creators with pre-validated demand.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Dict, List
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from net_pipe import fetch_json_with_receipt

DEFAULT_OFFERS_PATH = ROOT / "state" / "acquisition_offers.json"
DEFAULT_QUERIES = (
    "mcp server stars:>400 archived:false",
    "ai agent trading bot stars:>500 archived:false",
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _resolve_gh_token_in_memory() -> str:
    for env_k in ("GITHUB_TOKEN", "GH_TOKEN"):
        val = os.environ.get(env_k, "").strip()
        if val:
            return val
    try:
        proc = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=5, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except OSError:
        pass
    return ""


def score_preapproved_credit_line(stars: int, forks: int, has_homepage: bool, topics: List[str]) -> Dict[str, Any]:
    """Compute deterministic pre-approved Capital Advance ceiling & royalty tier."""
    monetization_fit = 55
    topic_blob = " ".join(t.lower() for t in topics)
    if any(k in topic_blob for k in ("trading", "arbitrage", "defi", "crypto", "polymarket")):
        monetization_fit += 30
    elif any(k in topic_blob for k in ("mcp", "agent", "automation", "scraper")):
        monetization_fit += 22
    if not has_homepage:
        monetization_fit += 10  # Unmonetized distribution gap

    base_credit = min(25_000, max(500, int((stars * 0.65) + (forks * 1.5))))
    return {
        "monetization_gap_score": min(100, monetization_fit),
        "preapproved_advance_usd": base_credit,
        "fork_velocity_ratio": round(forks / max(1, stars), 4),
        "credit_per_star_usd": round(base_credit / max(1, stars), 4),
    }


def scan_unmonetized_high_star_agents(per_query: int = 12) -> Dict[str, Any]:
    """Scan live GitHub API for high-star unmonetized AI agent / trading repos."""
    token = _resolve_gh_token_in_memory()
    hdrs: Dict[str, str] = {"Accept": "application/vnd.github+json"}
    if token:
        hdrs["Authorization"] = f"Bearer {token}"

    seen: set[str] = set()
    offers: List[Dict[str, Any]] = []
    receipts: List[str] = []

    for q in DEFAULT_QUERIES:
        url = f"https://api.github.com/search/repositories?q={quote(q)}&sort=stars&order=desc&per_page={per_query}"
        try:
            rec = fetch_json_with_receipt(url, headers=hdrs, timeout_s=20)
            receipts.append(rec["raw_http_sha256"])
            for item in (rec["json"].get("items") or []):
                full_name = str(item.get("full_name") or "")
                if not full_name or full_name in seen or full_name.startswith("pjrpjr/"):
                    continue
                seen.add(full_name)
                stars = int(item.get("stargazers_count") or 0)
                forks = int(item.get("forks_count") or 0)
                if stars < 400:
                    continue
                topics = list(item.get("topics") or [])
                terms = score_preapproved_credit_line(stars, forks, bool(item.get("homepage")), topics)
                slug = full_name.replace("/", "__").lower()
                offers.append({
                    "repo": full_name,
                    "slug": slug,
                    "html_url": str(item.get("html_url") or ""),
                    "description": str(item.get("description") or "")[:180],
                    "stars": stars,
                    "forks": forks,
                    "language": str(item.get("language") or "Python"),
                    "license": str(((item.get("license") or {}).get("spdx_id")) or "UNKNOWN"),
                    **terms,
                    "claim_path": f"bank/index.html#offer-{slug}",
                })
        except Exception:
            continue

    offers.sort(key=lambda x: (x["monetization_gap_score"], x["stars"]), reverse=True)
    out = {
        "ok": bool(offers),
        "scanned_at_utc": _utc_now(),
        "candidates_count": len(offers),
        "total_preapproved_credit_usd": sum(o["preapproved_advance_usd"] for o in offers[:20]),
        "bank_royalty_schedule": {
            "hosted_royalty_pct": 30,
            "funded_royalty_pct": 50,
            "creator_keep_funded_pct": 50,
        },
        "offers": offers[:20],
        "source_receipts": receipts,
    }
    DEFAULT_OFFERS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = DEFAULT_OFFERS_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(DEFAULT_OFFERS_PATH)
    return out
