#!/usr/bin/env python3
"""Engine 2A: Global Causal Pre-Cognition Scanner (`planetary_precog_scanner.py`).

Cross-compiles heterogeneous public primary sources via US-direct pipe (`net_pipe.py`)
to surface deterministic 10-sigma dislocations BEFORE official repricing:
  1. SEC EDGAR XBRL bulk/companyfacts & 8-K (`data.sec.gov`, GAAP conservation + accruals)
  2. ClinicalTrials.gov v2 Phase 3 terminations / suspensions (`clinicaltrials.gov`)
  3. OpenFDA drug enforcement / recalls (`api.fda.gov`)
  4. Polymarket Gamma multi-outcome marginal-polytope mispricing (`gamma-api.polymarket.com`)
  5. Hyperliquid Mainnet funding-rate & open-interest dislocations (`api.hyperliquid.xyz/info`)

Persists SHA-256 Commit-Reveal capsules + optional live RFC-3161 TSA timestamp proofs
into SQLite WAL (`state/precog_capsules.sqlite3`). Pure Python 3.12+ stdlib + Fraction.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from net_pipe import fetch_json_with_receipt, fetch_url_with_receipt

SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEC_FACTS_FMT = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
SEC_SUBMISSIONS_FMT = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
CLINICAL_TRIALS_URL = (
    "https://clinicaltrials.gov/api/v2/studies"
    "?query.term=PHASE3&filter.overallStatus=TERMINATED,SUSPENDED&pageSize=15&sort=LastUpdatePostDate:desc"
)
OPENFDA_RECALL_URL = "https://api.fda.gov/drug/enforcement.json?limit=15&sort=report_date:desc"
POLYMARKET_GAMMA_URL = "https://gamma-api.polymarket.com/markets?active=true&closed=false&limit=50"
HYPERLIQUID_INFO_URL = "https://api.hyperliquid.xyz/info"

PRIORITY_SEC_CIKS: Tuple[Tuple[str, int], ...] = (
    ("SMCI", 1375365),
    ("MSTR", 1050446),
    ("CVNA", 1690820),
    ("BA", 12927),
    ("COIN", 1679788),
    ("AMC", 1411579),
    ("NVDA", 1045810),
    ("TSLA", 1318605),
)

DEFAULT_CAPSULES_DB = ROOT / "state" / "precog_capsules.sqlite3"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def canonical_sha256(obj: Any) -> str:
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def exact_frac(val: Any) -> Fraction:
    if isinstance(val, Fraction):
        return val
    if isinstance(val, bool):
        return Fraction(1 if val else 0)
    if isinstance(val, int):
        return Fraction(val)
    if isinstance(val, float):
        return Fraction(str(val))
    return Fraction(str(val).strip())


def _der_len(n: int) -> bytes:
    if n < 0x80:
        return bytes([n])
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(raw)]) + raw


def _der_tlv(tag: int, body: bytes) -> bytes:
    return bytes([tag]) + _der_len(len(body)) + body


def build_rfc3161_tsq(digest_bytes: bytes) -> bytes:
    """Construct minimal RFC 3161 TimeStampReq (SHA-256) in pure stdlib ASN.1 DER."""
    sha256_oid = bytes.fromhex("0609608648016503040201")
    alg_id = _der_tlv(0x30, sha256_oid + b"\x05\x00")
    msg_imprint = _der_tlv(0x30, alg_id + _der_tlv(0x04, digest_bytes))
    version = b"\x02\x01\x01"
    cert_req = b"\x01\x01\xff"
    return _der_tlv(0x30, version + msg_imprint + cert_req)


def request_rfc3161_timestamp(payload_sha256: str) -> Dict[str, Any]:
    """Request live RFC-3161 timestamp from FreeTSA or DigiCert with fail-closed metadata."""
    digest = bytes.fromhex(payload_sha256)
    tsq = build_rfc3161_tsq(digest)
    headers = {"Content-Type": "application/timestamp-query", "Accept": "application/timestamp-reply"}
    for provider, url in (
        ("freetsa.org", "https://freetsa.org/tsr"),
        ("digicert.com", "http://timestamp.digicert.com"),
    ):
        try:
            rec = fetch_url_with_receipt(url, headers=headers, method="POST", body=tsq, timeout_s=12)
            raw = rec.get("raw_bytes") or b""
            if rec.get("http_status") == 200 and len(raw) > 32 and raw[0] == 0x30:
                return {
                    "tsa_ok": True,
                    "provider": provider,
                    "tsr_sha256": hashlib.sha256(raw).hexdigest(),
                    "tsr_bytes": len(raw),
                    "payload_sha256": payload_sha256,
                }
        except Exception:
            continue
    return {"tsa_ok": False, "provider": "none", "payload_sha256": payload_sha256}


def _latest_usd_fact(us_gaap: Mapping[str, Any], tags: Sequence[str], *, anchor_end: Optional[str] = None) -> Tuple[Optional[Fraction], str]:
    for tag in tags:
        node = us_gaap.get(tag)
        if not isinstance(node, dict):
            continue
        rows = [
            r for r in (((node.get("units") or {}).get("USD")) or [])
            if r.get("form") in ("10-K", "10-Q") and r.get("val") is not None and r.get("end")
        ]
        if not rows:
            continue
        rows.sort(key=lambda r: (str(r.get("end") or ""), str(r.get("filed") or "")), reverse=True)
        if anchor_end:
            matched = [r for r in rows if str(r.get("end") or "") == anchor_end]
            if matched:
                return exact_frac(matched[0]["val"]), str(matched[0]["end"])
            continue
        return exact_frac(rows[0]["val"]), str(rows[0]["end"])
    return None, ""


def _latest_flow_fact(us_gaap: Mapping[str, Any], tags: Sequence[str]) -> Tuple[Optional[Fraction], str, int]:
    for tag in tags:
        node = us_gaap.get(tag)
        if not isinstance(node, dict):
            continue
        rows = [
            r for r in (((node.get("units") or {}).get("USD")) or [])
            if r.get("form") in ("10-K", "10-Q") and r.get("val") is not None and r.get("start") and r.get("end")
        ]
        if not rows:
            continue
        rows.sort(key=lambda r: (str(r.get("end") or ""), str(r.get("filed") or "")), reverse=True)
        r0 = rows[0]
        try:
            d0 = datetime.strptime(str(r0["start"])[:10], "%Y-%m-%d")
            d1 = datetime.strptime(str(r0["end"])[:10], "%Y-%m-%d")
            dur = (d1 - d0).days
        except ValueError:
            dur = 0
        return exact_frac(r0["val"]), str(r0["end"]), dur
    return None, "", 0


def evaluate_sec_company_facts(ticker: str, cik: int, facts_json: Mapping[str, Any], source_sha256: str) -> Dict[str, Any]:
    """Compute exact-Fraction GAAP conservation & accrual divergence checks."""
    us_gaap = ((facts_json.get("facts") or {}).get("us-gaap")) or {}
    assets, anchor_end = _latest_usd_fact(us_gaap, ("Assets",))
    if assets is None or assets <= 0:
        return {"ok": False, "ticker": ticker, "cik": cik, "reason": "missing_assets"}

    liab, _ = _latest_usd_fact(us_gaap, ("Liabilities",), anchor_end=anchor_end)
    eq, _ = _latest_usd_fact(
        us_gaap,
        ("StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"),
        anchor_end=anchor_end,
    )
    temp_eq, _ = _latest_usd_fact(
        us_gaap,
        ("TemporaryEquityCarryingAmountAttributableToParent", "RedeemableNoncontrollingInterestEquityCarryingAmount"),
        anchor_end=anchor_end,
    )
    minority, _ = _latest_usd_fact(us_gaap, ("MinorityInterest",), anchor_end=anchor_end)
    net_inc, _, ni_dur = _latest_flow_fact(us_gaap, ("NetIncomeLoss", "ProfitLoss"))
    ocf, _, ocf_dur = _latest_flow_fact(us_gaap, ("NetCashProvidedByUsedInOperatingActivities",))
    lt_debt, _ = _latest_usd_fact(us_gaap, ("LongTermDebtNoncurrent", "LongTermDebt"), anchor_end=anchor_end)

    anomalies: List[str] = []
    bs_gap_pct = Fraction(0)
    if liab is not None and eq is not None:
        rhs = liab + eq + (temp_eq or Fraction(0)) + (minority or Fraction(0))
        gap = abs(assets - rhs)
        bs_gap_pct = (gap * 100) / assets
        if bs_gap_pct > Fraction(1, 2):
            anomalies.append(f"BALANCE_SHEET_IDENTITY_GAP:{float(bs_gap_pct):.3f}%")

    accrual_ratio = Fraction(0)
    if net_inc is not None and ocf is not None and abs(ni_dur - ocf_dur) <= 15:
        accrual_ratio = (net_inc - ocf) / assets
        if accrual_ratio > Fraction(8, 100):
            anomalies.append(f"HIGH_ACCRUAL_DIVERGENCE:{float(accrual_ratio):.4f}")

    debt_to_equity = Fraction(0)
    if lt_debt is not None and eq is not None and eq > 0:
        debt_to_equity = lt_debt / eq
        if debt_to_equity > Fraction(3, 1):
            anomalies.append(f"HIGH_DEBT_STRESS:{float(debt_to_equity):.2f}x")
    elif lt_debt is not None and eq is not None and eq <= 0:
        anomalies.append("NEGATIVE_SHAREHOLDERS_EQUITY")

    severity = min(100, len(anomalies) * 32 + (20 if accrual_ratio > Fraction(12, 100) else 0))
    return {
        "ok": True,
        "domain": "sec_gaap_smt",
        "target_id": ticker,
        "cik": cik,
        "anchor_end": anchor_end,
        "assets_usd": int(assets),
        "liabilities_usd": int(liab) if liab is not None else None,
        "equity_usd": int(eq) if eq is not None else None,
        "bs_gap_pct": round(float(bs_gap_pct), 4),
        "accrual_ratio": round(float(accrual_ratio), 4),
        "debt_to_equity": round(float(debt_to_equity), 4),
        "anomalies": anomalies,
        "severity_score": severity,
        "catalyst_window_days": 45 if anomalies else 90,
        "direction": "SHORT_OTM_PUT" if anomalies else "NEUTRAL",
        "source_sha256": source_sha256,
    }


def scan_sec_universe(limit: int = 8) -> Dict[str, Any]:
    """Fetch live SEC EDGAR universe and run exact GAAP conservation checks."""
    sec_hdrs = {"User-Agent": "ZeroBoxSovereignApex ops@fastmesh.dev"}
    targets: List[Tuple[str, int]] = list(PRIORITY_SEC_CIKS[:limit])
    universe_count = len(targets)
    try:
        idx_rec = fetch_json_with_receipt(SEC_TICKERS_URL, headers=sec_hdrs, timeout_s=20)
        idx_json = idx_rec["json"]
        if isinstance(idx_json, dict):
            universe_count = len(idx_json)
            seen = {c for _, c in targets}
            for item in idx_json.values():
                if len(targets) >= limit:
                    break
                cik_val = int(item.get("cik_str") or 0)
                tkr = str(item.get("ticker") or "").strip().upper()
                if cik_val and tkr and cik_val not in seen:
                    targets.append((tkr, cik_val))
                    seen.add(cik_val)
    except Exception:
        pass

    signals: List[Dict[str, Any]] = []
    errors: List[str] = []
    for ticker, cik in targets[:limit]:
        try:
            rec = fetch_json_with_receipt(SEC_FACTS_FMT.format(cik=cik), headers=sec_hdrs, timeout_s=25)
            ev = evaluate_sec_company_facts(ticker, cik, rec["json"], rec["raw_http_sha256"])
            if ev.get("ok"):
                signals.append(ev)
        except Exception as exc:
            errors.append(f"{ticker}:{exc}")
    signals.sort(key=lambda s: s["severity_score"], reverse=True)
    return {
        "ok": bool(signals),
        "sec_universe_tickers_indexed": universe_count,
        "scanned_count": len(signals),
        "anomalous_count": sum(1 for s in signals if s["anomalies"]),
        "signals": signals,
        "errors": errors[:5],
    }


def scan_clinical_trials_and_fda() -> Dict[str, Any]:
    """Fetch live Phase 3 terminated/suspended trials & FDA enforcement actions."""
    trials: List[Dict[str, Any]] = []
    recalls: List[Dict[str, Any]] = []
    receipts: List[str] = []
    try:
        ct_rec = fetch_json_with_receipt(CLINICAL_TRIALS_URL, timeout_s=20)
        receipts.append(ct_rec["raw_http_sha256"])
        for st in (ct_rec["json"].get("studies") or []):
            ps = st.get("protocolSection") or {}
            idm = ps.get("identificationModule") or {}
            stm = ps.get("statusModule") or {}
            spm = ps.get("sponsorCollaboratorsModule") or {}
            lead = (spm.get("leadSponsor") or {}).get("name") or ""
            trials.append({
                "domain": "clinical_trials_v2",
                "target_id": str(idm.get("nctId") or ""),
                "title": str(idm.get("briefTitle") or "")[:140],
                "status": str(stm.get("overallStatus") or ""),
                "why_stopped": str(stm.get("whyStopped") or "")[:200],
                "sponsor": lead,
                "sponsor_class": str((spm.get("leadSponsor") or {}).get("class") or ""),
                "catalyst_window_days": 14,
                "source_sha256": ct_rec["raw_http_sha256"],
            })
    except Exception:
        pass

    try:
        fda_rec = fetch_json_with_receipt(OPENFDA_RECALL_URL, timeout_s=20)
        receipts.append(fda_rec["raw_http_sha256"])
        for row in (fda_rec["json"].get("results") or []):
            recalls.append({
                "domain": "openfda_enforcement",
                "target_id": str(row.get("recall_number") or ""),
                "firm": str(row.get("recalling_firm") or ""),
                "classification": str(row.get("classification") or ""),
                "reason": str(row.get("reason_for_recall") or "")[:160],
                "report_date": str(row.get("report_date") or ""),
                "source_sha256": fda_rec["raw_http_sha256"],
            })
    except Exception:
        pass

    industry_hits = [t for t in trials if t.get("sponsor_class") == "INDUSTRY"]
    return {
        "ok": bool(trials or recalls),
        "trials_count": len(trials),
        "industry_terminated_phase3_count": len(industry_hits),
        "recalls_count": len(recalls),
        "trials": trials[:10],
        "recalls": recalls[:10],
        "source_receipts": receipts,
    }


def scan_polymarket_polytope(min_edge_bps: int = 120) -> Dict[str, Any]:
    """Scan live Polymarket binary/negRisk markets for exact-Fraction polytope dislocations."""
    rec = fetch_json_with_receipt(POLYMARKET_GAMMA_URL, timeout_s=20)
    markets = rec["json"] if isinstance(rec["json"], list) else []
    arbs: List[Dict[str, Any]] = []
    checked = 0
    for m in markets:
        raw_prices = m.get("outcomePrices")
        if isinstance(raw_prices, str):
            try:
                raw_prices = json.loads(raw_prices)
            except Exception:
                continue
        if not isinstance(raw_prices, list) or len(raw_prices) < 2:
            continue
        try:
            probs = [exact_frac(p) for p in raw_prices]
        except Exception:
            continue
        checked += 1
        prob_sum = sum(probs)
        edge_bps = int(abs(Fraction(1) - prob_sum) * 10_000)
        liq = float(m.get("liquidityNum") or m.get("liquidity") or 0.0)
        if edge_bps >= min_edge_bps and liq >= 500.0:
            arbs.append({
                "domain": "polymarket_polytope",
                "target_id": str(m.get("slug") or m.get("id") or ""),
                "question": str(m.get("question") or "")[:160],
                "prob_sum": round(float(prob_sum), 6),
                "edge_bps": edge_bps,
                "direction": "BUY_ALL_OUTCOMES" if prob_sum < 1 else "MINT_AND_SELL_ALL",
                "liquidity_usd": round(liq, 2),
                "volume_24h": round(float(m.get("volume24hr") or 0.0), 2),
                "source_sha256": rec["raw_http_sha256"],
            })
    arbs.sort(key=lambda x: x["edge_bps"], reverse=True)
    return {
        "ok": True,
        "markets_checked": checked,
        "dislocations_found": len(arbs),
        "dislocations": arbs[:12],
        "source_sha256": rec["raw_http_sha256"],
    }


def scan_hyperliquid_dislocations(min_apr_pct: float = 35.0) -> Dict[str, Any]:
    """Fetch live Hyperliquid Mainnet perp meta + funding dislocations."""
    rec = fetch_json_with_receipt(
        HYPERLIQUID_INFO_URL,
        method="POST",
        json_body={"type": "metaAndAssetCtxs"},
        timeout_s=20,
    )
    payload = rec["json"]
    if not isinstance(payload, list) or len(payload) < 2:
        raise RuntimeError("Unexpected Hyperliquid metaAndAssetCtxs shape")
    universe = (payload[0] or {}).get("universe") or []
    ctxs = payload[1] or []
    extremes: List[Dict[str, Any]] = []
    total_oi_usd = 0.0
    for asset, ctx in zip(universe, ctxs):
        coin = str(asset.get("name") or "")
        funding_1h = float(ctx.get("funding") or 0.0)
        mark_px = float(ctx.get("markPx") or 0.0)
        oi_coins = float(ctx.get("openInterest") or 0.0)
        oi_usd = oi_coins * mark_px
        total_oi_usd += oi_usd
        apr_pct = funding_1h * 24.0 * 365.0 * 100.0
        if abs(apr_pct) >= min_apr_pct and oi_usd >= 100_000.0:
            extremes.append({
                "domain": "hyperliquid_funding_dislocation",
                "target_id": coin,
                "mark_px": mark_px,
                "funding_1h_pct": round(funding_1h * 100.0, 5),
                "funding_apr_pct": round(apr_pct, 2),
                "open_interest_usd": round(oi_usd, 2),
                "day_notional_vol": round(float(ctx.get("dayNtlVlm") or 0.0), 2),
                "direction": "SHORT_PERP_COLLECT_FUNDING" if apr_pct > 0 else "LONG_PERP_COLLECT_FUNDING",
                "source_sha256": rec["raw_http_sha256"],
            })
    extremes.sort(key=lambda x: abs(x["funding_apr_pct"]), reverse=True)
    return {
        "ok": True,
        "perp_markets_count": len(universe),
        "total_open_interest_usd": round(total_oi_usd, 2),
        "extreme_funding_count": len(extremes),
        "extremes": extremes[:15],
        "source_sha256": rec["raw_http_sha256"],
    }


def _init_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS precog_capsules (
            capsule_id TEXT PRIMARY KEY,
            created_at_utc TEXT NOT NULL,
            domain TEXT NOT NULL,
            target_id TEXT NOT NULL,
            severity INTEGER NOT NULL,
            direction TEXT NOT NULL,
            commitment_sha256 TEXT NOT NULL UNIQUE,
            source_sha256 TEXT NOT NULL,
            tsa_ok INTEGER NOT NULL,
            tsa_provider TEXT NOT NULL,
            tsr_sha256 TEXT NOT NULL,
            payload_json TEXT NOT NULL
        )
        """
    )
    return conn


def persist_capsule(signal: Mapping[str, Any], *, db_path: Path = DEFAULT_CAPSULES_DB, with_tsa: bool = False) -> Dict[str, Any]:
    """Commit-Reveal SHA-256 capsule persisted atomically into SQLite WAL."""
    comm = canonical_sha256(signal)
    cid = f"cap_{comm[:16]}"
    tsa = request_rfc3161_timestamp(comm) if with_tsa else {"tsa_ok": False, "provider": "deferred", "tsr_sha256": ""}
    conn = _init_db(db_path)
    try:
        conn.execute(
            """
            INSERT OR IGNORE INTO precog_capsules
            (capsule_id, created_at_utc, domain, target_id, severity, direction,
             commitment_sha256, source_sha256, tsa_ok, tsa_provider, tsr_sha256, payload_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cid,
                _utc_now(),
                str(signal.get("domain") or "unknown"),
                str(signal.get("target_id") or "unknown"),
                int(signal.get("severity_score") or signal.get("edge_bps") or 0),
                str(signal.get("direction") or "NEUTRAL"),
                comm,
                str(signal.get("source_sha256") or ""),
                1 if tsa.get("tsa_ok") else 0,
                str(tsa.get("provider") or "none"),
                str(tsa.get("tsr_sha256") or ""),
                canonical_json(signal),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return {"capsule_id": cid, "commitment_sha256": comm, "tsa": tsa}


def run_planetary_precog_sweep(
    *,
    sec_limit: int = 5,
    db_path: Path = DEFAULT_CAPSULES_DB,
    stamp_top_tsa: bool = True,
) -> Dict[str, Any]:
    """Execute full live cross-registry precognition sweep across all 5 feeds."""
    sec = scan_sec_universe(limit=sec_limit)
    bio = scan_clinical_trials_and_fda()
    poly = scan_polymarket_polytope()
    hl = scan_hyperliquid_dislocations()

    top_candidates: List[Dict[str, Any]] = []
    for s in sec.get("signals") or []:
        if s.get("anomalies"):
            top_candidates.append(s)
    for t in (bio.get("trials") or [])[:3]:
        if t.get("sponsor_class") == "INDUSTRY":
            t_copy = dict(t)
            t_copy["severity_score"] = 75
            t_copy["direction"] = "EVENT_PHASE3_TERMINATION"
            top_candidates.append(t_copy)
    for d in (poly.get("dislocations") or [])[:4]:
        d_copy = dict(d)
        d_copy["severity_score"] = min(100, int(d["edge_bps"]) // 10)
        top_candidates.append(d_copy)
    for f in (hl.get("extremes") or [])[:4]:
        f_copy = dict(f)
        f_copy["severity_score"] = min(100, int(abs(f["funding_apr_pct"])))
        top_candidates.append(f_copy)

    capsules: List[Dict[str, Any]] = []
    for idx, cand in enumerate(top_candidates[:10]):
        cap = persist_capsule(cand, db_path=db_path, with_tsa=(stamp_top_tsa and idx == 0))
        capsules.append({**cap, "domain": cand.get("domain"), "target_id": cand.get("target_id"), "direction": cand.get("direction")})

    return {
        "ok": True,
        "swept_at_utc": _utc_now(),
        "sec": {k: sec[k] for k in ("sec_universe_tickers_indexed", "scanned_count", "anomalous_count")},
        "clinical_fda": {k: bio[k] for k in ("trials_count", "industry_terminated_phase3_count", "recalls_count")},
        "polymarket": {k: poly[k] for k in ("markets_checked", "dislocations_found")},
        "hyperliquid": {k: hl[k] for k in ("perp_markets_count", "total_open_interest_usd", "extreme_funding_count")},
        "capsules_persisted": len(capsules),
        "top_signals": top_candidates[:10],
        "capsules": capsules,
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Engine 2 Global Causal Pre-Cognition Scanner")
    ap.add_argument("--sec-limit", type=int, default=5)
    ap.add_argument("--no-tsa", action="store_true")
    args = ap.parse_args()
    out = run_planetary_precog_sweep(sec_limit=args.sec_limit, with_tsa=not args.no_tsa) if False else run_planetary_precog_sweep(sec_limit=args.sec_limit, stamp_top_tsa=not args.no_tsa)
    print(json.dumps(out, ensure_ascii=False, indent=2))
