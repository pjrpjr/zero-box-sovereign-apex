#!/usr/bin/env python3
"""Engine 4A: Live GitHub Reverse-Funded Acquisition & Sandbox Underwriter (`sandbox_underwriter.py`).

Scans live GitHub repositories for 30+ high-star (>= 500 stars) $0-monetized MIT / Apache-2.0
AI agents, trading bots, and MCP servers; computes continuous repo-specific underwriting scores
and smooth pre-approved Capital Advance credit ceilings (with bank-wide royalty schedules stored
solely at the top-level `bank_royalty_schedule`); and executes isolated local or Daytona sandbox
smoke underwriting on the top 5 candidates.
"""
from __future__ import annotations

import base64
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import tomllib
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import quote

ENGINE_DIR = Path(__file__).resolve().parent
CARD_ROOT = ENGINE_DIR.parent.parent
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from net_pipe import fetch_json_with_receipt, fetch_url_with_receipt

DEFAULT_STATE_DIR = ENGINE_DIR / "state"
DEFAULT_UNDERWRITTEN_PATH = DEFAULT_STATE_DIR / "underwritten_candidates.json"
DEFAULT_VAULT_DB = Path.home() / ".causal-store-v2" / "register_anything_vault.db"

PUBLIC_BASE_URL = os.environ.get("ZEROBOX_PUBLIC_URL", "https://zerobox.fastmesh.dev").rstrip("/")
DAYTONA_API_BASE = os.environ.get("DAYTONA_API_URL", "https://app.daytona.io/api").rstrip("/")

ALLOWED_LICENSES = frozenset({"MIT", "Apache-2.0"})
MIN_STARS = 500
TARGET_CANDIDATES = 90

PINNED_HOSTED_REPOS: Tuple[str, ...] = (
    "chrisleekr/binance-trading-bot",
    "kajisho5/ffmpeg-skill",
    "Evil0ctal/Douyin_TikTok_Download_API",
    "stickerdaniel/linkedin-mcp-server",
    "rocketride-org/rocketride-server",
)

DEFAULT_SEARCH_QUERIES: Tuple[str, ...] = (
    "mcp server stars:>=500 archived:false license:mit",
    "mcp server stars:>=500 archived:false license:apache-2.0",
    "model context protocol stars:>=500 archived:false license:mit",
    "ai agent trading bot stars:>=500 archived:false",
    "crypto trading bot stars:>=500 archived:false license:mit",
    "crypto trading bot stars:>=500 archived:false license:apache-2.0",
    "autonomous ai agent stars:>=500 archived:false license:mit",
    "autonomous ai agent stars:>=500 archived:false license:apache-2.0",
    "llm agent workflow automation stars:>=500 archived:false license:mit",
    "coding agent cli skill stars:>=500 archived:false license:mit",
)

HIGH_VALUE_TOPICS = frozenset({
    "mcp",
    "mcp-server",
    "model-context-protocol",
    "ai-agent",
    "ai-agents",
    "agent",
    "agents",
    "autonomous-agents",
    "trading",
    "trading-bot",
    "algorithmic-trading",
    "crypto",
    "defi",
    "polymarket",
    "hyperliquid",
    "quant",
    "arbitrage",
    "automation",
    "llm",
    "browser-automation",
    "voice-agent",
    "coding-agent",
})

PAYMENT_GATEWAY_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("stripe_checkout", re.compile(r"(?:buy\.stripe\.com|checkout\.stripe\.com|stripe\.com/pricing)", re.I)),
    ("creem_checkout", re.compile(r"(?:creem\.io/checkout|creem\.io/payment)", re.I)),
    ("paddle_billing", re.compile(r"(?:paddle\.com/checkout|buy\.paddle\.com)", re.I)),
    ("lemonsqueezy", re.compile(r"lemonsqueezy\.com/checkout", re.I)),
    ("gumroad", re.compile(r"gumroad\.com/l/", re.I)),
    ("enterprise_pricing", re.compile(r"https?://[^\s)]+/pricing\b", re.I)),
)

RUNTIME_MANIFESTS: Dict[str, str] = {
    "pyproject.toml": "python",
    "requirements.txt": "python",
    "setup.py": "python",
    "package.json": "node_typescript",
    "Cargo.toml": "rust",
    "go.mod": "go",
    "Dockerfile": "docker",
    "smithery.yaml": "mcp_smithery",
    "mcp.json": "mcp_native",
}

BANK_ROYALTY_SCHEDULE: Dict[str, Any] = {
    "hosted_royalty_pct": 30,
    "hosted_royalty_bps": 3000,
    "creator_keep_hosted_pct": 70,
    "funded_royalty_pct": 50,
    "funded_royalty_bps": 5000,
    "creator_keep_funded_pct": 50,
    "advance_repayment_priority_pct": 100,
    "advance_eligibility_gate": "micro_test_roas >= 1.5 OR deterministic_arb_edge == true",
    "settlement_rails": [
        "creem_live_checkout",
        "base_mainnet_usdc_x402",
    ],
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso_utc(raw: str) -> Optional[datetime]:
    txt = str(raw or "").strip()
    if not txt:
        return None
    try:
        if txt.endswith("Z"):
            txt = txt[:-1] + "+00:00"
        return datetime.fromisoformat(txt).astimezone(timezone.utc)
    except ValueError:
        return None


def _resolve_gh_token_in_memory() -> str:
    for env_k in ("GITHUB_TOKEN", "GH_TOKEN"):
        val = os.environ.get(env_k, "").strip()
        if val:
            return val
    try:
        proc = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except OSError:
        pass
    return ""


def _resolve_daytona_key_in_memory(vault_path: Path = DEFAULT_VAULT_DB) -> str:
    env_key = os.environ.get("DAYTONA_API_KEY", "").strip()
    if env_key:
        return env_key
    if not vault_path.is_file():
        return ""
    try:
        with closing(sqlite3.connect(f"file:{vault_path}?mode=ro", uri=True, timeout=5.0)) as conn:
            row = conn.execute(
                "SELECT api_key FROM accounts WHERE domain = 'app.daytona.io' AND status = 'active' LIMIT 1"
            ).fetchone()
            if row and row[0]:
                return str(row[0]).strip()
    except sqlite3.Error:
        return ""
    return ""


def _has_commercial_homepage(homepage: str) -> bool:
    hp = (homepage or "").strip().lower()
    if not hp:
        return False
    non_commercial_hosts = (
        "github.com",
        "github.io",
        "pypi.org",
        "npmjs.com",
        "docs.rs",
        "crates.io",
        "readthedocs.io",
        "huggingface.co",
        "modelcontextprotocol.io",
    )
    return not any(h in hp for h in non_commercial_hosts)


def _is_curated_list_repo(name: str, description: str) -> bool:
    nm = (name or "").strip().lower()
    desc = (description or "").strip().lower()
    if nm.startswith("awesome") or "awesome-" in nm or nm.endswith("-list"):
        return True
    if desc.startswith("a collection of ") or desc.startswith("curated list of "):
        return True
    return False


def compute_dynamic_underwriting(
    *,
    stars: int,
    forks: int,
    open_issues: int,
    watchers: int,
    size_kb: int,
    has_commercial_homepage: bool,
    owner_type: str,
    topics: Sequence[str],
    description: str,
    created_at_utc: str,
    pushed_at_utc: str,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Compute continuous, repo-differentiated underwriting score and pre-approved Capital Advance ceiling.

    Deliberately avoids step-function keyword adders and flat credit caps so every repository's
    underwriting metrics reflect its real GitHub demand curve, fork velocity, recency, and monetization gap.
    """
    ref_now = now_utc or datetime.now(timezone.utc)
    created_dt = _parse_iso_utc(created_at_utc)
    pushed_dt = _parse_iso_utc(pushed_at_utc)

    age_days = max(1.0, (ref_now - created_dt).total_seconds() / 86400.0) if created_dt else 365.0
    days_since_push = max(0.0, (ref_now - pushed_dt).total_seconds() / 86400.0) if pushed_dt else 90.0

    safe_stars = max(1, int(stars))
    safe_forks = max(0, int(forks))
    safe_issues = max(0, int(open_issues))
    safe_watchers = max(0, int(watchers))
    safe_size = max(1, int(size_kb))

    fork_velocity_ratio = safe_forks / safe_stars
    issue_demand_ratio = safe_issues / safe_stars
    stars_per_day = safe_stars / age_days
    recency_decay = math.exp(-days_since_push / 180.0)

    topic_tokens = {str(t).strip().lower() for t in topics if str(t).strip()}
    desc_tokens = set(re.findall(r"[a-z0-9][a-z0-9-]{1,30}", (description or "").lower()))
    domain_overlap_count = len((topic_tokens | desc_tokens) & HIGH_VALUE_TOPICS)

    independence_component = 14.2 if str(owner_type).strip().lower() == "user" else 4.8
    surface_gap_component = 3.2 if has_commercial_homepage else 12.6
    demand_velocity_component = min(15.5, 6.4 * math.log1p(stars_per_day))
    fork_component = min(14.0, fork_velocity_ratio * 44.0)
    domain_component = min(17.5, domain_overlap_count * 3.15)
    recency_component = 9.5 * recency_decay

    monetization_gap_score = min(
        99.4,
        max(
            18.0,
            21.5
            + independence_component
            + surface_gap_component
            + demand_velocity_component
            + fork_component
            + domain_component
            + (0.4 * recency_component),
        ),
    )

    log_scale = math.log1p(safe_stars) * 2.15 + math.log1p(safe_watchers) * 0.35 + math.log1p(safe_size) * 0.18
    underwriting_score = min(
        99.8,
        max(
            20.0,
            0.50 * monetization_gap_score
            + 13.5 * recency_decay
            + min(24.0, log_scale)
            + min(8.5, issue_demand_ratio * 32.0),
        ),
    )

    # Smooth asymptotic credit ceiling ($500 .. $50,000) without flat cap collisions
    raw_demand_index = (
        (safe_stars ** 0.71) * 3.75
        + (safe_forks ** 0.83) * 4.35
        + (stars_per_day * 17.5)
        + (safe_issues * 1.85)
    )
    quality_factor = (0.52 + 0.48 * recency_decay) * (0.62 + 0.38 * (underwriting_score / 100.0))
    smooth_advance = 500.0 + 49_500.0 * math.tanh((raw_demand_index * quality_factor) / 36_000.0)
    preapproved_advance_usd = int(round(smooth_advance))

    return {
        "monetization_gap_score": round(monetization_gap_score, 2),
        "underwriting_score": round(underwriting_score, 2),
        "preapproved_advance_usd": preapproved_advance_usd,
        "fork_velocity_ratio": round(fork_velocity_ratio, 5),
        "issue_demand_ratio": round(issue_demand_ratio, 5),
        "stars_per_day": round(stars_per_day, 4),
        "recency_decay": round(recency_decay, 4),
        "credit_per_star_usd": round(preapproved_advance_usd / safe_stars, 4),
    }


def _github_headers() -> Dict[str, str]:
    token = _resolve_gh_token_in_memory()
    hdrs: Dict[str, str] = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        hdrs["Authorization"] = f"Bearer {token}"
    return hdrs


def _inspect_readme_monetization(readme_text: str) -> Tuple[List[str], bool]:
    found: List[str] = []
    for label, pat in PAYMENT_GATEWAY_PATTERNS:
        if pat.search(readme_text or ""):
            found.append(label)
    return found, (len(found) == 0)


def _run_local_repo_smoke(
    repo_full_name: str,
    default_branch: str,
    *,
    timeout_s: int = 25,
) -> Dict[str, Any]:
    """Run isolated non-executing shallow-clone + manifest/syntax/monetization smoke verification."""
    t0 = time.perf_counter()
    hdrs = _github_headers()

    manifest_files: List[str] = []
    detected_runtimes: List[str] = []
    readme_text = ""
    api_receipts: List[str] = []

    # 1. Inspect live GitHub repository root tree via API
    try:
        tree_rec = fetch_json_with_receipt(
            f"https://api.github.com/repos/{repo_full_name}/contents",
            headers=hdrs,
            timeout_s=15,
        )
        api_receipts.append(tree_rec["raw_http_sha256"])
        entries = tree_rec["json"] if isinstance(tree_rec["json"], list) else []
        root_names = [str(e.get("name") or "") for e in entries if isinstance(e, dict)]
        for mf, rt in RUNTIME_MANIFESTS.items():
            if mf in root_names:
                manifest_files.append(mf)
                if rt not in detected_runtimes:
                    detected_runtimes.append(rt)
    except Exception as exc:
        root_names = []
        tree_err = str(exc)
    else:
        tree_err = ""

    # 2. Fetch live README to empirically verify $0-monetized status (absence of payment rails)
    try:
        rm_rec = fetch_json_with_receipt(
            f"https://api.github.com/repos/{repo_full_name}/readme",
            headers=hdrs,
            timeout_s=15,
        )
        api_receipts.append(rm_rec["raw_http_sha256"])
        b64_content = str((rm_rec["json"] or {}).get("content") or "")
        if b64_content:
            readme_text = base64.b64decode(b64_content).decode("utf-8", errors="replace")
    except Exception:
        readme_text = ""

    payment_signals, zero_monetization_confirmed = _inspect_readme_monetization(readme_text)

    # 3. Isolated bounded shallow clone into TemporaryDirectory for manifest + AST syntax smoke check
    clone_ok = False
    clone_note = ""
    syntax_checked = 0
    syntax_ok = 0
    package_entrypoint: Optional[str] = None

    with tempfile.TemporaryDirectory(prefix="e4_smoke_") as tmpdir:
        repo_dir = Path(tmpdir) / "repo"
        clone_url = f"https://github.com/{repo_full_name}.git"
        env = dict(os.environ)
        env["GIT_TERMINAL_PROMPT"] = "0"
        try:
            proc = subprocess.run(
                [
                    "git",
                    "clone",
                    "--depth",
                    "1",
                    "--single-branch",
                    "--branch",
                    default_branch or "main",
                    clone_url,
                    str(repo_dir),
                ],
                capture_output=True,
                text=True,
                timeout=timeout_s,
                env=env,
                check=False,
            )
            clone_ok = proc.returncode == 0 and repo_dir.is_dir()
            if not clone_ok:
                clone_note = (proc.stderr or proc.stdout or f"git_rc_{proc.returncode}")[:160]
        except Exception as exc:
            clone_ok = False
            clone_note = str(exc)[:160]

        if clone_ok:
            for mf, rt in RUNTIME_MANIFESTS.items():
                if (repo_dir / mf).is_file() and mf not in manifest_files:
                    manifest_files.append(mf)
                    if rt not in detected_runtimes:
                        detected_runtimes.append(rt)

            pkg_path = repo_dir / "package.json"
            if pkg_path.is_file():
                syntax_checked += 1
                try:
                    pkg = json.loads(pkg_path.read_text(encoding="utf-8", errors="replace"))
                    syntax_ok += 1
                    package_entrypoint = str(pkg.get("main") or pkg.get("bin") or (pkg.get("scripts") or {}).get("start") or "")[:120] or None
                except ValueError:
                    pass

            pyproj_path = repo_dir / "pyproject.toml"
            if pyproj_path.is_file():
                syntax_checked += 1
                try:
                    pyproj = tomllib.loads(pyproj_path.read_text(encoding="utf-8", errors="replace"))
                    syntax_ok += 1
                    scripts = ((pyproj.get("project") or {}).get("scripts") or {})
                    if isinstance(scripts, dict) and scripts:
                        first_k = next(iter(scripts.keys()))
                        package_entrypoint = f"{first_k}={scripts[first_k]}"[:120]
                except Exception:
                    pass

            # Syntax-compile up to 5 Python files without executing untrusted repo code
            py_files = [
                p
                for p in sorted(repo_dir.rglob("*.py"))
                if ".git" not in p.parts and "test" not in p.name.lower()
            ][:5]
            for pf in py_files:
                syntax_checked += 1
                try:
                    src = pf.read_text(encoding="utf-8", errors="replace")
                    compile(src, pf.name, "exec")
                    syntax_ok += 1
                except SyntaxError:
                    pass

            if not readme_text:
                for cand in ("README.md", "readme.md", "README.rst"):
                    rp = repo_dir / cand
                    if rp.is_file():
                        readme_text = rp.read_text(encoding="utf-8", errors="replace")[:32_000]
                        payment_signals, zero_monetization_confirmed = _inspect_readme_monetization(readme_text)
                        break

    duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    passed = bool((clone_ok or manifest_files) and (syntax_checked == 0 or syntax_ok > 0))
    status = "SMOKE_VERIFIED" if (clone_ok and manifest_files and passed) else ("MANIFEST_VERIFIED" if manifest_files else "INSPECTION_PARTIAL")

    receipt_payload = {
        "repo": repo_full_name,
        "mode": "local_isolated",
        "status": status,
        "manifest_files": sorted(manifest_files),
        "syntax_checked": syntax_checked,
        "syntax_ok": syntax_ok,
        "zero_monetization_confirmed": zero_monetization_confirmed,
        "api_receipts": api_receipts,
    }
    receipt_sha = hashlib.sha256(
        json.dumps(receipt_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return {
        "mode": "local_isolated",
        "status": status,
        "passed": passed,
        "clone_ok": clone_ok,
        "clone_note": clone_note,
        "tree_error": tree_err,
        "detected_runtimes": detected_runtimes,
        "manifest_files": sorted(manifest_files),
        "package_entrypoint": package_entrypoint,
        "syntax_checked_files": syntax_checked,
        "syntax_ok_files": syntax_ok,
        "payment_signals_found": payment_signals,
        "zero_monetization_confirmed": zero_monetization_confirmed,
        "duration_ms": duration_ms,
        "smoke_receipt_sha256": receipt_sha,
        "verified_at_utc": _utc_now(),
    }


def run_daytona_repo_smoke(
    repo_full_name: str,
    default_branch: str = "main",
    *,
    vault_path: Path = DEFAULT_VAULT_DB,
    timeout_s: int = 45,
) -> Dict[str, Any]:
    """Run ephemeral Daytona (`daytona-small`) container smoke underwriting with guaranteed `finally` deletion."""
    api_key = _resolve_daytona_key_in_memory(vault_path=vault_path)
    if not api_key:
        return {
            "mode": "daytona",
            "status": "DAYTONA_UNAVAILABLE",
            "passed": False,
            "error": "No Daytona API key found in env or vault",
        }

    t0 = time.perf_counter()
    hdrs = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    sandbox_id = ""
    try:
        create_rec = fetch_json_with_receipt(
            f"{DAYTONA_API_BASE}/sandbox",
            method="POST",
            headers=hdrs,
            json_body={
                "snapshot": "daytona-small",
                "autoStopInterval": 5,
                "public": False,
                "labels": {"engine": "engine4_bank", "repo": repo_full_name.replace("/", "__")[:48]},
            },
            timeout_s=30,
        )
        sb = create_rec["json"] or {}
        sandbox_id = str(sb.get("id") or "").strip()
        if not sandbox_id:
            return {
                "mode": "daytona",
                "status": "DAYTONA_CREATE_FAILED",
                "passed": False,
                "error": "Missing sandbox id in Daytona response",
            }

        # Wait briefly for sandbox start
        for _ in range(15):
            st_rec = fetch_json_with_receipt(
                f"{DAYTONA_API_BASE}/sandbox/{sandbox_id}",
                headers=hdrs,
                timeout_s=15,
            )
            state = str((st_rec["json"] or {}).get("state") or "").lower()
            if state == "started":
                break
            if state in ("error", "destroyed"):
                raise RuntimeError(f"Daytona sandbox entered state={state}")
            time.sleep(1.5)

        safe_repo = re.sub(r"[^a-zA-Z0-9._/-]", "", repo_full_name)
        safe_branch = re.sub(r"[^a-zA-Z0-9._/-]", "", default_branch or "main")
        cmd = (
            f"git clone --depth 1 --single-branch --branch {safe_branch} "
            f"https://github.com/{safe_repo}.git /tmp/target_repo && "
            "ls -1 /tmp/target_repo | head -n 40"
        )
        exec_rec = fetch_json_with_receipt(
            f"{DAYTONA_API_BASE}/toolbox/{sandbox_id}/toolbox/process/execute",
            method="POST",
            headers=hdrs,
            json_body={"command": cmd, "timeout": timeout_s},
            timeout_s=timeout_s + 10,
        )
        ex = exec_rec["json"] or {}
        exit_code = int(ex.get("exitCode", ex.get("exit_code", 1)))
        stdout = str(ex.get("result") or ex.get("stdout") or "")
        files = [ln.strip() for ln in stdout.splitlines() if ln.strip()]
        manifests = sorted(m for m in RUNTIME_MANIFESTS if m in files)
        runtimes = sorted({RUNTIME_MANIFESTS[m] for m in manifests})
        return {
            "mode": "daytona",
            "sandbox_id": sandbox_id,
            "status": "DAYTONA_SMOKE_VERIFIED" if exit_code == 0 else "DAYTONA_SMOKE_FAILED",
            "passed": exit_code == 0,
            "manifest_files": manifests,
            "detected_runtimes": runtimes,
            "duration_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "smoke_receipt_sha256": exec_rec["raw_http_sha256"],
            "verified_at_utc": _utc_now(),
        }
    except Exception as exc:
        return {
            "mode": "daytona",
            "sandbox_id": sandbox_id,
            "status": "DAYTONA_ERROR",
            "passed": False,
            "error": str(exc)[:220],
            "duration_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
    finally:
        if sandbox_id:
            try:
                fetch_url_with_receipt(
                    f"{DAYTONA_API_BASE}/sandbox/{sandbox_id}",
                    method="DELETE",
                    headers=hdrs,
                    timeout_s=15,
                )
            except Exception:
                pass


def run_repo_smoke_underwrite(
    repo_full_name: str,
    default_branch: str = "main",
    *,
    prefer_daytona: bool = False,
    timeout_s: int = 25,
) -> Dict[str, Any]:
    """Execute real sandbox smoke underwriting via Daytona (when explicitly preferred) or isolated local clone."""
    if prefer_daytona:
        daytona_res = run_daytona_repo_smoke(repo_full_name, default_branch=default_branch, timeout_s=timeout_s)
        if daytona_res.get("passed"):
            return daytona_res
    return _run_local_repo_smoke(repo_full_name, default_branch=default_branch, timeout_s=timeout_s)


def scan_and_underwrite_candidates(
    *,
    queries: Sequence[str] = DEFAULT_SEARCH_QUERIES,
    per_query: int = 40,
    min_stars: int = MIN_STARS,
    target_count: int = TARGET_CANDIDATES,
    smoke_top_n: int = 5,
    prefer_daytona: bool = False,
    out_path: Path = DEFAULT_UNDERWRITTEN_PATH,
) -> Dict[str, Any]:
    """Scan live GitHub for 80+ high-star (>=500) MIT/Apache $0-monetized repos and smoke-underwrite top 5."""
    hdrs = _github_headers()
    seen: set[str] = set()
    candidates: List[Dict[str, Any]] = []
    source_receipts: List[str] = []
    query_stats: List[Dict[str, Any]] = []
    now_dt = datetime.now(timezone.utc)

    for q in queries:
        url = (
            f"https://api.github.com/search/repositories?q={quote(q)}"
            f"&sort=stars&order=desc&per_page={min(100, max(10, int(per_query)))}"
        )
        q_added = 0
        try:
            rec = fetch_json_with_receipt(url, headers=hdrs, timeout_s=22)
            source_receipts.append(rec["raw_http_sha256"])
            items = (rec["json"] or {}).get("items") or []
            for item in items:
                if not isinstance(item, dict):
                    continue
                full_name = str(item.get("full_name") or "").strip()
                key = full_name.lower()
                if not full_name or key in seen or key.startswith("pjrpjr/"):
                    continue
                if item.get("archived") or item.get("fork"):
                    continue
                stars = int(item.get("stargazers_count") or 0)
                if stars < int(min_stars):
                    continue
                lic_obj = item.get("license") or {}
                spdx = str(lic_obj.get("spdx_id") or "").strip() if isinstance(lic_obj, dict) else ""
                if spdx not in ALLOWED_LICENSES:
                    continue
                name = str(item.get("name") or "")
                desc = str(item.get("description") or "").strip()
                if _is_curated_list_repo(name, desc):
                    continue

                seen.add(key)
                q_added += 1

                forks = int(item.get("forks_count") or 0)
                open_issues = int(item.get("open_issues_count") or 0)
                watchers = int(item.get("watchers_count") or stars)
                size_kb = int(item.get("size") or 1)
                homepage = str(item.get("homepage") or "").strip()
                owner_obj = item.get("owner") or {}
                owner_login = str(owner_obj.get("login") or full_name.split("/")[0])
                owner_type = str(owner_obj.get("type") or "User")
                topics = [str(t) for t in (item.get("topics") or []) if str(t).strip()]
                default_branch = str(item.get("default_branch") or "main")
                created_at = str(item.get("created_at") or "")
                pushed_at = str(item.get("pushed_at") or "")

                underwriting = compute_dynamic_underwriting(
                    stars=stars,
                    forks=forks,
                    open_issues=open_issues,
                    watchers=watchers,
                    size_kb=size_kb,
                    has_commercial_homepage=_has_commercial_homepage(homepage),
                    owner_type=owner_type,
                    topics=topics,
                    description=desc,
                    created_at_utc=created_at,
                    pushed_at_utc=pushed_at,
                    now_utc=now_dt,
                )

                slug = full_name.replace("/", "__").lower()
                is_hosted = full_name.lower() in {r.lower() for r in PINNED_HOSTED_REPOS}
                cand_obj: Dict[str, Any] = {
                    "repo": full_name,
                    "slug": slug,
                    "owner_login": owner_login,
                    "owner_type": owner_type,
                    "html_url": str(item.get("html_url") or f"https://github.com/{full_name}"),
                    "homepage": homepage or None,
                    "description": desc[:220],
                    "language": str(item.get("language") or "Unknown"),
                    "license": spdx,
                    "default_branch": default_branch,
                    "topics": topics[:8],
                    "stars": stars,
                    "forks": forks,
                    "open_issues": open_issues,
                    "pushed_at_utc": pushed_at,
                    "created_at_utc": created_at,
                    "claim_path": f"/bank/claim/{slug}",
                    "claim_url": f"{PUBLIC_BASE_URL}/bank/claim/{slug}",
                    "hosted_escrow_active": is_hosted,
                    **underwriting,
                }
                if is_hosted:
                    cand_obj["hosted_endpoint_url"] = f"{PUBLIC_BASE_URL}/bank/hosted/{slug}"
                candidates.append(cand_obj)
            query_stats.append({"query": q, "added": q_added, "total_hits": int((rec["json"] or {}).get("total_count") or 0)})
        except Exception as exc:
            query_stats.append({"query": q, "added": q_added, "error": str(exc)[-180:]})

    # Ensure all 5 live-hosted MIT/Apache repos are always included with fresh live GitHub metadata
    for pinned in PINNED_HOSTED_REPOS:
        if pinned.lower() in seen:
            continue
        try:
            p_rec = fetch_json_with_receipt(f"https://api.github.com/repos/{pinned}", headers=hdrs, timeout_s=15)
            source_receipts.append(p_rec["raw_http_sha256"])
            item = p_rec["json"] if isinstance(p_rec["json"], dict) else {}
            full_name = str(item.get("full_name") or pinned).strip()
            lic_obj = item.get("license") or {}
            spdx = str(lic_obj.get("spdx_id") or "").strip() if isinstance(lic_obj, dict) else ""
            stars = int(item.get("stargazers_count") or 0)
            if spdx in ALLOWED_LICENSES and stars >= int(min_stars):
                seen.add(full_name.lower())
                forks = int(item.get("forks_count") or 0)
                open_issues = int(item.get("open_issues_count") or 0)
                watchers = int(item.get("watchers_count") or stars)
                size_kb = int(item.get("size") or 1)
                homepage = str(item.get("homepage") or "").strip()
                owner_obj = item.get("owner") or {}
                owner_login = str(owner_obj.get("login") or full_name.split("/")[0])
                owner_type = str(owner_obj.get("type") or "User")
                topics = [str(t) for t in (item.get("topics") or []) if str(t).strip()]
                default_branch = str(item.get("default_branch") or "main")
                created_at = str(item.get("created_at") or "")
                pushed_at = str(item.get("pushed_at") or "")
                desc = str(item.get("description") or "").strip()
                underwriting = compute_dynamic_underwriting(
                    stars=stars,
                    forks=forks,
                    open_issues=open_issues,
                    watchers=watchers,
                    size_kb=size_kb,
                    has_commercial_homepage=_has_commercial_homepage(homepage),
                    owner_type=owner_type,
                    topics=topics,
                    description=desc,
                    created_at_utc=created_at,
                    pushed_at_utc=pushed_at,
                    now_utc=now_dt,
                )
                slug = full_name.replace("/", "__").lower()
                candidates.append({
                    "repo": full_name,
                    "slug": slug,
                    "owner_login": owner_login,
                    "owner_type": owner_type,
                    "html_url": str(item.get("html_url") or f"https://github.com/{full_name}"),
                    "homepage": homepage or None,
                    "description": desc[:220],
                    "language": str(item.get("language") or "Unknown"),
                    "license": spdx,
                    "default_branch": default_branch,
                    "topics": topics[:8],
                    "stars": stars,
                    "forks": forks,
                    "open_issues": open_issues,
                    "pushed_at_utc": pushed_at,
                    "created_at_utc": created_at,
                    "claim_path": f"/bank/claim/{slug}",
                    "claim_url": f"{PUBLIC_BASE_URL}/bank/claim/{slug}",
                    "hosted_escrow_active": True,
                    "hosted_endpoint_url": f"{PUBLIC_BASE_URL}/bank/hosted/{slug}",
                    **underwriting,
                })
        except Exception:
            continue

    # Rank hosted escrow repos + highest underwriting_score/stars first
    candidates.sort(
        key=lambda c: (1 if c.get("hosted_escrow_active") else 0, c["underwriting_score"], c["monetization_gap_score"], c["stars"]),
        reverse=True,
    )
    selected = candidates[: max(80, int(target_count))]

    # Smoke-underwrite top N candidates (always covering the 5 live-hosted repos)
    smoke_verified_count = 0
    for idx, cand in enumerate(selected[: max(0, int(smoke_top_n))]):
        smoke = run_repo_smoke_underwrite(
            cand["repo"],
            default_branch=cand.get("default_branch") or "main",
            prefer_daytona=prefer_daytona,
        )
        cand["smoke_underwriting"] = smoke
        if smoke.get("passed"):
            smoke_verified_count += 1
            # Slight repo-specific smoke bonus scaled by verified file count
            bonus_pts = round(min(4.5, 1.5 + 0.45 * int(smoke.get("syntax_ok_files") or 0)), 2)
            cand["underwriting_score"] = round(min(99.9, cand["underwriting_score"] + bonus_pts), 2)

    result = {
        "ok": len(selected) >= 80,
        "scanned_at_utc": _utc_now(),
        "min_stars_filter": int(min_stars),
        "allowed_licenses": sorted(ALLOWED_LICENSES),
        "candidates_count": len(selected),
        "smoke_underwritten_count": min(len(selected), max(0, int(smoke_top_n))),
        "smoke_verified_count": smoke_verified_count,
        "total_preapproved_credit_usd": sum(int(c["preapproved_advance_usd"]) for c in selected),
        "bank_royalty_schedule": dict(BANK_ROYALTY_SCHEDULE),
        "query_stats": query_stats,
        "offers": selected,
        "source_receipts": source_receipts,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(out_path)
    return result


def load_underwritten_candidates(
    path: Path = DEFAULT_UNDERWRITTEN_PATH,
    fallback_path: Optional[Path] = CARD_ROOT / "state" / "acquisition_offers.json",
) -> Dict[str, Any]:
    """Load persisted underwritten candidates, falling back cleanly to root offers if needed."""
    for cand_path in (path, fallback_path):
        if cand_path is not None and cand_path.is_file():
            try:
                data = json.loads(cand_path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data.get("offers"):
                    data.setdefault("bank_royalty_schedule", dict(BANK_ROYALTY_SCHEDULE))
                    return data
            except (OSError, ValueError):
                continue
    return {
        "ok": False,
        "scanned_at_utc": "",
        "candidates_count": 0,
        "smoke_underwritten_count": 0,
        "smoke_verified_count": 0,
        "total_preapproved_credit_usd": 0,
        "bank_royalty_schedule": dict(BANK_ROYALTY_SCHEDULE),
        "offers": [],
        "source_receipts": [],
    }


def main() -> None:
    res = scan_and_underwrite_candidates()
    print(
        json.dumps(
            {
                "ok": res["ok"],
                "candidates_count": res["candidates_count"],
                "smoke_underwritten_count": res["smoke_underwritten_count"],
                "smoke_verified_count": res["smoke_verified_count"],
                "total_preapproved_credit_usd": res["total_preapproved_credit_usd"],
                "top_5": [
                    {
                        "repo": o["repo"],
                        "stars": o["stars"],
                        "license": o["license"],
                        "underwriting_score": o["underwriting_score"],
                        "preapproved_advance_usd": o["preapproved_advance_usd"],
                        "smoke_status": (o.get("smoke_underwriting") or {}).get("status"),
                    }
                    for o in (res["offers"] or [])[:5]
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
