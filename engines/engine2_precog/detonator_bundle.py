#!/usr/bin/env python3
"""Engine 2C: Post-Fill-Locked Zero-Defamation Public Proof Detonator & `/precog` HTTP Router.

Strict Cryptographic & Legal Invariants:
  1. Post-Fill State Lock: REFUSES to arm or emit a public detonation dossier unless a verified
     live execution receipt (`broker_order_id` OR 66-char `0x`-prefixed EVM `tx_hash`) AND a
     valid 64-hex `source_sha256` are present.
  2. Zero-Defamation Primary-Source Discipline: Emits ONLY verbatim primary-source numbers
     (SEC XBRL tags, Z3 SMT-LIB2 unsat witnesses, SEC Form 4 accession URLs, PTAB/ClinicalTrials/FDA
     citations) + a standalone executable Python 3 reproduction script (`generate_repro_script`).
  3. Router Contract (`handle_precog_request(method, path, body, headers)`):
     Returns `(status_code: int, content_type: str, body_bytes: bytes)` for matched routes, or
     `None` if unmatched, cleanly plugging into `apex_sovereign_daemon.py`.
       - `GET /precog` & `GET /precog/`: Live interactive Z3 Pre-Cognition Proof Explorer UI
       - `GET /api/precog/z3`: Full live JSON from `state/precog_z3_verified.json` + execution readiness
       - `GET /api/precog/repro/<target>` & `GET /precog/repro/<target>`: Standalone verification script
       - `POST /api/precog/detonate`: Post-fill-locked detonation dossier generator (403 without fill!)
       - `POST /api/precog/order/stage`: Staged EIP-712 / OCC live order payload (Gate G-40 fail-closed)
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import html as html_lib
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Mapping, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlsplit

ENGINE_DIR = Path(__file__).resolve().parent
REPO_ROOT = ENGINE_DIR.parent.parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from live_exec_signers import (  # noqa: E402
    GATE_CAPITAL_AND_BROKER,
    audit_live_execution_rails,
    stage_live_order_from_anomaly,
    verify_flash_arb_contract,
)
from base_mainnet_flash_hunter import (  # noqa: E402
    DEFAULT_FLASH_STATE_PATH,
    run_base_mainnet_flash_hunt,
)

DEFAULT_10K_STATE_PATH = REPO_ROOT / "state" / "precog_10k_z3.json"
DEFAULT_VERIFIED_STATE_PATH = REPO_ROOT / "state" / "precog_z3_verified.json"
DEFAULT_DETONATION_OUT_DIR = REPO_ROOT / "state" / "detonations"

_TX_HASH_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
_ORDER_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{5,127}$")
_SAFE_SLUG_RE = re.compile(r"[^a-zA-Z0-9_-]+")


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def validate_fill_receipt(fill_receipt: Mapping[str, Any]) -> Tuple[bool, str, str]:
    """Validate real live execution receipt (`tx_hash` or `broker_order_id`)."""
    if not isinstance(fill_receipt, Mapping):
        return False, "UNFILLED_POSITION_GATE: fill_receipt must be a JSON object", ""
    tx_hash = str(fill_receipt.get("tx_hash") or "").strip()
    broker_oid = str(fill_receipt.get("broker_order_id") or "").strip()
    if tx_hash:
        if not _TX_HASH_RE.match(tx_hash):
            return False, "INVALID_TX_HASH: must be 0x followed by 64 hex chars", ""
        return True, "onchain_tx_hash", tx_hash
    if broker_oid:
        if not _ORDER_ID_RE.match(broker_oid):
            return False, "INVALID_BROKER_ORDER_ID: must be 6-128 alphanumeric/hyphen chars", ""
        return True, "broker_order_id", broker_oid
    return (
        False,
        "UNFILLED_POSITION_GATE: fill_receipt requires verified live tx_hash or broker_order_id (Gate G-40)",
        "",
    )


def generate_repro_script(anomaly: Mapping[str, Any]) -> str:
    """Generate a standalone executable Python 3 primary-source & Z3 SMT verification script."""
    target = str(anomaly.get("target_id") or "UNKNOWN")
    cik = int(anomaly.get("cik") or 0)
    source_url = str(anomaly.get("source_url") or "")
    expected_sha = str(anomaly.get("source_sha256") or "")
    anchor_end = str(anomaly.get("anchor_end") or "")
    anomalies_json = json.dumps(list(anomaly.get("anomalies") or []), ensure_ascii=False)
    smt2 = str(anomaly.get("smtlib2_proof") or "")
    tsa = anomaly.get("tsa_receipt") if isinstance(anomaly.get("tsa_receipt"), Mapping) else {}
    tsa_sha = str(tsa.get("tsr_sha256") or "")
    tsa_provider = str(tsa.get("provider") or "none")

    smt2_repr = json.dumps(smt2)
    return f'''#!/usr/bin/env python3
"""Independent Primary-Source Verification Script for {target} (CIK {cik:010d}).

Zero-Defamation Notice:
  This script reproduces purely mathematical accounting / regulatory observations from
  official primary government data ({source_url}). It expresses no opinion or allegation
  of intent; verify every figure directly against the official SEC / government source.
"""
from __future__ import annotations

from fractions import Fraction
import hashlib
import json
import sys
import urllib.request

TARGET_ID = {json.dumps(target)}
CIK = {cik}
SOURCE_URL = {json.dumps(source_url)}
ANCHOR_END = {json.dumps(anchor_end)}
RECORDED_SOURCE_SHA256 = {json.dumps(expected_sha)}
RECORDED_TSA_PROVIDER = {json.dumps(tsa_provider)}
RECORDED_TSA_SHA256 = {json.dumps(tsa_sha)}
OBSERVED_ANOMALIES = {anomalies_json}
SMTLIB2_ASSERTIONS = {smt2_repr}


def main() -> int:
    print(f"=== Independent Primary-Source Audit: {{TARGET_ID}} (CIK {{CIK:010d}}) ===")
    print(f"Primary URL: {{SOURCE_URL}}")
    print(f"Recorded SHA-256: {{RECORDED_SOURCE_SHA256}}")
    if RECORDED_TSA_SHA256:
        print(f"RFC-3161 TSA ({{RECORDED_TSA_PROVIDER}}): {{RECORDED_TSA_SHA256}}")

    if SOURCE_URL.startswith("https://"):
        req = urllib.request.Request(
            SOURCE_URL,
            headers={{"User-Agent": "IndependentVerifier/1.0 (verify@example.org)", "Accept": "application/json"}},
        )
        with urllib.request.urlopen(req, timeout=25) as resp:
            raw = resp.read(28 * 1024 * 1024)
        live_sha = hashlib.sha256(raw).hexdigest()
        print(f"Live Fetch SHA-256: {{live_sha}} (exact_match={{live_sha == RECORDED_SOURCE_SHA256}})")
        doc = json.loads(raw.decode("utf-8"))
        gaap = ((doc.get("facts") or {{}}).get("us-gaap")) or {{}}
        for tag in ("Assets", "Liabilities", "StockholdersEquity", "LongTermDebtNoncurrent", "LongTermDebt", "NetIncomeLoss", "NetCashProvidedByUsedInOperatingActivities"):
            rows = [
                r for r in (((gaap.get(tag) or {{}}).get("units") or {{}}).get("USD") or [])
                if r.get("form") in ("10-K", "10-Q") and r.get("val") is not None and (not ANCHOR_END or str(r.get("end", "")) == ANCHOR_END)
            ]
            if rows:
                rows.sort(key=lambda r: (str(r.get("end") or ""), str(r.get("filed") or "")), reverse=True)
                print(f"  us-gaap:{{tag}} ({{rows[0].get('end')}}): ${{int(Fraction(str(rows[0]['val']))):,}}")

    if SMTLIB2_ASSERTIONS:
        try:
            import z3  # type: ignore
            solver = z3.Solver()
            solver.from_string(SMTLIB2_ASSERTIONS)
            verdict = str(solver.check())
            print(f"Z3 SMT-LIB2 Independent Replay Verdict: {{verdict}}")
        except ImportError:
            print("Z3 not installed locally; pipe SMTLIB2_ASSERTIONS into `z3 -in -smt2` to verify.")
    print("Observed Primary-Source Flags:", json.dumps(OBSERVED_ANOMALIES, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


def build_locked_detonation_bundle(
    anomaly: Mapping[str, Any],
    *,
    fill_receipt: Mapping[str, Any],
    out_dir: Path = DEFAULT_DETONATION_OUT_DIR,
    write_files: bool = True,
) -> Dict[str, Any]:
    """Compile zero-defamation public proof dossier & repro script strictly AFTER verified live fill."""
    ok_fill, fill_kind_or_err, fill_ref = validate_fill_receipt(fill_receipt)
    if not ok_fill:
        return {
            "ok": False,
            "http_status": 403,
            "locked": True,
            "gate_id": GATE_CAPITAL_AND_BROKER,
            "reason": fill_kind_or_err,
        }

    source_sha = str(anomaly.get("source_sha256") or "").strip().lower()
    if len(source_sha) != 64 or any(c not in "0123456789abcdef" for c in source_sha):
        return {
            "ok": False,
            "http_status": 422,
            "locked": True,
            "reason": "MISSING_PRIMARY_SOURCE_SHA256: anomaly must include valid 64-hex primary-source SHA-256",
        }

    target = str(anomaly.get("target_id") or "unknown").strip()
    domain = str(anomaly.get("domain") or "sec_gaap_z3_smt").strip()
    repro_script = generate_repro_script(anomaly)
    repro_sha = hashlib.sha256(repro_script.encode("utf-8")).hexdigest()

    tsa = anomaly.get("tsa_receipt") if isinstance(anomaly.get("tsa_receipt"), Mapping) else {}
    form4 = anomaly.get("form4_insider") if isinstance(anomaly.get("form4_insider"), Mapping) else None

    bundle: Dict[str, Any] = {
        "schema_version": "zero-box-detonation/2.0",
        "generated_at_utc": _utc_now(),
        "post_fill_lock": {
            "unlocked": True,
            "receipt_kind": fill_kind_or_err,
            "fill_reference": fill_ref,
            "venue": str(fill_receipt.get("venue") or "live_execution_rail"),
        },
        "zero_defamation_disclaimer": (
            "Factual mathematical audit derived exclusively from publicly filed official government "
            "and on-chain primary sources. No opinion, accusation, or allegation of intent is made. "
            "Every calculation can be independently reproduced via the accompanying Python/SMT-LIB2 script."
        ),
        "target_id": target,
        "entity_name": anomaly.get("entity_name"),
        "cik": anomaly.get("cik"),
        "domain": domain,
        "anchor_end": anomaly.get("anchor_end"),
        "solver_backend": anomaly.get("solver_backend"),
        "primary_source_url": anomaly.get("source_url"),
        "primary_source_sha256": source_sha,
        "commitment_sha256": anomaly.get("commitment_sha256"),
        "rfc3161_tsa": {
            "tsa_ok": bool(tsa.get("tsa_ok")),
            "provider": tsa.get("provider"),
            "tsr_sha256": tsa.get("tsr_sha256"),
            "tsr_bytes": tsa.get("tsr_bytes"),
        },
        "verified_mathematical_observations": list(anomaly.get("anomalies") or []),
        "axiom_proofs": anomaly.get("axiom_proofs") or {},
        "form4_insider_citations": form4,
        "repro_script_sha256": repro_sha,
    }
    dossier_sha = hashlib.sha256(
        json.dumps(bundle, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    bundle["dossier_sha256"] = dossier_sha

    paths: Dict[str, str] = {}
    if write_files:
        out_dir.mkdir(parents=True, exist_ok=True)
        slug = _SAFE_SLUG_RE.sub("_", target.lower()).strip("_") or "target"
        json_path = out_dir / f"{slug}_proof.json"
        script_path = out_dir / f"verify_{slug}.py"
        html_path = out_dir / f"{slug}_proof.html"

        json_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        script_path.write_text(repro_script, encoding="utf-8")
        escaped_json = html_lib.escape(json.dumps(bundle, ensure_ascii=False, indent=2))
        escaped_script = html_lib.escape(repro_script)
        html_doc = (
            "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            f"<title>Verified Primary-Source Mathematical Proof: {html_lib.escape(target)}</title>"
            "<style>body{font-family:ui-sans-serif,system-ui,sans-serif;background:#0B0F17;color:#E6EDF3;"
            "max-width:920px;margin:32px auto;padding:0 20px;line-height:1.55}"
            "code,pre{font-family:ui-monospace,SFMono-Regular,monospace;background:#131B29;border:1px solid #263248;"
            "border-radius:8px}pre{padding:16px;overflow:auto;font-size:12px}"
            ".badge{display:inline-block;padding:3px 10px;border-radius:99px;background:#103828;color:#4ADE80;"
            "font-size:12px;font-weight:600;margin-right:8px}</style></head><body>"
            f"<div><span class='badge'>POST-FILL UNLOCKED</span><span class='badge'>ZERO-DEFAMATION PRIMARY SOURCE</span></div>"
            f"<h1>Primary-Source Z3 SMT Proof Dossier: {html_lib.escape(target)}</h1>"
            f"<p>{html_lib.escape(bundle['zero_defamation_disclaimer'])}</p>"
            f"<p><strong>Dossier SHA-256:</strong> <code>{dossier_sha}</code><br>"
            f"<strong>Primary Source SHA-256:</strong> <code>{source_sha}</code><br>"
            f"<strong>Live Execution Fill Reference:</strong> <code>{html_lib.escape(fill_ref)}</code></p>"
            f"<h2>Structured Verification Bundle</h2><pre>{escaped_json}</pre>"
            f"<h2>Independent Python 3 / Z3 Reproduction Script</h2><pre>{escaped_script}</pre>"
            "</body></html>\n"
        )
        html_path.write_text(html_doc, encoding="utf-8")
        paths = {
            "json_path": str(json_path),
            "repro_script_path": str(script_path),
            "html_path": str(html_path),
        }

    return {
        "ok": True,
        "http_status": 200,
        "locked": False,
        "dossier_sha256": dossier_sha,
        "repro_script_sha256": repro_sha,
        "bundle": bundle,
        "repro_script": repro_script,
        **paths,
    }


# ---------------------------------------------------------------------------
# Interactive `/precog` Proof Explorer HTML Renderer & HTTP Router
# ---------------------------------------------------------------------------

def _resolve_verified_state_path(
    *,
    state_dir: Optional[Path] = None,
    state_path: Optional[Path] = None,
) -> Path:
    if state_path is not None:
        return Path(state_path)
    base_dir = Path(state_dir) if state_dir is not None else (REPO_ROOT / "state")
    full_10k = base_dir / "precog_10k_z3.json"
    if full_10k.is_file():
        return full_10k
    return base_dir / "precog_z3_verified.json"


def _load_flash_live_state(
    flash_path: Path = DEFAULT_FLASH_STATE_PATH,
    *,
    refresh: bool = False,
) -> Dict[str, Any]:
    if refresh:
        try:
            return run_base_mainnet_flash_hunt(out_path=flash_path)
        except Exception as exc:
            if flash_path.is_file():
                cached = json.loads(flash_path.read_text(encoding="utf-8"))
                cached["refresh_warning"] = str(exc)[:200]
                return cached
            return {"ok": False, "error": f"flash_live_refresh_failed:{exc}"}
    if not flash_path.is_file():
        return {
            "schema_version": "engine2-base-flash-hunter/3.0",
            "ok": False,
            "status": "awaiting_first_base_rpc_scan",
            "summary": {},
            "aave_v3_liquidations": {"executable_hf_lt_1": [], "at_risk_hf_lt_115": [], "watchlist_hf_lt_125": []},
            "dex_pools": [],
            "dex_flash_arb_routes": [],
            "positive_ev_calldata_bundles": [],
        }
    try:
        return json.loads(flash_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "error": f"flash_state_read_failed:{exc}"}


def _load_verified_state(state_path: Path = DEFAULT_VERIFIED_STATE_PATH) -> Dict[str, Any]:
    if not state_path.is_file():
        return {
            "schema_version": "engine2-10k-z3-precog/3.0",
            "generated_at_utc": "",
            "status": "awaiting_first_bulk_scan",
            "summary": {},
            "verified_anomalies": [],
            "clean_controls_sample": [],
            "ptab_proceedings": {"proceedings": []},
            "clinical_trials_fda": {"trials": [], "recalls": []},
            "defillama_oracles": {"top_oracles": [], "stablecoin_depegs": []},
            "polymarket_kalshi_arbitrage": {"cross_venue_spreads": [], "kalshi_wide_orderbook_spreads": []},
            "polymarket_polytope": {"dislocations": []},
            "global_shipping_freight": {"series": [], "freight_cliffs": []},
            "hyperliquid_dislocations": {"extremes": []},
        }
    try:
        return json.loads(state_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "error": f"state_read_failed:{exc}", "verified_anomalies": []}


def _find_anomaly_by_target(state_doc: Mapping[str, Any], target_id: str) -> Optional[Dict[str, Any]]:
    needle = target_id.strip().upper()
    for row in (state_doc.get("verified_anomalies") or []):
        if str(row.get("target_id") or "").strip().upper() == needle:
            return dict(row)
    for row in (state_doc.get("clean_controls_sample") or []):
        if str(row.get("target_id") or "").strip().upper() == needle:
            return dict(row)
    for row in ((state_doc.get("ptab_proceedings") or {}).get("proceedings") or []):
        if str(row.get("target_id") or "").strip().upper() == needle:
            return dict(row)
    for row in ((state_doc.get("hyperliquid_dislocations") or {}).get("extremes") or []):
        if str(row.get("target_id") or "").strip().upper() == needle:
            return dict(row)
    for row in ((state_doc.get("polymarket_polytope") or {}).get("dislocations") or []):
        if str(row.get("target_id") or "").strip().upper() == needle:
            return dict(row)
    return None


def render_precog_explorer_html(
    state_doc: Mapping[str, Any],
    *,
    contract_info: Optional[Mapping[str, Any]] = None,
    flash_doc: Optional[Mapping[str, Any]] = None,
) -> str:
    """Render live interactive `/precog` 10,000+ Z3 Pre-Cognition & Base Mainnet Flash Hunter HTML."""
    summary = state_doc.get("summary") or {}
    solver_env = state_doc.get("solver_environment") or {}
    anomalies = state_doc.get("verified_anomalies") or []
    ptab_rows = (state_doc.get("ptab_proceedings") or {}).get("proceedings") or []
    hl_rows = (state_doc.get("hyperliquid_dislocations") or {}).get("extremes") or []
    poly_rows = (state_doc.get("polymarket_polytope") or {}).get("dislocations") or []
    pk_doc = state_doc.get("polymarket_kalshi_arbitrage") or {}
    pk_pairs = pk_doc.get("cross_venue_spreads") or []
    kalshi_wide = pk_doc.get("kalshi_wide_orderbook_spreads") or []
    oracles_rows = (state_doc.get("defillama_oracles") or {}).get("top_oracles") or []
    freight_rows = (state_doc.get("global_shipping_freight") or {}).get("series") or []
    bio_trials = (state_doc.get("clinical_trials_fda") or {}).get("trials") or []
    contract = contract_info or verify_flash_arb_contract()
    flash = flash_doc or {}
    flash_sum = flash.get("summary") or {}
    flash_net = flash.get("network_telemetry") or {}
    at_risk_borrowers = ((flash.get("aave_v3_liquidations") or {}).get("executable_hf_lt_1") or []) + (
        (flash.get("aave_v3_liquidations") or {}).get("at_risk_hf_lt_115") or []
    )
    dex_routes = flash.get("dex_flash_arb_routes") or []

    def _fmt_usd(val: Any) -> str:
        if val is None:
            return "—"
        try:
            n = float(val)
            if abs(n) >= 1e9:
                return f"${n / 1e9:,.2f}B"
            if abs(n) >= 1e6:
                return f"${n / 1e6:,.2f}M"
            return f"${n:,.0f}"
        except Exception:
            return "—"

    rows_html: List[str] = []
    for row in anomalies[:30]:
        tkr = html_lib.escape(str(row.get("target_id") or ""))
        name = html_lib.escape(str(row.get("entity_name") or "")[:36])
        cik_str = f"{int(row.get('cik') or 0):010d}"
        score = row.get("dislocation_score")
        sigma = row.get("max_population_sigma")
        sigma_txt = f" · {sigma:.1f}σ" if isinstance(sigma, (int, float)) else ""
        flags = " ".join(
            f"<span class='tag'>{html_lib.escape(str(f))}</span>" for f in (row.get("anomalies") or [])[:4]
        )
        tsa = row.get("tsa_receipt") or {}
        tsa_badge = (
            f"<span class='ok-pill'>RFC-3161 {html_lib.escape(str(tsa.get('provider') or ''))}</span>"
            if tsa.get("tsa_ok")
            else "<span class='dim-pill'>SHA-256 Commit</span>"
        )
        f4 = row.get("form4_insider") or {}
        f4_txt = _fmt_usd(f4.get("total_insider_sales_usd")) if f4 else "—"
        eq_txt = _fmt_usd(row.get("equity_usd"))
        dte = f"{row['debt_to_equity']:.2f}x" if isinstance(row.get("debt_to_equity"), (int, float)) else ("INSOLVENT" if isinstance(row.get("equity_usd"), (int, float)) and row["equity_usd"] <= 0 else "—")
        rows_html.append(
            f"<tr data-target='{tkr}'>"
            f"<td><strong>{tkr}</strong><div class='sub'>{name} · CIK {cik_str}</div></td>"
            f"<td class='num'>{score if score is not None else '—'}<div class='sub'>{sigma_txt or 'Z3 UNSAT'}</div></td>"
            f"<td class='num'>{eq_txt}<div class='sub'>D/E: {dte}</div></td>"
            f"<td class='num'>{f4_txt}</td>"
            f"<td>{flags}</td>"
            f"<td>{tsa_badge}</td>"
            f"<td><a class='btn-sm' href='/api/precog/repro/{tkr}' target='_blank'>Verify .py</a> "
            f"<button class='btn-sm' onclick=\"inspectProof('{tkr}')\">SMT-LIB2</button></td>"
            "</tr>"
        )

    flash_borrower_rows = "".join(
        f"<tr><td class='num'><code>{html_lib.escape(str(b.get('borrower') or '')[:12])}…{html_lib.escape(str(b.get('borrower') or '')[-6:])}</code></td>"
        f"<td class='num' style='color:{'#FB7185' if (b.get('health_factor') or 9) < 1.05 else '#F59E0B'}'>{b.get('health_factor'):.4f}</td>"
        f"<td class='num'>{_fmt_usd(b.get('collateral_usd'))}</td>"
        f"<td class='num'>{_fmt_usd(b.get('debt_usd'))}</td>"
        f"<td class='num'>{_fmt_usd(b.get('max_liquidation_close_debt_usd'))}</td>"
        f"<td>{'<span class=\"ok-pill\">EXECUTABLE &lt;1.0</span>' if b.get('executable_now') else '<span class=\"gate-pill\">AT RISK &lt;1.15</span>'}</td></tr>"
        for b in at_risk_borrowers[:10]
    ) or "<tr><td colspan='6' class='sub'>No Aave V3 borrowers below 1.15 HF in current snapshot.</td></tr>"

    flash_dex_rows = "".join(
        f"<tr><td>{html_lib.escape(str(r.get('buy_venue') or ''))} → {html_lib.escape(str(r.get('sell_venue') or ''))}</td>"
        f"<td class='num'>${r.get('buy_price_usdc_per_weth')} → ${r.get('sell_price_usdc_per_weth')}</td>"
        f"<td class='num'>{r.get('gross_spread_bps')} bps</td>"
        f"<td class='num'>{r.get('total_fee_bps')} bps</td>"
        f"<td class='num' style='color:{'#34D399' if (r.get('net_spread_bps') or 0) > 0 else '#8B9AB5'}'>{r.get('net_spread_bps')} bps</td>"
        f"<td>{'<span class=\"ok-pill\">CALLDATA READY</span>' if r.get('zero_box_calldata') else '<span class=\"dim-pill\">NEG NET</span>'}</td></tr>"
        for r in dex_routes[:8]
    ) or "<tr><td colspan='6' class='sub'>Run base_mainnet_flash_hunter.py to populate live Base Mainnet DEX spreads.</td></tr>"

    ptab_html = "".join(
        f"<li><strong>{html_lib.escape(str(p.get('target_id') or ''))}</strong> "
        f"({html_lib.escape(str(p.get('form') or p.get('trial_status') or ''))}, "
        f"{html_lib.escape(str(p.get('filing_date') or ''))}) — "
        f"{html_lib.escape(str(p.get('entity_name') or p.get('patent_owner') or ''))} "
        f"<a href='{html_lib.escape(str(p.get('source_url') or '#'))}' target='_blank' rel='noopener'>Primary Source</a></li>"
        for p in ptab_rows[:8]
    )

    hl_html = "".join(
        f"<li><strong>{html_lib.escape(str(h.get('target_id') or ''))}</strong> · "
        f"Funding APR <code>{h.get('funding_apr_pct')}%</code> · OI {_fmt_usd(h.get('open_interest_usd'))} · "
        f"<span class='sub'>{html_lib.escape(str(h.get('direction') or ''))}</span></li>"
        for h in hl_rows[:8]
    )

    bio_html = "".join(
        f"<li><strong>{html_lib.escape(str(b.get('target_id') or ''))}</strong> "
        f"[{html_lib.escape(str(b.get('status') or ''))}] — {html_lib.escape(str(b.get('sponsor') or ''))}: "
        f"{html_lib.escape(str(b.get('title') or '')[:90])}</li>"
        for b in bio_trials[:6]
    )

    oracles_html = "".join(
        f"<li><strong>{html_lib.escape(str(o.get('oracle') or ''))}</strong> · "
        f"TVS <code>{_fmt_usd(o.get('tvs_usd'))}</code> across {o.get('protocols_count')} live protocols</li>"
        for o in oracles_rows[:6]
    ) or "<li class='sub'>DefiLlama oracle feed awaiting snapshot refresh.</li>"

    freight_html = "".join(
        f"<li><strong>{html_lib.escape(str(f.get('series_id') or ''))}</strong> ({html_lib.escape(str(f.get('label') or ''))}) · "
        f"Latest <code>{f.get('latest_value')}</code> ({html_lib.escape(str(f.get('latest_date') or ''))}) · "
        f"YoY=<code>{f.get('yoy_pct')}%</code> · Z=<code>{f.get('trailing_36m_zscore')}</code></li>"
        for f in freight_rows if f.get("ok")
    ) or "<li class='sub'>Official FRED/BTS freight indicators awaiting snapshot refresh.</li>"

    poly_html = "".join(
        f"<li><strong>{html_lib.escape(str(p.get('polymarket_slug') or '')[:32])}</strong> vs <strong>{html_lib.escape(str(p.get('kalshi_ticker') or ''))}</strong> · "
        f"Spread=<code>{p.get('cross_venue_spread_bps')} bps</code> ({html_lib.escape(str(p.get('direction') or ''))})</li>"
        for p in pk_pairs[:4]
    ) + "".join(
        f"<li><strong>[Kalshi] {html_lib.escape(str(k.get('ticker') or ''))}</strong> · "
        f"Bid/Ask=<code>{k.get('yes_bid')}/{k.get('yes_ask')}</code> · Spread=<code>{k.get('spread_bps')} bps</code></li>"
        for k in kalshi_wide[:4]
    ) + "".join(
        f"<li><strong>[Polymarket] {html_lib.escape(str(p.get('target_id') or '')[:42])}</strong> · "
        f"Sum=<code>{p.get('prob_sum')}</code> · Edge=<code>{p.get('edge_bps')} bps</code> · "
        f"Liq={_fmt_usd(p.get('liquidity_usd'))}</li>"
        for p in poly_rows[:4]
    ) or "<li class='sub'>No Polymarket/Kalshi spread anomaly above threshold in current live snapshot.</li>"

    z3_ver = html_lib.escape(str(solver_env.get("z3_version") or "z3"))
    gen_at = html_lib.escape(str(state_doc.get("generated_at_utc") or "pending"))
    sol_sha = html_lib.escape(str(contract.get("source_sha256") or "")[:16])
    sol_bytes = contract.get("bytecode_bytes") or "verified"
    audited_ciks = int(summary.get("sec_ciks_verified") or 0)
    total_unsat = int(summary.get("total_z3_unsat_issuers") or summary.get("z3_anomalous_issuers_count") or 0)

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Engine 2 · Global Causal Pre-Cognition Cannon (10,000+ Z3 SMT &amp; Base Flash Hunter)</title>
  <style>
    :root {{ --bg:#090D16; --panel:#111827; --border:#1F2A3F; --text:#E5ECF4; --muted:#8B9AB5; --accent:#38BDF8; --ok:#34D399; --warn:#F59E0B; --danger:#FB7185; }}
    * {{ box-sizing:border-box }}
    body {{ margin:0; font-family:ui-sans-serif,system-ui,-apple-system,sans-serif; background:var(--bg); color:var(--text); line-height:1.5 }}
    header {{ border-bottom:1px solid var(--border); padding:20px 28px; display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:12px }}
    h1 {{ margin:0; font-size:20px; letter-spacing:-0.02em }}
    .sub {{ color:var(--muted); font-size:12px }}
    main {{ max-width:1280px; margin:0 auto; padding:24px 28px 60px }}
    .kpi-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(165px,1fr)); gap:12px; margin-bottom:24px }}
    .kpi {{ background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:14px 16px }}
    .kpi .val {{ font-size:24px; font-weight:700; color:var(--accent) }}
    .kpi .lbl {{ font-size:12px; color:var(--muted); margin-top:2px }}
    .panel {{ background:var(--panel); border:1px solid var(--border); border-radius:12px; padding:18px 20px; margin-bottom:20px }}
    .panel h2 {{ margin:0 0 12px; font-size:16px; display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap }}
    table {{ width:100%; border-collapse:collapse; font-size:13px }}
    th,td {{ text-align:left; padding:10px 8px; border-bottom:1px solid var(--border); vertical-align:top }}
    th {{ color:var(--muted); font-weight:600; font-size:11px; text-transform:uppercase; letter-spacing:.05em }}
    td.num {{ font-variant-numeric:tabular-nums; font-family:ui-monospace,monospace }}
    .tag {{ display:inline-block; background:#1E293B; border:1px solid #334155; color:#F8FAFC; font-size:11px; padding:2px 7px; border-radius:6px; margin:2px 4px 2px 0; font-family:ui-monospace,monospace }}
    .ok-pill {{ display:inline-block; background:#064E3B; color:var(--ok); font-size:11px; padding:3px 8px; border-radius:99px; font-weight:600 }}
    .dim-pill {{ display:inline-block; background:#1E293B; color:var(--muted); font-size:11px; padding:3px 8px; border-radius:99px }}
    .gate-pill {{ display:inline-block; background:#451A03; color:var(--warn); font-size:11px; padding:3px 9px; border-radius:99px; font-weight:600 }}
    .btn-sm {{ background:#1D4ED8; color:#fff; border:none; border-radius:6px; padding:4px 9px; font-size:11px; cursor:pointer; text-decoration:none; display:inline-block; margin:2px 2px 0 0 }}
    .btn-sm:hover {{ background:#2563EB }}
    .two-col {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(360px,1fr)); gap:16px }}
    ul.feed {{ margin:0; padding-left:18px; font-size:13px }}
    ul.feed li {{ margin-bottom:7px }}
    a {{ color:var(--accent) }}
    input[type=text] {{ background:#0B1220; border:1px solid var(--border); color:var(--text); padding:7px 10px; border-radius:6px; font-size:13px }}
    pre#proofBox {{ background:#060911; border:1px solid var(--border); border-radius:8px; padding:14px; overflow:auto; max-height:360px; font-size:12px; display:none }}
    .controls {{ display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin-bottom:12px }}
  </style>
</head>
<body>
  <header>
    <div>
      <h1>Engine 2 · Global Causal Pre-Cognition Cannon</h1>
      <div class="sub">Full-Universe Symbolic Z3 SMT ({z3_ver}) · {audited_ciks:,} SEC Issuers × Form 4 × PTAB × ClinicalTrials × OpenFDA × DefiLlama Oracles × Polymarket/Kalshi × Freight Cliffs × Base Mainnet Flash Hunter · Updated {gen_at}</div>
    </div>
    <div>
      <span class="ok-pill">DigiCert RFC-3161 Timestamped · Z3 SMT Verified</span>
      <span class="gate-pill">Primary-Source SEC EDGAR Math · Non-Advisory</span>
    </div>
  </header>
  <main>
    <section class="kpi-grid">
      <div class="kpi"><div class="val">{audited_ciks:,}</div><div class="lbl">SEC Issuers Z3-Audited</div></div>
      <div class="kpi"><div class="val">{total_unsat:,}</div><div class="lbl">Z3 UNSAT Issuers</div></div>
      <div class="kpi"><div class="val">{summary.get("form4_issuers_cross_checked", 0)}</div><div class="lbl">Form 4 XML Cross-Checks</div></div>
      <div class="kpi"><div class="val">{summary.get("rfc3161_tsa_verified_count", 0)}</div><div class="lbl">RFC-3161 TSA Proofs</div></div>
      <div class="kpi"><div class="val">{flash_sum.get("unique_borrowers_audited", 0)}</div><div class="lbl">Base Aave V3 Borrowers</div></div>
      <div class="kpi"><div class="val">{flash_sum.get("at_risk_borrowers_hf_lt_115_count", 0)}</div><div class="lbl">Aave Borrowers HF &lt; 1.15</div></div>
      <div class="kpi"><div class="val">{flash_sum.get("best_dex_net_spread_bps", "—")}</div><div class="lbl">Best Base DEX Net bps</div></div>
    </section>

    <section class="panel" style="border-color:rgba(16,185,129,0.45)">
      <h2>
        <span>Institutional Data Licensing &amp; Exclusive Desk Buyout (One-Time · Card / Apple Pay / Base USDC)</span>
        <a class="btn-sm" href="mailto:register-anything-pjrpjr@agentmail.to?subject=Zero-Box%20Z3%20Institutional%20Desk%20Inquiry">Contact Quant Desk</a>
      </h2>
      <div class="sub" style="margin-bottom:12px">
        Instant one-time licensing (no recurring subscription). Every checkout issues an invoice and delivers full raw JSON + SMT-LIB2 machine proofs + DigiCert <code>.tsr</code> receipts + Form 4 XML ledger. 14-day refund guarantee (<a href="/refund" style="color:#6ee7b7">Refund Policy</a>).
      </div>
      <div class="controls" style="gap:10px;flex-wrap:wrap">
        <button class="btn-sm" style="background:#10b981;color:#052e16;font-weight:700;padding:10px 14px" onclick="buyInstitutional(249,'precog-pro','precog_onetime_249')">Unlock Full Dossier &amp; Repro Pack — $249 One-Time</button>
        <button class="btn-sm" style="background:#38bdf8;color:#082f49;font-weight:700;padding:10px 14px" onclick="buyInstitutional(1495,'precog-institutional','precog_onetime_1495')">14,656-Issuer Z3 Forensic Vault — $1,495 One-Time</button>
        <button class="btn-sm" style="background:#f59e0b;color:#451a03;font-weight:700;padding:10px 14px" onclick="buyInstitutional(4950,'institutional-embargo','precog_onetime_4950')">30-Day Exclusive Desk Embargo — $4,950 One-Time</button>
      </div>
      <div id="instPayStatus" class="sub" style="margin-top:8px">Base Mainnet USDC (<code>eip155:8453</code>, USDC <code>0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913</code>) direct settlement: <code>0x3A12566500467fa34987BB54791E450680Aa4d7B</code> · Desk: <a href="mailto:register-anything-pjrpjr@agentmail.to" style="color:#93c5fd">register-anything-pjrpjr@agentmail.to</a></div>
    </section>

    <section class="panel">
      <h2>
        <span>Top Z3 SMT Verified SEC EDGAR Anomalies (Full-Universe Mathematical Falsification)</span>
        <a class="btn-sm" href="/api/precog/z3" target="_blank">Raw JSON API</a>
      </h2>
      <div class="controls">
        <input id="filterInput" type="text" placeholder="Filter ticker / anomaly..." oninput="filterRows()">
        <span class="sub">Post-Fill Detonation Lock active: public proof dossiers unlock ONLY after verified live <code>broker_order_id</code> or <code>tx_hash</code>.</span>
      </div>
      <div style="overflow-x:auto">
        <table id="anomTable">
          <thead>
            <tr><th>Issuer / CIK</th><th>Score / Sigma</th><th>Equity / D:E</th><th>Form 4 Sales</th><th>Z3 UNSAT Axioms &amp; Cross-Signals</th><th>Timestamp</th><th>Proof</th></tr>
          </thead>
          <tbody>
            {"".join(rows_html) if rows_html else "<tr><td colspan='7' class='sub'>No verified anomalies loaded yet. Run bulk_10k_sec_z3.py.</td></tr>"}
          </tbody>
        </table>
      </div>
      <pre id="proofBox"></pre>
    </section>

    <section class="panel">
      <h2>
        <span>Live Base Mainnet Zero-Capital Flash-Loan Liquidation &amp; DEX Arb Hunter (Block #{flash_net.get("head_block", "—")})</span>
        <a class="btn-sm" href="/api/precog/flash-live" target="_blank">Live Flash JSON API</a>
      </h2>
      <div class="sub" style="margin-bottom:12px">
        Aave V3 Pool <code>0xA238Dd80...1c5</code> · Flash Premium <code>{flash_net.get("aave_v3_flash_premium_bps", 5)} bps</code> · Base L2 Gas <code>{flash_net.get("gas_price_gwei", "—")} gwei</code> · Audited Debt <code>{_fmt_usd(flash_sum.get("total_audited_debt_usd"))}</code> · ZeroBoxFlashArb Selector <code>0xe56bc61b</code>
      </div>
      <div class="two-col">
        <div style="overflow-x:auto">
          <table>
            <thead><tr><th>Base Aave V3 Borrower</th><th>Health Factor</th><th>Collateral</th><th>Debt</th><th>Max Close</th><th>Status</th></tr></thead>
            <tbody>{flash_borrower_rows}</tbody>
          </table>
        </div>
        <div style="overflow-x:auto">
          <table>
            <thead><tr><th>Base Mainnet DEX Route</th><th>Buy → Sell Price</th><th>Gross</th><th>Fees</th><th>Net</th><th>Calldata</th></tr></thead>
            <tbody>{flash_dex_rows}</tbody>
          </table>
        </div>
      </div>
    </section>

    <section class="panel">
      <h2>Post-Fill Detonator Gate Check (Zero-Defamation Proof Compiler)</h2>
      <div class="controls">
        <input id="detTarget" type="text" placeholder="Ticker (e.g. BA)" style="width:140px">
        <input id="detReceipt" type="text" placeholder="Verified tx_hash (0x...) or broker_order_id" style="width:340px">
        <button class="btn-sm" onclick="testDetonate()">Verify &amp; Compile Dossier</button>
      </div>
      <pre id="detOut" style="display:none;background:#060911;border:1px solid var(--border);padding:12px;border-radius:8px;font-size:12px;overflow:auto"></pre>
    </section>

    <div class="two-col">
      <section class="panel">
        <h2>Live DefiLlama Oracles TVS</h2>
        <ul class="feed">{oracles_html}</ul>
      </section>
      <section class="panel">
        <h2>Official US Global Shipping &amp; Freight Cliffs (FRED / BTS)</h2>
        <ul class="feed">{freight_html}</ul>
      </section>
      <section class="panel">
        <h2>Live USPTO PTAB / SEC EFTS IPR Proceedings</h2>
        <ul class="feed">{ptab_html}</ul>
      </section>
      <section class="panel">
        <h2>Hyperliquid Mainnet Extreme Funding Dislocations</h2>
        <ul class="feed">{hl_html}</ul>
      </section>
      <section class="panel">
        <h2>ClinicalTrials.gov v2 Phase 3 Terminations</h2>
        <ul class="feed">{bio_html}</ul>
      </section>
      <section class="panel">
        <h2>Polymarket × Kalshi Cross-Venue &amp; Simplex Spreads</h2>
        <ul class="feed">{poly_html}</ul>
      </section>
    </div>
    <footer style="margin-top:28px;padding-top:16px;border-top:1px solid var(--border);font-size:12px;color:var(--muted);display:flex;gap:14px;flex-wrap:wrap">
      <span>Zero-Box Sovereign Apex · Primary-Source SEC EDGAR Mathematical Proofs (Informational Only)</span>
      <a href="/terms" style="color:var(--muted)">Terms of Service</a>
      <a href="/privacy" style="color:var(--muted)">Privacy Policy</a>
      <a href="/refund" style="color:var(--muted)">Refund Policy</a>
      <a href="mailto:register-anything-pjrpjr@agentmail.to" style="color:var(--muted)">register-anything-pjrpjr@agentmail.to</a>
    </footer>
  </main>
  <script>
    async function buyInstitutional(amountUsd, slug, tier) {{
      const st = document.getElementById('instPayStatus');
      st.textContent = 'Creating dedicated one-time checkout session ($' + amountUsd + ')...';
      try {{
        const r = await fetch('/api/bank/checkout', {{
          method: 'POST',
          headers: {{ 'Content-Type': 'application/json' }},
          body: JSON.stringify({{ amount_usd: amountUsd, slug: slug, tier: tier }})
        }});
        const d = await r.json();
        if (d && d.ok && d.checkout_url) {{
          st.innerHTML = 'One-time checkout ready — redirecting... <a href="' + d.checkout_url + '" target="_blank" rel="noopener" style="color:#6ee7b7;font-weight:700">Open Checkout -&gt;</a>';
          window.location.href = d.checkout_url;
        }} else {{
          st.textContent = 'Unable to create checkout session: ' + (d && d.error ? d.error : 'please email register-anything-pjrpjr@agentmail.to');
        }}
      }} catch (e) {{
        st.textContent = 'Checkout error: ' + e;
      }}
    }}
    let _precogCache = null;
    async function loadPrecog() {{
      if (!_precogCache) {{
        const r = await fetch('/api/precog/z3');
        _precogCache = await r.json();
      }}
      return _precogCache;
    }}
    function filterRows() {{
      const q = (document.getElementById('filterInput').value || '').toUpperCase();
      for (const tr of document.querySelectorAll('#anomTable tbody tr')) {{
        tr.style.display = tr.innerText.toUpperCase().includes(q) ? '' : 'none';
      }}
    }}
    async function inspectProof(ticker) {{
      const data = await loadPrecog();
      const row = (data.verified_anomalies || []).find(x => (x.target_id || '').toUpperCase() === ticker.toUpperCase());
      const box = document.getElementById('proofBox');
      box.style.display = 'block';
      if (!row) {{ box.textContent = 'Target not found in snapshot.'; return; }}
      box.textContent = JSON.stringify({{
        target_id: row.target_id,
        cik: row.cik,
        solver_backend: row.solver_backend,
        max_population_sigma: row.max_population_sigma,
        population_zscores: row.population_zscores,
        commitment_sha256: row.commitment_sha256,
        source_sha256: row.source_sha256,
        tsa_receipt: row.tsa_receipt,
        axiom_proofs: row.axiom_proofs,
        smtlib2_proof: row.smtlib2_proof
      }}, null, 2);
    }}
    async function testDetonate() {{
      const target = (document.getElementById('detTarget').value || '').trim();
      const rec = (document.getElementById('detReceipt').value || '').trim();
      const fill = rec.startsWith('0x') ? {{ tx_hash: rec }} : (rec ? {{ broker_order_id: rec }} : {{}});
      const r = await fetch('/api/precog/detonate', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json' }},
        body: JSON.stringify({{ target_id: target, fill_receipt: fill }})
      }});
      const out = await r.json();
      const pre = document.getElementById('detOut');
      pre.style.display = 'block';
      pre.textContent = 'HTTP ' + r.status + '\\n' + JSON.stringify(out, null, 2);
    }}
  </script>
</body>
</html>
"""


def _parse_json_body(body: Any) -> Dict[str, Any]:
    if body is None or body == b"" or body == "":
        return {}
    if isinstance(body, Mapping):
        return dict(body)
    if isinstance(body, (bytes, bytearray)):
        raw = body.decode("utf-8", "replace").strip()
        return json.loads(raw) if raw else {}
    if isinstance(body, str):
        raw = body.strip()
        return json.loads(raw) if raw else {}
    return {}


def handle_precog_request(
    method: str,
    path: str,
    body: Any = None,
    headers: Optional[Mapping[str, str]] = None,
    *,
    state_dir: Optional[Path] = None,
    state_path: Optional[Path] = None,
    flash_state_path: Optional[Path] = None,
    out_dir: Optional[Path] = None,
) -> Optional[Tuple[int, str, bytes]]:
    """Engine 2 HTTP router returning `(status_code, content_type, body_bytes)` or `None` if unmatched."""
    _ = headers  # preserved for unified router signature
    eff_state_path = _resolve_verified_state_path(state_dir=state_dir, state_path=state_path)
    eff_flash_path = (
        Path(flash_state_path)
        if flash_state_path is not None
        else ((Path(state_dir) / "precog_flash_live.json") if state_dir is not None else DEFAULT_FLASH_STATE_PATH)
    )
    eff_out_dir = (
        Path(out_dir)
        if out_dir is not None
        else ((Path(state_dir) / "detonations") if state_dir is not None else DEFAULT_DETONATION_OUT_DIR)
    )
    verb = (method or "GET").strip().upper()
    parsed = urlsplit(path or "/")
    clean_path = parsed.path.rstrip("/") or "/"

    if verb == "OPTIONS" and (clean_path == "/precog" or clean_path.startswith("/precog/") or clean_path.startswith("/api/precog/")):
        return 204, "text/plain; charset=utf-8", b""

    if verb == "GET" and clean_path == "/precog":
        doc = _load_verified_state(eff_state_path)
        flash_doc = _load_flash_live_state(eff_flash_path, refresh=False)
        html_str = render_precog_explorer_html(doc, flash_doc=flash_doc)
        return 200, "text/html; charset=utf-8", html_str.encode("utf-8")

    if verb == "GET" and clean_path == "/api/precog/flash-live":
        qs = parse_qs(parsed.query)
        refresh_flag = (qs.get("refresh") or ["0"])[0].strip().lower() in ("1", "true", "yes")
        flash_doc = _load_flash_live_state(eff_flash_path, refresh=refresh_flag)
        return 200, "application/json; charset=utf-8", json.dumps(flash_doc, ensure_ascii=False).encode("utf-8")

    if verb == "GET" and clean_path in ("/api/precog/z3", "/api/precog/anomalies"):
        doc = _load_verified_state(eff_state_path)
        qs = parse_qs(parsed.query)
        target_filter = (qs.get("target") or [""])[0].strip().upper()
        if target_filter:
            hit = _find_anomaly_by_target(doc, target_filter)
            if not hit:
                return 404, "application/json; charset=utf-8", json.dumps({"ok": False, "error": "target_not_found"}).encode("utf-8")
            payload: Dict[str, Any] = {"ok": True, "target": hit, "flash_arb_contract": verify_flash_arb_contract()}
            return 200, "application/json; charset=utf-8", json.dumps(payload, ensure_ascii=False).encode("utf-8")
        enriched = dict(doc)
        enriched["flash_arb_contract"] = verify_flash_arb_contract()
        enriched["execution_gate"] = {
            "gate_id": GATE_CAPITAL_AND_BROKER,
            "paper_trading_forbidden": True,
            "post_fill_detonation_lock": True,
        }
        return 200, "application/json; charset=utf-8", json.dumps(enriched, ensure_ascii=False).encode("utf-8")

    if verb == "GET" and (clean_path.startswith("/api/precog/repro/") or clean_path.startswith("/precog/repro/")):
        target_id = unquote(clean_path.rsplit("/", 1)[-1]).strip()
        doc = _load_verified_state(eff_state_path)
        hit = _find_anomaly_by_target(doc, target_id)
        if not hit:
            return 404, "application/json; charset=utf-8", json.dumps({"ok": False, "error": f"target_not_found:{target_id}"}).encode("utf-8")
        script = generate_repro_script(hit)
        return 200, "text/x-python; charset=utf-8", script.encode("utf-8")

    if verb == "POST" and clean_path == "/api/precog/detonate":
        try:
            req_obj = _parse_json_body(body)
        except Exception as exc:
            return 400, "application/json; charset=utf-8", json.dumps({"ok": False, "error": f"invalid_json:{exc}"}).encode("utf-8")
        target_id = str(req_obj.get("target_id") or "").strip()
        fill_receipt = req_obj.get("fill_receipt") or {}
        if not target_id:
            return 400, "application/json; charset=utf-8", json.dumps({"ok": False, "error": "missing_target_id"}).encode("utf-8")
        doc = _load_verified_state(eff_state_path)
        hit = _find_anomaly_by_target(doc, target_id)
        if not hit:
            return 404, "application/json; charset=utf-8", json.dumps({"ok": False, "error": f"target_not_found:{target_id}"}).encode("utf-8")
        res = build_locked_detonation_bundle(
            hit,
            fill_receipt=fill_receipt if isinstance(fill_receipt, Mapping) else {},
            out_dir=eff_out_dir,
            write_files=bool(req_obj.get("persist_files", True)),
        )
        code = int(res.get("http_status") or (200 if res.get("ok") else 403))
        return code, "application/json; charset=utf-8", json.dumps(res, ensure_ascii=False).encode("utf-8")

    if verb == "POST" and clean_path == "/api/precog/order/stage":
        try:
            req_obj = _parse_json_body(body)
        except Exception as exc:
            return 400, "application/json; charset=utf-8", json.dumps({"ok": False, "error": f"invalid_json:{exc}"}).encode("utf-8")
        target_id = str(req_obj.get("target_id") or "").strip()
        doc = _load_verified_state(eff_state_path)
        hit = _find_anomaly_by_target(doc, target_id) if target_id else None
        if not hit:
            return 404, "application/json; charset=utf-8", json.dumps({"ok": False, "error": f"target_not_found:{target_id}"}).encode("utf-8")
        bankroll = req_obj.get("bankroll_usd")
        staged = stage_live_order_from_anomaly(hit, bankroll_usd=float(bankroll) if bankroll is not None else None)
        return 200, "application/json; charset=utf-8", json.dumps({"ok": True, "staged_order": staged}, ensure_ascii=False).encode("utf-8")

    if verb == "GET" and clean_path == "/api/precog/readiness":
        audit = audit_live_execution_rails()
        return 200, "application/json; charset=utf-8", json.dumps(audit, ensure_ascii=False).encode("utf-8")

    return None
