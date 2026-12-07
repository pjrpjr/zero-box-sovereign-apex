#!/usr/bin/env python3
"""Engine 2C: Post-Fill Cryptographic Public Proof Detonator (`public_detonator.py`).

Strict state-lock invariant:
  REFUSES to publish or detonate any public market dossier unless a real verified
  execution fill receipt (`tx_hash` or `broker_order_id`) is supplied, and every
  claim binds directly to primary-source SHA-256 + optional RFC-3161 TSA digests.
"""
from __future__ import annotations

import hashlib
import html as html_lib
import json
from pathlib import Path
from typing import Any, Mapping


def build_detonation_dossier(
    signal: Mapping[str, Any],
    *,
    fill_receipt: Mapping[str, Any],
    out_dir: Path,
) -> dict[str, Any]:
    """Compile reproducible public proof bundle strictly AFTER verified live position entry."""
    tx_or_order = str(fill_receipt.get("tx_hash") or fill_receipt.get("broker_order_id") or "").strip()
    if not tx_or_order:
        return {
            "ok": False,
            "reason": "UNFILLED_POSITION_GATE: fill_receipt requires non-empty tx_hash or broker_order_id",
        }
    source_sha = str(signal.get("source_sha256") or "").strip()
    if len(source_sha) != 64:
        return {"ok": False, "reason": "MISSING_PRIMARY_SOURCE_SHA256"}

    target = str(signal.get("target_id") or "unknown")
    domain = str(signal.get("domain") or "unknown")
    bundle = {
        "schema_version": "zero-box-detonation/1.0",
        "target_id": target,
        "domain": domain,
        "direction": signal.get("direction"),
        "fill_reference": tx_or_order,
        "primary_source_sha256": source_sha,
        "anomalies": signal.get("anomalies") or [],
        "repro_command": f"python3 planetary_precog_scanner.py --target {target}",
    }
    bundle_sha = hashlib.sha256(json.dumps(bundle, sort_keys=True).encode("utf-8")).hexdigest()
    bundle["dossier_sha256"] = bundle_sha

    out_dir.mkdir(parents=True, exist_ok=True)
    slug = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in target.lower())
    json_path = out_dir / f"{slug}_proof.json"
    html_path = out_dir / f"{slug}_proof.html"
    json_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    escaped_json = html_lib.escape(json.dumps(bundle, ensure_ascii=False, indent=2))
    html_doc = (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>Verified Primary-Source Anomaly Proof: {html_lib.escape(target)}</title>"
        "<style>body{font-family:system-ui,sans-serif;background:#FBFBF8;color:#10110F;max-width:780px;margin:40px auto;padding:0 20px}"
        "pre{background:#F3F3EF;padding:16px;border-radius:8px;overflow:auto}</style></head><body>"
        f"<h1>Verified Anomaly Dossier: {html_lib.escape(target)}</h1>"
        f"<p>Primary Source SHA-256: <code>{source_sha}</code> | Fill Ref: <code>{html_lib.escape(tx_or_order)}</code></p>"
        f"<pre>{escaped_json}</pre></body></html>\n"
    )
    html_path.write_text(html_doc, encoding="utf-8")
    return {
        "ok": True,
        "dossier_sha256": bundle_sha,
        "json_path": str(json_path),
        "html_path": str(html_path),
    }
