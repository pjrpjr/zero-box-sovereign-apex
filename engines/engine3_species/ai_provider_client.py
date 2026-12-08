#!/usr/bin/env python3
"""Server-Side Real AI (Gemini / treg FLUX & Gemini Image / OpenAI-Compat) & Live Email Dispatch Rail.

Zero secrets are ever echoed, logged, returned to browsers, or committed to git.
Credentials are loaded strictly in-memory via:
  1. Environment variables (`GEMINI_API_KEY`, `TREG_TOKEN`, `AGENTMAIL_API_KEY`, etc.)
  2. Server keyring files under `/etc/fastmesh/` or `~/.causal-store-v2/` / `~/.treg/config.json`
  3. Read-only SQLite URI query on `~/.causal-store-v2/register_anything_vault.db`

Honest Fallback Contract (Anti-Castration):
  - Never pretends a client-side Canvas/CSS filter or static string template is AI.
  - Every response carries an explicit boolean `ai_generated` and exact `provider` / `model`.
"""
from __future__ import annotations

import base64
from contextlib import closing
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from typing import Any, Dict, List, Mapping, Optional, Tuple
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

CARD_ROOT = Path(__file__).resolve().parents[2]
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from net_pipe import fetch_json_with_receipt, fetch_url_with_receipt

DEFAULT_VAULT_DB = Path.home() / ".causal-store-v2" / "register_anything_vault.db"
DEFAULT_TREG_CONFIG = Path.home() / ".treg" / "config.json"
DEFAULT_AGENTMAIL_SEND_KEY_FILE = Path.home() / ".causal-store-v2" / "agentmail_send_key"

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
TREG_API_BASE = os.environ.get("TREG_BASE_URL", "https://treg.to").rstrip("/")
AGENTMAIL_API_BASE = "https://api.agentmail.to/v0"
AGENTMAIL_DEFAULT_INBOX = os.environ.get("AGENTMAIL_INBOX", "register-anything-pjrpjr@agentmail.to")
RESEND_API_URL = "https://api.resend.com/emails"
RESEND_DEFAULT_FROM = "Consumer Notice Desk <notices@fastmesh.dev>"
RESEND_DEFAULT_FROM_ADDR = "notices@fastmesh.dev"

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,24}$")
_BLOCKED_EMAIL_FRAGMENTS = (
    "localhost",
    ".local",
    "noreply@",
    "no-reply@",
    "mailer-daemon@",
)

AI_GLOW_STYLES: Dict[str, Dict[str, str]] = {
    "tokyo": {
        "name": "Tokyo Neon Cyber-Portrait",
        "prompt": (
            "Transform this portrait into a high-fashion Tokyo night editorial photograph: "
            "luminous electric cyan and magenta neon rim lighting, subtle 35mm halation glow on highlights, "
            "wet bokeh city lights in background, crisp skin texture, photorealistic 85mm f/1.4 lens."
        ),
    },
    "golden": {
        "name": "Golden Silk Editorial",
        "prompt": (
            "Transform this photo into a luxury golden-hour magazine editorial portrait: "
            "warm honey sunlight rim glow, silky soft skin luminance, delicate lens flare bloom, "
            "rich warm film shadows, shot on medium format Hasselblad."
        ),
    },
    "portra": {
        "name": "Portra 400 Analog Cinema",
        "prompt": (
            "Re-render this photograph with authentic Kodak Portra 400 35mm film chemistry: "
            "creamy pastel highlights, natural warm skin tones, gentle organic film grain, "
            "cinematic shallow depth of field, timeless editorial color grade."
        ),
    },
    "cyber": {
        "name": "Teal & Orange Anamorphic",
        "prompt": (
            "Transform this photo into a blockbuster anamorphic cinema frame: "
            "dramatic amber key lighting on the subject against deep teal atmospheric shadows, "
            "subtle horizontal anamorphic flare, high dynamic range contrast, sharp focus."
        ),
    },
    "noir": {
        "name": "Velvet Noir Leica M11",
        "prompt": (
            "Transform this portrait into a gallery-grade monochrome Leica M11 studio photograph: "
            "sculpted chiaroscuro key light, luminous silver-gelatin skin highlights, deep velvety blacks, "
            "fine silver film grain, timeless dramatic mood."
        ),
    },
    "seoul": {
        "name": "Seoul Glass Skin Vogue",
        "prompt": (
            "Transform this portrait into a high-end Seoul beauty editorial photograph: "
            "radiant glass-skin specular glow, soft diffused studio softbox lighting, pastel pearl background, "
            "ultra-clean luxury magazine retouching while preserving exact facial identity."
        ),
    },
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_env_file_key(env_path: Path, key_name: str) -> str:
    try:
        if not env_path.is_file():
            return ""
        for raw_line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == key_name:
                return v.strip().strip('"').strip("'")
    except OSError:
        return ""
    return ""


def _read_vault_api_key(domains: Tuple[str, ...], vault_path: Path = DEFAULT_VAULT_DB) -> str:
    if not vault_path.is_file():
        return ""
    try:
        with closing(sqlite3.connect(f"file:{vault_path}?mode=ro", uri=True, timeout=5.0)) as conn:
            for dom in domains:
                row = conn.execute(
                    "SELECT api_key FROM accounts WHERE domain = ? AND api_key IS NOT NULL AND api_key != '' ORDER BY id DESC LIMIT 1",
                    (dom,),
                ).fetchone()
                if row and str(row[0]).strip():
                    return str(row[0]).strip()
    except sqlite3.Error:
        return ""
    return ""


def _load_gemini_api_key(vault_path: Path = DEFAULT_VAULT_DB) -> str:
    for env_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        val = os.environ.get(env_name, "").strip()
        if val:
            return val
    for fpath in (Path("/etc/fastmesh/gemini_api_key"),):
        try:
            if fpath.is_file():
                val = fpath.read_text(encoding="utf-8").strip()
                if val:
                    return val
        except OSError:
            pass
    for env_file in (Path("/etc/fastmesh/.env"),):
        val = _read_env_file_key(env_file, "GEMINI_API_KEY")
        if val:
            return val
    return _read_vault_api_key(("generativelanguage.googleapis.com", "aistudio.google.com"), vault_path=vault_path)


def _load_treg_creds(config_path: Path = DEFAULT_TREG_CONFIG) -> Tuple[str, str]:
    tok = os.environ.get("TREG_TOKEN", "").strip()
    org = os.environ.get("TREG_ORG", "").strip()
    if not tok:
        for env_file in (Path("/etc/fastmesh/.env"),):
            tok = _read_env_file_key(env_file, "TREG_TOKEN")
            org = org or _read_env_file_key(env_file, "TREG_ORG")
            if tok:
                break
    if not tok and config_path.is_file():
        try:
            cfg = json.loads(config_path.read_text(encoding="utf-8"))
            if isinstance(cfg, dict):
                tok = str(cfg.get("token") or "").strip()
                org = org or str(cfg.get("active_org") or "").strip()
        except (OSError, ValueError):
            pass
    return tok, org


def _load_openai_compat_provider(vault_path: Path = DEFAULT_VAULT_DB) -> Tuple[str, str, str, str]:
    """Return (provider_name, base_url, api_key, default_model) for first configured fast LLM provider."""
    candidates = (
        ("groq", "https://api.groq.com/openai/v1/chat/completions", "GROQ_API_KEY", ("console.groq.com",), "llama-3.3-70b-versatile"),
        ("siliconflow", "https://api.siliconflow.cn/v1/chat/completions", "SILICONFLOW_API_KEY", ("cloud.siliconflow.cn",), "Qwen/Qwen2.5-7B-Instruct"),
        ("together", "https://api.together.xyz/v1/chat/completions", "TOGETHER_API_KEY", ("api.together.ai",), "meta-llama/Meta-Llama-3.1-8B-Instruct-Turbo"),
    )
    for name, url, env_var, doms, model in candidates:
        key = os.environ.get(env_var, "").strip() or _read_env_file_key(Path("/etc/fastmesh/.env"), env_var)
        if not key:
            key = _read_vault_api_key(doms, vault_path=vault_path)
        if key:
            return name, url, key, model
    return "", "", "", ""


def _load_mail_creds(
    vault_path: Path = DEFAULT_VAULT_DB,
    send_key_path: Path = DEFAULT_AGENTMAIL_SEND_KEY_FILE,
) -> Dict[str, str]:
    am_key = (
        os.environ.get("AGENTMAIL_API_KEY")
        or os.environ.get("RA_AGENTMAIL_SEND_API_KEY")
        or os.environ.get("RA_AGENTMAIL_API_KEY")
        or _read_env_file_key(Path("/etc/fastmesh/.env"), "AGENTMAIL_API_KEY")
        or _read_env_file_key(Path("/etc/fastmesh/.env"), "RA_AGENTMAIL_SEND_API_KEY")
        or ""
    ).strip()
    if not am_key and send_key_path.is_file():
        try:
            raw = send_key_path.read_text(encoding="utf-8").strip()
            if raw.startswith("{"):
                parsed = json.loads(raw)
                raw = str(parsed.get("api_key") or parsed.get("key") or "").strip()
            am_key = raw
        except (OSError, ValueError):
            pass
    if not am_key:
        am_key = _read_vault_api_key(("console.agentmail.to",), vault_path=vault_path)

    rs_key = (
        os.environ.get("RESEND_API_KEY")
        or _read_env_file_key(Path("/etc/fastmesh/.env"), "RESEND_API_KEY")
        or ""
    ).strip()
    if not rs_key:
        for fpath in (Path("/etc/fastmesh/resend_api_key"),):
            try:
                if fpath.is_file():
                    val = fpath.read_text(encoding="utf-8").strip()
                    if val:
                        rs_key = val
                        break
            except OSError:
                pass
    if not rs_key:
        rs_key = _read_vault_api_key(("resend.com", "api.resend.com"), vault_path=vault_path)

    rs_from = (
        os.environ.get("STATUTORY_NOTICE_FROM")
        or os.environ.get("RESEND_FROM_EMAIL")
        or _read_env_file_key(Path("/etc/fastmesh/.env"), "RESEND_FROM_EMAIL")
        or RESEND_DEFAULT_FROM
    ).strip()

    return {
        "agentmail_key": am_key,
        "agentmail_inbox": os.environ.get("AGENTMAIL_INBOX", AGENTMAIL_DEFAULT_INBOX).strip(),
        "resend_key": rs_key,
        "resend_from": rs_from,
    }


def inspect_ai_and_mail_capabilities(vault_path: Path = DEFAULT_VAULT_DB) -> Dict[str, Any]:
    """Safe capability summary (booleans only — ZERO raw secrets)."""
    gem_ok = bool(_load_gemini_api_key(vault_path=vault_path))
    treg_tok, treg_org = _load_treg_creds()
    oai_name, _, oai_key, _ = _load_openai_compat_provider(vault_path=vault_path)
    mail = _load_mail_creds(vault_path=vault_path)
    return {
        "gemini_text_ready": gem_ok,
        "openai_compat_provider": oai_name if oai_key else None,
        "treg_image_and_tiktok_ready": bool(treg_tok),
        "treg_org": treg_org or None,
        "resend_primary_ready": bool(mail["resend_key"]),
        "agentmail_dispatch_ready": bool(mail["agentmail_key"]),
        "resend_fallback_ready": bool(mail["resend_key"]),
        "sender_identity": RESEND_DEFAULT_FROM_ADDR if mail["resend_key"] else (mail["agentmail_inbox"] or RESEND_DEFAULT_FROM_ADDR),
        "telegram_bot_bound": bool(os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()),
    }


def generate_ai_text(
    *,
    prompt: str,
    system_instruction: str = "",
    max_tokens: int = 700,
    temperature: float = 0.85,
    timeout_s: int = 25,
    vault_path: Path = DEFAULT_VAULT_DB,
) -> Dict[str, Any]:
    """Call real live fast LLM (Gemini 2.5 Flash primary, Groq/SiliconFlow/Together fallback)."""
    clean_prompt = str(prompt or "").strip()
    if not clean_prompt:
        return {"ok": False, "ai_generated": False, "error": "empty_prompt"}

    errors: List[str] = []

    gem_key = _load_gemini_api_key(vault_path=vault_path)
    if gem_key:
        model = "gemini-2.5-flash"
        url = f"{GEMINI_API_BASE}/models/{model}:generateContent?key={urllib.parse.quote(gem_key, safe='')}"
        payload: Dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": clean_prompt}]}],
            "generationConfig": {
                "temperature": float(temperature),
                "maxOutputTokens": int(max_tokens),
                "thinkingConfig": {"thinkingBudget": 0},
            },
        }
        if system_instruction.strip():
            payload["systemInstruction"] = {"parts": [{"text": system_instruction.strip()}]}
        try:
            rec = fetch_json_with_receipt(
                url,
                method="POST",
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                json_body=payload,
                timeout_s=timeout_s,
            )
            data = rec["json"] if isinstance(rec["json"], dict) else {}
            cands = data.get("candidates") or []
            text_parts: List[str] = []
            if cands and isinstance(cands[0], dict):
                parts = ((cands[0].get("content") or {}).get("parts")) or []
                for p in parts:
                    if isinstance(p, dict) and p.get("text"):
                        text_parts.append(str(p["text"]))
            full_text = "\n".join(text_parts).strip()
            if full_text:
                return {
                    "ok": True,
                    "ai_generated": True,
                    "provider": "gemini",
                    "model": model,
                    "text": full_text,
                    "sha256": hashlib.sha256(full_text.encode("utf-8")).hexdigest()[:24],
                }
            errors.append("gemini_empty_candidates")
        except Exception as exc:
            errors.append(f"gemini:{str(exc)[:120]}")

    oai_name, oai_url, oai_key, oai_model = _load_openai_compat_provider(vault_path=vault_path)
    if oai_key and oai_url:
        msgs: List[Dict[str, str]] = []
        if system_instruction.strip():
            msgs.append({"role": "system", "content": system_instruction.strip()})
        msgs.append({"role": "user", "content": clean_prompt})
        try:
            rec = fetch_json_with_receipt(
                oai_url,
                method="POST",
                headers={
                    "Authorization": f"Bearer {oai_key}",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                json_body={
                    "model": oai_model,
                    "messages": msgs,
                    "max_tokens": int(max_tokens),
                    "temperature": float(temperature),
                },
                timeout_s=timeout_s,
            )
            data = rec["json"] if isinstance(rec["json"], dict) else {}
            choices = data.get("choices") or []
            if choices and isinstance(choices[0], dict):
                msg_txt = str(((choices[0].get("message") or {}).get("content")) or "").strip()
                if msg_txt:
                    return {
                        "ok": True,
                        "ai_generated": True,
                        "provider": oai_name,
                        "model": oai_model,
                        "text": msg_txt,
                        "sha256": hashlib.sha256(msg_txt.encode("utf-8")).hexdigest()[:24],
                    }
            errors.append(f"{oai_name}_empty_choices")
        except Exception as exc:
            errors.append(f"{oai_name}:{str(exc)[:120]}")

    return {
        "ok": False,
        "ai_generated": False,
        "provider": None,
        "model": None,
        "error": "; ".join(errors) or "no_llm_credentials_configured",
    }


def _strip_data_url_prefix(raw_b64: str, fallback_mime: str = "image/png") -> Tuple[str, str]:
    s = str(raw_b64 or "").strip()
    if s.startswith("data:") and ";base64," in s:
        header, payload = s.split(";base64,", 1)
        mime = header[5:].strip() or fallback_mime
        return payload.strip(), mime
    return s, fallback_mime


def _extract_gemini_inline_image(data: Mapping[str, Any]) -> Tuple[str, str]:
    cands = data.get("candidates") or []
    if not cands or not isinstance(cands[0], dict):
        return "", ""
    parts = ((cands[0].get("content") or {}).get("parts")) or []
    for p in parts:
        if isinstance(p, dict) and isinstance(p.get("inlineData"), dict):
            inline = p["inlineData"]
            b64 = str(inline.get("data") or "").strip()
            mime = str(inline.get("mimeType") or "image/png").strip()
            if b64:
                return b64, mime
    return "", ""


def _treg_headers(token: str, org: str, extra: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    hdrs = {
        "X-Treg-Token": token,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if org:
        hdrs["X-Treg-Org"] = org
    if extra:
        for k, v in extra.items():
            hdrs[str(k)] = str(v)
    return hdrs


def _raw_http_json(
    url: str,
    *,
    method: str = "POST",
    headers: Optional[Mapping[str, str]] = None,
    json_body: Any = None,
    timeout_s: int = 60,
) -> Tuple[int, Dict[str, str], Any]:
    raw_data = json.dumps(json_body, separators=(",", ":")).encode("utf-8") if json_body is not None else None
    req = urllib.request.Request(url, data=raw_data, method=method.upper())
    for k, v in (headers or {}).items():
        req.add_header(str(k), str(v))
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        status = int(resp.status)
        resp_hdrs = {k.lower(): v for k, v in resp.headers.items()}
        body_bytes = resp.read(16 * 1024 * 1024)
        parsed = json.loads(body_bytes.decode("utf-8", errors="replace")) if body_bytes else {}
        return status, resp_hdrs, parsed


def generate_ai_image_via_treg_minimax(
    *,
    prompt: str,
    aspect_ratio: str = "3:4",
) -> Dict[str, Any]:
    """Generate a real AI image synchronously via treg MiniMax image-01 (~$0.0035/image)."""
    tok, org = _load_treg_creds()
    if not tok:
        return {"ok": False, "ai_generated": False, "error": "treg_token_missing"}
    allowed_ratios = {"1:1", "16:9", "4:3", "3:2", "2:3", "3:4", "9:16", "21:9"}
    ratio = aspect_ratio if aspect_ratio in allowed_ratios else "3:4"
    try:
        _, hdrs, data = _raw_http_json(
            f"{TREG_API_BASE}/call/minimax.image-gen.from_text",
            method="POST",
            headers=_treg_headers(tok, org, {"X-Treg-Route-Max-Cost": "0.04"}),
            json_body={
                "model": "image-01",
                "prompt": str(prompt).strip()[:1200],
                "aspect_ratio": ratio,
            },
            timeout_s=45,
        )
        urls = ((data.get("data") or {}).get("image_urls")) or []
        img_url = str(urls[0]) if urls else ""
        if not img_url.startswith(("http://", "https://")):
            return {"ok": False, "ai_generated": False, "error": "minimax_missing_image_url"}
        dl = fetch_url_with_receipt(img_url, timeout_s=30, max_bytes=12_000_000)
        img_bytes = dl["raw_bytes"]
        if len(img_bytes) < 1000:
            return {"ok": False, "ai_generated": False, "error": "minimax_image_too_small"}
        mime = "image/png" if img_bytes.startswith(b"\x89PNG") else "image/jpeg"
        return {
            "ok": True,
            "ai_generated": True,
            "provider": "treg:minimax.image-gen.from_text",
            "model": "minimax/image-01",
            "mime_type": mime,
            "image_bytes": img_bytes,
            "image_base64": base64.b64encode(img_bytes).decode("ascii"),
            "bytes_len": len(img_bytes),
            "cost_micros": int(hdrs.get("x-treg-cost-micro") or 0),
            "call_id": hdrs.get("x-treg-call-id") or "",
            "sha256": hashlib.sha256(img_bytes).hexdigest(),
        }
    except Exception as exc:
        return {
            "ok": False,
            "ai_generated": False,
            "provider": "treg:minimax.image-gen.from_text",
            "error": str(exc)[:200],
        }


def generate_ai_image_via_treg_flux(
    *,
    prompt: str,
    aspect_ratio: str = "9:16",
    output_format: str = "png",
    max_wait_s: int = 60,
) -> Dict[str, Any]:
    """Generate a real AI image via treg Replicate FLUX Schnell (~$0.003/image)."""
    tok, org = _load_treg_creds()
    if not tok:
        return {"ok": False, "ai_generated": False, "error": "treg_token_missing"}

    allowed_ratios = {"1:1", "16:9", "21:9", "3:2", "2:3", "4:5", "5:4", "3:4", "4:3", "9:16", "9:21"}
    ratio = aspect_ratio if aspect_ratio in allowed_ratios else "9:16"
    fmt = output_format if output_format in ("png", "webp", "jpg") else "png"

    try:
        st, hdrs, created = _raw_http_json(
            f"{TREG_API_BASE}/call/replicate.image-gen.flux-schnell",
            method="POST",
            headers=_treg_headers(tok, org, {"X-Treg-Route-Max-Cost": "0.02"}),
            json_body={
                "input": {
                    "prompt": str(prompt).strip()[:1200],
                    "num_outputs": 1,
                    "aspect_ratio": ratio,
                    "output_format": fmt,
                }
            },
            timeout_s=30,
        )
        cost_micros = int(hdrs.get("x-treg-cost-micro") or 0)
        call_id = hdrs.get("x-treg-call-id") or ""
        pred_id = str(created.get("id") or "").strip()
        status = str(created.get("status") or "").lower()
        output = created.get("output")

        deadline = time.time() + max(10, int(max_wait_s))
        while status not in ("succeeded", "failed", "canceled") and pred_id and time.time() < deadline:
            time.sleep(2.0)
            poll_url = f"{TREG_API_BASE}/call/replicate.predictions.get?id={urllib.parse.quote(pred_id, safe='')}"
            _, _, polled = _raw_http_json(
                poll_url,
                method="GET",
                headers=_treg_headers(tok, org),
                timeout_s=20,
            )
            status = str(polled.get("status") or "").lower()
            output = polled.get("output")

        if status != "succeeded":
            return {
                "ok": False,
                "ai_generated": False,
                "provider": "treg:replicate.image-gen.flux-schnell",
                "error": f"flux_status_{status or 'timeout'}",
            }

        img_url = ""
        if isinstance(output, list) and output:
            img_url = str(output[0])
        elif isinstance(output, str):
            img_url = output
        if not img_url.startswith("https://"):
            return {"ok": False, "ai_generated": False, "error": "flux_missing_output_url"}

        dl = fetch_url_with_receipt(img_url, timeout_s=30, max_bytes=12_000_000)
        img_bytes = dl["raw_bytes"]
        if len(img_bytes) < 1000:
            return {"ok": False, "ai_generated": False, "error": "flux_image_too_small"}

        mime = "image/png" if fmt == "png" else ("image/webp" if fmt == "webp" else "image/jpeg")
        return {
            "ok": True,
            "ai_generated": True,
            "provider": "treg:replicate.image-gen.flux-schnell",
            "model": "black-forest-labs/flux-schnell",
            "mime_type": mime,
            "image_bytes": img_bytes,
            "image_base64": base64.b64encode(img_bytes).decode("ascii"),
            "bytes_len": len(img_bytes),
            "cost_micros": cost_micros,
            "call_id": call_id,
            "prediction_id": pred_id,
            "sha256": hashlib.sha256(img_bytes).hexdigest(),
        }
    except Exception as exc:
        return {
            "ok": False,
            "ai_generated": False,
            "provider": "treg:replicate.image-gen.flux-schnell",
            "error": str(exc)[:200],
        }


def generate_ai_image_remix(
    *,
    style_id: str = "tokyo",
    custom_prompt: str = "",
    image_b64: str = "",
    image_mime: str = "image/png",
    aspect_ratio: str = "3:4",
    allow_treg: bool = True,
    vault_path: Path = DEFAULT_VAULT_DB,
) -> Dict[str, Any]:
    """Real generative AI image style transformation (img2img or text2img).

    Tries:
      1. Direct Gemini Image REST (`gemini-3.1-flash-lite-image` / `gemini-2.5-flash-image`)
      2. treg `google-ai.image-gen.gemini-3-1-flash-lite-image` ($0.04, supports inline base64 img2img!)
      3. treg `replicate.image-gen.flux-schnell` ($0.003) when generating from prompt without input photo
    Never fabricates or fakes AI output; returns explicit `ai_generated: False, fallback_mode: 'client_lut_studio'`
    on upstream errors or rate limits.
    """
    style = AI_GLOW_STYLES.get(str(style_id or "tokyo").strip().lower(), AI_GLOW_STYLES["tokyo"])
    directive = style["prompt"]
    extra = str(custom_prompt or "").strip()[:300]
    full_prompt = f"{directive} Extra user direction: {extra}" if extra else directive

    clean_b64, clean_mime = _strip_data_url_prefix(image_b64, fallback_mime=image_mime)
    parts: List[Dict[str, Any]] = [{"text": full_prompt}]
    has_ref_image = False
    if clean_b64:
        # Guard size <= 4MB base64 (~3MB binary)
        if len(clean_b64) > 4_200_000:
            return {
                "ok": False,
                "ai_generated": False,
                "fallback_mode": "client_lut_studio",
                "error": "input_image_exceeds_3mb_limit",
            }
        parts.append({"inlineData": {"mimeType": clean_mime, "data": clean_b64}})
        has_ref_image = True

    allowed_ratios = {"1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9"}
    ratio = aspect_ratio if aspect_ratio in allowed_ratios else "3:4"

    body = {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "responseModalities": ["IMAGE"],
            "imageConfig": {"imageSize": "1K", "aspectRatio": ratio},
        },
    }

    errors: List[str] = []

    # 1. Direct Gemini REST (uses Vault GEMINI_API_KEY)
    gem_key = _load_gemini_api_key(vault_path=vault_path)
    if gem_key:
        for gem_model in ("gemini-3.1-flash-lite-image", "gemini-2.5-flash-image"):
            url = (
                f"{GEMINI_API_BASE}/models/{gem_model}:generateContent"
                f"?key={urllib.parse.quote(gem_key, safe='')}"
            )
            try:
                _, _, data = _raw_http_json(
                    url,
                    method="POST",
                    headers={"Content-Type": "application/json", "Accept": "application/json"},
                    json_body=body,
                    timeout_s=45,
                )
                out_b64, out_mime = _extract_gemini_inline_image(data)
                if out_b64:
                    raw_bytes = base64.b64decode(out_b64)
                    return {
                        "ok": True,
                        "ai_generated": True,
                        "mode": "img2img_ai" if has_ref_image else "text2img_ai",
                        "provider": "gemini_direct",
                        "model": gem_model,
                        "style_id": style_id,
                        "style_name": style["name"],
                        "mime_type": out_mime or "image/png",
                        "image_base64": out_b64,
                        "bytes_len": len(raw_bytes),
                        "sha256": hashlib.sha256(raw_bytes).hexdigest(),
                    }
                errors.append(f"{gem_model}:no_inline_image")
            except Exception as exc:
                errors.append(f"{gem_model}:{str(exc)[:100]}")

    # 2. treg Gemini 3.1 Flash Lite Image ($0.04, supports real inline base64 img2img!)
    if allow_treg:
        tok, org = _load_treg_creds()
        if tok:
            fields = "candidates(content(parts(text,inlineData)),finishReason),usageMetadata,modelVersion,responseId"
            qs = urllib.parse.urlencode({"model": "gemini-3.1-flash-lite-image", "fields": fields})
            treg_url = f"{TREG_API_BASE}/call/google-ai.image-gen.gemini-3-1-flash-lite-image?{qs}"
            try:
                _, hdrs, data = _raw_http_json(
                    treg_url,
                    method="POST",
                    headers=_treg_headers(tok, org, {"X-Treg-Route-Max-Cost": "0.08"}),
                    json_body=body,
                    timeout_s=60,
                )
                out_b64, out_mime = _extract_gemini_inline_image(data)
                if out_b64:
                    raw_bytes = base64.b64decode(out_b64)
                    return {
                        "ok": True,
                        "ai_generated": True,
                        "mode": "img2img_ai" if has_ref_image else "text2img_ai",
                        "provider": "treg:google-ai.image-gen.gemini-3-1-flash-lite-image",
                        "model": str(data.get("modelVersion") or "gemini-3.1-flash-lite-image"),
                        "style_id": style_id,
                        "style_name": style["name"],
                        "mime_type": out_mime or "image/png",
                        "image_base64": out_b64,
                        "bytes_len": len(raw_bytes),
                        "cost_micros": int(hdrs.get("x-treg-cost-micro") or 0),
                        "call_id": hdrs.get("x-treg-call-id") or "",
                        "sha256": hashlib.sha256(raw_bytes).hexdigest(),
                    }
                errors.append("treg_gemini_image:no_inline_image")
            except Exception as exc:
                errors.append(f"treg_gemini_image:{str(exc)[:100]}")

            # 3. Vision-guided FLUX Schnell ($0.003) — analyzes real uploaded photo via Gemini 2.5 Flash Vision
            #    when direct Gemini Image endpoints return 429/503, then renders genuine AI transformation via FLUX!
            flux_prompt = full_prompt
            flux_mode = "text2img_ai"
            flux_provider = "treg:replicate.image-gen.flux-schnell"
            vision_desc = ""
            if has_ref_image and gem_key:
                try:
                    v_url = (
                        f"{GEMINI_API_BASE}/models/gemini-2.5-flash:generateContent"
                        f"?key={urllib.parse.quote(gem_key, safe='')}"
                    )
                    _, _, v_data = _raw_http_json(
                        v_url,
                        method="POST",
                        headers={"Content-Type": "application/json", "Accept": "application/json"},
                        json_body={
                            "contents": [{
                                "parts": [
                                    {
                                        "text": (
                                            "Describe the subject, facial features, hair, pose, clothing, and framing "
                                            "of this photograph in 2 concise sentences so a photography model can restyle it accurately."
                                        )
                                    },
                                    {"inlineData": {"mimeType": clean_mime, "data": clean_b64}},
                                ]
                            }],
                            "generationConfig": {"maxOutputTokens": 160, "temperature": 0.3},
                        },
                        timeout_s=25,
                    )
                    vcands = v_data.get("candidates") or []
                    if vcands and isinstance(vcands[0], dict):
                        vparts = ((vcands[0].get("content") or {}).get("parts")) or []
                        vision_desc = " ".join(str(p.get("text") or "") for p in vparts if isinstance(p, dict)).strip()[:420]
                    if vision_desc:
                        flux_prompt = f"Subject from uploaded photo: {vision_desc}. {full_prompt}"
                        flux_mode = "vision_guided_flux_ai"
                        flux_provider = "gemini-2.5-flash+treg:replicate.image-gen.flux-schnell"
                except Exception as exc:
                    errors.append(f"gemini_vision:{str(exc)[:100]}")

            # Try fast synchronous MiniMax image-01 ($0.0035) first, then FLUX Schnell ($0.003)
            mm = generate_ai_image_via_treg_minimax(
                prompt=flux_prompt,
                aspect_ratio=ratio,
            )
            if mm.get("ok"):
                mm["mode"] = "vision_guided_minimax_ai" if vision_desc else "text2img_ai"
                mm["provider"] = (
                    "gemini-2.5-flash+treg:minimax.image-gen.from_text"
                    if vision_desc
                    else "treg:minimax.image-gen.from_text"
                )
                mm["style_id"] = style_id
                mm["style_name"] = style["name"]
                if vision_desc:
                    mm["vision_subject_summary"] = vision_desc
                mm.pop("image_bytes", None)
                return mm
            errors.append(f"minimax:{mm.get('error')}")

            flux = generate_ai_image_via_treg_flux(
                prompt=flux_prompt,
                aspect_ratio=ratio,
                output_format="png",
            )
            if flux.get("ok"):
                flux["mode"] = flux_mode
                flux["provider"] = flux_provider
                flux["style_id"] = style_id
                flux["style_name"] = style["name"]
                if vision_desc:
                    flux["vision_subject_summary"] = vision_desc
                flux.pop("image_bytes", None)
                return flux
            errors.append(f"flux:{flux.get('error')}")

    return {
        "ok": False,
        "ai_generated": False,
        "fallback_mode": "client_lut_studio",
        "style_id": style_id,
        "style_name": style["name"],
        "error": "; ".join(errors) or "no_ai_image_provider_available",
    }


def validate_recipient_email(addr: str) -> Tuple[bool, str]:
    clean = str(addr or "").strip()
    if not clean or len(clean) > 180 or not _EMAIL_RE.match(clean):
        return False, "invalid_email_format"
    low = clean.lower()
    for frag in _BLOCKED_EMAIL_FRAGMENTS:
        if frag in low:
            return False, f"blocked_recipient:{frag}"
    return True, clean


def build_rfc5322_eml(
    *,
    from_email: str,
    to_email: str,
    subject: str,
    body_text: str,
    reply_to: str = "",
) -> str:
    """Build a standards-compliant .eml notice ready to open in Apple Mail / Outlook / Thunderbird."""
    msg = EmailMessage()
    msg["From"] = from_email or RESEND_DEFAULT_FROM_ADDR
    msg["To"] = to_email or "billing@merchant.example"
    if reply_to:
        msg["Reply-To"] = reply_to
    msg["Subject"] = subject
    msg["Date"] = formatdate(usegmt=True)
    msg["Message-ID"] = make_msgid(domain="fastmesh.dev")
    msg["X-Notice-Class"] = "Consumer-Statutory-Cancellation-Refund-Demand"
    msg.set_content(body_text, charset="utf-8")
    return msg.as_string()


_PDF_UNICODE_REPLACEMENTS: Dict[str, str] = {
    "\u2014": "--",   # em dash
    "\u2015": "--",   # horizontal bar
    "\u2013": "-",    # en dash
    "\u2012": "-",    # figure dash
    "\u2010": "-",    # hyphen
    "\u2011": "-",    # non-breaking hyphen
    "\u2212": "-",    # minus sign
    "\u2018": "'",    # left single curly quote
    "\u2019": "'",    # right single curly quote
    "\u201a": "'",    # single low-9 quote
    "\u201b": "'",    # single high-reversed-9 quote
    "\u2032": "'",    # prime
    "\u201c": '"',    # left double curly quote
    "\u201d": '"',    # right double curly quote
    "\u201e": '"',    # double low-9 quote
    "\u201f": '"',    # double high-reversed-9 quote
    "\u2033": '"',    # double prime
    "\u00ab": '"',    # left guillemet
    "\u00bb": '"',    # right guillemet
    "\u300c": '"',    # CJK corner bracket open
    "\u300d": '"',    # CJK corner bracket close
    "\u300e": '"',    # CJK white corner bracket open
    "\u300f": '"',    # CJK white corner bracket close
    "\u3001": ", ",   # ideographic comma
    "\u3002": ". ",   # ideographic full stop
    "\u3000": " ",    # ideographic space
    "\u30fc": "-",    # katakana prolonged sound mark
    "\u2026": "...",  # ellipsis
    "\u2022": "*",    # bullet
    "\u25e6": "-",    # white bullet
    "\u2023": ">",    # triangular bullet
    "\u00a0": " ",    # NBSP
    "\u202f": " ",    # narrow NBSP
    "\u2002": " ",    # en space
    "\u2003": " ",    # em space
    "\u2009": " ",    # thin space
    "\u200b": "",     # zero-width space
    "\u200c": "",     # ZWNJ
    "\u200d": "",     # ZWJ
    "\ufeff": "",     # BOM
    "\u2122": "(TM)", # trademark
    "\u20ac": "EUR ", # euro
    "\u2192": "->",   # right arrow
    "\u2190": "<-",   # left arrow
    "\u2194": "<->",  # left-right arrow
    "\u2264": "<=",   # less-or-equal
    "\u2265": ">=",   # greater-or-equal
    "\u2260": "!=",   # not-equal
    "\u2248": "~",    # approx
    # Special Latin-Extended letters not decomposed by NFKD
    "\u0141": "L", "\u0142": "l",
    "\u0110": "D", "\u0111": "d",
    "\u0126": "H", "\u0127": "h",
    "\u0131": "i",
    "\u0152": "OE", "\u0153": "oe",
    "\u1e9e": "SS",
    "\u0166": "T", "\u0167": "t",
    "\u014a": "N", "\u014b": "n",
    # Cyrillic transliteration
    "\u0410": "A", "\u0430": "a", "\u0411": "B", "\u0431": "b",
    "\u0412": "V", "\u0432": "v", "\u0413": "G", "\u0433": "g",
    "\u0414": "D", "\u0434": "d", "\u0415": "E", "\u0435": "e",
    "\u0401": "Yo", "\u0451": "yo", "\u0416": "Zh", "\u0436": "zh",
    "\u0417": "Z", "\u0437": "z", "\u0418": "I", "\u0438": "i",
    "\u0419": "Y", "\u0439": "y", "\u041a": "K", "\u043a": "k",
    "\u041b": "L", "\u043b": "l", "\u041c": "M", "\u043c": "m",
    "\u041d": "N", "\u043d": "n", "\u041e": "O", "\u043e": "o",
    "\u041f": "P", "\u043f": "p", "\u0420": "R", "\u0440": "r",
    "\u0421": "S", "\u0441": "s", "\u0422": "T", "\u0442": "t",
    "\u0423": "U", "\u0443": "u", "\u0424": "F", "\u0444": "f",
    "\u0425": "Kh", "\u0445": "kh", "\u0426": "Ts", "\u0446": "ts",
    "\u0427": "Ch", "\u0447": "ch", "\u0428": "Sh", "\u0448": "sh",
    "\u0429": "Shch", "\u0449": "shch", "\u042a": "", "\u044a": "",
    "\u042b": "Y", "\u044b": "y", "\u042c": "", "\u044c": "",
    "\u042d": "E", "\u044d": "e", "\u042e": "Yu", "\u044e": "yu",
    "\u042f": "Ya", "\u044f": "ya", "\u0404": "Ye", "\u0454": "ye",
    "\u0406": "I", "\u0456": "i", "\u0407": "Yi", "\u0457": "yi",
    # Greek transliteration
    "\u0391": "A", "\u03b1": "a", "\u0392": "B", "\u03b2": "b",
    "\u0393": "G", "\u03b3": "g", "\u0394": "D", "\u03b4": "d",
    "\u0395": "E", "\u03b5": "e", "\u0396": "Z", "\u03b6": "z",
    "\u0397": "E", "\u03b7": "e", "\u0398": "Th", "\u03b8": "th",
    "\u0399": "I", "\u03b9": "i", "\u039a": "K", "\u03ba": "k",
    "\u039b": "L", "\u03bb": "l", "\u039c": "M", "\u03bc": "m",
    "\u039d": "N", "\u03bd": "n", "\u039e": "X", "\u03be": "x",
    "\u039f": "O", "\u03bf": "o", "\u03a0": "P", "\u03c0": "p",
    "\u03a1": "R", "\u03c1": "r", "\u03a3": "S", "\u03c3": "s", "\u03c2": "s",
    "\u03a4": "T", "\u03c4": "t", "\u03a5": "Y", "\u03c5": "y",
    "\u03a6": "Ph", "\u03c6": "ph", "\u03a7": "Ch", "\u03c7": "ch",
    "\u03a8": "Ps", "\u03c8": "ps", "\u03a9": "O", "\u03c9": "o",
}


def _transliterate_non_latin_char(ch: str) -> str:
    """Best-effort transliteration for characters outside Latin-1 so PDF output never prints '?'."""
    mapped = _PDF_UNICODE_REPLACEMENTS.get(ch)
    if mapped is not None:
        return mapped
    # Decompose accented Latin-Extended and fullwidth ASCII/punctuation via NFKD
    decomposed = unicodedata.normalize("NFKD", ch)
    kept: List[str] = []
    for c in decomposed:
        if unicodedata.combining(c):
            continue
        m2 = _PDF_UNICODE_REPLACEMENTS.get(c)
        if m2 is not None:
            kept.append(m2)
            continue
        code = ord(c)
        if (32 <= code <= 126) or (160 <= code <= 255):
            kept.append(c)
    if kept:
        return "".join(kept)
    # Hiragana / Katakana syllable romanization via Unicode character name
    uname = unicodedata.name(ch, "")
    if uname.startswith(("HIRAGANA LETTER ", "KATAKANA LETTER ")):
        tok = uname.split()[-1].lower()
        if tok.isascii() and tok.isalpha():
            return tok
    cat = unicodedata.category(ch)
    if cat.startswith("Z"):
        return " "
    return ""


def _normalize_pdf_text(text: str) -> str:
    """Normalize Unicode punctuation and non-Latin scripts into clean WinAnsi/Latin-1 text (zero '?' corruption)."""
    out: List[str] = []
    for ch in str(text or ""):
        if ch in ("\n", "\r"):
            out.append(ch)
            continue
        if ch == "\t":
            out.append("    ")
            continue
        mapped = _PDF_UNICODE_REPLACEMENTS.get(ch)
        if mapped is not None:
            out.append(mapped)
            continue
        code = ord(ch)
        if (32 <= code <= 126) or (160 <= code <= 255):
            out.append(ch)
        elif code > 255:
            out.append(_transliterate_non_latin_char(ch))
    return "".join(out)


def _pdf_escape_text(text: str) -> str:
    normalized = _normalize_pdf_text(text)
    latin1_safe = normalized.encode("latin-1", errors="ignore").decode("latin-1")
    return latin1_safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_minimal_pdf_bytes(*, title: str, body_text: str) -> bytes:
    """Pure stdlib valid PDF 1.4 generator for formal statutory demand letters (zero third-party deps)."""
    clean_title = _normalize_pdf_text(title)
    clean_body = _normalize_pdf_text(body_text)
    wrapped: List[str] = []
    for raw_line in (f"{clean_title}\n" + "=" * 72 + "\n\n" + clean_body).splitlines():
        line = raw_line.rstrip()
        if not line:
            wrapped.append("")
            continue
        while len(line) > 84:
            split_at = line.rfind(" ", 0, 84)
            if split_at <= 20:
                split_at = 84
            wrapped.append(line[:split_at])
            line = line[split_at:].lstrip()
        wrapped.append(line)

    lines_per_page = 48
    pages = [wrapped[i : i + lines_per_page] for i in range(0, max(1, len(wrapped)), lines_per_page)]

    objects: List[bytes] = []
    # 1: Catalog, 2: Pages, 3: Font (WinAnsiEncoding aligns 0xA0-0xFF glyphs like section sign)
    page_obj_ids: List[int] = []
    content_obj_ids: List[int] = []
    next_id = 4
    for _ in pages:
        page_obj_ids.append(next_id)
        content_obj_ids.append(next_id + 1)
        next_id += 2

    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    kids = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects.append(f"2 0 obj\n<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>\nendobj\n".encode("ascii"))
    objects.append(
        b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>\nendobj\n"
    )

    for p_idx, page_lines in enumerate(pages):
        pid = page_obj_ids[p_idx]
        cid = content_obj_ids[p_idx]
        stream_cmds = ["BT", "/F1 10 Tf", "50 752 Td", "14 TL"]
        for l_idx, ln in enumerate(page_lines):
            esc = _pdf_escape_text(ln)
            if l_idx == 0:
                stream_cmds.append(f"({esc}) Tj")
            else:
                stream_cmds.append(f"T* ({esc}) Tj")
        stream_cmds.append("ET")
        stream_bytes = ("\n".join(stream_cmds) + "\n").encode("latin-1", errors="ignore")
        objects.append(
            f"{pid} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {cid} 0 R >>\nendobj\n".encode("ascii")
        )
        objects.append(
            f"{cid} 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"endstream\nendobj\n"
        )

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: List[int] = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


def dispatch_statutory_letter_email(
    *,
    to_email: str,
    subject: str,
    body_text: str,
    reply_to: str = "",
    dry_run: bool = False,
    vault_path: Path = DEFAULT_VAULT_DB,
) -> Dict[str, Any]:
    """Dispatch a verified paid statutory cancellation/refund notice via verified DKIM Resend (`notices@fastmesh.dev`), falling back to AgentMail only if unavailable."""
    ok_email, clean_to_or_err = validate_recipient_email(to_email)
    if not ok_email:
        return {"ok": False, "dispatched": False, "error": clean_to_or_err}
    clean_to = clean_to_or_err
    clean_reply_to = reply_to.strip() if (reply_to and validate_recipient_email(reply_to)[0]) else ""

    creds = _load_mail_creds(vault_path=vault_path)
    rs_key = creds["resend_key"]
    rs_from = creds.get("resend_from") or RESEND_DEFAULT_FROM
    am_key = creds["agentmail_key"]
    inbox = creds["agentmail_inbox"]

    if dry_run:
        return {
            "ok": True,
            "dispatched": False,
            "dry_run": True,
            "provider": "resend" if rs_key else ("agentmail" if am_key else "eml_pdf_export"),
            "from": rs_from if rs_key else (inbox or RESEND_DEFAULT_FROM_ADDR),
            "inbox_id": inbox,
            "to": clean_to,
            "reply_to": clean_reply_to,
            "subject": subject,
        }

    errors: List[str] = []

    # Primary: Verified DKIM Resend (`notices@fastmesh.dev`) with consumer Reply-To
    if rs_key:
        try:
            payload: Dict[str, Any] = {
                "from": rs_from,
                "to": [clean_to],
                "subject": subject[:200],
                "text": body_text,
            }
            if clean_reply_to:
                payload["reply_to"] = clean_reply_to
            rec = fetch_json_with_receipt(
                RESEND_API_URL,
                method="POST",
                headers={
                    "Authorization": f"Bearer {rs_key}",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                json_body=payload,
                timeout_s=20,
            )
            resp = rec["json"] if isinstance(rec["json"], dict) else {}
            return {
                "ok": True,
                "dispatched": True,
                "provider": "resend",
                "from": RESEND_DEFAULT_FROM_ADDR,
                "to": clean_to,
                "reply_to": clean_reply_to,
                "message_id": str(resp.get("id") or ""),
                "http_status": int(rec["http_status"]),
                "raw_http_sha256": rec["raw_http_sha256"],
                "sent_at_utc": _utc_now(),
            }
        except Exception as exc:
            errors.append(f"resend:{str(exc)[:140]}")

    # Fallback: AgentMail only if Resend is unavailable or errors out
    if am_key:
        active_inbox = inbox
        if not active_inbox:
            try:
                irec = fetch_json_with_receipt(
                    f"{AGENTMAIL_API_BASE}/inboxes",
                    headers={"Authorization": f"Bearer {am_key}", "Accept": "application/json"},
                    timeout_s=15,
                )
                ibs = (irec["json"] or {}).get("inboxes") or []
                if ibs and isinstance(ibs[0], dict):
                    active_inbox = str(ibs[0].get("inbox_id") or "")
            except Exception as exc:
                errors.append(f"agentmail_inboxes:{str(exc)[:100]}")

        if active_inbox:
            send_url = f"{AGENTMAIL_API_BASE}/inboxes/{urllib.parse.quote(active_inbox, safe='')}/messages/send"
            send_body: Dict[str, Any] = {
                "to": [clean_to],
                "subject": subject[:200],
                "text": body_text,
            }
            if clean_reply_to:
                send_body["reply_to"] = [clean_reply_to]
            try:
                rec = fetch_json_with_receipt(
                    send_url,
                    method="POST",
                    headers={
                        "Authorization": f"Bearer {am_key}",
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                    },
                    json_body=send_body,
                    timeout_s=20,
                )
                resp = rec["json"] if isinstance(rec["json"], dict) else {}
                msg_id = str(resp.get("message_id") or resp.get("id") or "")
                return {
                    "ok": True,
                    "dispatched": True,
                    "provider": "agentmail",
                    "from": active_inbox,
                    "inbox_id": active_inbox,
                    "to": clean_to,
                    "reply_to": clean_reply_to,
                    "message_id": msg_id,
                    "http_status": int(rec["http_status"]),
                    "raw_http_sha256": rec["raw_http_sha256"],
                    "sent_at_utc": _utc_now(),
                }
            except Exception as exc:
                errors.append(f"agentmail_send:{str(exc)[:140]}")

    return {
        "ok": False,
        "dispatched": False,
        "provider": None,
        "to": clean_to,
        "error": "; ".join(errors) or "no_email_dispatch_credentials_configured",
    }


__all__ = [
    "AI_GLOW_STYLES",
    "build_minimal_pdf_bytes",
    "build_rfc5322_eml",
    "dispatch_statutory_letter_email",
    "generate_ai_image_remix",
    "generate_ai_image_via_treg_flux",
    "generate_ai_text",
    "inspect_ai_and_mail_capabilities",
    "validate_recipient_email",
]
