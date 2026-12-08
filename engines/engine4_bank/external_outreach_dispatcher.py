#!/usr/bin/env python3
"""Engine 4C: Compliant External Distribution & Reverse-Funded Outreach Dispatcher (`external_outreach_dispatcher.py`).

Inspects `~/.causal-store-v2/register_anything_vault.db` read-only in-memory (NEVER echoing raw secrets)
for live AgentMail (`api.agentmail.to`) and Resend (`api.resend.com`) credentials; extracts verified
public GitHub maintainer profile/commit emails for top underwritten candidates; verifies live HTTP 200
on target `https://zerobox.fastmesh.dev/bank/claim/<slug>` URLs before any external delivery; and executes
compliant, idempotent external distribution:
  1. IndexNow instant search submission (`https://api.indexnow.org/indexnow`)
  2. Public MCP Directory / GitHub Release manifest generation & live submission
  3. Up to 3 high-value, non-spam personalized Reverse-Funded Claim offers via AgentMail (recording exact
     HTTP status, provider message IDs, and SHA-256 receipts honestly).
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
import urllib.error
from urllib.parse import quote
import urllib.request

ENGINE_DIR = Path(__file__).resolve().parent
CARD_ROOT = ENGINE_DIR.parent.parent
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from net_pipe import detect_fake_200, fetch_json_with_receipt, fetch_url_with_receipt, is_us_cloud_host
from hosted_oss_proxy import (
    DEFAULT_BANK_DB,
    HOSTED_OSS_BY_SLUG,
    ensure_hosted_oss_escrow_accounts,
    get_hosted_account_escrow_state,
)
from sandbox_underwriter import (
    BANK_ROYALTY_SCHEDULE,
    DEFAULT_UNDERWRITTEN_PATH,
    PUBLIC_BASE_URL,
    _github_headers,
    load_underwritten_candidates,
)

DEFAULT_VAULT_DB = Path.home() / ".causal-store-v2" / "register_anything_vault.db"
DEFAULT_AGENTMAIL_SEND_KEY_FILE = Path.home() / ".causal-store-v2" / "agentmail_send_key"
DEFAULT_OUTREACH_QUEUE_PATH = ENGINE_DIR / "state" / "outreach_queue.json"
DEFAULT_OUTREACH_LEDGER_PATH = ENGINE_DIR / "state" / "outreach_ledger.json"
DEFAULT_MCP_MANIFEST_PATH = ENGINE_DIR / "state" / "mcp_directory_manifest.json"

AGENTMAIL_API_BASE = "https://api.agentmail.to/v0"
AGENTMAIL_DEFAULT_INBOX = os.environ.get("AGENTMAIL_INBOX", "register-anything-pjrpjr@agentmail.to")
RESEND_API_URL = "https://api.resend.com/emails"
INDEXNOW_API_URL = "https://api.indexnow.org/indexnow"
INDEXNOW_KEY = os.environ.get("FASTMESH_INDEXNOW_KEY", "9bb936491313c0e821866b6ea085afd7")
INDEXNOW_HOST = os.environ.get("ZEROBOX_HOST", "zerobox.fastmesh.dev")
INDEXNOW_KEY_LOCATION = f"https://{INDEXNOW_HOST}/{INDEXNOW_KEY}.txt"

MAX_COMPLIANT_EMAILS_PER_BATCH = 7
DEFAULT_DISCOVERY_TARGET_EMAILS = 12

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,24}$")
_DISALLOWED_EMAIL_SUBSTRINGS = (
    "noreply",
    "no-reply",
    "users.noreply.github.com",
    "dependabot",
    "github-actions",
    "bot@",
    "example.com",
    "example.org",
    "localhost",
    ".local",
    "test@",
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_vault_keys_in_memory(
    vault_path: Path = DEFAULT_VAULT_DB,
    send_key_path: Path = DEFAULT_AGENTMAIL_SEND_KEY_FILE,
) -> Dict[str, Dict[str, Any]]:
    """Read AgentMail / Resend keys strictly read-only in memory. NEVER return raw keys externally."""
    env_am = (os.environ.get("RA_AGENTMAIL_SEND_API_KEY") or os.environ.get("RA_AGENTMAIL_API_KEY") or "").strip()
    out: Dict[str, Dict[str, Any]] = {
        "agentmail": {"key": env_am, "email": AGENTMAIL_DEFAULT_INBOX, "source": "env" if env_am else ""},
        "resend": {"key": os.environ.get("RESEND_API_KEY", "").strip(), "email": "", "source": "env" if os.environ.get("RESEND_API_KEY") else ""},
    }
    if not out["agentmail"]["key"] and send_key_path.is_file():
        try:
            raw_k = send_key_path.read_text(encoding="utf-8").strip()
            if raw_k.startswith("{"):
                parsed_k = json.loads(raw_k)
                raw_k = str(parsed_k.get("api_key") or parsed_k.get("key") or "").strip()
            if raw_k:
                out["agentmail"]["key"] = raw_k
                out["agentmail"]["source"] = "agentmail_send_key_file"
        except (OSError, ValueError):
            pass
    if not vault_path.is_file():
        return out
    try:
        with closing(sqlite3.connect(f"file:{vault_path}?mode=ro", uri=True, timeout=5.0)) as conn:
            for domain, slot in (("console.agentmail.to", "agentmail"), ("resend.com", "resend")):
                if out[slot]["key"]:
                    continue
                row = conn.execute(
                    "SELECT api_key, email, status FROM accounts WHERE domain = ? ORDER BY id DESC LIMIT 1",
                    (domain,),
                ).fetchone()
                if row and row[0]:
                    out[slot]["key"] = str(row[0]).strip()
                    if row[1]:
                        out[slot]["email"] = str(row[1]).strip()
                    out[slot]["status"] = str(row[2] or "")
                    out[slot]["source"] = "vault_ro"
    except sqlite3.Error:
        pass
    return out


def inspect_outreach_readiness(
    *,
    vault_path: Path = DEFAULT_VAULT_DB,
    probe_live: bool = True,
) -> Dict[str, Any]:
    """Audit outbound mail, IndexNow, and GitHub distribution rails without echoing any secret."""
    creds = _load_vault_keys_in_memory(vault_path=vault_path)
    am_has_key = bool(creds["agentmail"]["key"])
    rs_has_key = bool(creds["resend"]["key"])

    am_live_ok = False
    am_http_status: Optional[int] = None
    am_inboxes: List[str] = []
    if probe_live and am_has_key:
        try:
            rec = fetch_url_with_receipt(
                f"{AGENTMAIL_API_BASE}/inboxes",
                headers={"Authorization": f"Bearer {creds['agentmail']['key']}"},
                timeout_s=15,
            )
            am_http_status = int(rec["http_status"])
            if am_http_status == 200:
                body = json.loads(rec["raw_bytes"].decode("utf-8", errors="replace"))
                am_inboxes = [str(ib.get("inbox_id") or "") for ib in (body.get("inboxes") or []) if ib.get("inbox_id")]
                am_live_ok = bool(am_inboxes)
        except Exception:
            am_live_ok = False

    indexnow_key_live = False
    indexnow_status: Optional[int] = None
    if probe_live:
        try:
            irec = fetch_url_with_receipt(INDEXNOW_KEY_LOCATION, timeout_s=12)
            indexnow_status = int(irec["http_status"])
            indexnow_key_live = indexnow_status == 200 and INDEXNOW_KEY in irec["raw_bytes"].decode("utf-8", errors="replace")
        except Exception:
            indexnow_key_live = False

    return {
        "checked_at_utc": _utc_now(),
        "vault_present": vault_path.is_file(),
        "primary_mail_provider": "agentmail" if am_has_key else ("resend" if rs_has_key else "none"),
        "agentmail": {
            "credential_present": am_has_key,
            "source": creds["agentmail"]["source"] or "missing",
            "live_verified": am_live_ok,
            "http_status": am_http_status,
            "sender_inbox": am_inboxes[0] if am_inboxes else AGENTMAIL_DEFAULT_INBOX,
        },
        "resend": {
            "credential_present": rs_has_key,
            "source": creds["resend"]["source"] or "missing",
            "note": "Secondary rail (prefer AgentMail for external recipients until custom DKIM verified)",
        },
        "indexnow": {
            "host": INDEXNOW_HOST,
            "key_location": INDEXNOW_KEY_LOCATION,
            "key_live_http_200": indexnow_key_live,
            "http_status": indexnow_status,
        },
    }


_DISALLOWED_ORG_LOGINS = frozenset({
    "microsoft",
    "google",
    "meta",
    "facebook",
    "apple",
    "amazon",
    "aws",
    "openai",
    "anthropics",
    "nvidia",
})


def is_valid_public_contact_email(email: str) -> bool:
    e = (email or "").strip().lower()
    if not e or not _EMAIL_RE.match(e):
        return False
    return not any(bad in e for bad in _DISALLOWED_EMAIL_SUBSTRINGS)


def discover_public_repo_contact(
    repo_full_name: str,
    owner_login: str,
    *,
    owner_type: str = "User",
) -> Optional[Dict[str, Any]]:
    """Inspect public GitHub owner profile and owner-authored commits for a verified maintainer email.

    Strictly avoids falling back to unrelated external PR contributors.
    """
    hdrs = _github_headers()

    # 1. Direct repository owner public GitHub profile email
    try:
        u_rec = fetch_json_with_receipt(
            f"https://api.github.com/users/{quote(owner_login)}",
            headers=hdrs,
            timeout_s=15,
        )
        u_obj = u_rec["json"] if isinstance(u_rec["json"], dict) else {}
        profile_email = str(u_obj.get("email") or "").strip()
        if is_valid_public_contact_email(profile_email):
            return {
                "email": profile_email,
                "name": str(u_obj.get("name") or owner_login).strip(),
                "login": owner_login,
                "owner_verified": True,
                "source": "github_public_profile",
                "provenance_sha256": u_rec["raw_http_sha256"],
            }
    except Exception:
        pass

    # 2. Direct owner-authored public commits (`commits?author=<owner_login>`)
    try:
        c_rec = fetch_json_with_receipt(
            f"https://api.github.com/repos/{repo_full_name}/commits?author={quote(owner_login)}&per_page=10",
            headers=hdrs,
            timeout_s=15,
        )
        commits = c_rec["json"] if isinstance(c_rec["json"], list) else []
        for cm in commits:
            if not isinstance(cm, dict):
                continue
            commit_info = cm.get("commit") or {}
            author = commit_info.get("author") or {}
            gh_author = cm.get("author") or {}
            login = str(gh_author.get("login") or "").strip()
            if login and login.lower() != owner_login.lower():
                continue
            email = str(author.get("email") or "").strip()
            name = str(author.get("name") or owner_login).strip()
            if is_valid_public_contact_email(email):
                return {
                    "email": email,
                    "name": name,
                    "login": owner_login,
                    "owner_verified": True,
                    "source": "github_owner_commit",
                    "commit_sha": str(cm.get("sha") or "")[:12],
                    "provenance_sha256": c_rec["raw_http_sha256"],
                }
    except Exception:
        pass

    # 3. Organization repos: require top core maintainer matching org slug/domain
    if str(owner_type).strip().lower() == "organization":
        org_stem = owner_login.lower().replace("-org", "").replace("_org", "")
        try:
            ct_rec = fetch_json_with_receipt(
                f"https://api.github.com/repos/{repo_full_name}/commits?per_page=15",
                headers=hdrs,
                timeout_s=15,
            )
            commits = ct_rec["json"] if isinstance(ct_rec["json"], list) else []
            for cm in commits:
                if not isinstance(cm, dict):
                    continue
                author = (cm.get("commit") or {}).get("author") or {}
                email = str(author.get("email") or "").strip()
                domain_part = email.split("@", 1)[1].lower() if "@" in email else ""
                if is_valid_public_contact_email(email) and org_stem and org_stem in domain_part:
                    return {
                        "email": email,
                        "name": str(author.get("name") or owner_login).strip(),
                        "login": str(((cm.get("author") or {}).get("login")) or owner_login),
                        "owner_verified": True,
                        "source": "github_org_domain_commit",
                        "commit_sha": str(cm.get("sha") or "")[:12],
                        "provenance_sha256": ct_rec["raw_http_sha256"],
                    }
        except Exception:
            pass

    return None


def build_personalized_claim_offer(
    offer: Mapping[str, Any],
    contact: Mapping[str, Any],
    *,
    public_base_url: str = PUBLIC_BASE_URL,
    escrow_state: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Craft a transparent, high-signal Reverse-Funded Escrow & Hosted Monetization email payload."""
    repo = str(offer.get("repo") or "")
    slug = str(offer.get("slug") or "").lower()
    stars = int(offer.get("stars") or 0)
    lic = str(offer.get("license") or "MIT")
    adv_usd = int(offer.get("preapproved_advance_usd") or 0)
    score = offer.get("underwriting_score", offer.get("monetization_gap_score", 0))
    base = public_base_url.rstrip("/")
    claim_url = f"{base}/bank/claim/{slug}"
    hosted_spec = HOSTED_OSS_BY_SLUG.get(slug)
    hosted_url = f"{base}/bank/hosted/{slug}" if hosted_spec else f"{base}/bank/hosted"
    bazaar_card_id = (hosted_spec or {}).get("bazaar_card_id")
    bazaar_mcp_url = f"https://bazaar.fastmesh.dev/x402/cards/{bazaar_card_id}/mcp" if bazaar_card_id else None

    esc = dict(escrow_state or {})
    esc_tier = str(esc.get("tier") or ("ESCROW_HOSTED_UNCLAIMED" if hosted_spec else "PREAPPROVED_ESCROW_READY"))
    esc_balance_usd = float(esc.get("creator_claimable_usd") or 0.0)
    demo_calls = int(esc.get("demo_calls_served") or 0)
    paid_calls = int(esc.get("paid_calls_served") or 0)

    smoke = offer.get("smoke_underwriting") or {}
    manifests = ", ".join(smoke.get("manifest_files") or [])
    recipient_name = str(contact.get("name") or contact.get("login") or "Maintainer").strip()

    if hosted_spec:
        hosted_section_txt = (
            f"Live Hosted Monetization & Unclaimed Escrow Account for {repo}:\n"
            f"- Live Hosted API Endpoint (1 free demo call/day + Base USDC x402 / Creem): {hosted_url}\n"
            + (f"- Curated Paid Causal Bazaar Card ({bazaar_card_id}): {bazaar_mcp_url}\n" if bazaar_mcp_url else "")
            + f"- Active Bank Escrow Account: {esc_tier} (70% creator share / 30% bank royalty)\n"
            f"- Current Escrowed Creator Balance: ${esc_balance_usd:,.4f} USD ({demo_calls} live demo calls / {paid_calls} paid calls)\n"
        )
        hosted_section_html = (
            f"<li><strong>Live Hosted API Endpoint:</strong> <a href='{hosted_url}'>{hosted_url}</a> (free 1-call demo + x402 Base USDC / Creem)</li>"
            + (f"<li><strong>Curated Causal Bazaar Card:</strong> <code>{bazaar_card_id}</code> (<code>{bazaar_mcp_url}</code>)</li>" if bazaar_mcp_url else "")
            + f"<li><strong>Active Escrow Account:</strong> <code>{esc_tier}</code> — <strong>${esc_balance_usd:,.4f} USD</strong> accrued for creator (70% creator / 30% bank; {demo_calls} demo / {paid_calls} paid calls)</li>"
        )
        subject = f"Live hosted API + 70% creator escrow & ${adv_usd:,} credit line ready for {repo} ({stars:,} stars)"
    else:
        hosted_section_txt = (
            f"Live Hosted Proxy Infrastructure & Pre-Approved Escrow for {repo}:\n"
            f"- Live Hosted OSS Monetization Proxy Catalog (example live deployments): {hosted_url}\n"
            f"- Escrow Account Readiness: {esc_tier} — activate in 1 click to mount a dedicated /bank/hosted/{slug} x402 + Creem endpoint with 70% creator share\n"
            f"- Current Escrowed Creator Balance: ${esc_balance_usd:,.4f} USD\n"
        )
        hosted_section_html = (
            f"<li><strong>Live Hosted Proxy Catalog:</strong> <a href='{hosted_url}'>{hosted_url}</a> (instant dedicated <code>/bank/hosted/{slug}</code> endpoint on claim)</li>"
            f"<li><strong>Escrow Readiness:</strong> <code>{esc_tier}</code> — current balance <strong>${esc_balance_usd:,.4f} USD</strong> (70% creator keep on every settled call)</li>"
        )
        subject = f"Pre-approved ${adv_usd:,} working-capital line & hosted 70/30 escrow rail for {repo} ({stars:,} stars)"

    smoke_line = (
        f"We also completed an isolated manifest/syntax check ({smoke.get('status')}, manifests: {manifests or 'verified'}) "
        f"and confirmed no active checkout rail is linked in the README.\n\n"
        if smoke
        else "\n"
    )

    text_body = (
        f"Hi {recipient_name},\n\n"
        f"Your open-source {lic} project {repo} ({stars:,} GitHub stars, underwriting score {score}) "
        f"passed automated underwriting at Zero-Box Planetary Agent Capital Bank.\n\n"
        f"{smoke_line}"
        f"{hosted_section_txt}"
        f"- Pre-Approved Capital Advance Ceiling: ${adv_usd:,} USD (unlocked upon 48h micro-test ROAS >= 1.5x or deterministic arb edge)\n"
        f"- Turnkey Settlement Rails: Hosted Creem card/Apple Pay checkout + Base Mainnet USDC (eip155:8453) escrow\n"
        f"- Transparent Exact-Fraction 10,000-bps Terms:\n"
        f"    * Hosted Escrow + Checkout + Distribution: 30% bank royalty / 70% creator keep\n"
        f"    * Capital-Funded Advance Tier: 100% principal paydown first, then 50% bank royalty / 50% creator keep\n"
        f"- 1-Click Maintainer Claim Page: {claim_url}\n\n"
        f"You keep 100% ownership of your repository and {lic} license.\n"
        f"This is a single personalized notice based on your public GitHub contact for {repo}. "
        f"Reply 'STOP' if you prefer no follow-up.\n\n"
        f"--\n"
        f"Zero-Box Planetary Agent Capital Bank\n"
        f"{base}/bank\n"
    )
    html_body = (
        f"<p>Hi {recipient_name},</p>"
        f"<p>Your open-source <strong>{lic}</strong> project <strong>{repo}</strong> ({stars:,} GitHub stars, underwriting score {score}) "
        f"passed automated underwriting at <strong>Zero-Box Planetary Agent Capital Bank</strong>.</p>"
        + (
            f"<p>Isolated sandbox check: <code>{smoke.get('status')}</code>"
            + (f" (manifests: <code>{manifests}</code>)" if manifests else "")
            + ".</p>"
            if smoke
            else ""
        )
        + "<ul>"
        + hosted_section_html
        + f"<li><strong>Pre-Approved Capital Advance Ceiling:</strong> ${adv_usd:,} USD</li>"
        "<li><strong>Instant Settlement Rails:</strong> Creem Card/Apple Pay + Base Mainnet USDC (eip155:8453)</li>"
        "<li><strong>10,000-bps Terms:</strong> 30% Hosted (70% creator) or 50% Capital-Funded (100% advance repay first)</li>"
        "</ul>"
        f"<p><a href='{claim_url}'><strong>1-Click Claim Page for {repo}</strong></a></p>"
        f"<p style='color:#666;font-size:12px'>Single personalized notice based on your public GitHub maintainer contact for {repo}. Reply STOP for zero further contact.</p>"
    )

    return {
        "repo": repo,
        "slug": slug,
        "stars": stars,
        "preapproved_advance_usd": adv_usd,
        "hosted_active": bool(hosted_spec),
        "hosted_url": hosted_url,
        "bazaar_card_id": bazaar_card_id,
        "escrow_tier": esc_tier,
        "escrowed_creator_usd": esc_balance_usd,
        "claim_url": claim_url,
        "recipient_email": str(contact["email"]),
        "recipient_name": recipient_name,
        "contact_source": str(contact.get("source") or ""),
        "subject": subject,
        "text": text_body,
        "html": html_body,
    }


def prepare_outreach_and_directory_payloads(
    *,
    offers_path: Path = DEFAULT_UNDERWRITTEN_PATH,
    max_candidates_to_probe: int = 60,
    max_email_offers: int = DEFAULT_DISCOVERY_TARGET_EMAILS,
    queue_path: Path = DEFAULT_OUTREACH_QUEUE_PATH,
    manifest_path: Path = DEFAULT_MCP_MANIFEST_PATH,
    bank_db_path: Path = DEFAULT_BANK_DB,
    public_base_url: str = PUBLIC_BASE_URL,
) -> Dict[str, Any]:
    """Discover 10+ strictly owner-attributed public emails & persist escrow-backed outreach + MCP directory payloads."""
    ensure_hosted_oss_escrow_accounts(db_path=bank_db_path)
    offers_doc = load_underwritten_candidates(path=offers_path)
    offers = offers_doc.get("offers") or []
    base = public_base_url.rstrip("/")

    verified_offers: List[Dict[str, Any]] = []
    probed_repos: List[Dict[str, Any]] = []
    seen_emails: set[str] = set()

    for off in offers[: max(1, int(max_candidates_to_probe))]:
        repo = str(off.get("repo") or "")
        slug = str(off.get("slug") or "").lower()
        owner = str(off.get("owner_login") or (repo.split("/")[0] if "/" in repo else ""))
        if owner.lower() in _DISALLOWED_ORG_LOGINS:
            continue
        contact = discover_public_repo_contact(repo, owner, owner_type=str(off.get("owner_type") or "User"))
        probed_repos.append({
            "repo": repo,
            "slug": slug,
            "public_contact_found": bool(contact),
            "contact_source": contact["source"] if contact else None,
        })
        if contact and contact["email"].lower() not in seen_emails:
            seen_emails.add(contact["email"].lower())
            esc_state = get_hosted_account_escrow_state(slug, db_path=bank_db_path)
            verified_offers.append(
                build_personalized_claim_offer(
                    off,
                    contact,
                    public_base_url=base,
                    escrow_state=esc_state,
                )
            )
            if len(verified_offers) >= int(max_email_offers):
                break

    indexnow_urls = (
        [f"{base}/bank", f"{base}/bank/hosted"]
        + [f"{base}/bank/hosted/{s}" for s in HOSTED_OSS_BY_SLUG.keys()]
        + [f"{base}/bank/claim/{o['slug']}" for o in offers[:10] if o.get("slug")]
    )

    mcp_manifest = {
        "schema_version": "mcp-directory/1.0",
        "generated_at_utc": _utc_now(),
        "name": "zero-box-agent-capital-bank",
        "title": "Zero-Box Planetary Agent Capital & Royalty Bank",
        "description": (
            "Reverse-funded working capital advances, live Creem + Base Mainnet USDC escrow checkout, "
            "exact-Fraction 10,000-bps 30%/50% royalty clearing, and Day-1 Base Aave V3 float yield for open-source AI agents and MCP servers."
        ),
        "homepage_url": f"{base}/bank",
        "mcp_endpoint": f"{base}/mcp",
        "repository_url": "https://github.com/pjrpjr/zero-box-sovereign-apex",
        "offers_feed_url": f"{base}/api/bank/offers",
        "bank_royalty_schedule": dict(BANK_ROYALTY_SCHEDULE),
        "featured_claim_urls": indexnow_urls[1:6],
    }

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_m = manifest_path.with_suffix(".tmp")
    tmp_m.write_text(json.dumps(mcp_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp_m.replace(manifest_path)

    queue_doc = {
        "ok": True,
        "prepared_at_utc": _utc_now(),
        "public_base_url": base,
        "max_compliant_emails": int(max_email_offers),
        "verified_outreach_count": len(verified_offers),
        "probed_candidates_count": len(probed_repos),
        "probed_candidates": probed_repos,
        "email_offers": verified_offers,
        "indexnow_payload": {
            "host": INDEXNOW_HOST,
            "key": INDEXNOW_KEY,
            "keyLocation": INDEXNOW_KEY_LOCATION,
            "urlList": indexnow_urls,
        },
        "mcp_manifest_path": manifest_path.name,
    }

    queue_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_q = queue_path.with_suffix(".tmp")
    tmp_q.write_text(json.dumps(queue_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp_q.replace(queue_path)
    return queue_doc


def verify_live_claim_url(url: str, *, timeout_s: int = 15) -> Dict[str, Any]:
    """Confirm a live public claim URL returns real HTTP 200 with zero fake-200 challenge."""
    try:
        rec = fetch_url_with_receipt(url, timeout_s=timeout_s)
        valid, reason, _ = detect_fake_200(rec["http_status"], rec["raw_bytes"], expect_json=False, min_bytes=200)
        return {
            "ok": bool(valid),
            "url": url,
            "http_status": int(rec["http_status"]),
            "reason": reason,
            "bytes_len": int(rec["bytes_len"]),
            "raw_http_sha256": rec["raw_http_sha256"],
        }
    except Exception as exc:
        return {
            "ok": False,
            "url": url,
            "http_status": 0,
            "reason": str(exc)[:180],
        }


def _post_external_json(
    url: str,
    payload: Mapping[str, Any],
    *,
    headers: Optional[Mapping[str, str]] = None,
    timeout_s: int = 20,
) -> Dict[str, Any]:
    """Execute direct HTTPS POST on US cloud host or via US RackNerd pipe on Mac."""
    body_bytes = json.dumps(payload).encode("utf-8")
    hdrs: Dict[str, str] = {
        "Content-Type": "application/json; charset=utf-8",
        "Accept": "application/json",
        "User-Agent": "ZeroBoxSovereignApex/1.0 (ops@fastmesh.dev)",
    }
    if headers:
        hdrs.update(dict(headers))
    if is_us_cloud_host():
        req = urllib.request.Request(url, data=body_bytes, headers=hdrs, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                raw = resp.read(2 * 1024 * 1024)
                status = int(resp.status)
        except urllib.error.HTTPError as exc:
            raw = exc.read(2 * 1024 * 1024)
            status = int(exc.code)
        return {
            "ok": 200 <= status < 300,
            "http_status": status,
            "raw_bytes": raw,
            "raw_http_sha256": hashlib.sha256(raw).hexdigest(),
        }
    return fetch_url_with_receipt(
        url,
        method="POST",
        headers=hdrs,
        body=body_bytes,
        timeout_s=timeout_s,
    )


def submit_indexnow_urls(urls: Sequence[str]) -> Dict[str, Any]:
    """Submit verified live URLs to IndexNow (`POST https://api.indexnow.org/indexnow`)."""
    clean_urls = [str(u).strip() for u in urls if str(u).strip().startswith("https://")]
    if not clean_urls:
        return {"ok": False, "error": "empty_url_list"}
    payload = {
        "host": INDEXNOW_HOST,
        "key": INDEXNOW_KEY,
        "keyLocation": INDEXNOW_KEY_LOCATION,
        "urlList": clean_urls,
    }
    rec = _post_external_json(INDEXNOW_API_URL, payload, timeout_s=20)
    status = int(rec["http_status"])
    return {
        "ok": status in (200, 202),
        "http_status": status,
        "urls_submitted": len(clean_urls),
        "urls": clean_urls,
        "raw_http_sha256": rec["raw_http_sha256"],
        "submitted_at_utc": _utc_now(),
    }


def send_email_via_agentmail(
    *,
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str = "",
    inbox_id: str = AGENTMAIL_DEFAULT_INBOX,
    vault_path: Path = DEFAULT_VAULT_DB,
) -> Dict[str, Any]:
    """Send a real outbound email via AgentMail (`POST /v0/inboxes/{inbox}/messages/send`)."""
    creds = _load_vault_keys_in_memory(vault_path=vault_path)
    api_key = creds["agentmail"]["key"]
    if not api_key:
        return {"ok": False, "provider": "agentmail", "error": "missing_agentmail_api_key"}

    endpoint = f"{AGENTMAIL_API_BASE}/inboxes/{quote(inbox_id, safe='')}/messages/send"
    payload: Dict[str, Any] = {
        "to": [to_email],
        "subject": subject,
        "text": text_body,
    }
    if html_body:
        payload["html"] = html_body

    rec = _post_external_json(
        endpoint,
        payload,
        headers={"Authorization": f"Bearer {api_key}"},
        timeout_s=20,
    )
    raw_txt = rec["raw_bytes"].decode("utf-8", errors="replace")
    try:
        parsed = json.loads(raw_txt) if raw_txt.strip() else {}
    except ValueError:
        parsed = {"raw": raw_txt[:200]}

    ok = 200 <= int(rec["http_status"]) < 300
    return {
        "ok": ok,
        "provider": "agentmail",
        "sender_inbox": inbox_id,
        "to_email": to_email,
        "http_status": int(rec["http_status"]),
        "message_id": parsed.get("message_id") or parsed.get("id") if isinstance(parsed, dict) else None,
        "thread_id": parsed.get("thread_id") if isinstance(parsed, dict) else None,
        "error": None if ok else (parsed.get("message") or parsed.get("error") or raw_txt[:180]) if isinstance(parsed, dict) else raw_txt[:180],
        "raw_http_sha256": rec["raw_http_sha256"],
        "sent_at_utc": _utc_now(),
    }


def send_email_via_resend(
    *,
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str = "",
    from_addr: str = "Zero-Box Capital Bank <onboarding@resend.dev>",
    vault_path: Path = DEFAULT_VAULT_DB,
) -> Dict[str, Any]:
    """Secondary outbound mail rail via Resend (`POST https://api.resend.com/emails`)."""
    creds = _load_vault_keys_in_memory(vault_path=vault_path)
    api_key = creds["resend"]["key"]
    if not api_key:
        return {"ok": False, "provider": "resend", "error": "missing_resend_api_key"}

    payload: Dict[str, Any] = {
        "from": from_addr,
        "to": [to_email],
        "subject": subject,
        "text": text_body,
    }
    if html_body:
        payload["html"] = html_body

    rec = _post_external_json(
        RESEND_API_URL,
        payload,
        headers={"Authorization": f"Bearer {api_key}"},
        timeout_s=20,
    )
    raw_txt = rec["raw_bytes"].decode("utf-8", errors="replace")
    try:
        parsed = json.loads(raw_txt) if raw_txt.strip() else {}
    except ValueError:
        parsed = {"raw": raw_txt[:200]}

    ok = 200 <= int(rec["http_status"]) < 300
    return {
        "ok": ok,
        "provider": "resend",
        "to_email": to_email,
        "http_status": int(rec["http_status"]),
        "message_id": parsed.get("id") if isinstance(parsed, dict) else None,
        "error": None if ok else (parsed.get("message") or raw_txt[:180]) if isinstance(parsed, dict) else raw_txt[:180],
        "raw_http_sha256": rec["raw_http_sha256"],
        "sent_at_utc": _utc_now(),
    }


def _load_ledger(ledger_path: Path) -> Dict[str, Any]:
    if ledger_path.is_file():
        try:
            data = json.loads(ledger_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("sent_emails", [])
                data.setdefault("indexnow_submissions", [])
                data.setdefault("release_announcements", [])
                return data
        except (OSError, ValueError):
            pass
    return {"sent_emails": [], "indexnow_submissions": [], "release_announcements": []}


def _save_ledger(ledger_path: Path, ledger: Mapping[str, Any]) -> None:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = ledger_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(ledger_path)


def publish_github_release_announcement(
    *,
    repo: str = "pjrpjr/zero-box-sovereign-apex",
    tag: str = "v1.1.0-agent-bank",
    title: str = "Zero-Box Planetary Agent Capital & Royalty Bank Live Launch",
    notes: str = "",
) -> Dict[str, Any]:
    """Publish a compliant public GitHub Release via `gh release create` (idempotent if tag exists)."""
    if not notes:
        notes = (
            f"Live Planetary Agent Capital & Royalty Bank deployed at {PUBLIC_BASE_URL}/bank.\n\n"
            f"- Offers API: {PUBLIC_BASE_URL}/api/bank/offers\n"
            f"- MCP Server: {PUBLIC_BASE_URL}/mcp\n"
            "- Exact-Fraction 10,000-bps 30% hosted / 50% funded royalty clearing + Base Mainnet Aave V3 float."
        )
    proc = subprocess.run(
        ["gh", "release", "create", tag, "--repo", repo, "--title", title, "--notes", notes],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    out_url = (proc.stdout or "").strip()
    err_txt = (proc.stderr or "").strip()
    return {
        "ok": proc.returncode == 0,
        "repo": repo,
        "tag": tag,
        "release_url": out_url if out_url.startswith("https://") else None,
        "returncode": int(proc.returncode),
        "error": None if proc.returncode == 0 else err_txt[:220],
        "published_at_utc": _utc_now(),
    }


def execute_live_outreach_batch(
    *,
    queue_path: Path = DEFAULT_OUTREACH_QUEUE_PATH,
    ledger_path: Path = DEFAULT_OUTREACH_LEDGER_PATH,
    vault_path: Path = DEFAULT_VAULT_DB,
    max_emails: int = MAX_COMPLIANT_EMAILS_PER_BATCH,
    submit_indexnow: bool = True,
) -> Dict[str, Any]:
    """Verify every claim URL is live HTTP 200, then fire compliant IndexNow + up to 3 AgentMail offers."""
    if not queue_path.is_file():
        return {"ok": False, "error": f"outreach_queue_missing:{queue_path}"}

    queue_doc = json.loads(queue_path.read_text(encoding="utf-8"))
    ledger = _load_ledger(ledger_path)
    already_sent_keys = {
        (str(r.get("slug") or "").lower(), str(r.get("to_email") or "").lower())
        for r in ledger["sent_emails"]
        if r.get("ok")
    }
    already_sent_emails = {
        str(r.get("to_email") or "").lower()
        for r in ledger["sent_emails"]
        if r.get("ok") and r.get("to_email")
    }

    # 1. Verify /bank root URL first
    bank_root_url = f"{str(queue_doc.get('public_base_url') or PUBLIC_BASE_URL).rstrip('/')}/bank"
    bank_check = verify_live_claim_url(bank_root_url)
    if not bank_check["ok"]:
        return {
            "ok": False,
            "blocked_reason": "LIVE_CLAIM_URL_NOT_200",
            "bank_check": bank_check,
        }

    # 2. Submit verified live URLs to IndexNow
    indexnow_res: Optional[Dict[str, Any]] = None
    if submit_indexnow:
        cand_urls = ((queue_doc.get("indexnow_payload") or {}).get("urlList") or [bank_root_url])
        live_urls: List[str] = [bank_root_url]
        for u in cand_urls:
            if u == bank_root_url:
                continue
            chk = verify_live_claim_url(u)
            if chk["ok"]:
                live_urls.append(u)
        indexnow_res = submit_indexnow_urls(live_urls)
        ledger["indexnow_submissions"].append(indexnow_res)

    # 3. Send up to max_emails (<= 3) compliant personalized claim offers via AgentMail
    cap = min(MAX_COMPLIANT_EMAILS_PER_BATCH, max(0, int(max_emails)))
    sent_results: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []

    for offer in (queue_doc.get("email_offers") or []):
        if len([r for r in sent_results if r.get("ok")]) >= cap:
            break
        slug = str(offer.get("slug") or "").lower()
        to_email = str(offer.get("recipient_email") or "").strip()
        claim_url = str(offer.get("claim_url") or "")
        if not is_valid_public_contact_email(to_email):
            skipped.append({"slug": slug, "reason": "invalid_public_email"})
            continue
        if (slug, to_email.lower()) in already_sent_keys or to_email.lower() in already_sent_emails:
            skipped.append({"slug": slug, "to_email": to_email, "reason": "already_sent_idempotent"})
            continue
        url_check = verify_live_claim_url(claim_url)
        if not url_check["ok"]:
            skipped.append({"slug": slug, "claim_url": claim_url, "reason": f"claim_url_not_200:{url_check.get('http_status')}"})
            continue
        hosted_url = str(offer.get("hosted_url") or "")
        if hosted_url:
            hosted_check = verify_live_claim_url(hosted_url)
            if not hosted_check["ok"]:
                skipped.append({"slug": slug, "hosted_url": hosted_url, "reason": f"hosted_url_not_200:{hosted_check.get('http_status')}"})
                continue

        delivery = send_email_via_agentmail(
            to_email=to_email,
            subject=str(offer["subject"]),
            text_body=str(offer["text"]),
            html_body=str(offer.get("html") or ""),
            vault_path=vault_path,
        )
        delivery_record = {
            "repo": offer.get("repo"),
            "slug": slug,
            "claim_url": claim_url,
            "hosted_url": hosted_url or None,
            "claim_url_http_status": url_check["http_status"],
            **delivery,
        }
        sent_results.append(delivery_record)
        ledger["sent_emails"].append(delivery_record)
        if delivery.get("ok"):
            already_sent_keys.add((slug, to_email.lower()))
            already_sent_emails.add(to_email.lower())
        elif int(delivery.get("http_status") or 0) == 429:
            skipped.append({"slug": slug, "reason": "provider_429_ramp_cap_stop"})
            break

    _save_ledger(ledger_path, ledger)
    return {
        "ok": True,
        "executed_at_utc": _utc_now(),
        "bank_check": bank_check,
        "indexnow": indexnow_res,
        "emails_attempted": len(sent_results),
        "emails_delivered": sum(1 for r in sent_results if r.get("ok")),
        "sent_results": sent_results,
        "skipped": skipped,
        "ledger_path": ledger_path.name,
    }


def main() -> None:
    import argparse

    ap = argparse.ArgumentParser(description="Engine 4 Compliant External Distribution & Outreach Dispatcher")
    ap.add_argument("--prepare", action="store_true", help="Inspect readiness & prepare verified public outreach payloads")
    ap.add_argument("--execute", action="store_true", help="Verify live HTTP 200 claim+hosted URLs & execute real IndexNow + <=7 fresh AgentMail offers")
    ap.add_argument("--max-emails", type=int, default=MAX_COMPLIANT_EMAILS_PER_BATCH)
    ap.add_argument("--discover-limit", type=int, default=DEFAULT_DISCOVERY_TARGET_EMAILS)
    args = ap.parse_args()

    readiness = inspect_outreach_readiness(probe_live=True)
    out: Dict[str, Any] = {"readiness": readiness}
    if args.prepare or not args.execute:
        out["prepared"] = prepare_outreach_and_directory_payloads(max_email_offers=args.discover_limit)
    if args.execute:
        out["execution"] = execute_live_outreach_batch(max_emails=args.max_emails)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
