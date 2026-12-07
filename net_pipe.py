#!/usr/bin/env python3
"""US-Direct HTTPS, JSON-RPC, SSRF-Hardened Transport & Zero-Fake-200 Pipe (`net_pipe.py`).

Uses direct HTTPS when executed on the US cloud node (`/root/ainaive-work` or
`APEX_DIRECT_HTTP=1`) and transparently pipes outbound calls through `ssh racknerd`
when running locally on Mac so zero local TLS lag or regional blocks occur.
Every response records exact provenance `(url, http_status, bytes_len, raw_http_sha256)`.
"""
from __future__ import annotations

import base64
import hashlib
import ipaddress
import json
import os
import re
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple

BLOCKED_NETWORKS: Tuple[ipaddress._BaseNetwork, ...] = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.0.0.0/24"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("198.18.0.0/15"),
    ipaddress.ip_network("224.0.0.0/4"),
    ipaddress.ip_network("240.0.0.0/4"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("::/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("ff00::/8"),
)

FAKE_200_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"just\s+a\s+moment\.\.\.", re.I),
    re.compile(r"attention\s+required!\s*\|\s*cloudflare", re.I),
    re.compile(r"__cf_chl_", re.I),
    re.compile(r"cf-turnstile", re.I),
    re.compile(r"enable\s+javascript\s+and\s+cookies", re.I),
    re.compile(r"verify\s+you\s+are\s+human", re.I),
    re.compile(r"access\s+denied\s*\|\s*cloudflare", re.I),
    re.compile(r"<title>\s*(?:404|page\s+not\s+found|sign\s+in|log\s+in)\b", re.I),
)


def is_us_cloud_host() -> bool:
    """Return True when executing directly on US RackNerd/cloud runner."""
    return Path("/root/ainaive-work").exists() or os.environ.get("APEX_DIRECT_HTTP") == "1"


def _ip_is_blocked(ip_str: str) -> bool:
    clean = ip_str.split("%", 1)[0].strip("[]")
    try:
        addr = ipaddress.ip_address(clean)
    except ValueError:
        return True
    if (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    ):
        return True
    return any(addr in net for net in BLOCKED_NETWORKS)


def ssrf_validate_url(url: str, *, allow_private_for_test: bool = False) -> Tuple[bool, str]:
    """Fail-closed SSRF validator rejecting private, loopback, and metadata addresses."""
    try:
        parsed = urllib.parse.urlparse((url or "").strip())
    except Exception as exc:
        return False, f"invalid_url:{exc}"
    if parsed.scheme.lower() not in ("http", "https"):
        return False, f"blocked_scheme:{parsed.scheme or 'none'}"
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False, "missing_hostname"
    if allow_private_for_test:
        return True, "ok_test_override"
    if host in ("localhost", "localhost.localdomain") or host.endswith((".local", ".internal")):
        return False, f"blocked_host:{host}"
    try:
        ipaddress.ip_address(host.strip("[]"))
        is_literal_ip = True
    except ValueError:
        is_literal_ip = False
    if is_literal_ip:
        if _ip_is_blocked(host):
            return False, f"blocked_literal_ip:{host}"
        return True, "ok"
    if is_us_cloud_host():
        try:
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError as exc:
            return False, f"dns_resolution_failed:{exc}"
        if not infos:
            return False, "dns_empty"
        for info in infos:
            if _ip_is_blocked(info[4][0]):
                return False, f"blocked_resolved_ip:{info[4][0]}"
    return True, "ok"


def detect_fake_200(
    status: int,
    body: bytes | str,
    *,
    expect_json: bool = False,
    min_bytes: int = 8,
) -> Tuple[bool, str, Any]:
    """Trap bot challenges, soft-404 pages, and malformed JSON disguised as HTTP 200."""
    if not (200 <= int(status) < 300):
        return False, f"http_status_{status}", None
    raw = body.encode("utf-8", "replace") if isinstance(body, str) else bytes(body)
    if len(raw) < min_bytes:
        return False, f"body_too_short:{len(raw)}", None
    text = raw[:16384].decode("utf-8", "replace")
    for pat in FAKE_200_PATTERNS:
        if pat.search(text):
            return False, f"fake_200_challenge:{pat.pattern[:32]}", None
    if expect_json:
        try:
            decoded = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            return False, f"invalid_json:{exc}", None
        return True, "ok", decoded
    return True, "ok", text


def _racknerd_py(worker_code: str, stdin_obj: Mapping[str, Any], *, timeout_s: int = 45) -> Dict[str, Any]:
    b64 = base64.b64encode(worker_code.encode("utf-8")).decode("ascii")
    proc = subprocess.run(
        [
            "ssh",
            "-o",
            "ControlPath=none",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=10",
            "racknerd",
            f"python3 -c 'import base64; exec(base64.b64decode(\"{b64}\").decode())'",
        ],
        input=json.dumps(stdin_obj),
        capture_output=True,
        text=True,
        timeout=timeout_s,
        check=False,
    )
    lines = [ln for ln in (proc.stdout or "").splitlines() if ln.strip()]
    if lines:
        try:
            return json.loads(lines[-1])
        except ValueError:
            return {"ok": False, "error": f"non_json:{lines[-1][:200]}"}
    return {"ok": False, "error": f"ssh rc={proc.returncode} err={(proc.stderr or '')[:200]}"}


def fetch_url_with_receipt(
    url: str,
    *,
    headers: Optional[Mapping[str, str]] = None,
    method: str = "GET",
    body: Optional[bytes] = None,
    timeout_s: int = 20,
    max_bytes: int = 16 * 1024 * 1024,
    allow_private_for_test: bool = False,
) -> Dict[str, Any]:
    """Fetch HTTPS URL via US-direct pipe with SSRF shield and SHA-256 provenance."""
    ok_ssrf, reason = ssrf_validate_url(url, allow_private_for_test=allow_private_for_test)
    if not ok_ssrf:
        raise ValueError(f"SSRF_BLOCKED:{reason}")

    t0 = time.perf_counter()
    hdrs: Dict[str, str] = {"User-Agent": "ZeroBoxSovereignApex/1.0 (ops@fastmesh.dev)"}
    if headers:
        hdrs.update(dict(headers))

    if is_us_cloud_host() or allow_private_for_test:
        req = urllib.request.Request(url, data=body, headers=hdrs, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                raw = resp.read(max_bytes)
                status = int(resp.status)
        except urllib.error.HTTPError as exc:
            raw = exc.read(max_bytes)
            status = int(exc.code)
        return {
            "ok": 200 <= status < 300,
            "url": url,
            "http_status": status,
            "raw_bytes": raw,
            "bytes_len": len(raw),
            "raw_http_sha256": hashlib.sha256(raw).hexdigest(),
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "transport": "us_direct_http",
        }

    worker = (
        "import base64,json,sys,urllib.request,urllib.error\n"
        "cfg=json.loads(sys.stdin.read())\n"
        "body=base64.b64decode(cfg['body_b64']) if cfg.get('body_b64') else None\n"
        "req=urllib.request.Request(cfg['url'],data=body,headers=cfg['headers'],method=cfg['method'])\n"
        "try:\n"
        "  with urllib.request.urlopen(req,timeout=cfg['timeout']) as r:\n"
        "    raw=r.read(cfg['max_bytes'])\n"
        "    print(json.dumps({'ok':True,'status':r.status,'b64':base64.b64encode(raw).decode('ascii')}))\n"
        "except urllib.error.HTTPError as e:\n"
        "  raw=e.read(cfg['max_bytes'])\n"
        "  print(json.dumps({'ok':True,'status':e.code,'b64':base64.b64encode(raw).decode('ascii')}))\n"
        "except Exception as e:\n"
        "  print(json.dumps({'ok':False,'error':str(e)}))\n"
    )
    meta = _racknerd_py(
        worker,
        {
            "url": url,
            "headers": hdrs,
            "method": method.upper(),
            "body_b64": base64.b64encode(body).decode("ascii") if body else "",
            "timeout": timeout_s,
            "max_bytes": max_bytes,
        },
        timeout_s=timeout_s + 15,
    )
    if not meta.get("ok"):
        raise RuntimeError(f"US pipe fetch failed ({url}): {meta.get('error')}")
    raw = base64.b64decode(meta["b64"])
    status = int(meta["status"])
    return {
        "ok": 200 <= status < 300,
        "url": url,
        "http_status": status,
        "raw_bytes": raw,
        "bytes_len": len(raw),
        "raw_http_sha256": hashlib.sha256(raw).hexdigest(),
        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "transport": "racknerd_ssh_pipe",
    }


def fetch_json_with_receipt(
    url: str,
    *,
    headers: Optional[Mapping[str, str]] = None,
    method: str = "GET",
    json_body: Optional[Any] = None,
    timeout_s: int = 20,
    max_bytes: int = 16 * 1024 * 1024,
) -> Dict[str, Any]:
    """Fetch and parse JSON endpoint with fake-200 rejection and SHA-256 receipt."""
    hdrs: Dict[str, str] = {"Accept": "application/json"}
    if headers:
        hdrs.update(dict(headers))
    body_bytes: Optional[bytes] = None
    if json_body is not None:
        body_bytes = json.dumps(json_body, separators=(",", ":")).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    rec = fetch_url_with_receipt(
        url,
        headers=hdrs,
        method=method,
        body=body_bytes,
        timeout_s=timeout_s,
        max_bytes=max_bytes,
    )
    valid, reason, parsed = detect_fake_200(rec["http_status"], rec["raw_bytes"], expect_json=True)
    if not valid:
        raise RuntimeError(f"Invalid JSON response ({url}): {reason}")
    rec["json"] = parsed
    rec.pop("raw_bytes", None)
    return rec


def json_rpc_call(rpc_url: str, method: str, params: Any, *, timeout_s: int = 15) -> Tuple[Any, Dict[str, Any]]:
    """Execute EVM JSON-RPC call over US-direct pipe and return `(result, receipt)`."""
    payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    rec = fetch_json_with_receipt(rpc_url, method="POST", json_body=payload, timeout_s=timeout_s)
    data = rec["json"]
    if isinstance(data, dict) and data.get("error"):
        raise RuntimeError(f"RPC error ({method}): {data['error']}")
    return data.get("result") if isinstance(data, dict) else None, rec


def decode_json_array_prefix(raw_bytes: bytes, *, start_marker: str = "[") -> list[Dict[str, Any]]:
    """Incrementally decode complete dict items from a bounded JSON array prefix in `<1 MB` RAM."""
    text = raw_bytes.decode("utf-8", "replace")
    pos = text.find(start_marker)
    if pos < 0:
        return []
    pos += len(start_marker)
    dec = json.JSONDecoder()
    items: list[Dict[str, Any]] = []
    n = len(text)
    while pos < n:
        while pos < n and text[pos] in " \r\n\t,":
            pos += 1
        if pos >= n or text[pos] == "]":
            break
        try:
            obj, next_pos = dec.raw_decode(text, pos)
        except json.JSONDecodeError:
            break
        if isinstance(obj, dict):
            items.append(obj)
        pos = next_pos
    return items
