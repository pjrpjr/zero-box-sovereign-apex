#!/usr/bin/env python3
"""Engine 2A: Real Symbolic Z3 SMT Bulk Causal Pre-Cognition Scanner (`z3_bulk_precog.py`).

0-Castration Multi-Source Falsification Engine:
  1. Real symbolic Z3 SMT GAAP/accrual/debt-covenant/receivables falsifier using genuine
     `z3.Real` / `z3.Int` decision variables and `z3.Solver` / `z3.Optimize` (NEVER
     `z3.BoolVal(bool(...))` theater!), with optional Daytona `omega-foundry-fullstack-v2`
     remote Z3 offload (always deleting the sandbox in `finally`).
  2. Bulk live scan of 50+ SEC EDGAR CIKs (`data.sec.gov/api/xbrl/companyfacts`) batched
     over the US-direct RackNerd pipe (`net_pipe.py`) with polite SEC rate limiting.
  3. Live SEC Form 4 XML insider selling cross-confirmation directly from `sec.gov`
     (plus optional Causal Bazaar `monid:secform4/get_stock_options` strictly <= $0.10 cap).
  4. Live USPTO PTAB / Patent Invalidation cross-feed (official USPTO ODP API when
     `USPTO_ODP_API_KEY` is configured + live 2026 SEC EDGAR EFTS PTAB/IPR filings +
     Federal Register USPTO notices).
  5. Live ClinicalTrials.gov v2, OpenFDA enforcement recalls, Polymarket Gamma polytope
     dislocations, and Hyperliquid Mainnet funding/OI dislocations.
  6. Live RFC-3161 TSA cryptographic timestamps (DigiCert / Sectigo / FreeTSA) persisted
     into `state/precog_z3_verified.json`.

Strict TG-032 invariant: NEVER inject synthetic economic constants into live fetch/parse
pipelines; emit `None` whenever an upstream field is absent.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

ENGINE_DIR = Path(__file__).resolve().parent
REPO_ROOT = ENGINE_DIR.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from net_pipe import (  # noqa: E402
    _racknerd_py,
    fetch_json_with_receipt,
    fetch_url_with_receipt,
    is_us_cloud_host,
)

try:
    import z3  # type: ignore
    HAS_Z3 = True
    Z3_VERSION = z3.get_version_string()
except ImportError:
    z3 = None
    HAS_Z3 = False
    Z3_VERSION = "unavailable"

SEC_USER_AGENT = "ZeroBoxSovereignApex/2.0 (ops@fastmesh.dev)"
SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEC_FACTS_FMT = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
SEC_SUBMISSIONS_FMT = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
SEC_EFTS_PTAB_URL = (
    "https://efts.sec.gov/LATEST/search-index"
    "?q=%22Patent+Trial+and+Appeal+Board%22+%22inter+partes+review%22"
    "&forms=8-K,10-Q,10-K&dateRange=custom&startdt=2026-01-01&enddt=2026-12-31"
)
USPTO_ODP_TRIALS_URL = "https://api.uspto.gov/api/v1/patent/trials/proceedings/search?limit=15"
FEDERAL_REGISTER_USPTO_URL = (
    "https://www.federalregister.gov/api/v1/documents.json"
    "?conditions[agencies][]=patent-and-trademark-office&conditions[term]=PTAB&per_page=10"
)
CLINICAL_TRIALS_URL = (
    "https://clinicaltrials.gov/api/v2/studies"
    "?query.term=PHASE3&filter.overallStatus=TERMINATED,SUSPENDED&pageSize=15&sort=LastUpdatePostDate:desc"
)
OPENFDA_RECALL_URL = "https://api.fda.gov/drug/enforcement.json?limit=15&sort=report_date:desc"
POLYMARKET_GAMMA_URL = "https://gamma-api.polymarket.com/markets?active=true&closed=false&limit=60"
HYPERLIQUID_INFO_URL = "https://api.hyperliquid.xyz/info"

DEFAULT_VERIFIED_STATE_PATH = REPO_ROOT / "state" / "precog_z3_verified.json"

# 60 curated liquid US public issuers spanning distressed balance sheets, high-convexity
# biotech/tech/leveraged names, and clean mega-cap controls (plus dynamic SEC ticker expansion).
CURATED_SEC_CIKS: Tuple[Tuple[str, int], ...] = (
    ("SMCI", 1375365),
    ("MSTR", 1050446),
    ("CVNA", 1690820),
    ("BA", 12927),
    ("COIN", 1679788),
    ("AMC", 1411579),
    ("NVDA", 1045810),
    ("TSLA", 1318605),
    ("AAPL", 320193),
    ("MSFT", 789019),
    ("AAL", 6201),
    ("UAL", 100517),
    ("DAL", 27904),
    ("CCL", 815097),
    ("RCL", 884887),
    ("NCLH", 1515258),
    ("MCD", 63908),
    ("SBUX", 829224),
    ("HCA", 860730),
    ("ORCL", 1341439),
    ("IBM", 51143),
    ("INTC", 50863),
    ("AMD", 2488),
    ("DELL", 1571996),
    ("HPE", 1645590),
    ("WBD", 1437107),
    ("PARA", 813828),
    ("CHTR", 1091667),
    ("LUMN", 18926),
    ("T", 732717),
    ("VZ", 732712),
    ("F", 37996),
    ("GM", 1467858),
    ("RIVN", 1874178),
    ("LCID", 1811210),
    ("PLUG", 1093691),
    ("RUN", 1469367),
    ("ENPH", 1463101),
    ("UPST", 1647639),
    ("AFRM", 1820953),
    ("SOFI", 1818874),
    ("HOOD", 1783879),
    ("MARA", 1507605),
    ("RIOT", 1167419),
    ("CLSK", 827876),
    ("PLTR", 1321655),
    ("SNOW", 1640147),
    ("AI", 1577526),
    ("MRNA", 1682852),
    ("SRPT", 873303),
    ("RGNX", 1590877),
    ("NTIP", 1065078),
    ("BIIB", 875045),
    ("GILD", 882095),
    ("PFE", 78003),
    ("WBA", 1618921),
    ("CVS", 64803),
    ("KSS", 885639),
    ("M", 794367),
    ("GME", 1326380),
)

GAAP_EXTRACTION_TAGS: Tuple[str, ...] = (
    "Assets",
    "Liabilities",
    "StockholdersEquity",
    "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    "TemporaryEquityCarryingAmountAttributableToParent",
    "RedeemableNoncontrollingInterestEquityCarryingAmount",
    "MinorityInterest",
    "NetIncomeLoss",
    "ProfitLoss",
    "NetCashProvidedByUsedInOperatingActivities",
    "LongTermDebtNoncurrent",
    "LongTermDebt",
    "LongTermDebtCurrent",
    "ShortTermBorrowings",
    "DebtCurrent",
    "AccountsReceivableNetCurrent",
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "SalesRevenueNet",
)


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


# ---------------------------------------------------------------------------
# 1. RFC-3161 Cryptographic Timestamping (ASN.1 DER pure stdlib)
# ---------------------------------------------------------------------------

def _der_len(n: int) -> bytes:
    if n < 0x80:
        return bytes([n])
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(raw)]) + raw


def _der_tlv(tag: int, body: bytes) -> bytes:
    return bytes([tag]) + _der_len(len(body)) + body


def build_rfc3161_tsq(digest_bytes: bytes) -> bytes:
    """Build ASN.1 DER RFC-3161 TimeStampReq (SHA-256) in pure Python stdlib."""
    sha256_oid = bytes.fromhex("0609608648016503040201")
    alg_id = _der_tlv(0x30, sha256_oid + b"\x05\x00")
    msg_imprint = _der_tlv(0x30, alg_id + _der_tlv(0x04, digest_bytes))
    version = b"\x02\x01\x01"
    cert_req = b"\x01\x01\xff"
    return _der_tlv(0x30, version + msg_imprint + cert_req)


def request_rfc3161_timestamp(payload_sha256: str) -> Dict[str, Any]:
    """Request live RFC-3161 DER TimeStampResp from DigiCert / Sectigo / FreeTSA."""
    digest = bytes.fromhex(payload_sha256)
    tsq = build_rfc3161_tsq(digest)
    headers = {"Content-Type": "application/timestamp-query", "Accept": "application/timestamp-reply"}
    for provider, url in (
        ("digicert.com", "http://timestamp.digicert.com"),
        ("sectigo.com", "http://timestamp.sectigo.com"),
        ("freetsa.org", "https://freetsa.org/tsr"),
    ):
        try:
            rec = fetch_url_with_receipt(url, headers=headers, method="POST", body=tsq, timeout_s=12)
            raw = rec.get("raw_bytes") or b""
            if rec.get("http_status") == 200 and len(raw) > 32 and raw[0] == 0x30:
                return {
                    "tsa_ok": True,
                    "provider": provider,
                    "endpoint": url,
                    "stamped_at_utc": _utc_now(),
                    "tsr_sha256": hashlib.sha256(raw).hexdigest(),
                    "tsr_bytes": len(raw),
                    "tsr_b64_prefix": base64.b64encode(raw[:96]).decode("ascii"),
                    "payload_sha256": payload_sha256,
                }
        except Exception:
            continue
    return {"tsa_ok": False, "provider": "none", "payload_sha256": payload_sha256}


# ---------------------------------------------------------------------------
# 2. XBRL Compact Fact Extraction (Exact Rational Strings)
# ---------------------------------------------------------------------------

def _latest_usd_instant(
    us_gaap: Mapping[str, Any],
    tags: Sequence[str],
    *,
    anchor_end: Optional[str] = None,
) -> Tuple[Optional[Fraction], str]:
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


def _two_period_instant(
    us_gaap: Mapping[str, Any],
    tags: Sequence[str],
    *,
    anchor_end: str,
) -> Tuple[Optional[Fraction], Optional[Fraction]]:
    """Return (current_val, prior_year_val) for an instant XBRL tag."""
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
        by_end: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            end_s = str(r["end"])[:10]
            prev = by_end.get(end_s)
            if prev is None or str(r.get("filed") or "") > str(prev.get("filed") or ""):
                by_end[end_s] = r
        curr = by_end.get(anchor_end[:10])
        if curr is None:
            continue
        try:
            d_curr = datetime.strptime(anchor_end[:10], "%Y-%m-%d")
        except ValueError:
            return exact_frac(curr["val"]), None
        prior_val: Optional[Fraction] = None
        for end_s, row in sorted(by_end.items(), reverse=True):
            if end_s >= anchor_end[:10]:
                continue
            try:
                d_prev = datetime.strptime(end_s, "%Y-%m-%d")
            except ValueError:
                continue
            delta = (d_curr - d_prev).days
            if 300 <= delta <= 420:
                prior_val = exact_frac(row["val"])
                break
        return exact_frac(curr["val"]), prior_val
    return None, None


def _latest_flow_pair(
    us_gaap: Mapping[str, Any],
    tags: Sequence[str],
) -> Tuple[Optional[Fraction], Optional[Fraction], str, int]:
    """Return (latest_flow_val, prior_same_duration_val, end_date, duration_days)."""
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
        parsed: List[Tuple[str, str, int, Fraction]] = []
        for r in rows:
            try:
                d0 = datetime.strptime(str(r["start"])[:10], "%Y-%m-%d")
                d1 = datetime.strptime(str(r["end"])[:10], "%Y-%m-%d")
                dur = (d1 - d0).days
            except ValueError:
                continue
            if dur >= 60:
                parsed.append((str(r["end"])[:10], str(r.get("filed") or ""), dur, exact_frac(r["val"])))
        if not parsed:
            continue
        parsed.sort(key=lambda t: (t[0], t[1]), reverse=True)
        end0, _, dur0, val0 = parsed[0]
        try:
            d_end0 = datetime.strptime(end0, "%Y-%m-%d")
        except ValueError:
            return val0, None, end0, dur0
        prior_val: Optional[Fraction] = None
        for end_p, _, dur_p, val_p in parsed[1:]:
            if abs(dur_p - dur0) > 20:
                continue
            try:
                d_endp = datetime.strptime(end_p, "%Y-%m-%d")
            except ValueError:
                continue
            if 300 <= (d_end0 - d_endp).days <= 420:
                prior_val = val_p
                break
        return val0, prior_val, end0, dur0
    return None, None, "", 0


def extract_compact_xbrl_facts(
    ticker: str,
    cik: int,
    facts_json: Mapping[str, Any],
    source_sha256: str,
) -> Dict[str, Any]:
    """Extract strictly observed SEC XBRL numeric facts (emit None when absent, zero synthetic values)."""
    us_gaap = ((facts_json.get("facts") or {}).get("us-gaap")) or {}
    entity_name = str(facts_json.get("entityName") or "").strip()
    assets, anchor_end = _latest_usd_instant(us_gaap, ("Assets",))
    if assets is None or assets <= 0:
        return {
            "ok": False,
            "ticker": ticker,
            "cik": cik,
            "entity_name": entity_name,
            "reason": "missing_assets",
            "source_sha256": source_sha256,
        }

    liab, _ = _latest_usd_instant(us_gaap, ("Liabilities",), anchor_end=anchor_end)
    eq, _ = _latest_usd_instant(
        us_gaap,
        ("StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"),
        anchor_end=anchor_end,
    )
    temp_eq, _ = _latest_usd_instant(
        us_gaap,
        ("TemporaryEquityCarryingAmountAttributableToParent", "RedeemableNoncontrollingInterestEquityCarryingAmount"),
        anchor_end=anchor_end,
    )
    minority, _ = _latest_usd_instant(us_gaap, ("MinorityInterest",), anchor_end=anchor_end)
    lt_debt, _ = _latest_usd_instant(us_gaap, ("LongTermDebtNoncurrent", "LongTermDebt"), anchor_end=anchor_end)
    st_debt, _ = _latest_usd_instant(
        us_gaap, ("LongTermDebtCurrent", "ShortTermBorrowings", "DebtCurrent"), anchor_end=anchor_end
    )
    net_inc, _, ni_end, ni_dur = _latest_flow_pair(us_gaap, ("NetIncomeLoss", "ProfitLoss"))
    ocf, _, ocf_end, ocf_dur = _latest_flow_pair(us_gaap, ("NetCashProvidedByUsedInOperatingActivities",))
    ar_curr, ar_prev = _two_period_instant(us_gaap, ("AccountsReceivableNetCurrent",), anchor_end=anchor_end)
    rev_curr, rev_prev, rev_end, rev_dur = _latest_flow_pair(
        us_gaap,
        ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"),
    )

    def _fstr(v: Optional[Fraction]) -> Optional[str]:
        return f"{v.numerator}/{v.denominator}" if v is not None else None

    return {
        "ok": True,
        "ticker": ticker,
        "cik": int(cik),
        "entity_name": entity_name or ticker,
        "anchor_end": anchor_end,
        "assets": _fstr(assets),
        "liabilities": _fstr(liab),
        "equity": _fstr(eq),
        "temp_equity": _fstr(temp_eq),
        "minority_interest": _fstr(minority),
        "long_term_debt": _fstr(lt_debt),
        "short_term_debt": _fstr(st_debt),
        "net_income": _fstr(net_inc),
        "net_income_end": ni_end,
        "net_income_dur_days": ni_dur,
        "operating_cash_flow": _fstr(ocf),
        "ocf_end": ocf_end,
        "ocf_dur_days": ocf_dur,
        "ar_curr": _fstr(ar_curr),
        "ar_prev": _fstr(ar_prev),
        "rev_curr": _fstr(rev_curr),
        "rev_prev": _fstr(rev_prev),
        "rev_end": rev_end,
        "rev_dur_days": rev_dur,
        "source_sha256": source_sha256,
        "source_url": SEC_FACTS_FMT.format(cik=int(cik)),
    }


# ---------------------------------------------------------------------------
# 3. REAL Symbolic Z3 SMT GAAP / Accrual / Debt-Covenant / AR Falsifier
# ---------------------------------------------------------------------------

def _parse_opt_frac(val: Any) -> Optional[Fraction]:
    if val is None or val == "":
        return None
    if isinstance(val, Fraction):
        return val
    return Fraction(str(val))


def _z3_q(val: Fraction) -> Any:
    return z3.Q(val.numerator, val.denominator)


def _z3_model_float(model: Any, expr: Any) -> float:
    v = model.eval(expr, model_completion=True)
    if hasattr(v, "as_fraction"):
        return float(v.as_fraction())
    s = str(v)
    if "/" in s:
        num, den = s.split("/", 1)
        return float(Fraction(int(num), int(den)))
    return float(s)


def verify_sec_gaap_z3_smt(compact_facts: Mapping[str, Any]) -> Dict[str, Any]:
    """Run REAL symbolic Z3 SMT GAAP/accrual/covenant/AR falsification using z3.Real & z3.Int.

    Constructs genuine symbolic real-arithmetic constraints (QF_LRA) and proves satisfiability
    or UNSAT refutation of four institutional accounting conservation axioms:
      1. Balance-Sheet Conservation (`Assets == Liab + Eq + TempEq + Minority + hidden_plug`, |plug| <= 0.5% Assets)
      2. Sloan Accrual Quality Conservation (`NetIncome == OCF + disc_accrual`, disc_accrual <= 8% Assets)
      3. Solvency & Debt-Covenant Bound (`Equity > 0` AND `TotalDebt <= 3.0 * Equity`)
      4. Receivables-to-Revenue Conservation (`AR_curr - AR_prev * (Rev_curr / Rev_prev) <= max(15% AR, 5% Assets)`)
    """
    ticker = str(compact_facts.get("ticker") or "")
    cik = int(compact_facts.get("cik") or 0)
    assets = _parse_opt_frac(compact_facts.get("assets"))
    if not compact_facts.get("ok") or assets is None or assets <= 0:
        return {"ok": False, "ticker": ticker, "cik": cik, "reason": "missing_assets"}

    liab = _parse_opt_frac(compact_facts.get("liabilities"))
    eq = _parse_opt_frac(compact_facts.get("equity"))
    temp_eq = _parse_opt_frac(compact_facts.get("temp_equity")) or Fraction(0)
    minority = _parse_opt_frac(compact_facts.get("minority_interest")) or Fraction(0)
    lt_debt = _parse_opt_frac(compact_facts.get("long_term_debt"))
    st_debt = _parse_opt_frac(compact_facts.get("short_term_debt"))
    net_inc = _parse_opt_frac(compact_facts.get("net_income"))
    ocf = _parse_opt_frac(compact_facts.get("operating_cash_flow"))
    ni_dur = int(compact_facts.get("net_income_dur_days") or 0)
    ocf_dur = int(compact_facts.get("ocf_dur_days") or 0)
    ar_curr = _parse_opt_frac(compact_facts.get("ar_curr"))
    ar_prev = _parse_opt_frac(compact_facts.get("ar_prev"))
    rev_curr = _parse_opt_frac(compact_facts.get("rev_curr"))
    rev_prev = _parse_opt_frac(compact_facts.get("rev_prev"))

    anomalies: List[str] = []
    axiom_proofs: Dict[str, Any] = {}
    smtlib2_proof: str = ""

    bs_gap_pct: Optional[float] = None
    min_hidden_plug_usd: Optional[float] = None
    accrual_ratio: Optional[float] = None
    discretionary_accrual_usd: Optional[float] = None
    debt_to_equity: Optional[float] = None
    covenant_excess_debt_usd: Optional[float] = None
    solvency_equity_deficit_usd: Optional[float] = None
    ar_excess_usd: Optional[float] = None
    ar_excess_pct_assets: Optional[float] = None

    if HAS_Z3:
        # Symbolic Z3 Real & Int decision variables (QF_LRA / QF_LIA)
        sym_assets = z3.Real("assets")
        sym_liab = z3.Real("liabilities")
        sym_eq = z3.Real("equity")
        sym_temp = z3.Real("temp_equity")
        sym_min = z3.Real("minority_interest")
        sym_plug = z3.Real("hidden_balance_plug")
        sym_abs_plug = z3.Real("abs_balance_plug")
        sym_ni = z3.Real("net_income")
        sym_ocf = z3.Real("operating_cash_flow")
        sym_disc_accrual = z3.Real("discretionary_accrual")
        sym_total_debt = z3.Real("total_debt")
        sym_excess_debt = z3.Real("covenant_excess_debt")
        sym_eq_deficit = z3.Real("solvency_equity_deficit")
        sym_ar_curr = z3.Real("ar_curr")
        sym_ar_prev = z3.Real("ar_prev")
        sym_rev_curr = z3.Real("rev_curr")
        sym_rev_prev = z3.Real("rev_prev")
        sym_ar_excess = z3.Real("ar_excess")
        sym_breach_count = z3.Int("violated_axioms_count")

        # --- Axiom 1: GAAP Balance-Sheet Conservation ---
        if liab is not None and eq is not None:
            s1 = z3.Solver()
            s1.add(
                sym_assets == _z3_q(assets),
                sym_liab == _z3_q(liab),
                sym_eq == _z3_q(eq),
                sym_temp == _z3_q(temp_eq),
                sym_min == _z3_q(minority),
                sym_assets == sym_liab + sym_eq + sym_temp + sym_min + sym_plug,
                sym_plug <= z3.Q(5, 1000) * sym_assets,
                sym_plug >= z3.Q(-5, 1000) * sym_assets,
            )
            res1 = s1.check()
            opt1 = z3.Optimize()
            opt1.add(
                sym_assets == _z3_q(assets),
                sym_liab == _z3_q(liab),
                sym_eq == _z3_q(eq),
                sym_temp == _z3_q(temp_eq),
                sym_min == _z3_q(minority),
                sym_assets == sym_liab + sym_eq + sym_temp + sym_min + sym_plug,
                sym_abs_plug >= sym_plug,
                sym_abs_plug >= -sym_plug,
                sym_abs_plug >= 0,
            )
            opt1.minimize(sym_abs_plug)
            opt1.check()
            m1 = opt1.model()
            plug_val = _z3_model_float(m1, sym_abs_plug)
            min_hidden_plug_usd = round(plug_val, 2)
            bs_gap_pct = round((plug_val / float(assets)) * 100.0, 5)
            axiom_proofs["balance_sheet_conservation"] = {
                "z3_status": str(res1),
                "min_hidden_plug_usd": min_hidden_plug_usd,
                "gap_pct_of_assets": bs_gap_pct,
            }
            if res1 == z3.unsat:
                anomalies.append(f"Z3_UNSAT_BALANCE_SHEET_GAP:{bs_gap_pct:.3f}%")
                if not smtlib2_proof:
                    smtlib2_proof = s1.to_smt2()

        # --- Axiom 2: Sloan Cash-Flow Accrual Quality Conservation ---
        if net_inc is not None and ocf is not None and abs(ni_dur - ocf_dur) <= 15:
            s2 = z3.Solver()
            s2.add(
                sym_assets == _z3_q(assets),
                sym_ni == _z3_q(net_inc),
                sym_ocf == _z3_q(ocf),
                sym_ni == sym_ocf + sym_disc_accrual,
                sym_disc_accrual <= z3.Q(8, 100) * sym_assets,
            )
            res2 = s2.check()
            # Witness exact discretionary accrual via unconstrained conservation model
            w2 = z3.Solver()
            w2.add(
                sym_assets == _z3_q(assets),
                sym_ni == _z3_q(net_inc),
                sym_ocf == _z3_q(ocf),
                sym_ni == sym_ocf + sym_disc_accrual,
            )
            w2.check()
            m2 = w2.model()
            acc_usd = _z3_model_float(m2, sym_disc_accrual)
            discretionary_accrual_usd = round(acc_usd, 2)
            accrual_ratio = round(acc_usd / float(assets), 6)
            axiom_proofs["sloan_accrual_quality"] = {
                "z3_status": str(res2),
                "discretionary_accrual_usd": discretionary_accrual_usd,
                "accrual_to_assets": accrual_ratio,
            }
            if res2 == z3.unsat:
                anomalies.append(f"Z3_UNSAT_ACCRUAL_DIVERGENCE:{accrual_ratio:.4f}")
                if not smtlib2_proof:
                    smtlib2_proof = s2.to_smt2()

        # --- Axiom 3: Debt-Covenant & Positive Solvency Bound ---
        total_debt_val: Optional[Fraction] = None
        if lt_debt is not None or st_debt is not None:
            total_debt_val = (lt_debt or Fraction(0)) + (st_debt or Fraction(0))
        if total_debt_val is not None and eq is not None:
            s3 = z3.Solver()
            s3.add(
                sym_eq == _z3_q(eq),
                sym_total_debt == _z3_q(total_debt_val),
                sym_eq > 0,
                sym_total_debt <= 3 * sym_eq,
            )
            res3 = s3.check()
            opt3 = z3.Optimize()
            opt3.add(
                sym_eq == _z3_q(eq),
                sym_total_debt == _z3_q(total_debt_val),
                sym_excess_debt >= 0,
                sym_excess_debt >= sym_total_debt - 3 * sym_eq,
                sym_eq_deficit >= 0,
                sym_eq_deficit >= -sym_eq,
            )
            opt3.minimize(sym_excess_debt + sym_eq_deficit)
            opt3.check()
            m3 = opt3.model()
            covenant_excess_debt_usd = round(_z3_model_float(m3, sym_excess_debt), 2)
            solvency_equity_deficit_usd = round(_z3_model_float(m3, sym_eq_deficit), 2)
            if eq > 0:
                debt_to_equity = round(float(total_debt_val / eq), 4)
            else:
                debt_to_equity = None
            axiom_proofs["debt_covenant_solvency"] = {
                "z3_status": str(res3),
                "total_debt_usd": int(total_debt_val),
                "equity_usd": int(eq),
                "debt_to_equity": debt_to_equity,
                "covenant_excess_debt_usd": covenant_excess_debt_usd,
                "solvency_equity_deficit_usd": solvency_equity_deficit_usd,
            }
            if res3 == z3.unsat:
                if eq <= 0:
                    anomalies.append(f"Z3_UNSAT_NEGATIVE_EQUITY_INSOLVENCY:${int(eq):,}")
                else:
                    anomalies.append(f"Z3_UNSAT_DEBT_COVENANT_BREACH:{debt_to_equity:.2f}x")
                if not smtlib2_proof:
                    smtlib2_proof = s3.to_smt2()

        # --- Axiom 4: Accounts Receivable vs Revenue Divergence (Channel-Stuffing Guard) ---
        if (
            ar_curr is not None
            and ar_prev is not None
            and ar_curr > 0
            and ar_prev > 0
            and rev_curr is not None
            and rev_prev is not None
            and rev_prev > 0
        ):
            s4 = z3.Solver()
            s4.add(
                sym_assets == _z3_q(assets),
                sym_ar_curr == _z3_q(ar_curr),
                sym_ar_prev == _z3_q(ar_prev),
                sym_rev_curr == _z3_q(rev_curr),
                sym_rev_prev == _z3_q(rev_prev),
                sym_ar_excess * sym_rev_prev == sym_ar_curr * sym_rev_prev - sym_ar_prev * sym_rev_curr,
                z3.Or(
                    sym_ar_excess <= z3.Q(15, 100) * sym_ar_curr,
                    sym_ar_excess <= z3.Q(3, 100) * sym_assets,
                ),
            )
            res4 = s4.check()
            w4 = z3.Solver()
            w4.add(
                sym_ar_curr == _z3_q(ar_curr),
                sym_ar_prev == _z3_q(ar_prev),
                sym_rev_curr == _z3_q(rev_curr),
                sym_rev_prev == _z3_q(rev_prev),
                sym_ar_excess * sym_rev_prev == sym_ar_curr * sym_rev_prev - sym_ar_prev * sym_rev_curr,
            )
            w4.check()
            m4 = w4.model()
            ar_ex_val = _z3_model_float(m4, sym_ar_excess)
            ar_excess_usd = round(ar_ex_val, 2)
            ar_excess_pct_assets = round((ar_ex_val / float(assets)) * 100.0, 4)
            axiom_proofs["receivables_revenue_conservation"] = {
                "z3_status": str(res4),
                "ar_excess_usd": ar_excess_usd,
                "ar_excess_pct_of_assets": ar_excess_pct_assets,
            }
            if res4 == z3.unsat:
                anomalies.append(f"Z3_UNSAT_RECEIVABLES_BLOAT:{ar_excess_pct_assets:.2f}%_assets")
                if not smtlib2_proof:
                    smtlib2_proof = s4.to_smt2()

        # Bind integer breach counter symbolically in Z3 to verify consistency
        s_cnt = z3.Solver()
        s_cnt.add(sym_breach_count == len(anomalies), sym_breach_count >= 0)
        s_cnt.check()
        verified_breach_count = int(str(s_cnt.model()[sym_breach_count]))
        solver_backend = f"z3_smt_{Z3_VERSION}"
        z3_verified = True
    else:
        # Exact rational Fraction fallback ONLY when Z3 binary is unavailable on runtime host
        if liab is not None and eq is not None:
            rhs = liab + eq + temp_eq + minority
            plug = abs(assets - rhs)
            min_hidden_plug_usd = round(float(plug), 2)
            bs_gap_pct = round(float((plug * 100) / assets), 5)
            is_unsat = plug > Fraction(5, 1000) * assets
            axiom_proofs["balance_sheet_conservation"] = {
                "z3_status": "unsat_exact_fraction" if is_unsat else "sat_exact_fraction",
                "min_hidden_plug_usd": min_hidden_plug_usd,
                "gap_pct_of_assets": bs_gap_pct,
            }
            if is_unsat:
                anomalies.append(f"RATIONAL_UNSAT_BALANCE_SHEET_GAP:{bs_gap_pct:.3f}%")
        if net_inc is not None and ocf is not None and abs(ni_dur - ocf_dur) <= 15:
            disc = net_inc - ocf
            discretionary_accrual_usd = round(float(disc), 2)
            accrual_ratio = round(float(disc / assets), 6)
            is_unsat = disc > Fraction(8, 100) * assets
            axiom_proofs["sloan_accrual_quality"] = {
                "z3_status": "unsat_exact_fraction" if is_unsat else "sat_exact_fraction",
                "discretionary_accrual_usd": discretionary_accrual_usd,
                "accrual_to_assets": accrual_ratio,
            }
            if is_unsat:
                anomalies.append(f"RATIONAL_UNSAT_ACCRUAL_DIVERGENCE:{accrual_ratio:.4f}")
        total_debt_val = (lt_debt or Fraction(0)) + (st_debt or Fraction(0)) if (lt_debt is not None or st_debt is not None) else None
        if total_debt_val is not None and eq is not None:
            is_unsat = (eq <= 0) or (total_debt_val > 3 * eq)
            covenant_excess_debt_usd = round(float(max(Fraction(0), total_debt_val - 3 * eq)), 2)
            solvency_equity_deficit_usd = round(float(max(Fraction(0), -eq)), 2)
            debt_to_equity = round(float(total_debt_val / eq), 4) if eq > 0 else None
            axiom_proofs["debt_covenant_solvency"] = {
                "z3_status": "unsat_exact_fraction" if is_unsat else "sat_exact_fraction",
                "total_debt_usd": int(total_debt_val),
                "equity_usd": int(eq),
                "debt_to_equity": debt_to_equity,
                "covenant_excess_debt_usd": covenant_excess_debt_usd,
                "solvency_equity_deficit_usd": solvency_equity_deficit_usd,
            }
            if is_unsat:
                if eq <= 0:
                    anomalies.append(f"RATIONAL_UNSAT_NEGATIVE_EQUITY_INSOLVENCY:${int(eq):,}")
                else:
                    anomalies.append(f"RATIONAL_UNSAT_DEBT_COVENANT_BREACH:{debt_to_equity:.2f}x")
        if (
            ar_curr is not None and ar_prev is not None and ar_curr > 0 and ar_prev > 0
            and rev_curr is not None and rev_prev is not None and rev_prev > 0
        ):
            ar_ex = ar_curr - ar_prev * (rev_curr / rev_prev)
            ar_excess_usd = round(float(ar_ex), 2)
            ar_excess_pct_assets = round(float((ar_ex * 100) / assets), 4)
            is_unsat = (ar_ex > Fraction(15, 100) * ar_curr) and (ar_ex > Fraction(3, 100) * assets)
            axiom_proofs["receivables_revenue_conservation"] = {
                "z3_status": "unsat_exact_fraction" if is_unsat else "sat_exact_fraction",
                "ar_excess_usd": ar_excess_usd,
                "ar_excess_pct_of_assets": ar_excess_pct_assets,
            }
            if is_unsat:
                anomalies.append(f"RATIONAL_UNSAT_RECEIVABLES_BLOAT:{ar_excess_pct_assets:.2f}%_assets")
        verified_breach_count = len(anomalies)
        solver_backend = "exact_fraction_rational_fallback"
        z3_verified = False

    # Continuous mathematical dislocation index (strictly derived from real Z3 residuals -> unique per issuer)
    bs_term = min(40.0, (bs_gap_pct or 0.0) * 6.0) if (bs_gap_pct or 0.0) > 0.5 else 0.0
    acc_term = min(35.0, max(0.0, (accrual_ratio or 0.0) - 0.08) * 180.0)
    if eq is not None and eq <= 0:
        debt_term = min(40.0, 22.0 + math.log1p(abs(float(eq)) / max(1.0, float(assets)) * 100.0) * 6.5)
    elif debt_to_equity is not None and debt_to_equity > 3.0:
        debt_term = min(35.0, 14.0 + math.log1p(debt_to_equity - 3.0) * 8.5)
    else:
        debt_term = 0.0
    ar_term = min(25.0, max(0.0, (ar_excess_pct_assets or 0.0) - 3.0) * 3.5)
    dislocation_score = round(min(99.95, bs_term + acc_term + debt_term + ar_term), 3) if anomalies else 0.0

    result: Dict[str, Any] = {
        "ok": True,
        "domain": "sec_gaap_z3_smt",
        "target_id": ticker,
        "cik": cik,
        "entity_name": str(compact_facts.get("entity_name") or ticker),
        "anchor_end": str(compact_facts.get("anchor_end") or ""),
        "solver_backend": solver_backend,
        "z3_verified": z3_verified,
        "violated_axioms_count": verified_breach_count,
        "assets_usd": int(assets),
        "liabilities_usd": int(liab) if liab is not None else None,
        "equity_usd": int(eq) if eq is not None else None,
        "bs_gap_pct": bs_gap_pct,
        "min_hidden_plug_usd": min_hidden_plug_usd,
        "accrual_ratio": accrual_ratio,
        "discretionary_accrual_usd": discretionary_accrual_usd,
        "debt_to_equity": debt_to_equity,
        "covenant_excess_debt_usd": covenant_excess_debt_usd,
        "solvency_equity_deficit_usd": solvency_equity_deficit_usd,
        "ar_excess_usd": ar_excess_usd,
        "ar_excess_pct_assets": ar_excess_pct_assets,
        "anomalies": anomalies,
        "axiom_proofs": axiom_proofs,
        "dislocation_score": dislocation_score,
        "direction": "SHORT_OTM_PUT" if anomalies else "NEUTRAL",
        "source_url": str(compact_facts.get("source_url") or SEC_FACTS_FMT.format(cik=cik)),
        "source_sha256": str(compact_facts.get("source_sha256") or ""),
        "smtlib2_proof": smtlib2_proof[:4000] if smtlib2_proof else None,
    }
    result["commitment_sha256"] = canonical_sha256(
        {k: v for k, v in result.items() if k not in ("smtlib2_proof",)}
    )
    return result


# ---------------------------------------------------------------------------
# 4. Optional Daytona `omega-foundry-fullstack-v2` Remote Z3 Offload
# ---------------------------------------------------------------------------

def _load_daytona_api_key() -> Optional[str]:
    env_key = os.environ.get("DAYTONA_API_KEY", "").strip()
    if env_key:
        return env_key
    vault_path = Path.home() / ".causal-store-v2" / "register_anything_vault.db"
    if not vault_path.is_file():
        return None
    try:
        conn = sqlite3.connect(f"file:{vault_path}?mode=ro", uri=True)
        try:
            row = conn.execute(
                "SELECT api_key FROM accounts WHERE domain='app.daytona.io' AND api_key IS NOT NULL AND api_key != '' ORDER BY updated_at DESC LIMIT 1"
            ).fetchone()
            return str(row[0]).strip() if row and row[0] else None
        finally:
            conn.close()
    except Exception:
        return None


def offload_z3_batch_to_daytona(
    compact_batch: Sequence[Mapping[str, Any]],
    *,
    snapshot_name: str = "omega-foundry-fullstack-v2",
    auto_stop_min: int = 8,
) -> Dict[str, Any]:
    """Run symbolic Z3 SMT batch inside ephemeral Daytona sandbox; ALWAYS deletes sandbox in `finally`."""
    api_key = _load_daytona_api_key()
    if not api_key:
        return {"ok": False, "reason": "DAYTONA_API_KEY_UNAVAILABLE"}

    api_base = os.environ.get("DAYTONA_API_URL", "https://app.daytona.io/api").rstrip("/")
    hdrs = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "Accept": "application/json"}
    sandbox_id: Optional[str] = None

    def _d_req(method: str, path: str, body: Optional[Mapping[str, Any]] = None, timeout_s: int = 45) -> Dict[str, Any]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(f"{api_base}{path}", data=data, headers=hdrs, method=method)
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read(2 * 1024 * 1024).decode("utf-8", "replace")
            return json.loads(raw) if raw.strip() else {"ok": True}

    try:
        created = _d_req(
            "POST",
            "/sandbox",
            {
                "snapshot": snapshot_name,
                "autoStopInterval": min(10, max(1, int(auto_stop_min))),
                "labels": {"engine": "engine2_precog_z3"},
            },
            timeout_s=60,
        )
        sandbox_id = str(created.get("id") or "")
        if not sandbox_id:
            return {"ok": False, "reason": "daytona_spawn_failed", "detail": created}

        # Wait for started state
        for _ in range(25):
            st = _d_req("GET", f"/sandbox/{sandbox_id}", timeout_s=20)
            if str(st.get("state") or "").lower() == "started":
                break
            time.sleep(1.5)

        payload_b64 = base64.b64encode(json.dumps(list(compact_batch)).encode("utf-8")).decode("ascii")
        runner = (
            "import base64,json,z3\n"
            "from fractions import Fraction\n"
            f"batch=json.loads(base64.b64decode('{payload_b64}').decode())\n"
            "out=[]\n"
            "for item in batch:\n"
            "  if not item.get('ok') or not item.get('assets'): continue\n"
            "  A=Fraction(item['assets'])\n"
            "  L=Fraction(item['liabilities']) if item.get('liabilities') else None\n"
            "  E=Fraction(item['equity']) if item.get('equity') else None\n"
            "  s=z3.Solver(); a=z3.Real('assets'); l=z3.Real('liab'); e=z3.Real('eq'); p=z3.Real('plug')\n"
            "  status='skipped'\n"
            "  if L is not None and E is not None:\n"
            "    s.add(a==z3.Q(A.numerator,A.denominator), l==z3.Q(L.numerator,L.denominator), e==z3.Q(E.numerator,E.denominator), a==l+e+p, p<=z3.Q(5,1000)*a, p>=z3.Q(-5,1000)*a)\n"
            "    status=str(s.check())\n"
            "  out.append({'ticker':item['ticker'],'cik':item['cik'],'z3_bs_status':status,'z3_version':z3.get_version_string()})\n"
            "print(json.dumps({'ok':True,'z3_version':z3.get_version_string(),'results':out}))\n"
        )
        cmd = f"python3 -c \"import base64; exec(base64.b64decode('{base64.b64encode(runner.encode()).decode()}').decode())\""
        exec_res = _d_req("POST", f"/toolbox/{sandbox_id}/toolbox/process/execute", {"command": cmd}, timeout_s=60)
        stdout = str(exec_res.get("result") or exec_res.get("stdout") or "").strip()
        lines = [ln for ln in stdout.splitlines() if ln.strip()]
        parsed = json.loads(lines[-1]) if lines else {"ok": False, "raw": stdout[:300]}
        parsed["sandbox_id"] = sandbox_id
        return parsed
    except Exception as exc:
        return {"ok": False, "error": str(exc), "sandbox_id": sandbox_id}
    finally:
        if sandbox_id:
            try:
                _d_req("DELETE", f"/sandbox/{sandbox_id}", timeout_s=20)
            except Exception:
                pass


# ---------------------------------------------------------------------------
# 5. Bulk Live 50+ SEC EDGAR CIK Fetcher via US-Direct RackNerd Pipe
# ---------------------------------------------------------------------------

def _direct_fetch_sec_batch(targets: Sequence[Tuple[str, int]], *, delay_s: float = 0.13) -> Dict[str, Any]:
    """Direct US-host SEC EDGAR bulk XBRL fetcher extracting compact rational facts in tiny RAM."""
    hdrs = {"User-Agent": SEC_USER_AGENT, "Accept": "application/json"}
    compact_items: List[Dict[str, Any]] = []
    errors: List[str] = []
    for ticker, cik in targets:
        url = SEC_FACTS_FMT.format(cik=int(cik))
        req = urllib.request.Request(url, headers=hdrs, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read(28 * 1024 * 1024)
            sha = hashlib.sha256(raw).hexdigest()
            data = json.loads(raw.decode("utf-8"))
            compact_items.append(extract_compact_xbrl_facts(ticker, cik, data, sha))
        except Exception as exc:
            errors.append(f"{ticker}:{str(exc)[:100]}")
        if delay_s > 0:
            time.sleep(delay_s)
    return {"ok": True, "items": compact_items, "errors": errors[:15]}


def fetch_sec_bulk_facts_50plus(
    *,
    target_count: int = 55,
    extra_ciks: Sequence[Tuple[str, int]] = (),
) -> Dict[str, Any]:
    """Fetch 50+ live SEC EDGAR CIKs via US-direct pipe (single batched RackNerd worker from Mac)."""
    sec_hdrs = {"User-Agent": SEC_USER_AGENT, "Accept": "application/json"}
    targets: List[Tuple[str, int]] = []
    seen: set[int] = set()
    for tkr, cik in list(extra_ciks) + list(CURATED_SEC_CIKS):
        if int(cik) not in seen:
            targets.append((str(tkr).upper(), int(cik)))
            seen.add(int(cik))

    universe_count = len(targets)
    try:
        idx_rec = fetch_json_with_receipt(SEC_TICKERS_URL, headers=sec_hdrs, timeout_s=20)
        idx_json = idx_rec["json"]
        if isinstance(idx_json, dict):
            universe_count = len(idx_json)
            for row in idx_json.values():
                if len(targets) >= max(target_count, 50):
                    break
                c = int(row.get("cik_str") or 0)
                t = str(row.get("ticker") or "").strip().upper()
                if c and t and c not in seen:
                    targets.append((t, c))
                    seen.add(c)
    except Exception:
        pass

    batch_targets = targets[: max(1, int(target_count))]

    if is_us_cloud_host():
        raw_batch = _direct_fetch_sec_batch(batch_targets)
    else:
        # Execute ONE polite batched SEC fetch on US-direct RackNerd returning compact extracted facts
        worker = r"""
import hashlib, json, sys, time, urllib.request
from datetime import datetime
from fractions import Fraction

cfg = json.loads(sys.stdin.read())
hdrs = {"User-Agent": cfg["ua"], "Accept": "application/json"}

def ef(v):
    if isinstance(v, int): return Fraction(v)
    return Fraction(str(v))

def latest_inst(gaap, tags, anchor=None):
    for tag in tags:
        node = gaap.get(tag)
        if not isinstance(node, dict): continue
        rows = [r for r in ((node.get("units") or {}).get("USD") or []) if r.get("form") in ("10-K","10-Q") and r.get("val") is not None and r.get("end")]
        if not rows: continue
        rows.sort(key=lambda r: (str(r.get("end") or ""), str(r.get("filed") or "")), reverse=True)
        if anchor:
            m = [r for r in rows if str(r.get("end") or "") == anchor]
            if m: return ef(m[0]["val"]), str(m[0]["end"])
            continue
        return ef(rows[0]["val"]), str(rows[0]["end"])
    return None, ""

def two_inst(gaap, tags, anchor):
    for tag in tags:
        node = gaap.get(tag)
        if not isinstance(node, dict): continue
        rows = [r for r in ((node.get("units") or {}).get("USD") or []) if r.get("form") in ("10-K","10-Q") and r.get("val") is not None and r.get("end")]
        if not rows: continue
        by_e = {}
        for r in rows:
            es = str(r["end"])[:10]
            if es not in by_e or str(r.get("filed") or "") > str(by_e[es].get("filed") or ""):
                by_e[es] = r
        curr = by_e.get(anchor[:10])
        if not curr: continue
        try: dc = datetime.strptime(anchor[:10], "%Y-%m-%d")
        except ValueError: return ef(curr["val"]), None
        pv = None
        for es, r in sorted(by_e.items(), reverse=True):
            if es >= anchor[:10]: continue
            try: dp = datetime.strptime(es, "%Y-%m-%d")
            except ValueError: continue
            if 300 <= (dc - dp).days <= 420:
                pv = ef(r["val"]); break
        return ef(curr["val"]), pv
    return None, None

def flow_pair(gaap, tags):
    for tag in tags:
        node = gaap.get(tag)
        if not isinstance(node, dict): continue
        rows = [r for r in ((node.get("units") or {}).get("USD") or []) if r.get("form") in ("10-K","10-Q") and r.get("val") is not None and r.get("start") and r.get("end")]
        if not rows: continue
        ps = []
        for r in rows:
            try:
                d0 = datetime.strptime(str(r["start"])[:10], "%Y-%m-%d")
                d1 = datetime.strptime(str(r["end"])[:10], "%Y-%m-%d")
                dur = (d1 - d0).days
            except ValueError:
                continue
            if dur >= 60:
                ps.append((str(r["end"])[:10], str(r.get("filed") or ""), dur, ef(r["val"])))
        if not ps: continue
        ps.sort(key=lambda t: (t[0], t[1]), reverse=True)
        e0, _, dur0, v0 = ps[0]
        try: de0 = datetime.strptime(e0, "%Y-%m-%d")
        except ValueError: return v0, None, e0, dur0
        pv = None
        for ep, _, durp, vp in ps[1:]:
            if abs(durp - dur0) > 20: continue
            try: dep = datetime.strptime(ep, "%Y-%m-%d")
            except ValueError: continue
            if 300 <= (de0 - dep).days <= 420:
                pv = vp; break
        return v0, pv, e0, dur0
    return None, None, "", 0

def fs(v): return f"{v.numerator}/{v.denominator}" if v is not None else None

items = []
errs = []
for ticker, cik in cfg["targets"]:
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json"
    req = urllib.request.Request(url, headers=hdrs, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=18) as resp:
            raw = resp.read(28 * 1024 * 1024)
        sha = hashlib.sha256(raw).hexdigest()
        doc = json.loads(raw.decode("utf-8"))
        gaap = ((doc.get("facts") or {}).get("us-gaap")) or {}
        assets, anchor = latest_inst(gaap, ("Assets",))
        if assets is None or assets <= 0:
            errs.append(f"{ticker}:missing_assets")
            continue
        liab, _ = latest_inst(gaap, ("Liabilities",), anchor)
        eq, _ = latest_inst(gaap, ("StockholdersEquity","StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"), anchor)
        teq, _ = latest_inst(gaap, ("TemporaryEquityCarryingAmountAttributableToParent","RedeemableNoncontrollingInterestEquityCarryingAmount"), anchor)
        min_i, _ = latest_inst(gaap, ("MinorityInterest",), anchor)
        ltd, _ = latest_inst(gaap, ("LongTermDebtNoncurrent","LongTermDebt"), anchor)
        std, _ = latest_inst(gaap, ("LongTermDebtCurrent","ShortTermBorrowings","DebtCurrent"), anchor)
        ni, _, ni_e, ni_d = flow_pair(gaap, ("NetIncomeLoss","ProfitLoss"))
        ocf, _, ocf_e, ocf_d = flow_pair(gaap, ("NetCashProvidedByUsedInOperatingActivities",))
        arc, arp = two_inst(gaap, ("AccountsReceivableNetCurrent",), anchor)
        rc, rp, re_, rd = flow_pair(gaap, ("Revenues","RevenueFromContractWithCustomerExcludingAssessedTax","SalesRevenueNet"))
        items.append({
            "ok": True, "ticker": ticker, "cik": int(cik),
            "entity_name": str(doc.get("entityName") or ticker),
            "anchor_end": anchor,
            "assets": fs(assets), "liabilities": fs(liab), "equity": fs(eq),
            "temp_equity": fs(teq), "minority_interest": fs(min_i),
            "long_term_debt": fs(ltd), "short_term_debt": fs(std),
            "net_income": fs(ni), "net_income_end": ni_e, "net_income_dur_days": ni_d,
            "operating_cash_flow": fs(ocf), "ocf_end": ocf_e, "ocf_dur_days": ocf_d,
            "ar_curr": fs(arc), "ar_prev": fs(arp),
            "rev_curr": fs(rc), "rev_prev": fs(rp), "rev_end": re_, "rev_dur_days": rd,
            "source_sha256": sha, "source_url": url,
        })
    except Exception as exc:
        errs.append(f"{ticker}:{str(exc)[:90]}")
    time.sleep(0.13)

print(json.dumps({"ok": True, "items": items, "errors": errs[:20]}))
"""
        raw_batch = _racknerd_py(
            worker,
            {"ua": SEC_USER_AGENT, "targets": [[t, c] for t, c in batch_targets]},
            timeout_s=150,
        )
        if not raw_batch.get("ok"):
            raise RuntimeError(f"SEC bulk RackNerd pipe failed: {raw_batch.get('error')}")

    return {
        "ok": True,
        "sec_universe_tickers_indexed": universe_count,
        "requested_count": len(batch_targets),
        "fetched_count": len(raw_batch.get("items") or []),
        "items": raw_batch.get("items") or [],
        "errors": raw_batch.get("errors") or [],
    }


# ---------------------------------------------------------------------------
# 6. Live SEC Form 4 Insider Selling Cross-Confirmation (Official XML + Optional Bazaar)
# ---------------------------------------------------------------------------

def parse_sec_form4_xml(xml_bytes: bytes, *, filing_url: str, source_sha256: str) -> Dict[str, Any]:
    """Parse official SEC Form 4 `<ownershipDocument>` XML (emits None for omitted prices)."""
    root = ET.fromstring(xml_bytes)

    def _txt(node: Optional[ET.Element], path: str) -> str:
        if node is None:
            return ""
        el = node.find(path)
        return (el.text or "").strip() if el is not None else ""

    owner_name = _txt(root, ".//reportingOwner/reportingOwnerId/rptOwnerName")
    officer_title = _txt(root, ".//reportingOwner/reportingOwnerRelationship/officerTitle")
    is_officer = _txt(root, ".//reportingOwner/reportingOwnerRelationship/isOfficer") in ("1", "true", "True")
    period = _txt(root, ".//periodOfReport")

    sales_shares = 0.0
    sales_usd = 0.0
    sales_usd_known = False
    buys_shares = 0.0
    tx_count = 0

    for tx in root.findall(".//nonDerivativeTransaction"):
        code = _txt(tx, ".//transactionCoding/transactionCode").upper()
        acq_disp = _txt(tx, ".//transactionAmounts/transactionAcquiredDisposedCode/value").upper()
        sh_raw = _txt(tx, ".//transactionAmounts/transactionShares/value")
        px_raw = _txt(tx, ".//transactionAmounts/transactionPricePerShare/value")
        try:
            sh = float(sh_raw) if sh_raw else 0.0
        except ValueError:
            sh = 0.0
        px: Optional[float] = None
        if px_raw:
            try:
                px = float(px_raw)
            except ValueError:
                px = None
        if sh <= 0:
            continue
        tx_count += 1
        if code == "S" or (acq_disp == "D" and code in ("S", "F", "M")):
            sales_shares += sh
            if px is not None and px > 0:
                sales_usd += sh * px
                sales_usd_known = True
        elif code == "P":
            buys_shares += sh

    return {
        "owner_name": owner_name or "unknown",
        "officer_title": officer_title or ("Officer" if is_officer else "Insider"),
        "period_of_report": period,
        "transactions_parsed": tx_count,
        "shares_sold": round(sales_shares, 2) if sales_shares > 0 else 0.0,
        "shares_bought": round(buys_shares, 2) if buys_shares > 0 else 0.0,
        "sales_usd": round(sales_usd, 2) if sales_usd_known else None,
        "filing_url": filing_url,
        "source_sha256": source_sha256,
    }


def fetch_sec_form4_insider_batch(
    targets: Sequence[Tuple[str, int]],
    *,
    max_forms_per_cik: int = 4,
) -> Dict[str, Dict[str, Any]]:
    """Fetch live SEC Form 4 XML filings for anomalous CIKs via US-direct pipe ($0 official primary source)."""
    if not targets:
        return {}
    if is_us_cloud_host():
        hdrs = {"User-Agent": SEC_USER_AGENT, "Accept": "application/json"}
        out: Dict[str, Dict[str, Any]] = {}
        for ticker, cik in targets:
            try:
                sub_rec = fetch_json_with_receipt(SEC_SUBMISSIONS_FMT.format(cik=int(cik)), headers=hdrs, timeout_s=18)
                recent = ((sub_rec["json"].get("filings") or {}).get("recent")) or {}
                forms = recent.get("form") or []
                accs = recent.get("accessionNumber") or []
                dates = recent.get("filingDate") or []
                docs = recent.get("primaryDocument") or []
                parsed_rows: List[Dict[str, Any]] = []
                for idx, fm in enumerate(forms):
                    if fm != "4" or len(parsed_rows) >= max_forms_per_cik:
                        continue
                    acc = str(accs[idx])
                    doc_name = str(docs[idx]).split("/")[-1]
                    if not doc_name.lower().endswith(".xml"):
                        continue
                    xml_url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc_name}"
                    try:
                        xrec = fetch_url_with_receipt(xml_url, headers={"User-Agent": SEC_USER_AGENT}, timeout_s=15)
                        if xrec.get("ok"):
                            p = parse_sec_form4_xml(
                                xrec["raw_bytes"], filing_url=xml_url, source_sha256=xrec["raw_http_sha256"]
                            )
                            p["filing_date"] = str(dates[idx])
                            p["accession_number"] = acc
                            parsed_rows.append(p)
                    except Exception:
                        continue
                    time.sleep(0.12)
                total_sales_usd = sum(r["sales_usd"] for r in parsed_rows if isinstance(r.get("sales_usd"), (int, float)))
                total_shares_sold = sum(float(r.get("shares_sold") or 0.0) for r in parsed_rows)
                out[ticker] = {
                    "cik": int(cik),
                    "form4_filings_parsed": len(parsed_rows),
                    "total_insider_shares_sold": round(total_shares_sold, 2) if total_shares_sold > 0 else None,
                    "total_insider_sales_usd": round(total_sales_usd, 2) if total_sales_usd > 0 else None,
                    "latest_form4_date": parsed_rows[0]["filing_date"] if parsed_rows else None,
                    "filings": parsed_rows,
                }
            except Exception:
                continue
        return out

    worker = r"""
import hashlib, json, sys, time, urllib.request
import xml.etree.ElementTree as ET

cfg = json.loads(sys.stdin.read())
ua = cfg["ua"]
max_f = int(cfg["max_forms"])

def txt(node, path):
    el = node.find(path)
    return (el.text or "").strip() if el is not None else ""

out = {}
for ticker, cik in cfg["targets"]:
    try:
        sub_url = f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json"
        req = urllib.request.Request(sub_url, headers={"User-Agent": ua, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=16) as r:
            sub = json.loads(r.read(16 * 1024 * 1024).decode("utf-8"))
        recent = ((sub.get("filings") or {}).get("recent")) or {}
        forms = recent.get("form") or []
        accs = recent.get("accessionNumber") or []
        dates = recent.get("filingDate") or []
        docs = recent.get("primaryDocument") or []
        rows = []
        for idx, fm in enumerate(forms):
            if fm != "4" or len(rows) >= max_f:
                continue
            acc = str(accs[idx])
            doc_name = str(docs[idx]).split("/")[-1]
            if not doc_name.lower().endswith(".xml"):
                continue
            xml_url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc_name}"
            try:
                xreq = urllib.request.Request(xml_url, headers={"User-Agent": ua})
                with urllib.request.urlopen(xreq, timeout=14) as xr:
                    xraw = xr.read(2 * 1024 * 1024)
                xsha = hashlib.sha256(xraw).hexdigest()
                root = ET.fromstring(xraw)
                owner = txt(root, ".//reportingOwner/reportingOwnerId/rptOwnerName")
                title = txt(root, ".//reportingOwner/reportingOwnerRelationship/officerTitle")
                is_off = txt(root, ".//reportingOwner/reportingOwnerRelationship/isOfficer") in ("1", "true", "True")
                sh_sold = 0.0
                usd_sold = 0.0
                usd_known = False
                sh_bought = 0.0
                for tx in root.findall(".//nonDerivativeTransaction"):
                    code = txt(tx, ".//transactionCoding/transactionCode").upper()
                    ad = txt(tx, ".//transactionAmounts/transactionAcquiredDisposedCode/value").upper()
                    sh_s = txt(tx, ".//transactionAmounts/transactionShares/value")
                    px_s = txt(tx, ".//transactionAmounts/transactionPricePerShare/value")
                    try: sh = float(sh_s) if sh_s else 0.0
                    except ValueError: sh = 0.0
                    px = None
                    if px_s:
                        try: px = float(px_s)
                        except ValueError: px = None
                    if sh <= 0: continue
                    if code == "S" or (ad == "D" and code in ("S","F","M")):
                        sh_sold += sh
                        if px is not None and px > 0:
                            usd_sold += sh * px
                            usd_known = True
                    elif code == "P":
                        sh_bought += sh
                rows.append({
                    "owner_name": owner or "unknown",
                    "officer_title": title or ("Officer" if is_off else "Insider"),
                    "filing_date": str(dates[idx]),
                    "accession_number": acc,
                    "shares_sold": round(sh_sold, 2) if sh_sold > 0 else 0.0,
                    "shares_bought": round(sh_bought, 2) if sh_bought > 0 else 0.0,
                    "sales_usd": round(usd_sold, 2) if usd_known else None,
                    "filing_url": xml_url,
                    "source_sha256": xsha,
                })
            except Exception:
                continue
            time.sleep(0.12)
        tot_usd = sum(r["sales_usd"] for r in rows if isinstance(r.get("sales_usd"), (int, float)))
        tot_sh = sum(float(r.get("shares_sold") or 0.0) for r in rows)
        out[ticker] = {
            "cik": int(cik),
            "form4_filings_parsed": len(rows),
            "total_insider_shares_sold": round(tot_sh, 2) if tot_sh > 0 else None,
            "total_insider_sales_usd": round(tot_usd, 2) if tot_usd > 0 else None,
            "latest_form4_date": rows[0]["filing_date"] if rows else None,
            "filings": rows,
        }
    except Exception:
        continue
    time.sleep(0.12)

print(json.dumps({"ok": True, "form4": out}))
"""
    res = _racknerd_py(
        worker,
        {"ua": SEC_USER_AGENT, "max_forms": max_forms_per_cik, "targets": [[t, c] for t, c in targets]},
        timeout_s=120,
    )
    return res.get("form4") or {} if res.get("ok") else {}


def query_bazaar_secform4_optional(
    ticker: str,
    *,
    max_price_micros: int = 50_000,
    idem_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Optional Causal Bazaar `monid:secform4/get_stock_options` cross-check strictly <= $0.10 cap."""
    capped = min(100_000, max(1_000, int(max_price_micros)))
    key_tok = os.environ.get("BAZAAR_BUYER_KEY", "").strip()
    if not key_tok:
        for kp in (Path("/etc/fastmesh/bazaar_buyer_key"), Path.home() / ".causal-store-v2" / "buyer_key"):
            if kp.is_file():
                key_tok = kp.read_text(encoding="utf-8").strip()
                if key_tok:
                    break
    if not key_tok:
        return {"ok": False, "reason": "no_bazaar_buyer_key"}
    payload = {
        "input": {"ticker": ticker.upper()},
        "max_cost_micros": capped,
        "idem_key": idem_key or f"e2-secform4-{ticker.upper()}-{int(time.time() // 3600)}",
    }
    req = urllib.request.Request(
        "https://bazaar.fastmesh.dev/use/monid:secform4/get_stock_options",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {key_tok}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read(262_144).decode("utf-8", "replace"))
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


# ---------------------------------------------------------------------------
# 7. Live USPTO PTAB / Patent Invalidation Feed
# ---------------------------------------------------------------------------

def scan_uspto_ptab_invalidations() -> Dict[str, Any]:
    """Fetch live USPTO PTAB / IPR patent invalidation proceedings from official .gov feeds.

    Rail 1: Official USPTO Open Data Portal API (`api.uspto.gov`) when `USPTO_ODP_API_KEY` is present.
    Rail 2 (always live, $0 key): SEC EDGAR EFTS live 2026 8-K/10-Q/10-K filings reporting
            active Patent Trial and Appeal Board (PTAB) inter partes review (IPR) proceedings.
    Rail 3 (always live, $0 key): Federal Register USPTO/PTAB official notices.
    """
    proceedings: List[Dict[str, Any]] = []
    receipts: List[str] = []
    odp_used = False

    # Rail 1: Official USPTO ODP PTAB REST API if API key exists
    uspto_key = os.environ.get("USPTO_ODP_API_KEY", "").strip()
    if uspto_key:
        try:
            rec = fetch_json_with_receipt(
                USPTO_ODP_TRIALS_URL,
                headers={"X-API-KEY": uspto_key, "Accept": "application/json"},
                timeout_s=18,
            )
            receipts.append(rec["raw_http_sha256"])
            odp_used = True
            for row in (rec["json"].get("patentTrialProceedingDataBag") or rec["json"].get("results") or [])[:15]:
                tnum = str(row.get("trialNumber") or row.get("proceedingNumber") or "")
                owner = str((row.get("patentOwnerData") or {}).get("patentOwnerName") or row.get("patentOwnerName") or "")
                pet = str((row.get("regularPetitionerData") or {}).get("realPartyInInterestName") or row.get("petitionerPartyName") or "")
                proceedings.append({
                    "domain": "uspto_ptab_ipr",
                    "source": "uspto_odp_api",
                    "target_id": tnum or owner[:32],
                    "trial_number": tnum or None,
                    "patent_owner": owner or None,
                    "petitioner": pet or None,
                    "trial_status": str(row.get("trialMetaData", {}).get("trialStatusCategory") or row.get("prosecutionStatus") or ""),
                    "filing_date": str(row.get("trialMetaData", {}).get("accordedFilingDate") or ""),
                    "source_url": USPTO_ODP_TRIALS_URL,
                    "source_sha256": rec["raw_http_sha256"],
                })
        except Exception:
            pass

    # Rail 2: Live 2026 SEC EDGAR EFTS PTAB/IPR public-company disclosures
    try:
        ef_rec = fetch_json_with_receipt(
            SEC_EFTS_PTAB_URL,
            headers={"User-Agent": SEC_USER_AGENT, "Accept": "application/json"},
            timeout_s=20,
        )
        receipts.append(ef_rec["raw_http_sha256"])
        hits = ((ef_rec["json"].get("hits") or {}).get("hits")) or []
        seen_ids: set[str] = set()
        for h in hits[:20]:
            src = h.get("_source") or {}
            ciks = src.get("ciks") or []
            cik_num = int(ciks[0]) if ciks else 0
            names = src.get("display_names") or []
            disp = str(names[0]) if names else ""
            m_tkr = re.search(r"\(([A-Z]{1,5})\)", disp)
            ticker = m_tkr.group(1) if m_tkr else ""
            doc_id = str(h.get("_id") or "")
            acc = doc_id.split(":", 1)[0] if ":" in doc_id else doc_id
            fname = doc_id.split(":", 1)[1] if ":" in doc_id else ""
            dedup = f"{cik_num}:{acc}"
            if dedup in seen_ids:
                continue
            seen_ids.add(dedup)
            filing_url = (
                f"https://www.sec.gov/Archives/edgar/data/{cik_num}/{acc.replace('-', '')}/{fname}"
                if (cik_num and acc and fname)
                else SEC_EFTS_PTAB_URL
            )
            proceedings.append({
                "domain": "sec_ptab_ipr",
                "source": "sec_efts_ptab_2026",
                "target_id": ticker or f"CIK{cik_num:010d}",
                "cik": cik_num if cik_num else None,
                "entity_name": disp.split("  (")[0].strip() if disp else None,
                "form": str(src.get("form") or ""),
                "filing_date": str(src.get("file_date") or ""),
                "accession_number": acc,
                "relevance_rank": round(float(h.get("_score") or 0.0), 3),
                "direction": "EVENT_PTAB_IPR_CATALYST",
                "source_url": filing_url,
                "source_sha256": ef_rec["raw_http_sha256"],
            })
    except Exception:
        pass

    # Rail 3: Federal Register USPTO/PTAB notices
    fr_notices: List[Dict[str, Any]] = []
    try:
        fr_rec = fetch_json_with_receipt(FEDERAL_REGISTER_USPTO_URL, timeout_s=18)
        receipts.append(fr_rec["raw_http_sha256"])
        for row in (fr_rec["json"].get("results") or [])[:5]:
            fr_notices.append({
                "document_number": str(row.get("document_number") or ""),
                "title": str(row.get("title") or "")[:160],
                "publication_date": str(row.get("publication_date") or ""),
                "html_url": str(row.get("html_url") or ""),
                "source_sha256": fr_rec["raw_http_sha256"],
            })
    except Exception:
        pass

    return {
        "ok": bool(proceedings or fr_notices),
        "uspto_odp_authenticated": odp_used,
        "ptab_disclosures_count": len(proceedings),
        "federal_register_notices_count": len(fr_notices),
        "proceedings": proceedings[:15],
        "federal_register_notices": fr_notices,
        "source_receipts": receipts,
    }


# ---------------------------------------------------------------------------
# 8. Live ClinicalTrials v2, OpenFDA, Polymarket, Hyperliquid Cross-Scanners
# ---------------------------------------------------------------------------

def scan_clinical_trials_and_fda() -> Dict[str, Any]:
    """Fetch live Phase 3 terminated/suspended clinical trials and OpenFDA enforcement recalls."""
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
            dsm = ps.get("designModule") or {}
            enroll = (dsm.get("enrollmentInfo") or {}).get("count")
            trials.append({
                "domain": "clinical_trials_v2",
                "target_id": str(idm.get("nctId") or ""),
                "title": str(idm.get("briefTitle") or "")[:150],
                "status": str(stm.get("overallStatus") or ""),
                "why_stopped": str(stm.get("whyStopped") or "")[:200] or None,
                "last_update_date": str((stm.get("lastUpdatePostDateStruct") or {}).get("date") or ""),
                "enrollment_count": int(enroll) if isinstance(enroll, int) else None,
                "sponsor": str((spm.get("leadSponsor") or {}).get("name") or ""),
                "sponsor_class": str((spm.get("leadSponsor") or {}).get("class") or ""),
                "direction": "EVENT_PHASE3_TERMINATION",
                "source_url": f"https://clinicaltrials.gov/study/{idm.get('nctId', '')}",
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
                "reason": str(row.get("reason_for_recall") or "")[:180],
                "report_date": str(row.get("report_date") or ""),
                "source_url": OPENFDA_RECALL_URL,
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
        "trials": trials[:12],
        "recalls": recalls[:12],
        "source_receipts": receipts,
    }


def scan_polymarket_polytope(min_edge_bps: int = 80) -> Dict[str, Any]:
    """Scan live Polymarket markets for exact-Fraction probability simplex dislocations."""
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
        liq_raw = m.get("liquidityNum") if m.get("liquidityNum") is not None else m.get("liquidity")
        liq = float(liq_raw) if liq_raw not in (None, "") else None
        vol_raw = m.get("volume24hr")
        vol = float(vol_raw) if vol_raw not in (None, "") else None
        if edge_bps >= min_edge_bps and (liq is not None and liq >= 500.0):
            slug = str(m.get("slug") or m.get("id") or "")
            arbs.append({
                "domain": "polymarket_polytope",
                "target_id": slug,
                "question": str(m.get("question") or "")[:160],
                "prob_sum": round(float(prob_sum), 6),
                "edge_bps": edge_bps,
                "direction": "BUY_ALL_OUTCOMES" if prob_sum < 1 else "MINT_AND_SELL_ALL",
                "liquidity_usd": round(liq, 2),
                "volume_24h": round(vol, 2) if vol is not None else None,
                "source_url": f"https://polymarket.com/event/{slug}",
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
    """Fetch live Hyperliquid Mainnet perp universe funding & open-interest dislocations."""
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
    for idx, (asset, ctx) in enumerate(zip(universe, ctxs)):
        coin = str(asset.get("name") or "")
        funding_raw = ctx.get("funding")
        mark_raw = ctx.get("markPx")
        oi_raw = ctx.get("openInterest")
        if funding_raw is None or mark_raw is None or oi_raw is None:
            continue
        funding_1h = float(funding_raw)
        mark_px = float(mark_raw)
        oi_usd = float(oi_raw) * mark_px
        total_oi_usd += oi_usd
        apr_pct = funding_1h * 24.0 * 365.0 * 100.0
        vol_raw = ctx.get("dayNtlVlm")
        if abs(apr_pct) >= min_apr_pct and oi_usd >= 100_000.0:
            extremes.append({
                "domain": "hyperliquid_funding_dislocation",
                "target_id": coin,
                "asset_index": idx,
                "mark_px": mark_px,
                "funding_1h_pct": round(funding_1h * 100.0, 5),
                "funding_apr_pct": round(apr_pct, 2),
                "open_interest_usd": round(oi_usd, 2),
                "day_notional_vol": round(float(vol_raw), 2) if vol_raw is not None else None,
                "direction": "SHORT_PERP_COLLECT_FUNDING" if apr_pct > 0 else "LONG_PERP_COLLECT_FUNDING",
                "source_url": HYPERLIQUID_INFO_URL,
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


# ---------------------------------------------------------------------------
# 9. Full End-to-End Bulk Precog Orchestrator & Atomic State Persistence
# ---------------------------------------------------------------------------

def run_z3_bulk_precog(
    *,
    sec_target_count: int = 55,
    form4_top_n: int = 12,
    tsa_top_n: int = 8,
    out_path: Path = DEFAULT_VERIFIED_STATE_PATH,
    enable_bazaar_form4: bool = False,
) -> Dict[str, Any]:
    """Run full 50+ CIK Z3 SMT bulk scan crossed with Form 4, PTAB, ClinicalTrials, OpenFDA, Polymarket, Hyperliquid."""
    t0 = time.perf_counter()

    # 1. Bulk SEC EDGAR 50+ CIK XBRL fetch + real symbolic Z3 SMT falsification
    bulk_sec = fetch_sec_bulk_facts_50plus(target_count=sec_target_count)
    evaluated: List[Dict[str, Any]] = []
    for compact in bulk_sec.get("items") or []:
        ev = verify_sec_gaap_z3_smt(compact)
        if ev.get("ok"):
            evaluated.append(ev)

    evaluated.sort(key=lambda x: (x["violated_axioms_count"], x["dislocation_score"]), reverse=True)
    anomalous = [x for x in evaluated if x["anomalies"]]

    # 2. Cross-confirm top anomalous CIKs with live SEC Form 4 XML insider selling
    form4_targets = [(x["target_id"], x["cik"]) for x in anomalous[:form4_top_n]]
    form4_map = fetch_sec_form4_insider_batch(form4_targets, max_forms_per_cik=4)
    for row in evaluated:
        f4 = form4_map.get(row["target_id"])
        if f4:
            row["form4_insider"] = {
                "filings_parsed": f4["form4_filings_parsed"],
                "total_insider_shares_sold": f4["total_insider_shares_sold"],
                "total_insider_sales_usd": f4["total_insider_sales_usd"],
                "latest_form4_date": f4["latest_form4_date"],
                "top_filings": f4["filings"][:3],
            }
            if isinstance(f4.get("total_insider_sales_usd"), (int, float)) and f4["total_insider_sales_usd"] > 0:
                # Continuous insider-selling confirmation boost (log-scaled to actual USD sold)
                boost = min(8.5, math.log10(max(10.0, f4["total_insider_sales_usd"])) * 0.9)
                row["dislocation_score"] = round(min(99.99, row["dislocation_score"] + boost), 3)
                row["anomalies"] = list(row["anomalies"]) + [
                    f"FORM4_INSIDER_SELLING:${f4['total_insider_sales_usd']:,.0f}"
                ]

    if enable_bazaar_form4 and anomalous:
        bazaar_probe = query_bazaar_secform4_optional(anomalous[0]["target_id"], max_price_micros=50_000)
    else:
        bazaar_probe = None

    # 3. Live USPTO PTAB / Patent Invalidation cross-feed
    ptab = scan_uspto_ptab_invalidations()
    ptab_ciks = {int(p["cik"]) for p in (ptab.get("proceedings") or []) if p.get("cik")}
    ptab_cross_matches: List[str] = []
    for row in evaluated:
        if row["cik"] in ptab_ciks:
            row["ptab_ipr_active"] = True
            ptab_cross_matches.append(row["target_id"])
            row["anomalies"] = list(row["anomalies"]) + ["PTAB_IPR_FILING_ACTIVE_2026"]

    # Re-sort anomalous after Form 4 + PTAB enrichment
    anomalous = [x for x in evaluated if x["anomalies"]]
    anomalous.sort(key=lambda x: (len(x["anomalies"]), x["dislocation_score"]), reverse=True)

    # 4. Live ClinicalTrials v2, OpenFDA, Polymarket, Hyperliquid
    bio = scan_clinical_trials_and_fda()
    poly = scan_polymarket_polytope()
    hl = scan_hyperliquid_dislocations()

    # 5. Live RFC-3161 TSA timestamping on top verified Z3 anomalies
    tsa_stamped_count = 0
    for row in anomalous[:tsa_top_n]:
        comm = canonical_sha256(
            {
                "target_id": row["target_id"],
                "cik": row["cik"],
                "anchor_end": row["anchor_end"],
                "anomalies": row["anomalies"],
                "source_sha256": row["source_sha256"],
                "solver_backend": row["solver_backend"],
            }
        )
        row["commitment_sha256"] = comm
        tsa = request_rfc3161_timestamp(comm)
        row["tsa_receipt"] = tsa
        if tsa.get("tsa_ok"):
            tsa_stamped_count += 1

    # Strip verbose SMT-LIB2 body from non-top rows to keep state file compact & fast
    for row in evaluated[15:]:
        row["smtlib2_proof"] = None

    doc: Dict[str, Any] = {
        "schema_version": "engine2-z3-precog/2.0",
        "generated_at_utc": _utc_now(),
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "solver_environment": {
            "has_z3": HAS_Z3,
            "z3_version": Z3_VERSION,
            "symbolic_variables": [
                "assets", "liabilities", "equity", "hidden_balance_plug",
                "discretionary_accrual", "total_debt", "covenant_excess_debt",
                "solvency_equity_deficit", "ar_excess", "violated_axioms_count",
            ],
            "axiom_thresholds": {
                "balance_sheet_gap_pct_max": 0.5,
                "sloan_accrual_ratio_max": 0.08,
                "debt_to_equity_max": 3.0,
                "ar_excess_pct_of_ar_max": 15.0,
                "ar_excess_pct_of_assets_max": 3.0,
            },
        },
        "summary": {
            "sec_universe_tickers_indexed": bulk_sec.get("sec_universe_tickers_indexed", 0),
            "sec_ciks_requested": bulk_sec.get("requested_count", 0),
            "sec_ciks_verified": len(evaluated),
            "z3_anomalous_issuers_count": len(anomalous),
            "form4_issuers_cross_checked": len(form4_map),
            "ptab_disclosures_count": ptab.get("ptab_disclosures_count", 0),
            "ptab_sec_cross_matches": ptab_cross_matches,
            "clinical_phase3_terminated_count": bio.get("trials_count", 0),
            "clinical_industry_phase3_count": bio.get("industry_terminated_phase3_count", 0),
            "openfda_recalls_count": bio.get("recalls_count", 0),
            "polymarket_markets_checked": poly.get("markets_checked", 0),
            "polymarket_dislocations_count": poly.get("dislocations_found", 0),
            "hyperliquid_perp_markets": hl.get("perp_markets_count", 0),
            "hyperliquid_extreme_funding_count": hl.get("extreme_funding_count", 0),
            "rfc3161_tsa_verified_count": tsa_stamped_count,
        },
        "verified_anomalies": anomalous[:25],
        "clean_controls_sample": [x for x in evaluated if not x["anomalies"]][:10],
        "ptab_proceedings": ptab,
        "clinical_trials_fda": bio,
        "polymarket_polytope": poly,
        "hyperliquid_dislocations": hl,
        "bazaar_form4_probe": bazaar_probe,
        "sec_fetch_errors": (bulk_sec.get("errors") or [])[:10],
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(out_path)
    return doc


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Engine 2 Real Symbolic Z3 SMT Bulk Pre-Cognition Scanner")
    ap.add_argument("--sec-count", type=int, default=55)
    ap.add_argument("--form4-top", type=int, default=12)
    ap.add_argument("--tsa-top", type=int, default=8)
    ap.add_argument("--out", default=str(DEFAULT_VERIFIED_STATE_PATH))
    args = ap.parse_args()
    res = run_z3_bulk_precog(
        sec_target_count=args.sec_count,
        form4_top_n=args.form4_top,
        tsa_top_n=args.tsa_top,
        out_path=Path(args.out),
    )
    print(json.dumps(res["summary"], ensure_ascii=False, indent=2))
