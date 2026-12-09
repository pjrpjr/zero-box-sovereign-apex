#!/usr/bin/env python3
"""Species #1: AI Glow Studio (`ai-glow-remix`) — Cinema Portrait Studio & 3D LUT Creator.

Pure consumer photo app:
  - Generates real AI cinema portrait styles (`POST /api/species/ai-glow/remix`) with
    honest fallback (`ai_generated: true/false`) when upstream capacity is busy.
  - Protects unpaid previews with downscaled, visibly watermarked output while caching the
    clean HD render in a bounded preview cache for instant unlock delivery via
    `get_ai_glow_hd_download` (`POST /api/species/ai-glow/download`).
  - Differentiates paid tiers ($9 -> 15 HD renders, $19 -> 50 HD renders, $49 -> 200 HD renders)
    and resets daily free previews per 24h UTC window.
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import io
import math
from pathlib import Path
import re
import secrets
import sqlite3
import struct
import threading
import time
from typing import Any, Dict, Mapping, Optional, Tuple

from ..ai_provider_client import (
    AI_GLOW_STYLES,
    generate_ai_image_remix,
    inspect_ai_and_mail_capabilities,
)
from ..creem_usdc_rail import DEFAULT_ROAS_DB, verify_unlock_token
from .shared_ui import render_app_shell

FREE_AI_PREVIEWS_PER_DAY = 2
FREE_AI_PREVIEWS_PER_SESSION = FREE_AI_PREVIEWS_PER_DAY
PAID_TIER_RENDER_QUOTAS: Dict[int, int] = {
    4: 3,
    9: 15,
    19: 50,
    49: 200,
}
PAID_AI_REMIX_CAP_PER_ORDER = PAID_TIER_RENDER_QUOTAS[9]

GLOW_PREVIEW_CACHE_DIRNAME = "glow_previews"
GLOW_PREVIEW_CACHE_MAX_FILES = 40
PREVIEW_MAX_WIDTH = 480
PREVIEW_JPEG_QUALITY = 65
PREVIEW_WATERMARK_TEXT = "GLOW STUDIO PREVIEW \u00b7 UNLOCK HD"

_HEX_PREVIEW_ID_RE = re.compile(r"^[0-9a-f]{8,64}$")

_AI_GLOW_JOBS: Dict[str, Dict[str, Any]] = {}
_AI_GLOW_JOBS_LOCK = threading.Lock()
_AI_GLOW_JOBS_MAX = 120
_AI_GLOW_JOBS_TTL_SEC = 600.0


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _utc_day() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _tier_render_quota(tier_usd: int) -> int:
    tier = int(tier_usd or 4)
    if tier in PAID_TIER_RENDER_QUOTAS:
        return PAID_TIER_RENDER_QUOTAS[tier]
    if tier >= 49:
        return PAID_TIER_RENDER_QUOTAS[49]
    if tier >= 19:
        return PAID_TIER_RENDER_QUOTAS[19]
    if tier >= 9:
        return PAID_TIER_RENDER_QUOTAS[9]
    return PAID_TIER_RENDER_QUOTAS[4]


def _init_glow_audit_db(db_path: Path) -> sqlite3.Connection:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_glow_renders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id TEXT NOT NULL,
            session_key TEXT NOT NULL,
            style_id TEXT NOT NULL,
            paid INTEGER NOT NULL,
            ai_generated INTEGER NOT NULL,
            provider TEXT NOT NULL,
            model TEXT NOT NULL,
            bytes_len INTEGER NOT NULL,
            created_at_utc TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_ai_glow_renders_sess_day "
        "ON ai_glow_renders (paid, session_key, created_at_utc)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_ai_glow_renders_order "
        "ON ai_glow_renders (order_id)"
    )
    conn.commit()
    return conn


def _count_paid_renders(db_path: Path, order_id: str) -> int:
    if not order_id:
        return 0
    conn = _init_glow_audit_db(db_path)
    try:
        row = conn.execute(
            "SELECT COUNT(*) FROM ai_glow_renders WHERE order_id = ? AND ai_generated = 1",
            (order_id,),
        ).fetchone()
        return int(row[0]) if row else 0
    finally:
        conn.close()


def _strip_data_url(raw_b64: str, fallback_mime: str = "image/png") -> Tuple[str, str]:
    s = str(raw_b64 or "").strip()
    if s.startswith("data:") and ";base64," in s:
        header, payload = s.split(";base64,", 1)
        mime = header[5:].strip() or fallback_mime
        return payload.strip(), mime
    return s, fallback_mime


def _detect_mime_and_ext(raw_bytes: bytes, fallback_mime: str = "image/png") -> Tuple[str, str]:
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", ".jpg"
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", ".png"
    if len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        return "image/webp", ".webp"
    low = str(fallback_mime or "").strip().lower()
    if "jpeg" in low or "jpg" in low:
        return "image/jpeg", ".jpg"
    if "webp" in low:
        return "image/webp", ".webp"
    return "image/png", ".png"


def _sniff_image_dimensions(raw_bytes: bytes) -> Tuple[int, int]:
    """Best-effort pure-Python width/height sniff for PNG/JPEG, clamped to preview width."""
    w, h = 480, 640
    try:
        if len(raw_bytes) >= 24 and raw_bytes.startswith(b"\x89PNG\r\n\x1a\n") and raw_bytes[12:16] == b"IHDR":
            pw, ph = struct.unpack(">II", raw_bytes[16:24])
            if 16 <= pw <= 16384 and 16 <= ph <= 16384:
                w, h = int(pw), int(ph)
        elif len(raw_bytes) >= 4 and raw_bytes[:2] == b"\xff\xd8":
            pos = 2
            n = len(raw_bytes)
            while pos + 4 <= n:
                if raw_bytes[pos] != 0xFF:
                    pos += 1
                    continue
                while pos < n and raw_bytes[pos] == 0xFF:
                    pos += 1
                if pos >= n:
                    break
                marker = raw_bytes[pos]
                pos += 1
                if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
                    continue
                if pos + 2 > n:
                    break
                seg_len = struct.unpack(">H", raw_bytes[pos : pos + 2])[0]
                if seg_len < 2 or pos + seg_len > n:
                    break
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    if seg_len >= 7:
                        jh, jw = struct.unpack(">HH", raw_bytes[pos + 3 : pos + 7])
                        if 16 <= jw <= 16384 and 16 <= jh <= 16384:
                            w, h = int(jw), int(jh)
                    break
                pos += seg_len
    except Exception:
        pass

    if w > PREVIEW_MAX_WIDTH:
        h = max(1, int(round(h * (float(PREVIEW_MAX_WIDTH) / float(w)))))
        w = PREVIEW_MAX_WIDTH
    return w, h


def _save_hd_preview_cache(hd_bytes: bytes, hd_mime: str, *, db_path: Path) -> str:
    """Save clean HD bytes into bounded preview cache (pruned to newest 40 files)."""
    cache_dir = Path(db_path).parent / GLOW_PREVIEW_CACHE_DIRNAME
    cache_dir.mkdir(parents=True, exist_ok=True)
    preview_id = secrets.token_hex(12)
    _, ext = _detect_mime_and_ext(hd_bytes, fallback_mime=hd_mime)
    target = cache_dir / f"{preview_id}{ext}"
    target.write_bytes(hd_bytes)

    try:
        entries = []
        for p in cache_dir.iterdir():
            if p.is_file() and not p.is_symlink():
                try:
                    st = p.stat()
                    entries.append((st.st_mtime_ns, p.name, p))
                except OSError:
                    continue
        if len(entries) > GLOW_PREVIEW_CACHE_MAX_FILES:
            entries.sort(key=lambda item: (item[0], item[1]), reverse=True)
            for _, _, old_path in entries[GLOW_PREVIEW_CACHE_MAX_FILES:]:
                if old_path != target:
                    try:
                        old_path.unlink(missing_ok=True)
                    except OSError:
                        pass
    except OSError:
        pass
    return preview_id


def _load_pil_font(image_font_mod: Any, font_size: int) -> Any:
    for font_path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    ):
        try:
            if Path(font_path).is_file():
                return image_font_mod.truetype(font_path, font_size)
        except Exception:
            continue
    try:
        return image_font_mod.load_default(size=font_size)
    except TypeError:
        return image_font_mod.load_default()


def _build_watermarked_preview(hd_bytes: bytes, hd_mime: str) -> Tuple[str, str, str, int]:
    """Return (preview_b64, preview_mime, preview_data_url, preview_bytes_len).

    Uses Pillow to downscale (<=480px wide) and burn a visible diagonal tiled watermark
    into JPEG quality 65 bytes when available; otherwise returns a watermarked SVG data URI
    so saving the preview image never yields a clean raw HD photo.
    """
    try:
        from PIL import Image, ImageDraw, ImageFont  # type: ignore[import-not-found]
    except ImportError:
        Image = None  # type: ignore[assignment]
        ImageDraw = None  # type: ignore[assignment]
        ImageFont = None  # type: ignore[assignment]

    if Image is not None and ImageDraw is not None and ImageFont is not None:
        try:
            with Image.open(io.BytesIO(hd_bytes)) as src_im:
                im = src_im.convert("RGBA")
                w, h = im.size
                if w > PREVIEW_MAX_WIDTH:
                    new_h = max(1, int(round(h * (float(PREVIEW_MAX_WIDTH) / float(w)))))
                    resample_cls = getattr(Image, "Resampling", Image)
                    resample = getattr(resample_cls, "LANCZOS", getattr(Image, "BICUBIC", 3))
                    im = im.resize((PREVIEW_MAX_WIDTH, new_h), resample)
                    w, h = im.size

                diag = int(math.ceil(math.hypot(w, h))) + 160
                overlay = Image.new("RGBA", (diag, diag), (0, 0, 0, 0))
                draw = ImageDraw.Draw(overlay)
                font_size = max(13, int(round(w * 0.04)))
                font = _load_pil_font(ImageFont, font_size)
                if hasattr(draw, "textbbox"):
                    bbox = draw.textbbox((0, 0), PREVIEW_WATERMARK_TEXT, font=font)
                    tw = max(120, int(bbox[2] - bbox[0]))
                    th = max(16, int(bbox[3] - bbox[1]))
                else:
                    tw, th = 220, 20

                step_x = tw + 44
                step_y = max(th * 4, 68)
                row_idx = 0
                for y in range(-step_y, diag + step_y, step_y):
                    x_off = (step_x // 2) if (row_idx % 2 == 1) else 0
                    for x in range(-step_x, diag + step_x, step_x):
                        draw.text((x + x_off + 1, y + 1), PREVIEW_WATERMARK_TEXT, font=font, fill=(0, 0, 0, 96))
                        draw.text((x + x_off, y), PREVIEW_WATERMARK_TEXT, font=font, fill=(255, 255, 255, 136))
                    row_idx += 1

                resample_cls = getattr(Image, "Resampling", Image)
                rot_res = getattr(resample_cls, "BICUBIC", getattr(Image, "BICUBIC", 3))
                rotated = overlay.rotate(30, resample=rot_res, expand=False)
                left = (rotated.width - w) // 2
                top = (rotated.height - h) // 2
                wm_crop = rotated.crop((left, top, left + w, top + h))

                composited = Image.alpha_composite(im, wm_crop).convert("RGB")
                buf = io.BytesIO()
                composited.save(buf, format="JPEG", quality=PREVIEW_JPEG_QUALITY, optimize=True)
                out_bytes = buf.getvalue()
                out_b64 = base64.b64encode(out_bytes).decode("ascii")
                out_mime = "image/jpeg"
                return out_b64, out_mime, f"data:{out_mime};base64,{out_b64}", len(out_bytes)
        except Exception:
            pass

    # Fallback when Pillow is absent or input bytes cannot be decoded by Pillow:
    # Wrap preview in a watermarked SVG data URI so right-click saving never yields a clean raw HD JPEG.
    w, h = _sniff_image_dimensions(hd_bytes)
    safe_mime, _ = _detect_mime_and_ext(hd_bytes, fallback_mime=hd_mime)
    hd_b64 = base64.b64encode(hd_bytes).decode("ascii")
    svg_markup = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
        "<defs>"
        '<pattern id="glowWm" width="320" height="108" patternUnits="userSpaceOnUse" patternTransform="rotate(-30)">'
        '<text x="11" y="56" font-family="system-ui,-apple-system,Segoe UI,sans-serif" '
        'font-size="14" font-weight="700" letter-spacing="1" fill="rgba(0,0,0,0.38)">'
        f"{PREVIEW_WATERMARK_TEXT}</text>"
        '<text x="10" y="55" font-family="system-ui,-apple-system,Segoe UI,sans-serif" '
        'font-size="14" font-weight="700" letter-spacing="1" fill="rgba(255,255,255,0.52)">'
        f"{PREVIEW_WATERMARK_TEXT}</text>"
        "</pattern>"
        "</defs>"
        f'<image href="data:{safe_mime};base64,{hd_b64}" width="{w}" height="{h}" preserveAspectRatio="xMidYMid meet"/>'
        f'<rect x="0" y="0" width="{w}" height="{h}" fill="url(#glowWm)"/>'
        "</svg>"
    )
    svg_bytes = svg_markup.encode("utf-8")
    svg_b64 = base64.b64encode(svg_bytes).decode("ascii")
    svg_mime = "image/svg+xml"
    return svg_b64, svg_mime, f"data:{svg_mime};base64,{svg_b64}", len(svg_bytes)


def get_ai_glow_hd_download(
    preview_id: str,
    unlock_token: str,
    *,
    db_path: Path = DEFAULT_ROAS_DB,
) -> Dict[str, Any]:
    """Deliver clean watermark-free HD portrait from cache after verified paid unlock."""
    db_path = Path(db_path)
    tok = str(unlock_token or "").strip()
    ver = verify_unlock_token(tok, slug="ai-glow-remix", db_path=db_path) if tok else {"valid": False, "reason": "missing_unlock_token"}
    if not ver.get("valid"):
        return {
            "ok": False,
            "http_status": 402,
            "error": f"payment_required:{ver.get('reason') or 'invalid_unlock_token'}",
            "checkout_endpoint": "/api/species/checkout",
            "price_usd": 9,
        }

    clean_id = str(preview_id or "").strip().lower()
    if not _HEX_PREVIEW_ID_RE.fullmatch(clean_id):
        return {
            "ok": False,
            "http_status": 404,
            "error": "invalid_preview_id",
        }

    cache_dir = (db_path.parent / GLOW_PREVIEW_CACHE_DIRNAME).resolve()
    found_path: Optional[Path] = None
    found_mime = "image/png"
    for ext, mime in ((".jpg", "image/jpeg"), (".png", "image/png"), (".webp", "image/webp")):
        cand = cache_dir / f"{clean_id}{ext}"
        try:
            resolved = cand.resolve()
        except OSError:
            continue
        if resolved.parent == cache_dir and resolved.is_file() and not cand.is_symlink():
            found_path = resolved
            found_mime = mime
            break

    if found_path is None:
        return {
            "ok": False,
            "http_status": 404,
            "error": "preview_not_found",
        }

    try:
        raw_bytes = found_path.read_bytes()
    except OSError:
        return {
            "ok": False,
            "http_status": 404,
            "error": "preview_unreadable",
        }

    b64 = base64.b64encode(raw_bytes).decode("ascii")
    tier_usd = int(ver.get("tier_usd") or 9)
    tier_cap = _tier_render_quota(tier_usd)
    used = _count_paid_renders(db_path, str(ver.get("order_id") or ""))
    return {
        "ok": True,
        "http_status": 200,
        "preview_id": clean_id,
        "mime_type": found_mime,
        "image_base64": b64,
        "image_data_url": f"data:{found_mime};base64,{b64}",
        "bytes_len": len(raw_bytes),
        "paid_hd_unlocked": True,
        "watermark_applied": False,
        "tier_usd": tier_usd,
        "renders_remaining": max(0, tier_cap - used),
        "renders_cap": tier_cap,
    }


def execute_ai_glow_remix_request(
    payload: Mapping[str, Any],
    *,
    db_path: Path = DEFAULT_ROAS_DB,
    session_key: str = "anon",
    ai_generator: Any = None,
) -> Dict[str, Any]:
    """Process `POST /api/species/ai-glow/remix` with watermark protection, tier quotas, and honest fallback."""
    db_path = Path(db_path)
    style_id = str(payload.get("style_id") or "tokyo").strip().lower()
    if style_id not in AI_GLOW_STYLES:
        style_id = "tokyo"
    custom_prompt = str(payload.get("custom_prompt") or "").strip()[:300]
    image_b64 = str(payload.get("image_base64") or "").strip()
    image_mime = str(payload.get("image_mime") or "image/jpeg").strip()
    aspect_ratio = str(payload.get("aspect_ratio") or "3:4").strip()
    unlock_token = str(payload.get("unlock_token") or "").strip()

    ver = verify_unlock_token(unlock_token, slug="ai-glow-remix", db_path=db_path) if unlock_token else {"valid": False}
    is_paid = bool(ver.get("valid"))
    order_id = str(ver.get("order_id") or "") if is_paid else ""
    tier_usd = int(ver.get("tier_usd") or 9) if is_paid else 0
    paid_cap = _tier_render_quota(tier_usd) if is_paid else 0
    clean_sess = str(session_key or "anon").strip()[:64]
    today_utc = _utc_day()

    used = 0
    conn = _init_glow_audit_db(db_path)
    try:
        if is_paid:
            used = int(
                conn.execute(
                    "SELECT COUNT(*) FROM ai_glow_renders WHERE order_id = ? AND ai_generated = 1",
                    (order_id,),
                ).fetchone()[0]
            )
            if used >= paid_cap:
                return {
                    "ok": False,
                    "http_status": 429,
                    "ai_generated": False,
                    "paid_hd_unlocked": True,
                    "tier_usd": tier_usd,
                    "renders_remaining": 0,
                    "renders_cap": paid_cap,
                    "error": f"order_ai_quota_reached:{paid_cap}",
                }
        else:
            # Daily 24h free quota keyed by (session_key, YYYY-MM-DD) instead of permanent IP lockout.
            used = int(
                conn.execute(
                    """
                    SELECT COUNT(*) FROM ai_glow_renders
                    WHERE paid = 0 AND session_key = ? AND ai_generated = 1
                      AND substr(created_at_utc, 1, 10) = ?
                    """,
                    (clean_sess, today_utc),
                ).fetchone()[0]
            )
            if used >= FREE_AI_PREVIEWS_PER_DAY:
                return {
                    "ok": False,
                    "http_status": 402,
                    "ai_generated": False,
                    "error": "free_ai_preview_limit_reached",
                    "checkout_endpoint": "/api/species/checkout",
                    "price_usd": 9,
                    "window_utc_day": today_utc,
                }
    finally:
        conn.close()

    gen_fn = ai_generator or generate_ai_image_remix
    res = gen_fn(
        style_id=style_id,
        custom_prompt=custom_prompt,
        image_b64=image_b64,
        image_mime=image_mime,
        aspect_ratio=aspect_ratio,
        allow_treg=True,
    )

    raw_b64, res_mime = _strip_data_url(
        str(res.get("image_base64") or ""),
        fallback_mime=str(res.get("mime_type") or "image/png"),
    )
    hd_bytes = b""
    if bool(res.get("ok") and res.get("ai_generated")) and raw_b64:
        try:
            hd_bytes = base64.b64decode(raw_b64)
        except Exception:
            hd_bytes = b""

    ai_ok = bool(res.get("ok") and res.get("ai_generated") and len(hd_bytes) > 0)
    conn = _init_glow_audit_db(db_path)
    try:
        conn.execute(
            """
            INSERT INTO ai_glow_renders (
                order_id, session_key, style_id, paid, ai_generated, provider, model, bytes_len, created_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                order_id,
                clean_sess,
                style_id,
                1 if is_paid else 0,
                1 if ai_ok else 0,
                str(res.get("provider") or "none")[:80],
                str(res.get("model") or "none")[:80],
                len(hd_bytes) if ai_ok else int(res.get("bytes_len") or 0),
                _utc_now(),
            ),
        )
        conn.commit()
    finally:
        conn.close()

    if ai_ok:
        hd_mime, _ = _detect_mime_and_ext(hd_bytes, fallback_mime=res_mime)
        used_after = used + 1
        if is_paid:
            hd_b64 = base64.b64encode(hd_bytes).decode("ascii")
            return {
                "ok": True,
                "http_status": 200,
                "ai_generated": True,
                "paid_hd_unlocked": True,
                "watermark_applied": False,
                "tier_usd": tier_usd,
                "renders_remaining": max(0, paid_cap - used_after),
                "renders_cap": paid_cap,
                "mode": res.get("mode") or ("img2img_ai" if image_b64 else "text2img_ai"),
                "style_id": style_id,
                "style_name": res.get("style_name") or AI_GLOW_STYLES[style_id]["name"],
                "mime_type": hd_mime,
                "image_data_url": f"data:{hd_mime};base64,{hd_b64}",
                "image_base64": hd_b64,
                "bytes_len": len(hd_bytes),
            }

        # Free preview: save clean HD render to bounded cache and return visibly watermarked preview only.
        preview_id = _save_hd_preview_cache(hd_bytes, hd_mime, db_path=db_path)
        prev_b64, prev_mime, prev_data_url, prev_len = _build_watermarked_preview(hd_bytes, hd_mime)
        return {
            "ok": True,
            "http_status": 200,
            "ai_generated": True,
            "paid_hd_unlocked": False,
            "watermark_applied": True,
            "preview_id": preview_id,
            "mode": res.get("mode") or ("img2img_ai" if image_b64 else "text2img_ai"),
            "style_id": style_id,
            "style_name": res.get("style_name") or AI_GLOW_STYLES[style_id]["name"],
            "mime_type": prev_mime,
            "image_data_url": prev_data_url,
            "image_base64": prev_b64,
            "bytes_len": prev_len,
            "free_previews_remaining": max(0, FREE_AI_PREVIEWS_PER_DAY - used_after),
        }

    # Honest fallback: clearly distinguish instant color grading from AI portraits.
    return {
        "ok": False,
        "http_status": 503,
        "ai_generated": False,
        "fallback_mode": "client_lut_studio",
        "honest_notice": (
            "Our AI portrait studio is briefly at peak demand. "
            "You can fine-tune the Instant Color Studio controls below or retry in a moment."
        ),
        "style_id": style_id,
        "error": str(res.get("error") or "upstream_ai_unavailable"),
    }


def _prune_ai_glow_jobs_locked(now_ts: float) -> None:
    expired = [
        jid
        for jid, rec in _AI_GLOW_JOBS.items()
        if (now_ts - float(rec.get("created_ts") or 0.0)) > _AI_GLOW_JOBS_TTL_SEC
    ]
    for jid in expired:
        _AI_GLOW_JOBS.pop(jid, None)
    if len(_AI_GLOW_JOBS) > _AI_GLOW_JOBS_MAX:
        ordered = sorted(
            _AI_GLOW_JOBS.items(),
            key=lambda kv: float(kv[1].get("created_ts") or 0.0),
        )
        for jid, _ in ordered[: len(_AI_GLOW_JOBS) - _AI_GLOW_JOBS_MAX]:
            _AI_GLOW_JOBS.pop(jid, None)


def start_ai_glow_remix_job(
    payload: Mapping[str, Any],
    *,
    db_path: Path = DEFAULT_ROAS_DB,
    session_key: str = "anon",
    ai_generator: Any = None,
) -> Dict[str, Any]:
    """Start async AI portrait render so upstream proxy timeouts never drop slow (>10s) renders."""
    db_path = Path(db_path)
    unlock_token = str(payload.get("unlock_token") or "").strip()
    ver = verify_unlock_token(unlock_token, slug="ai-glow-remix", db_path=db_path) if unlock_token else {"valid": False}
    is_paid = bool(ver.get("valid"))
    order_id = str(ver.get("order_id") or "") if is_paid else ""
    tier_usd = int(ver.get("tier_usd") or 9) if is_paid else 0
    paid_cap = _tier_render_quota(tier_usd) if is_paid else 0
    clean_sess = str(session_key or "anon").strip()[:64]
    today_utc = _utc_day()

    conn = _init_glow_audit_db(db_path)
    try:
        if is_paid:
            used = int(
                conn.execute(
                    "SELECT COUNT(*) FROM ai_glow_renders WHERE order_id = ? AND ai_generated = 1",
                    (order_id,),
                ).fetchone()[0]
            )
            if used >= paid_cap:
                return {
                    "ok": False,
                    "http_status": 429,
                    "ai_generated": False,
                    "paid_hd_unlocked": True,
                    "tier_usd": tier_usd,
                    "renders_remaining": 0,
                    "renders_cap": paid_cap,
                    "error": f"order_ai_quota_reached:{paid_cap}",
                }
        else:
            used = int(
                conn.execute(
                    """
                    SELECT COUNT(*) FROM ai_glow_renders
                    WHERE paid = 0 AND session_key = ? AND ai_generated = 1
                      AND substr(created_at_utc, 1, 10) = ?
                    """,
                    (clean_sess, today_utc),
                ).fetchone()[0]
            )
            if used >= FREE_AI_PREVIEWS_PER_DAY:
                return {
                    "ok": False,
                    "http_status": 402,
                    "ai_generated": False,
                    "error": "free_ai_preview_limit_reached",
                    "checkout_endpoint": "/api/species/checkout",
                    "price_usd": 9,
                    "window_utc_day": today_utc,
                }
    finally:
        conn.close()

    job_id = secrets.token_hex(12)
    payload_copy = dict(payload)
    payload_copy.pop("async_mode", None)
    now_ts = time.time()
    with _AI_GLOW_JOBS_LOCK:
        _prune_ai_glow_jobs_locked(now_ts)
        _AI_GLOW_JOBS[job_id] = {
            "status": "pending",
            "created_ts": now_ts,
            "session_key": clean_sess,
            "result": None,
        }

    def _worker() -> None:
        try:
            res = execute_ai_glow_remix_request(
                payload_copy,
                db_path=db_path,
                session_key=clean_sess,
                ai_generator=ai_generator,
            )
            with _AI_GLOW_JOBS_LOCK:
                rec = _AI_GLOW_JOBS.get(job_id)
                if rec is not None:
                    rec["status"] = "done"
                    rec["result"] = res
                    rec["finished_ts"] = time.time()
        except Exception as exc:
            with _AI_GLOW_JOBS_LOCK:
                rec = _AI_GLOW_JOBS.get(job_id)
                if rec is not None:
                    rec["status"] = "done"
                    rec["result"] = {
                        "ok": False,
                        "http_status": 503,
                        "ai_generated": False,
                        "fallback_mode": "client_lut_studio",
                        "honest_notice": "AI portrait queue is briefly busy. Please try again in a moment.",
                        "error": f"async_worker_error:{type(exc).__name__}",
                    }
                    rec["finished_ts"] = time.time()

    t = threading.Thread(target=_worker, name=f"ai-glow-job-{job_id[:8]}", daemon=True)
    t.start()
    return {
        "ok": True,
        "http_status": 202,
        "async": True,
        "status": "pending",
        "job_id": job_id,
    }


def get_ai_glow_remix_job(job_id: str, *, session_key: str = "") -> Dict[str, Any]:
    """Poll status/result of an async AI portrait render job (`GET /api/species/ai-glow/job`)."""
    clean_id = str(job_id or "").strip().lower()
    if not _HEX_PREVIEW_ID_RE.fullmatch(clean_id):
        return {"ok": False, "http_status": 404, "error": "invalid_job_id"}
    now_ts = time.time()
    with _AI_GLOW_JOBS_LOCK:
        _prune_ai_glow_jobs_locked(now_ts)
        rec = _AI_GLOW_JOBS.get(clean_id)
        if not rec:
            return {"ok": False, "http_status": 404, "error": "job_not_found"}
        if session_key and rec.get("session_key") and rec["session_key"] != str(session_key).strip()[:64]:
            return {"ok": False, "http_status": 404, "error": "job_not_found"}
        if rec.get("status") != "done" or not isinstance(rec.get("result"), dict):
            return {
                "ok": True,
                "http_status": 202,
                "async": True,
                "status": "pending",
                "job_id": clean_id,
            }
        out = dict(rec["result"])
        out["job_id"] = clean_id
        out["status"] = "done"
        return out


def render_ai_glow_remix(live_bundle: Mapping[str, Any] | None = None, *, lang: str = "en") -> str:
    _ = live_bundle  # Reserved for shared species renderer interface
    caps = inspect_ai_and_mail_capabilities()
    ai_ready = bool(caps.get("gemini_text_ready") or caps.get("treg_image_and_tiktok_ready"))
    ai_status_label = (
        "AI Cinema Portrait Studio Ready · 2 Free Daily Previews"
        if ai_ready
        else "Instant Color Grading Studio Ready"
    )

    extra_head = (
        "<style>"
        ".glow-stage{position:relative;width:100%;aspect-ratio:3/4;max-height:430px;background:radial-gradient(circle at 30% 20%,#262B3A,#10110F 72%);"
        "border-radius:12px;overflow:hidden;user-select:none;-webkit-user-select:none;touch-action:pan-y;cursor:ew-resize}"
        ".glow-layer{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block}"
        ".glow-after-clip{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;will-change:clip-path}"
        ".glow-divider{position:absolute;top:0;bottom:0;width:2px;background:rgba(255,255,255,.92);box-shadow:0 0 12px rgba(0,0,0,.55);"
        "transform:translateX(-1px);pointer-events:none;z-index:4}"
        ".glow-knob{position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);width:34px;height:34px;border-radius:999px;"
        "background:#fff;color:#10110F;font-weight:800;font-size:14px;display:flex;align-items:center;justify-content:center;"
        "box-shadow:0 4px 14px rgba(0,0,0,.35)}"
        ".glow-tag{position:absolute;top:10px;z-index:5;padding:4px 9px;border-radius:999px;font-size:11px;font-weight:700;"
        "letter-spacing:.03em;background:rgba(16,17,15,.68);color:#fff;backdrop-filter:blur(6px);pointer-events:none}"
        ".glow-tag-l{left:10px}.glow-tag-r{right:10px}"
        ".glow-busy{position:absolute;inset:0;z-index:8;background:rgba(16,17,15,.74);backdrop-filter:blur(4px);"
        "display:none;flex-direction:column;align-items:center;justify-content:center;gap:12px;color:#fff;text-align:center;padding:20px}"
        ".glow-spinner{width:38px;height:38px;border:3px solid rgba(255,255,255,.26);border-top-color:#34D399;border-radius:50%;"
        "animation:glowSpin .85s linear infinite}"
        "@keyframes glowSpin{to{transform:rotate(360deg)}}"
        ".btn:disabled{opacity:.58;cursor:not-allowed}"
        ".glow-unlocked-card{border:1.5px solid var(--acc);background:#F2FBF6;border-radius:12px;padding:14px;margin-top:14px}"
        ".glow-upsell-bar{display:none;margin-top:10px;padding:12px;border-radius:10px;background:#F2FBF6;border:1px solid #B7E4CA}"
        ".glow-demo-btn{background:#E7F6EE;color:#0B613C;border:1.5px solid var(--acc);font-weight:700}"
        ".glow-demo-btn:hover{background:#D5F0E2;border-color:var(--acc2);color:#084C2E}"
        ".glow-lut-card{margin:10px 0 12px;padding:12px;border-radius:11px;background:#F8FAF8;border:1px solid #CFE7D9}"
        ".glow-lut-free-btn{background:#FFFFFF;color:#10110F;border:1.5px solid #10110F;font-weight:700}"
        ".glow-lut-free-btn:hover{background:#F1F5F2;border-color:var(--acc);color:#0B613C}"
        ".glow-lut-upsell{margin-top:10px;padding:11px 12px;border-radius:10px;background:#10110F;color:#FBFBF8;border:1.5px solid #10110F;transition:box-shadow .2s,border-color .2s}"
        ".glow-lut-upsell.pulse{box-shadow:0 0 0 3px rgba(16,185,129,.45);border-color:#10B981}"
        ".glow-upsell-cta{background:#10B981;color:#052E16;font-weight:800;letter-spacing:-.01em}"
        ".glow-upsell-cta:hover{background:#34D399;color:#052E16}"
        "</style>"
    )

    body_html = (
        "<div class='grid2'>"
        "<div class='panel'>"
        "<div style='display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:10px'>"
        "<strong>Before &amp; After Portrait Studio</strong>"
        "<div style='display:flex;gap:8px;flex-wrap:wrap;align-items:center'>"
        "<label class='btn sm' style='cursor:pointer'>Upload Selfie &rarr; Free AI Portrait<input id='glow-file' type='file' accept='image/*' style='display:none'></label>"
        "<button type='button' id='btn-demo-portrait-ai' class='btn sec sm glow-demo-btn js-glow-gen-btn' data-idle='1-Tap Live AI Demo (No Selfie Needed)' onclick='window.__tryDemoPortraitAi()'>1-Tap Live AI Demo (No Selfie Needed)</button>"
        "</div></div>"
        f"<div id='ai-mode-badge' class='surf' style='margin-bottom:10px;font-size:12px'><strong>Studio Status:</strong> {ai_status_label}. "
        "Drag the divider below to compare Before &amp; After, or tap <strong>Try Live AI on Sample Portrait</strong> with no upload needed.</div>"
        "<div id='glow-stage' class='glow-stage' aria-label='Interactive Before and After Portrait Comparison'>"
        "<canvas id='before-canvas' width='720' height='960' class='glow-layer'></canvas>"
        "<div id='glow-after-clip' class='glow-after-clip' style='clip-path:inset(0 32% 0 0)'>"
        "<canvas id='glow-canvas' width='720' height='960' class='glow-layer'></canvas>"
        "<img id='ai-result-img' alt='AI Cinema Portrait Result' class='glow-layer' style='display:none'>"
        "</div>"
        "<div id='glow-divider' class='glow-divider' style='left:68%'><div class='glow-knob' aria-hidden='true'>&#8596;</div></div>"
        "<span class='glow-tag glow-tag-l' id='glow-after-tag'>After &middot; Cinema Glow</span>"
        "<span class='glow-tag glow-tag-r'>Before</span>"
        "<div id='glow-busy-overlay' class='glow-busy'>"
        "<div class='glow-spinner'></div>"
        "<div id='glow-busy-text' style='font-weight:700;font-size:14px'>Generating your cinema portrait (~5s)...</div>"
        "<div class='mut' style='color:rgba(255,255,255,.78)'>Please keep this tab open &mdash; crafting studio lighting &amp; bokeh</div>"
        "</div>"
        "</div>"
        "<div style='margin-top:10px'>"
        "<label class='fld' for='glow-split'>Before / After Wipe (<span id='split-pct'>68</span>% After)</label>"
        "<input id='glow-split' type='range' min='0' max='100' value='68' oninput='window.__updateWipe(this.value)'>"
        "</div>"
        "<div id='glow-preview-upsell' class='glow-upsell-bar'>"
        "<div style='display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap'>"
        "<div style='font-size:13px'><strong>Your clean HD portrait is saved &amp; ready!</strong> Remove the watermark right now (+ 3 HD renders &amp; free LUT).</div>"
        "<button type='button' class='btn sm' onclick='window.__quickCreemCheckout(4,this)'>Download Clean HD ($4 &middot; Apple Pay / Card)</button>"
        "</div>"
        "<div class='mut' style='margin-top:6px;font-size:12px'>One-time payment &middot; Instant download &middot; "
        "<a href='#' style='color:var(--acc);font-weight:600' onclick='window.__startGlowCheckout(9);return false'>$9 (15 HD + 6 LUTs) / $19 Creator / Base USDC / Restore Key</a></div></div>"
        "<div style='display:flex;gap:8px;flex-wrap:wrap;margin-top:12px'>"
        "<button type='button' id='btn-real-ai-remix' class='btn sm js-glow-gen-btn' data-idle='Generate Cinema Portrait' onclick='window.__runRealAiRemix()'>Generate Cinema Portrait</button>"
        "<button type='button' class='btn sec sm' onclick='window.__toggleCanvasView()'>Instant Color View</button>"
        "<button type='button' id='btn-hd-export' class='btn sec sm' onclick='window.__exportHdOrUnlock()'>Unlock Clean HD ($4)</button>"
        "<button type='button' id='btn-batch-export' class='btn sec sm' onclick='window.__exportAllPresets()'>Export All 6 Looks</button>"
        "<button type='button' id='btn-cube-export' class='btn sec sm' onclick='window.__exportCubeLut()'>Download .CUBE 3D LUT</button>"
        "</div>"
        "<div id='glow-msg' class='mut' style='margin-top:8px'></div>"
        "<div style='display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:12px;padding-top:10px;border-top:1px solid var(--bd)'>"
        "<span class='mut' style='font-weight:700'>Share your look:</span>"
        "<button type='button' class='btn sec sm' onclick='window.__shareGlow(\"x\")'>Share on X</button>"
        "<button type='button' class='btn sec sm' onclick='window.__shareGlow(\"tg\")'>Share on Telegram</button>"
        "<button type='button' class='btn sec sm' onclick='window.__shareGlow(\"copy\")'>Copy Invite Link</button>"
        "</div>"
        "<div id='glow-share-status' class='mut' style='margin-top:4px'></div>"
        "</div>"
        "<div class='panel'>"
        "<h3>1. Pick Your Cinema Portrait Style</h3>"
        "<div class='grid3' id='preset-grid' style='margin-bottom:10px'></div>"
        "<div id='glow-free-lut-card' class='glow-lut-card'>"
        "<div style='display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:8px'>"
        "<strong style='font-size:13px'>Instant Free 3D LUT Sample</strong>"
        "<span class='ok-badge' style='font-size:11px'>17&times;17&times;17 .CUBE &middot; Free</span>"
        "</div>"
        "<button type='button' id='btn-free-portra-lut' class='btn sec full glow-lut-free-btn' onclick='window.__downloadFreePortraCubeLut()'>Download Free Portra 400 .CUBE LUT (CapCut / Premiere)</button>"
        "<div id='free-lut-status' class='mut' style='margin-top:6px;font-size:12px'></div>"
        "<div id='glow-lut-upsell' class='glow-lut-upsell'>"
        "<div style='font-size:13px;line-height:1.4'>Loved the look? Download clean watermark-free HD portraits starting at $4 one-time (or $9 for all 6 Cinema .CUBE LUTs + 15 HD renders)</div>"
        "<button type='button' id='btn-lut-upsell-9' class='btn full glow-upsell-cta' style='margin-top:8px' onclick='window.__quickCreemCheckout(4,this)'>Unlock Clean HD Portraits &mdash; $4 One-Time (Card / Apple Pay)</button>"
        "<div style='margin-top:6px;font-size:11px;text-align:center;color:rgba(251,251,248,.76)'>Instant browser unlock &middot; No renewal &middot; "
        "<a href='#' style='color:#6EE7B7;font-weight:600' onclick='window.__startGlowCheckout(9);return false'>$9 All-6 LUT Pack / $19 Creator / Base USDC</a></div>"
        "</div></div>"
        "<label class='fld' for='ai-custom-prompt'>Optional Lighting Note</label>"
        "<input id='ai-custom-prompt' placeholder='e.g. rain reflections, soft golden bokeh, magazine studio light'>"
        "<button type='button' id='btn-real-ai-remix-main' class='btn full js-glow-gen-btn' data-idle='Generate Cinema Portrait Now' style='margin-top:10px' onclick='window.__runRealAiRemix()'>Generate Cinema Portrait Now</button>"
        "<h3 style='margin-top:18px'>2. Instant Color Studio Sliders</h3>"
        "<label class='fld' for='sl-glow'>Halation Glow Bloom (<span id='v-glow'>45</span>%)</label>"
        "<input id='sl-glow' type='range' min='0' max='100' value='45' oninput='window.__renderGlow()'>"
        "<label class='fld' for='sl-warm'>Warmth / Skin Tone (<span id='v-warm'>18</span>)</label>"
        "<input id='sl-warm' type='range' min='-50' max='60' value='18' oninput='window.__renderGlow()'>"
        "<label class='fld' for='sl-con'>Cinematic Contrast (<span id='v-con'>16</span>)</label>"
        "<input id='sl-con' type='range' min='-30' max='60' value='16' oninput='window.__renderGlow()'>"
        "<label class='fld' for='sl-vig'>Studio Vignette (<span id='v-vig'>28</span>%)</label>"
        "<input id='sl-vig' type='range' min='0' max='80' value='28' oninput='window.__renderGlow()'>"
        "<label class='fld' for='sl-grain'>35mm Film Grain (<span id='v-grain'>12</span>%)</label>"
        "<input id='sl-grain' type='range' min='0' max='50' value='12' oninput='window.__renderGlow()'>"
        "<div id='glow-lock-box' class='lock-box'>"
        "<strong>Instant HD Portrait Unlock ($4 One-Time) Includes:</strong>"
        "<ul class='mut' style='margin:6px 0 10px;padding-left:18px'>"
        "<li>Instant watermark-free download of your current portrait + 3 clean HD AI portrait renders</li>"
        "<li>Need more? Pick $9 (15 HD renders + all 6 Cinema <code>.CUBE</code> LUTs) or $19 Creator (50 renders + batch 6-look export)</li>"
        "</ul>"
        "<button type='button' class='btn full' onclick='window.__quickCreemCheckout(4,this)'>Download Clean HD Portrait &mdash; $4 One-Time (Apple Pay / Card)</button>"
        "<div class='mut' style='margin-top:6px;font-size:12px;text-align:center'>No account needed &middot; 14-day refund &middot; "
        "<a href='#' style='color:var(--acc);font-weight:600' onclick='window.__startGlowCheckout(9);return false'>$9 All-6 LUTs / $19 Creator / Base USDC / Restore Key</a></div>"
        "</div>"
        "<div id='glow-unlocked-box' class='glow-unlocked-card' style='display:none'>"
        "<div style='display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap'>"
        "<strong id='glow-unlocked-title'>HD Photo Pack Active</strong>"
        "<span class='ok-badge'><span id='glow-renders-remaining'>15</span> HD renders left</span>"
        "</div>"
        "<p class='mut' style='margin:6px 0 8px'>Watermarks are removed. Save your pass token below to restore access on another device:</p>"
        "<div style='display:flex;gap:8px;align-items:center;flex-wrap:wrap'>"
        "<code id='glow-unlock-token-display' style='flex:1;min-width:160px'></code>"
        "<button type='button' class='btn sec sm' onclick='window.__copyUnlockToken()'>Copy Token</button>"
        "</div>"
        "<div id='glow-copy-tok-msg' class='mut' style='margin-top:6px'></div>"
        "</div>"
        "</div>"
        "</div>"
    )

    app_script = r"""(function(){
const STATE_KEY='zb_glow_state_v1';
const SHOWCASE_URL='/app/creatives/ai-glow-remix_ad_v1.png';
const PRESETS=[
  {id:'tokyo',name:'Tokyo Neon',glow:58,warm:-8,con:24,vig:34,grain:14,r:1.08,g:0.96,b:1.18,lift:[12,4,22]},
  {id:'golden',name:'Golden Silk',glow:52,warm:34,con:14,vig:24,grain:10,r:1.14,g:1.04,b:0.86,lift:[16,10,0]},
  {id:'portra',name:'Portra 400',glow:28,warm:16,con:10,vig:18,grain:22,r:1.06,g:1.03,b:0.95,lift:[10,8,6]},
  {id:'cyber',name:'Teal & Orange',glow:44,warm:22,con:32,vig:38,grain:12,r:1.16,g:0.98,b:1.06,lift:[0,16,22]},
  {id:'noir',name:'Velvet Noir',glow:48,warm:0,con:42,vig:50,grain:26,r:1.0,g:1.0,b:1.0,lift:[6,6,6],mono:true},
  {id:'seoul',name:'Seoul Glass',glow:66,warm:6,con:8,vig:14,grain:6,r:1.04,g:1.05,b:1.09,lift:[18,16,20]}
];
let activePreset=PRESETS[0];
let srcCanvas=document.createElement('canvas');
let hasUserPhoto=false;
let uploadedThumbDataUrl='';
let unlocked=false;
let unlockedTier=0;
let unlockedToken='';
let rendersRemaining=null;
let lastAiDataUrl='';
let lastAiMime='image/png';
let lastAiPaidClean=false;
let lastPreviewId='';
let fetchedHdPreviewId='';
let fetchingHdPreviewId='';
let isGenerating=false;
let progressTimers=[];
const hookEmitted=new Set();

function tierQuota(tier){
  const t=Number(tier)||4;
  if(t>=49)return 200;
  if(t>=19)return 50;
  if(t>=9)return 15;
  return 3;
}
function tierLabel(tier){
  const t=Number(tier)||4;
  if(t>=49)return 'Studio Collector ($49)';
  if(t>=19)return 'Creator 6-Style Pack ($19)';
  if(t>=9)return 'HD Photo + 6-LUT Pack ($9)';
  return 'Instant HD Unlock ($4)';
}
function emitHookOnce(key,styleId){
  if(hookEmitted.has(key))return;
  hookEmitted.add(key);
  if(typeof window.__postSpeciesEvent==='function'){
    window.__postSpeciesEvent('hook_complete','ai_glow_preview',styleId);
  }
}
function makeThumbDataUrl(canvas){
  try{
    if(!canvas||!canvas.width||!canvas.height)return '';
    const maxDim=400;
    const sc=Math.min(1,maxDim/Math.max(canvas.width,canvas.height));
    const tc=document.createElement('canvas');
    tc.width=Math.max(120,Math.round(canvas.width*sc));
    tc.height=Math.max(120,Math.round(canvas.height*sc));
    tc.getContext('2d').drawImage(canvas,0,0,tc.width,tc.height);
    return tc.toDataURL('image/jpeg',0.72);
  }catch(_){return '';}
}
function loadGlowState(){
  try{
    const raw=sessionStorage.getItem(STATE_KEY);
    return raw?JSON.parse(raw):null;
  }catch(_){return null;}
}
function saveGlowState(){
  const promptEl=document.getElementById('ai-custom-prompt');
  const state={
    preview_id:lastPreviewId||'',
    style_id:activePreset.id,
    custom_prompt:promptEl?(promptEl.value||'').trim().slice(0,300):'',
    thumb_data_url:hasUserPhoto?(uploadedThumbDataUrl||makeThumbDataUrl(srcCanvas)):'',
    is_user_photo:!!hasUserPhoto,
    saved_at:Date.now()
  };
  try{
    sessionStorage.setItem(STATE_KEY,JSON.stringify(state));
  }catch(_){
    try{
      state.thumb_data_url='';
      sessionStorage.setItem(STATE_KEY,JSON.stringify(state));
    }catch(__){}
  }
}
function updateUnlockUi(){
  const lockBox=document.getElementById('glow-lock-box');
  const unBox=document.getElementById('glow-unlocked-box');
  const upsell=document.getElementById('glow-preview-upsell');
  const lutUpsell=document.getElementById('glow-lut-upsell');
  const titleEl=document.getElementById('glow-unlocked-title');
  const remEl=document.getElementById('glow-renders-remaining');
  const tokEl=document.getElementById('glow-unlock-token-display');
  const hdBtn=document.getElementById('btn-hd-export');
  if(unlocked){
    if(lockBox)lockBox.style.display='none';
    if(unBox)unBox.style.display='block';
    if(upsell)upsell.style.display='none';
    if(lutUpsell)lutUpsell.style.display='none';
    if(titleEl)titleEl.textContent=tierLabel(unlockedTier)+' Active';
    if(remEl)remEl.textContent=String(rendersRemaining===null?tierQuota(unlockedTier):rendersRemaining);
    if(tokEl)tokEl.textContent=unlockedToken||'';
    if(hdBtn)hdBtn.textContent='Download Clean HD Portrait';
  }else{
    if(lockBox)lockBox.style.display='block';
    if(unBox)unBox.style.display='none';
    if(lutUpsell)lutUpsell.style.display='block';
    if(hdBtn)hdBtn.textContent='Unlock Clean HD ($4)';
  }
}
function setGeneratingUi(busy){
  isGenerating=!!busy;
  const btns=document.querySelectorAll('.js-glow-gen-btn');
  btns.forEach(function(b){
    b.disabled=isGenerating;
    b.textContent=isGenerating?'Generating (~5s)...':(b.getAttribute('data-idle')||'Generate Cinema Portrait');
  });
  const ov=document.getElementById('glow-busy-overlay');
  const txt=document.getElementById('glow-busy-text');
  progressTimers.forEach(function(t){clearTimeout(t);});
  progressTimers=[];
  if(ov)ov.style.display=isGenerating?'flex':'none';
  if(isGenerating){
    if(txt)txt.textContent='Generating your cinema portrait (~5s)...';
    progressTimers.push(setTimeout(function(){
      if(isGenerating&&txt)txt.textContent='Sculpting studio lighting & bokeh...';
    },3200));
    progressTimers.push(setTimeout(function(){
      if(isGenerating&&txt)txt.textContent='Finalizing HD portrait details...';
    },7500));
  }
}
window.__updateWipe=function(val){
  const pct=Math.max(0,Math.min(100,Number(val)));
  const rightInset=(100-pct).toFixed(2);
  const clip=document.getElementById('glow-after-clip');
  const div=document.getElementById('glow-divider');
  const lbl=document.getElementById('split-pct');
  const rng=document.getElementById('glow-split');
  if(clip){
    clip.style.clipPath='inset(0 '+rightInset+'% 0 0)';
    clip.style.webkitClipPath='inset(0 '+rightInset+'% 0 0)';
  }
  if(div)div.style.left=pct.toFixed(2)+'%';
  if(lbl)lbl.textContent=String(Math.round(pct));
  if(rng&&Math.round(Number(rng.value))!==Math.round(pct))rng.value=String(Math.round(pct));
};
function syncStageAspect(w,h){
  const st=document.getElementById('glow-stage');
  if(!st||!w||!h)return;
  const ratio=Math.max(0.55,Math.min(1.45,w/h));
  st.style.aspectRatio=ratio.toFixed(3);
}
function drawBeforeCanvas(){
  const bc=document.getElementById('before-canvas');
  if(!bc||!srcCanvas.width||!srcCanvas.height)return;
  bc.width=srcCanvas.width;
  bc.height=srcCanvas.height;
  const ctx=bc.getContext('2d');
  ctx.save();
  if(!hasUserPhoto){
    ctx.filter='saturate(0.38) contrast(0.88) brightness(0.92)';
  }else{
    ctx.filter='none';
  }
  ctx.drawImage(srcCanvas,0,0,bc.width,bc.height);
  ctx.restore();
}
function drawEditorialFallback(){
  const w=720,h=960;
  srcCanvas.width=w;srcCanvas.height=h;
  const c=srcCanvas.getContext('2d');
  const bg=c.createLinearGradient(0,0,w,h);
  bg.addColorStop(0,'#0E1528');
  bg.addColorStop(0.45,'#2C1F3E');
  bg.addColorStop(1,'#C46D4E');
  c.fillStyle=bg;c.fillRect(0,0,w,h);
  for(let i=0;i<16;i++){
    const bx=(i*113+60)%w,by=(i*157+40)%h,br=26+(i%5)*22;
    const g=c.createRadialGradient(bx,by,2,bx,by,br);
    g.addColorStop(0,i%2===0?'rgba(56,189,248,0.22)':'rgba(251,191,36,0.24)');
    g.addColorStop(1,'rgba(0,0,0,0)');
    c.fillStyle=g;c.beginPath();c.arc(bx,by,br,0,Math.PI*2);c.fill();
  }
  const rim=c.createRadialGradient(w*0.5,h*0.36,36,w*0.5,h*0.38,290);
  rim.addColorStop(0,'rgba(255,228,196,0.68)');
  rim.addColorStop(0.55,'rgba(232,121,249,0.22)');
  rim.addColorStop(1,'rgba(0,0,0,0)');
  c.fillStyle=rim;c.fillRect(0,0,w,h);
  c.fillStyle='rgba(16,18,28,0.86)';
  c.beginPath();c.ellipse(w*0.5,h*0.92,235,210,0,Math.PI,0);c.fill();
  c.beginPath();c.ellipse(w*0.5,h*0.37,108,142,0,0,Math.PI*2);c.fill();
  const key=c.createLinearGradient(w*0.36,h*0.24,w*0.64,h*0.52);
  key.addColorStop(0,'rgba(255,220,185,0.45)');
  key.addColorStop(0.5,'rgba(56,189,248,0.12)');
  key.addColorStop(1,'rgba(0,0,0,0)');
  c.fillStyle=key;
  c.beginPath();c.ellipse(w*0.48,h*0.37,104,138,0,0,Math.PI*2);c.fill();
  syncStageAspect(w,h);
  drawBeforeCanvas();
  if(!lastAiDataUrl)window.__toggleCanvasView();
  window.__renderGlow();
}
function loadImageIntoSource(srcUrl,userFlag,onFail,onReady){
  const im=new Image();
  if(/^https?:|^\//.test(srcUrl))im.crossOrigin='anonymous';
  im.onload=function(){
    if(!im.naturalWidth||!im.naturalHeight){if(onFail)onFail();return;}
    const scale=Math.min(1,1080/Math.max(im.naturalWidth,im.naturalHeight));
    srcCanvas.width=Math.max(240,Math.round(im.naturalWidth*scale));
    srcCanvas.height=Math.max(240,Math.round(im.naturalHeight*scale));
    srcCanvas.getContext('2d').drawImage(im,0,0,srcCanvas.width,srcCanvas.height);
    hasUserPhoto=!!userFlag;
    if(hasUserPhoto){
      uploadedThumbDataUrl=makeThumbDataUrl(srcCanvas);
      saveGlowState();
    }
    syncStageAspect(srcCanvas.width,srcCanvas.height);
    drawBeforeCanvas();
    if(!lastAiDataUrl)window.__toggleCanvasView();
    window.__renderGlow();
    if(typeof onReady==='function')onReady();
  };
  im.onerror=function(){if(onFail)onFail();};
  im.src=srcUrl;
}
function buildPresetButtons(){
  const g=document.getElementById('preset-grid');
  if(!g)return;
  g.innerHTML=PRESETS.map(function(p){
    return '<button type="button" class="btn '+(p.id===activePreset.id?'':'sec ')+'sm" onclick="window.__pickPreset(\''+p.id+'\')">'+p.name+'</button>';
  }).join('');
}
function applyPresetSliders(preset){
  document.getElementById('sl-glow').value=preset.glow;
  document.getElementById('sl-warm').value=preset.warm;
  document.getElementById('sl-con').value=preset.con;
  document.getElementById('sl-vig').value=preset.vig;
  document.getElementById('sl-grain').value=preset.grain;
}
window.__pickPreset=function(id){
  const found=PRESETS.find(function(p){return p.id===id;});
  if(!found)return;
  activePreset=found;
  applyPresetSliders(found);
  buildPresetButtons();
  saveGlowState();
  window.__toggleCanvasView();
  window.__renderGlow();
  emitHookOnce('preset:'+found.id,found.id);
};
window.__toggleCanvasView=function(){
  const cv=document.getElementById('glow-canvas');
  const img=document.getElementById('ai-result-img');
  const tag=document.getElementById('glow-after-tag');
  if(cv)cv.style.display='block';
  if(img)img.style.display='none';
  if(tag)tag.textContent='After \u00b7 '+activePreset.name;
};
function showAiResultInStage(dataUrl,isCleanHd){
  const cv=document.getElementById('glow-canvas');
  const img=document.getElementById('ai-result-img');
  const tag=document.getElementById('glow-after-tag');
  const upsell=document.getElementById('glow-preview-upsell');
  if(img){
    img.src=dataUrl;
    img.style.display='block';
    img.oncontextmenu=function(){return !!unlocked&&!!isCleanHd;};
  }
  if(cv)cv.style.display='none';
  if(tag)tag.textContent=(isCleanHd?'After \u00b7 HD Studio':'After \u00b7 AI Preview');
  if(upsell)upsell.style.display=(!unlocked&&!isCleanHd&&lastPreviewId)?'block':'none';
  const rng=document.getElementById('glow-split');
  const curSplit=rng?Number(rng.value):68;
  window.__updateWipe((curSplit<=10||curSplit>=90)?68:curSplit);
}
window.__loadStudioSample=function(){
  hasUserPhoto=false;
  uploadedThumbDataUrl='';
  lastAiDataUrl='';
  lastAiPaidClean=false;
  loadImageIntoSource(SHOWCASE_URL,false,drawEditorialFallback);
};
function applyGradeToCanvas(targetCanvas,preset,params,withWatermark){
  const w=srcCanvas.width||720,h=srcCanvas.height||960;
  targetCanvas.width=w;targetCanvas.height=h;
  const ctx=targetCanvas.getContext('2d');
  ctx.drawImage(srcCanvas,0,0,w,h);
  try{
    const img=ctx.getImageData(0,0,w,h);
    const d=img.data;
    const conF=(259*(params.con*2.2+255))/(255*(259-params.con*2.2));
    const warm=params.warm*0.9;
    const grain=params.grain*0.65;
    for(let y=0;y<h;y++){
      for(let x=0;x<w;x++){
        const i=(y*w+x)*4;
        let r=d[i],g=d[i+1],b=d[i+2];
        r=conF*(r*preset.r+warm+preset.lift[0]-128)+128;
        g=conF*(g*preset.g+warm*0.25+preset.lift[1]-128)+128;
        b=conF*(b*preset.b-warm*0.85+preset.lift[2]-128)+128;
        if(preset.mono){const lum=0.299*r+0.587*g+0.114*b;r=g=b=lum;}
        if(grain>0){
          const n=(((x*374761393+y*668265263)^(x*y))&255)/255-0.5;
          r+=n*grain;g+=n*grain;b+=n*grain;
        }
        d[i]=Math.max(0,Math.min(255,r));
        d[i+1]=Math.max(0,Math.min(255,g));
        d[i+2]=Math.max(0,Math.min(255,b));
      }
    }
    ctx.putImageData(img,0,0);
  }catch(_){}
  if(params.glow>0){
    ctx.save();
    ctx.globalCompositeOperation='screen';
    ctx.globalAlpha=Math.min(0.62,params.glow/135);
    ctx.filter='blur('+Math.max(4,Math.round(w*0.018))+'px)';
    ctx.drawImage(targetCanvas,0,0);
    ctx.restore();
  }
  if(params.vig>0){
    ctx.save();
    const vg=ctx.createRadialGradient(w/2,h/2,w*0.25,w/2,h/2,w*0.78);
    vg.addColorStop(0,'rgba(0,0,0,0)');
    vg.addColorStop(1,'rgba(0,0,0,'+(params.vig/100)+')');
    ctx.fillStyle=vg;ctx.fillRect(0,0,w,h);
    ctx.restore();
  }
  if(withWatermark){
    ctx.save();
    ctx.translate(w/2,h/2);
    ctx.rotate(-0.48);
    ctx.font='700 '+Math.max(18,Math.round(w*0.04))+'px system-ui,-apple-system,sans-serif';
    ctx.textAlign='center';
    for(let row=-2;row<=2;row++){
      ctx.fillStyle='rgba(0,0,0,0.22)';
      ctx.fillText('GLOW STUDIO PREVIEW \u00b7 UNLOCK HD',1,row*120+1);
      ctx.fillStyle='rgba(255,255,255,0.34)';
      ctx.fillText('GLOW STUDIO PREVIEW \u00b7 UNLOCK HD',0,row*120);
    }
    ctx.restore();
  }
}
function readParams(){
  return{
    glow:Number(document.getElementById('sl-glow').value),
    warm:Number(document.getElementById('sl-warm').value),
    con:Number(document.getElementById('sl-con').value),
    vig:Number(document.getElementById('sl-vig').value),
    grain:Number(document.getElementById('sl-grain').value)
  };
}
window.__renderGlow=function(){
  const p=readParams();
  document.getElementById('v-glow').textContent=p.glow;
  document.getElementById('v-warm').textContent=p.warm;
  document.getElementById('v-con').textContent=p.con;
  document.getElementById('v-vig').textContent=p.vig;
  document.getElementById('v-grain').textContent=p.grain;
  applyGradeToCanvas(document.getElementById('glow-canvas'),activePreset,p,!unlocked);
  const rng=document.getElementById('glow-split');
  window.__updateWipe(rng?rng.value:68);
};
function triggerDownload(url,filename){
  const a=document.createElement('a');
  a.href=url;a.download=filename;
  document.body.appendChild(a);a.click();a.remove();
}
function fileExtForMime(mime){
  const m=String(mime||'').toLowerCase();
  if(m.indexOf('jpeg')>=0||m.indexOf('jpg')>=0)return 'jpg';
  if(m.indexOf('webp')>=0)return 'webp';
  return 'png';
}
window.__beforeCheckoutRedirect=saveGlowState;
window.__startGlowCheckout=function(usd){
  saveGlowState();
  if(typeof window.__openCheckout==='function')window.__openCheckout(usd||9);
};
if(typeof window.__launchCreemCheckout==='function'){
  const origLaunch=window.__launchCreemCheckout;
  window.__launchCreemCheckout=function(){
    saveGlowState();
    return origLaunch.apply(this,arguments);
  };
}
async function fetchCleanHdFromPreview(pid,tok,autoStatus){
  if(!pid||!tok)return false;
  if(fetchingHdPreviewId===pid)return false;
  fetchingHdPreviewId=pid;
  const msg=document.getElementById('glow-msg');
  const badge=document.getElementById('ai-mode-badge');
  if(autoStatus&&msg)msg.textContent='Unlock verified! Loading your watermark-free HD Studio portrait...';
  try{
    const r=await fetch('/api/species/ai-glow/download',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({preview_id:pid,unlock_token:tok})
    });
    const d=await r.json();
    if(r.ok&&d.ok&&d.image_data_url){
      lastAiDataUrl=d.image_data_url;
      lastAiMime=d.mime_type||'image/png';
      lastAiPaidClean=true;
      fetchedHdPreviewId=pid;
      if(typeof d.renders_remaining==='number')rendersRemaining=d.renders_remaining;
      if(typeof d.tier_usd==='number'&&d.tier_usd>0)unlockedTier=d.tier_usd;
      updateUnlockUi();
      showAiResultInStage(lastAiDataUrl,true);
      if(badge)badge.innerHTML='<strong>HD Studio Unlocked:</strong> Watermark removed. Drag the wipe slider to inspect, or click <strong>Download Clean HD Portrait</strong>.';
      if(msg)msg.textContent='Your clean watermark-free HD Studio portrait is ready to download!';
      return true;
    }
    if(autoStatus&&msg){
      msg.textContent='Your HD Studio pass is active! Click Generate Cinema Portrait to create a fresh watermark-free HD photo.';
    }
    return false;
  }catch(_){
    return false;
  }finally{
    if(fetchingHdPreviewId===pid)fetchingHdPreviewId='';
  }
}
function canvasToCleanJpegDataUrl(canvas,maxDim,quality){
  try{
    const cw=(canvas&&canvas.width)||720;
    const ch=(canvas&&canvas.height)||960;
    const scaled=document.createElement('canvas');
    const ratio=Math.min(1,(maxDim||768)/Math.max(cw,ch));
    scaled.width=Math.max(256,Math.round(cw*ratio));
    scaled.height=Math.max(256,Math.round(ch*ratio));
    const sctx=scaled.getContext('2d');
    sctx.fillStyle='#10110F';
    sctx.fillRect(0,0,scaled.width,scaled.height);
    sctx.drawImage(canvas,0,0,scaled.width,scaled.height);
    return scaled.toDataURL('image/jpeg',quality||0.86);
  }catch(_){return '';}
}
async function ensureDemoPortraitOnCanvas(){
  try{
    const resp=await fetch(SHOWCASE_URL,{cache:'force-cache'});
    if(!resp||!resp.ok)throw new Error('demo_fetch_failed');
    const blob=await resp.blob();
    if(!blob||!blob.size)throw new Error('demo_empty_blob');
    if(typeof URL==='undefined'||typeof URL.createObjectURL!=='function'||typeof Image==='undefined'){
      throw new Error('demo_no_img_api');
    }
    const objUrl=URL.createObjectURL(blob);
    try{
      await new Promise(function(resolve,reject){
        const im=new Image();
        im.onload=function(){
          if(!im.naturalWidth||!im.naturalHeight){reject(new Error('demo_zero_dims'));return;}
          const scale=Math.min(1,1080/Math.max(im.naturalWidth,im.naturalHeight));
          srcCanvas.width=Math.max(240,Math.round(im.naturalWidth*scale));
          srcCanvas.height=Math.max(240,Math.round(im.naturalHeight*scale));
          srcCanvas.getContext('2d').drawImage(im,0,0,srcCanvas.width,srcCanvas.height);
          hasUserPhoto=false;
          syncStageAspect(srcCanvas.width,srcCanvas.height);
          drawBeforeCanvas();
          window.__renderGlow();
          resolve();
        };
        im.onerror=function(){reject(new Error('demo_img_error'));};
        im.src=objUrl;
      });
      return true;
    }finally{
      try{URL.revokeObjectURL(objUrl);}catch(_){}
    }
  }catch(_){
    hasUserPhoto=false;
    drawEditorialFallback();
    return false;
  }
}
async function executeAiRemixFlow(isDemo){
  if(isGenerating)return;
  const msg=document.getElementById('glow-msg');
  const badge=document.getElementById('ai-mode-badge');
  const selectedStyle=activePreset.id;
  const selectedStyleName=activePreset.name;
  setGeneratingUi(true);
  if(msg){
    msg.textContent=isDemo
      ?('Loading sample portrait & running live AI ('+selectedStyleName+')...')
      :'Generating your cinema portrait (~5s)...';
  }
  if(typeof window.__trackClick==='function'){
    window.__trackClick(isDemo?'ai_glow_demo_portrait':'ai_glow_cinema_portrait');
  }
  try{
    if(isDemo){
      hasUserPhoto=false;
      uploadedThumbDataUrl='';
      lastPreviewId='';
      lastAiDataUrl='';
      lastAiPaidClean=false;
      await ensureDemoPortraitOnCanvas();
    }
    const dataUrl=canvasToCleanJpegDataUrl(srcCanvas,768,0.86);
    const u=typeof window.__getSpeciesUnlock==='function'?window.__getSpeciesUnlock():null;
    const promptEl=document.getElementById('ai-custom-prompt');
    let r=await fetch('/api/species/ai-glow/remix',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({
        style_id:selectedStyle,
        custom_prompt:(promptEl&&promptEl.value||'').trim(),
        image_base64:dataUrl,
        image_mime:'image/jpeg',
        aspect_ratio:'3:4',
        unlock_token:(u&&u.unlock_token)||unlockedToken||'',
        async_mode:true
      })
    });
    let d=await r.json();
    if(r.status===202&&d&&d.job_id){
      const jid=String(d.job_id);
      for(let poll=0;poll<40;poll++){
        await new Promise(function(res){setTimeout(res,1200);});
        r=await fetch('/api/species/ai-glow/job?job_id='+encodeURIComponent(jid),{cache:'no-store'});
        d=await r.json();
        if(r.status!==202&&(!d||d.status!=='pending'))break;
      }
    }
    if(r.status===402){
      if(msg)msg.textContent='Your 2 free daily previews are used — unlock the $9 HD Photo + 6-LUT Pack for 15 clean HD renders + all 6 .CUBE LUTs (or return tomorrow for fresh free previews).';
      window.__startGlowCheckout(9);
      return;
    }
    if(r.status===429){
      if(typeof d.renders_remaining==='number'){rendersRemaining=d.renders_remaining;updateUnlockUi();}
      if(msg)msg.textContent='You have used all HD renders in this pack. Upgrade to Creator ($19 · 50 renders) or Studio Collector ($49 · 200 renders).';
      window.__startGlowCheckout(unlockedTier<19?19:49);
      return;
    }
    const outUrl=d.image_data_url||(d.image_base64?('data:'+(d.mime_type||'image/png')+';base64,'+d.image_base64):'');
    if(d.ok&&d.ai_generated&&outUrl){
      lastAiDataUrl=outUrl;
      lastAiMime=d.mime_type||'image/png';
      lastAiPaidClean=!!d.paid_hd_unlocked;
      if(d.preview_id){
        lastPreviewId=d.preview_id;
        fetchedHdPreviewId='';
      }
      if(typeof d.renders_remaining==='number'){
        rendersRemaining=d.renders_remaining;
        if(typeof d.tier_usd==='number'&&d.tier_usd>0)unlockedTier=d.tier_usd;
        updateUnlockUi();
      }
      saveGlowState();
      showAiResultInStage(lastAiDataUrl,lastAiPaidClean);
      if(isDemo){
        if(typeof window.__postSpeciesEvent==='function'){
          window.__postSpeciesEvent('hook_complete','ai_glow_demo_portrait',selectedStyle);
        }
      }else{
        emitHookOnce('ai:'+selectedStyle+':'+(d.preview_id||'paid'),selectedStyle);
      }
      if(badge){
        badge.innerHTML=lastAiPaidClean
          ?('<strong>HD Studio Portrait Ready:</strong> '+selectedStyleName+' · Clean watermark-free HD ('+String(rendersRemaining!==null?rendersRemaining:tierQuota(unlockedTier))+' renders left).')
          :('<strong>Free '+(isDemo?'Demo ':'')+'Preview Ready:</strong> '+selectedStyleName+' · Drag the wipe slider to compare Before &amp; After, then unlock HD ($9) for clean portraits + all 6 LUTs.');
      }
      if(msg){
        if(lastAiPaidClean){
          msg.textContent='Clean HD Studio portrait complete! Click Download Clean HD Portrait to save.';
        }else{
          const remTxt=typeof d.free_previews_remaining==='number'?(' · '+d.free_previews_remaining+' free preview'+(d.free_previews_remaining===1?'':'s')+' left today'):'';
          msg.textContent='Preview ready ('+selectedStyleName+remTxt+'). Unlock $9 to download this exact photo without watermarks + all 6 .CUBE LUTs.';
        }
      }
    }else{
      window.__toggleCanvasView();
      if(badge)badge.innerHTML='<strong>Instant Color Studio Active:</strong> AI portrait queue is momentarily busy — showing instant studio color grade below.';
      if(msg)msg.textContent=d.honest_notice||'AI portrait queue is briefly busy. Please try again in a moment.';
    }
  }catch(_){
    window.__toggleCanvasView();
    if(msg)msg.textContent='Connection interrupted — please check your network and try again.';
  }finally{
    setGeneratingUi(false);
  }
}
window.__runRealAiRemix=function(){
  return executeAiRemixFlow(false);
};
window.__tryDemoPortraitAi=function(){
  return executeAiRemixFlow(true);
};
window.__exportHdOrUnlock=async function(){
  if(!unlocked){
    window.__quickCreemCheckout(4,document.getElementById('btn-hd-export'));
    return;
  }
  const msg=document.getElementById('glow-msg');
  if(lastAiDataUrl&&lastAiPaidClean){
    triggerDownload(lastAiDataUrl,'ai-glow-hd-'+activePreset.id+'.'+fileExtForMime(lastAiMime));
    if(msg)msg.textContent='Downloaded clean HD Studio portrait!';
    return;
  }
  if(lastPreviewId&&unlockedToken){
    const ok=await fetchCleanHdFromPreview(lastPreviewId,unlockedToken,true);
    if(ok&&lastAiDataUrl){
      triggerDownload(lastAiDataUrl,'ai-glow-hd-'+activePreset.id+'.'+fileExtForMime(lastAiMime));
      if(msg)msg.textContent='Downloaded clean HD Studio portrait!';
      return;
    }
  }
  const out=document.createElement('canvas');
  applyGradeToCanvas(out,activePreset,readParams(),false);
  triggerDownload(out.toDataURL('image/png'),'ai-glow-hd-studio-'+activePreset.id+'.png');
  if(msg)msg.textContent='Downloaded watermark-free HD Studio image!';
};
window.__exportAllPresets=function(){
  if(!unlocked||unlockedTier<19){
    const msg=document.getElementById('glow-msg');
    if(unlocked&&unlockedTier<19&&msg){
      msg.textContent='All-6 batch export unlocks with the Creator 6-Style Pack ($19 · 50 HD renders + all 6 LUTs).';
    }
    window.__startGlowCheckout(19);
    return;
  }
  const out=document.createElement('canvas');
  PRESETS.forEach(function(pr,idx){
    setTimeout(function(){
      applyGradeToCanvas(out,pr,{glow:pr.glow,warm:pr.warm,con:pr.con,vig:pr.vig,grain:pr.grain},false);
      triggerDownload(out.toDataURL('image/png'),'ai-glow-pack-'+pr.id+'.png');
    },idx*240);
  });
  document.getElementById('glow-msg').textContent='Exporting all 6 HD Studio looks...';
};
function buildCubeLutText(preset,params,titleText){
  const N=17;
  const conVal=Number(params&&params.con!==undefined?params.con:preset.con)||0;
  const warmVal=Number(params&&params.warm!==undefined?params.warm:preset.warm)||0;
  const conF=(259*(conVal*2.2+255))/(255*(259-conVal*2.2));
  const lines=[
    'TITLE "'+(titleText||('AI_Glow_'+preset.id))+'"',
    'LUT_3D_SIZE '+N,
    'DOMAIN_MIN 0.0 0.0 0.0',
    'DOMAIN_MAX 1.0 1.0 1.0'
  ];
  for(let b=0;b<N;b++){
    for(let g=0;g<N;g++){
      for(let r=0;r<N;r++){
        let rv=(r/(N-1))*255,gv=(g/(N-1))*255,bv=(b/(N-1))*255;
        rv=conF*(rv*preset.r+warmVal*0.9+preset.lift[0]-128)+128;
        gv=conF*(gv*preset.g+warmVal*0.22+preset.lift[1]-128)+128;
        bv=conF*(bv*preset.b-warmVal*0.76+preset.lift[2]-128)+128;
        if(preset.mono){const l=0.299*rv+0.587*gv+0.114*bv;rv=gv=bv=l;}
        lines.push(
          (Math.max(0,Math.min(255,rv))/255).toFixed(6)+' '+
          (Math.max(0,Math.min(255,gv))/255).toFixed(6)+' '+
          (Math.max(0,Math.min(255,bv))/255).toFixed(6)
        );
      }
    }
  }
  return lines.join('\n')+'\n';
}
window.__downloadFreePortraCubeLut=function(){
  const portra=PRESETS.find(function(p){return p.id==='portra';})||PRESETS[2]||PRESETS[0];
  const cubeText=buildCubeLutText(portra,{warm:portra.warm,con:portra.con},'AI_Glow_Portra_400_Free');
  const blob=new Blob([cubeText],{type:'text/plain;charset=utf-8'});
  const dlUrl=URL.createObjectURL(blob);
  triggerDownload(dlUrl,'ai-glow-portra-400-free.cube');
  setTimeout(function(){try{URL.revokeObjectURL(dlUrl);}catch(_){}},4000);
  if(typeof window.__postSpeciesEvent==='function'){
    window.__postSpeciesEvent('hook_complete','free_lut_sample','portra');
  }
  const st=document.getElementById('free-lut-status');
  if(st){
    st.style.color='#0B613C';
    st.style.fontWeight='600';
    st.textContent='Downloaded ai-glow-portra-400-free.cube (valid 17x17x17 .CUBE for CapCut, Premiere & DaVinci Resolve)!';
  }
  const msg=document.getElementById('glow-msg');
  if(msg)msg.textContent='Downloaded Free Portra 400 .CUBE 3D LUT! Ready to import into CapCut or Premiere.';
  const upsell=document.getElementById('glow-lut-upsell');
  if(upsell&&!unlocked){upsell.classList.add('pulse');}
};
window.__exportCubeLut=function(){
  if(!unlocked){
    window.__quickCreemCheckout(4,document.getElementById('btn-hd-export'));
    return;
  }
  const p=readParams();
  const cubeText=buildCubeLutText(activePreset,p,'AI_Glow_'+activePreset.id);
  const blob=new Blob([cubeText],{type:'text/plain;charset=utf-8'});
  const dlUrl=URL.createObjectURL(blob);
  triggerDownload(dlUrl,'ai-glow-'+activePreset.id+'.cube');
  setTimeout(function(){try{URL.revokeObjectURL(dlUrl);}catch(_){}},4000);
  const msg=document.getElementById('glow-msg');
  if(msg)msg.textContent='Exported CapCut / Premiere / DaVinci .CUBE 3D LUT!';
};
window.__copyUnlockToken=function(){
  const msg=document.getElementById('glow-copy-tok-msg');
  if(!unlockedToken)return;
  if(navigator.clipboard&&navigator.clipboard.writeText){
    navigator.clipboard.writeText(unlockedToken).then(function(){
      if(msg)msg.textContent='Copied your HD Studio pass token.';
    }).catch(function(){
      if(msg)msg.textContent='Select and copy the token above.';
    });
  }else if(msg){
    msg.textContent='Select and copy the token above.';
  }
};
window.__shareGlow=function(channel){
  const msg='Transformed my portrait with '+activePreset.name+' cinema lighting on AI Glow Studio — try your own selfie free:';
  if(typeof window.__shareViral==='function'){
    window.__shareViral(channel,msg,'glow-share-status');
  }
};
window.__onSpeciesUnlocked=async function(rec){
  const r=rec||(typeof window.__getSpeciesUnlock==='function'?window.__getSpeciesUnlock():null)||{};
  unlocked=true;
  unlockedTier=Number(r.tier_usd)||9;
  unlockedToken=String(r.unlock_token||'');
  if(rendersRemaining===null)rendersRemaining=tierQuota(unlockedTier);
  updateUnlockUi();
  window.__renderGlow();
  const saved=loadGlowState();
  const pid=lastPreviewId||(saved&&saved.preview_id)||'';
  if(pid&&unlockedToken&&pid!==fetchedHdPreviewId){
    lastPreviewId=pid;
    await fetchCleanHdFromPreview(pid,unlockedToken,true);
  }
};
(function bindStageWipe(){
  const stage=document.getElementById('glow-stage');
  if(!stage)return;
  let dragging=false;
  function moveFromClientX(clientX){
    const rect=stage.getBoundingClientRect();
    if(!rect.width)return;
    const pct=((clientX-rect.left)/rect.width)*100;
    window.__updateWipe(pct);
  }
  stage.addEventListener('pointerdown',function(ev){
    if(isGenerating)return;
    dragging=true;
    if(stage.setPointerCapture)try{stage.setPointerCapture(ev.pointerId);}catch(_){}
    moveFromClientX(ev.clientX);
  });
  stage.addEventListener('pointermove',function(ev){
    if(!dragging)return;
    moveFromClientX(ev.clientX);
  });
  function stopDrag(){dragging=false;}
  stage.addEventListener('pointerup',stopDrag);
  stage.addEventListener('pointercancel',stopDrag);
})();
document.getElementById('glow-file').addEventListener('change',function(ev){
  const f=ev.target.files&&ev.target.files[0];
  if(!f)return;
  const rd=new FileReader();
  rd.onload=function(e){
    lastPreviewId='';
    lastAiDataUrl='';
    lastAiPaidClean=false;
    loadImageIntoSource(e.target.result,true,drawEditorialFallback,function(){
      if(!isGenerating&&typeof window.__runRealAiRemix==='function'){
        window.__runRealAiRemix();
      }
    });
  };
  rd.readAsDataURL(f);
});
const promptInput=document.getElementById('ai-custom-prompt');
if(promptInput){
  promptInput.addEventListener('input',function(){saveGlowState();});
}
window.addEventListener('pagehide',function(){saveGlowState();});
(function initStudio(){
  const saved=loadGlowState();
  if(saved){
    if(saved.style_id){
      const match=PRESETS.find(function(p){return p.id===saved.style_id;});
      if(match){activePreset=match;applyPresetSliders(match);}
    }
    if(saved.custom_prompt&&promptInput)promptInput.value=saved.custom_prompt;
    if(saved.preview_id)lastPreviewId=saved.preview_id;
  }
  buildPresetButtons();
  window.__updateWipe(68);
  if(saved&&saved.thumb_data_url){
    uploadedThumbDataUrl=saved.thumb_data_url;
    loadImageIntoSource(saved.thumb_data_url,!!saved.is_user_photo,function(){
      loadImageIntoSource(SHOWCASE_URL,false,drawEditorialFallback);
    });
  }else{
    loadImageIntoSource(SHOWCASE_URL,false,drawEditorialFallback);
  }
})();
})();"""

    return render_app_shell(
        slug="ai-glow-remix",
        title="AI Glow Studio — Cinema Portrait Lighting & 3D LUTs",
        badge="AI Cinema Portrait Studio · Instant Before & After",
        headline="Turn Any Selfie Into a Cinema-Grade Studio Portrait",
        lead=(
            "Upload a selfie or try live AI on our sample portrait in 1 tap (no upload needed), "
            "compare Before & After with a live wipe slider, and download a free Portra 400 .CUBE 3D LUT for CapCut or Premiere."
        ),
        body_html=body_html,
        tiers=(
            (4, "Instant HD Unlock", "Download this clean HD portrait + 3 HD renders + free LUT"),
            (9, "HD Photo + 6-LUT Pack", "15 watermark-free HD renders + all 6 .CUBE LUTs"),
            (19, "Creator 6-Style Pack", "50 HD renders + all 6 .CUBE LUTs + batch export"),
        ),
        app_script=app_script,
        lang=lang,
        extra_head=extra_head,
    )
