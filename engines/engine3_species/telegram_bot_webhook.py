#!/usr/bin/env python3
"""Engine 3D: Real Telegram Bot Webhook & Telegram WebApp Mini App (`telegram_bot_webhook.py`).

Smashes passive "waiting for SEO" by opening an active C-end Telegram distribution rail:
  - `GET  /app/tg-miniapp`         -> Full Telegram WebApp SDK (`telegram-web-app.js`) Mini App
                                      uniting live Hyperliquid whale alerts + all 6 pure C-end apps
                                      + 1-tap Creem Card/Apple Pay & Base Mainnet USDC checkout!
  - `POST /telegram/webhook`       -> Production Telegram Bot API Update handler (`/start`, `/whales`,
                                      `/bleed`, `/glow`, `/pulse`, `/yield`, `/drama`, `/creatives`,
                                      `/alert`, `callback_query`), verifying optional secret header,
                                      persisting chat subscriptions in SQLite WAL, and sending live
                                      `web_app` inline-keyboard replies when `TELEGRAM_BOT_TOKEN` is set.
  - `GET  /api/species/telegram/status` -> Safe binding status & exact 1-step BotFather bind recipe.

ZERO secrets echoed or committed. Strictly 0% B2B.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hmac
import html as html_lib
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Mapping, Optional
import urllib.parse

CARD_ROOT = Path(__file__).resolve().parents[2]
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from net_pipe import fetch_json_with_receipt
from roas_compounder_50lang import DEFAULT_ROAS_DB, record_attribution_event

from .apps import SPECIES_CATALOG
from .apps.shared_ui import BASE_PAY_TO, SHARED_CSS
from .creem_usdc_rail import PUBLIC_BASE_URL

TELEGRAM_API_BASE = "https://api.telegram.org"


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


def _load_telegram_bot_token() -> str:
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if tok:
        return tok
    for env_file in (Path("/etc/fastmesh/.env"),):
        val = _read_env_file_key(env_file, "TELEGRAM_BOT_TOKEN")
        if val:
            return val
    return ""


def _load_telegram_webhook_secret() -> str:
    sec = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "").strip()
    if sec:
        return sec
    for env_file in (Path("/etc/fastmesh/.env"),):
        val = _read_env_file_key(env_file, "TELEGRAM_WEBHOOK_SECRET")
        if val:
            return val
    return ""


def _init_tg_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS telegram_bot_chats (
            chat_id TEXT PRIMARY KEY,
            username TEXT NOT NULL,
            first_name TEXT NOT NULL,
            last_command TEXT NOT NULL,
            whale_alerts_enabled INTEGER NOT NULL,
            updated_at_utc TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def get_telegram_binding_status(
    *,
    db_path: Path = DEFAULT_ROAS_DB,
    public_base_url: str = PUBLIC_BASE_URL,
) -> Dict[str, Any]:
    """Return safe Telegram Bot & Mini App deployment readiness + exact 1-step BotFather bind instructions."""
    has_token = bool(_load_telegram_bot_token())
    base = public_base_url.rstrip("/")
    webhook_url = f"{base}/telegram/webhook"
    miniapp_url = f"{base}/app/tg-miniapp"
    chats_cnt = 0
    try:
        conn = _init_tg_db(db_path)
        try:
            chats_cnt = int(conn.execute("SELECT COUNT(*) FROM telegram_bot_chats").fetchone()[0])
        finally:
            conn.close()
    except sqlite3.Error:
        chats_cnt = 0

    return {
        "ok": True,
        "zero_b2b_verified": True,
        "bot_token_bound": has_token,
        "webhook_url": webhook_url,
        "miniapp_url": miniapp_url,
        "miniapp_sdk_ready": True,
        "registered_chats": chats_cnt,
        "one_step_botfather_bind": {
            "step_1": "In Telegram @BotFather run /newbot (copy token) and /newapp pointing to " + miniapp_url,
            "step_2": "Add TELEGRAM_BOT_TOKEN=<token> to /etc/fastmesh/.env and restart zero-box-sovereign-apex.service",
            "step_3": (
                f'curl -sS -X POST "https://api.telegram.org/bot$TELEGRAM_BOT_TOKEN/setWebhook" '
                f'-H "Content-Type: application/json" '
                f'-d \'{{"url":"{webhook_url}"}}\''
            ),
        },
    }


def _build_whale_digest_text(live_bundle: Mapping[str, Any] | None) -> str:
    whales = (((live_bundle or {}).get("whales_feed") or {}).get("whales")) or []
    if not whales:
        return (
            "Live Hyperliquid Whale Radar is online.\n"
            "Open the Mini App below to inspect live mainnet top-PnL whales and open perp positions."
        )
    lines = ["Top Hyperliquid Mainnet Whales (7d PnL):"]
    for idx, w in enumerate(whales[:5], start=1):
        name = str(w.get("display_name") or f"Whale #{idx}")
        wk = float(w.get("week_pnl_usd") or 0.0)
        acct = float(w.get("account_value_usd") or 0.0)
        pos = w.get("open_positions") or []
        pos_str = (
            " | " + ", ".join(f"{p.get('side')} {p.get('coin')}" for p in pos[:2])
            if pos
            else ""
        )
        lines.append(f"{idx}. {name}: ${wk:,.0f} (Acct ${acct:,.0f}){pos_str}")
    lines.append("\nTap below to mirror sizes or activate real-time $19/mo whale alerts.")
    return "\n".join(lines)


def _build_reply_for_command(
    command_text: str,
    *,
    live_bundle: Mapping[str, Any] | None,
    public_base_url: str,
) -> Dict[str, Any]:
    cmd = str(command_text or "").strip().lower()
    base = public_base_url.rstrip("/")
    miniapp_url = f"{base}/app/tg-miniapp?ref=tg_bot"

    if cmd.startswith("/whales") or cmd.startswith("cb:whales"):
        text = _build_whale_digest_text(live_bundle)
        buttons = [
            [{"text": "Open Live Whale Radar Mini App", "web_app": {"url": f"{base}/app/whale-copy-radar?ref=tg_bot"}}],
            [{"text": "All 6 Consumer Mini Apps", "web_app": {"url": miniapp_url}}],
        ]
        target_slug = "whale-copy-radar"
    elif cmd.startswith("/bleed") or cmd.startswith("cb:bleed"):
        text = (
            "Sub-Bleed Killer — 100% browser-local subscription scanner.\n"
            "Expose hidden monthly subscriptions & silent price hikes in 3s, then fire FTC ROSCA / CFPB Reg E / EU refund demand letters."
        )
        buttons = [
            [{"text": "Scan Hidden Subscriptions Free", "web_app": {"url": f"{base}/app/sub-bleed-killer?ref=tg_bot"}}],
        ]
        target_slug = "sub-bleed-killer"
    elif cmd.startswith("/glow") or cmd.startswith("cb:glow"):
        text = (
            "AI Glow Studio — Real Generative AI Portrait Style Remix.\n"
            "Upload any photo for live Gemini Vision / FLUX cinema lighting transforms + CapCut .CUBE 3D LUTs."
        )
        buttons = [
            [{"text": "Launch AI Glow Studio", "web_app": {"url": f"{base}/app/ai-glow-remix?ref=tg_bot"}}],
        ]
        target_slug = "ai-glow-remix"
    elif cmd.startswith("/pulse") or cmd.startswith("cb:pulse"):
        events = (((live_bundle or {}).get("polymarket_feed") or {}).get("events")) or []
        top_q = events[0]["question"] if events else "Live Polymarket top-volume markets"
        text = f"Pulse Arena Pool — Live Polymarket Odds & Base USDC Pool Math.\nTop heat: {top_q[:120]}"
        buttons = [
            [{"text": "Open Pulse Arena", "web_app": {"url": f"{base}/app/pulse-arena-pool?ref=tg_bot"}}],
        ]
        target_slug = "pulse-arena-pool"
    elif cmd.startswith("/yield") or cmd.startswith("cb:yield"):
        apy = (((live_bundle or {}).get("aave_feed") or {}).get("supply_apy_pct"))
        apy_txt = f"{apy}% APY" if isinstance(apy, (int, float)) else "live on-chain APY"
        text = f"Yield & Card Arb — Live Base Aave V3 USDC ({apy_txt}) vs 0.01% banks & 0.035% Hyperliquid fees."
        buttons = [
            [{"text": "Calculate Annual Yield Edge", "web_app": {"url": f"{base}/app/yield-card-arb?ref=tg_bot"}}],
        ]
        target_slug = "yield-card-arb"
    elif cmd.startswith("/drama") or cmd.startswith("cb:drama"):
        text = "TwistFate: SILK & LEDGER — Play Chapters 1-3 free, then unlock Chapters 4-5 + Live AI Custom Ending."
        buttons = [
            [{"text": "Play TwistFate Micro-Drama", "web_app": {"url": f"{base}/app/twist-drama-unlock?ref=tg_bot"}}],
        ]
        target_slug = "twist-drama-unlock"
    elif cmd.startswith("/creatives"):
        text = "Deployable 9:16 AI Ad Posters & 15s short-video scripts are live in the Creative Gallery."
        buttons = [
            [{"text": "Open 9:16 Ad Creatives", "web_app": {"url": f"{base}/app/creatives?ref=tg_bot"}}],
        ]
        target_slug = "whale-copy-radar"
    else:
        text = (
            "Welcome to Zero-Box Consumer Mini Apps!\n"
            "6 live consumer & retail-trading apps right inside Telegram:\n"
            "- /whales : Live Hyperliquid Whale Radar & alerts\n"
            "- /bleed  : Hidden Subscription Bleed Scanner & Refund Letters\n"
            "- /glow   : Real Generative AI Photo Style Remix\n"
            "- /pulse  : Live Polymarket Odds & Base USDC Pool Calculator\n"
            "- /yield  : Base Aave V3 Yield & Exchange Fee Arb\n"
            "- /drama  : Interactive Micro-Drama + Live AI Endings"
        )
        buttons = [
            [{"text": "Launch All 6 Mini Apps", "web_app": {"url": miniapp_url}}],
            [
                {"text": "Whale Radar", "callback_data": "cb:whales"},
                {"text": "Sub Bleed Killer", "callback_data": "cb:bleed"},
            ],
            [
                {"text": "AI Glow Studio", "callback_data": "cb:glow"},
                {"text": "Pulse Arena", "callback_data": "cb:pulse"},
            ],
        ]
        target_slug = "whale-copy-radar"

    return {
        "text": text,
        "reply_markup": {"inline_keyboard": buttons},
        "target_slug": target_slug,
    }


def _send_telegram_api_message(
    *,
    bot_token: str,
    chat_id: str,
    text: str,
    reply_markup: Mapping[str, Any],
) -> Dict[str, Any]:
    url = f"{TELEGRAM_API_BASE}/bot{urllib.parse.quote(bot_token, safe=':')}/sendMessage"
    try:
        rec = fetch_json_with_receipt(
            url,
            method="POST",
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            json_body={
                "chat_id": chat_id,
                "text": text[:4000],
                "reply_markup": dict(reply_markup),
                "disable_web_page_preview": True,
            },
            timeout_s=15,
        )
        resp = rec["json"] if isinstance(rec["json"], dict) else {}
        return {
            "sent": bool(resp.get("ok")),
            "http_status": int(rec["http_status"]),
            "telegram_message_id": (resp.get("result") or {}).get("message_id") if isinstance(resp.get("result"), dict) else None,
        }
    except Exception as exc:
        return {"sent": False, "error": str(exc)[:160]}


def handle_telegram_webhook(
    payload: Mapping[str, Any],
    headers: Optional[Mapping[str, str]] = None,
    *,
    db_path: Path = DEFAULT_ROAS_DB,
    live_bundle: Optional[Mapping[str, Any]] = None,
    public_base_url: str = PUBLIC_BASE_URL,
    bot_token_override: Optional[str] = None,
    webhook_secret_override: Optional[str] = None,
    sender_fn: Any = None,
) -> Dict[str, Any]:
    """Handle `POST /telegram/webhook` updates with optional secret validation & live Bot API reply."""
    expected_secret = (
        webhook_secret_override if webhook_secret_override is not None else _load_telegram_webhook_secret()
    ).strip()
    if expected_secret:
        norm = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
        got = norm.get("x-telegram-bot-api-secret-token", "").strip()
        if not got or not hmac.compare_digest(got, expected_secret):
            return {"ok": False, "http_status": 401, "error": "invalid_telegram_webhook_secret"}

    msg = payload.get("message") if isinstance(payload.get("message"), Mapping) else None
    cbq = payload.get("callback_query") if isinstance(payload.get("callback_query"), Mapping) else None

    chat_id = ""
    username = ""
    first_name = ""
    command_text = "/start"

    if msg:
        chat = msg.get("chat") if isinstance(msg.get("chat"), Mapping) else {}
        frm = msg.get("from") if isinstance(msg.get("from"), Mapping) else {}
        chat_id = str(chat.get("id") or "")
        username = str(frm.get("username") or "")[:64]
        first_name = str(frm.get("first_name") or "")[:64]
        command_text = str(msg.get("text") or "/start").strip()[:200]
    elif cbq:
        cb_msg = cbq.get("message") if isinstance(cbq.get("message"), Mapping) else {}
        chat = cb_msg.get("chat") if isinstance(cb_msg.get("chat"), Mapping) else {}
        frm = cbq.get("from") if isinstance(cbq.get("from"), Mapping) else {}
        chat_id = str(chat.get("id") or frm.get("id") or "")
        username = str(frm.get("username") or "")[:64]
        first_name = str(frm.get("first_name") or "")[:64]
        command_text = str(cbq.get("data") or "/start").strip()[:200]
    else:
        return {"ok": True, "http_status": 200, "ignored": True, "reason": "unsupported_update_type"}

    reply = _build_reply_for_command(command_text, live_bundle=live_bundle, public_base_url=public_base_url)

    if chat_id:
        conn = _init_tg_db(db_path)
        try:
            conn.execute(
                """
                INSERT INTO telegram_bot_chats (chat_id, username, first_name, last_command, whale_alerts_enabled, updated_at_utc)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    username = excluded.username,
                    first_name = excluded.first_name,
                    last_command = excluded.last_command,
                    whale_alerts_enabled = MAX(whale_alerts_enabled, excluded.whale_alerts_enabled),
                    updated_at_utc = excluded.updated_at_utc
                """,
                (
                    chat_id,
                    username,
                    first_name,
                    command_text[:80],
                    1 if command_text.lower().startswith(("/alert", "/whales")) else 0,
                    _utc_now(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

        try:
            record_attribution_event(
                slug=reply["target_slug"],
                event_type="click",
                amount_micros=0,
                source_channel="telegram_bot",
                external_ref=f"tg_cmd:{command_text[:40]}",
                db_path=db_path,
            )
        except Exception:
            pass

    token = (bot_token_override if bot_token_override is not None else _load_telegram_bot_token()).strip()
    delivery: Dict[str, Any] = {"sent": False, "mode": "token_not_bound"}
    if token and chat_id:
        fn = sender_fn or _send_telegram_api_message
        delivery = fn(
            bot_token=token,
            chat_id=chat_id,
            text=reply["text"],
            reply_markup=reply["reply_markup"],
        )

    return {
        "ok": True,
        "http_status": 200,
        "chat_id": chat_id,
        "command": command_text,
        "target_slug": reply["target_slug"],
        "bot_token_bound": bool(token),
        "delivery": delivery,
        "reply_preview": reply["text"],
        "inline_keyboard": reply["reply_markup"]["inline_keyboard"],
    }


def render_telegram_miniapp_html(
    live_bundle: Mapping[str, Any] | None = None,
    *,
    public_base_url: str = PUBLIC_BASE_URL,
) -> str:
    """Render `GET /app/tg-miniapp` — 100% Telegram WebApp SDK Mini App uniting Whale Alerts + all 6 C-end apps."""
    whales = (((live_bundle or {}).get("whales_feed") or {}).get("whales")) or []
    events = (((live_bundle or {}).get("polymarket_feed") or {}).get("events")) or []
    aave_apy = ((live_bundle or {}).get("aave_feed") or {}).get("supply_apy_pct")

    whale_cards = []
    for idx, w in enumerate(whales[:5], start=1):
        nm = html_lib.escape(str(w.get("display_name") or f"Whale #{idx}"))
        wk = float(w.get("week_pnl_usd") or 0.0)
        acct = float(w.get("account_value_usd") or 0.0)
        pos_pills = "".join(
            f"<span class='pill' style='margin:2px'>{html_lib.escape(str(p.get('side')))} {html_lib.escape(str(p.get('coin')))}</span>"
            for p in (w.get("open_positions") or [])[:3]
        ) or "<span class='mut'>Flat / Inspect live</span>"
        whale_cards.append(
            "<div class='surf' style='margin-bottom:8px'>"
            f"<div style='display:flex;justify-content:space-between;align-items:center;gap:8px'><strong>#{idx} {nm}</strong>"
            f"<strong style='color:var(--acc)'>${wk:,.0f} (7d)</strong></div>"
            f"<div class='mut'>Acct ${acct:,.0f} · {pos_pills}</div>"
            "</div>"
        )
    whales_html = "".join(whale_cards) or "<div class='surf'>Live Hyperliquid whales hydrating...</div>"

    app_cards = []
    for sp in SPECIES_CATALOG:
        slug = sp["slug"]
        app_cards.append(
            "<div class='panel' style='padding:12px'>"
            f"<div style='display:flex;justify-content:space-between;align-items:center;gap:6px'>"
            f"<strong>{html_lib.escape(sp['short_name'])}</strong>"
            f"<span class='pill'>${int(sp['primary_tier_usd'])}</span></div>"
            f"<p class='mut' style='margin:6px 0 10px;font-size:12px'>{html_lib.escape(sp['hook'])}</p>"
            f"<a class='btn sm full' href='/app/{html_lib.escape(slug)}?ref=tg_miniapp' "
            f"onclick='window.__tgOpenApp({json.dumps(slug)})'>Launch {html_lib.escape(sp['short_name'])}</a>"
            "</div>"
        )

    top_ev = html_lib.escape(str(events[0]["question"])[:90]) if events else "Live Polymarket 24h Leaders"
    apy_str = f"{aave_apy:.2f}%" if isinstance(aave_apy, (int, float)) else "Live RPC"

    tg_script = (
        "(function(){"
        "const tg=(window.Telegram&&window.Telegram.WebApp)?window.Telegram.WebApp:null;"
        "const st=document.getElementById('tg-sdk-status');"
        "if(tg){"
        "try{tg.ready();tg.expand();}catch(_){}"
        "const user=(tg.initDataUnsafe&&tg.initDataUnsafe.user)?tg.initDataUnsafe.user:null;"
        "if(st){st.textContent=user?('Telegram Mini App Active · Welcome, '+(user.first_name||user.username||'Trader')+' (@'+(user.username||'tg')+')'):'Telegram WebApp SDK Active (Ready & Expanded)';}"
        "if(tg.themeParams&&tg.themeParams.bg_color){document.documentElement.style.setProperty('--bg',tg.themeParams.bg_color);}"
        "if(tg.MainButton){tg.MainButton.setText('Unlock Whale Alerts ($19/mo)');tg.MainButton.show();"
        "tg.MainButton.onClick(function(){window.__tgQuickCheckout('whale-copy-radar',19);});}"
        "}else if(st){"
        "st.textContent='Telegram WebApp SDK Ready — Open inside Telegram Bot or launch any app below in mobile browser.';"
        "}"
        "window.__tgOpenApp=function(slug){try{fetch('/api/species/event',{method:'POST',headers:{'Content-Type':'application/json'},"
        "body:JSON.stringify({slug:slug,event_type:'click',amount_micros:0,source_channel:'tg_miniapp',external_ref:window.location.href})});}catch(_){}};"
        "window.__tgQuickCheckout=async function(slug,tier){"
        "const msg=document.getElementById('tg-pay-status');if(msg)msg.textContent='Creating live Creem checkout session...';"
        "try{const r=await fetch('/api/species/checkout',{method:'POST',headers:{'Content-Type':'application/json'},"
        "body:JSON.stringify({slug:slug,tier_usd:tier,rail:'creem',source_channel:'tg_miniapp'})});"
        "const d=await r.json();if(d.ok&&d.checkout_url){if(tg&&tg.openLink){tg.openLink(d.checkout_url);}else{window.location.href=d.checkout_url;}}"
        "else if(msg){msg.textContent='Checkout error: '+(d.error||'unavailable');}}catch(e){if(msg)msg.textContent='Error: '+e;}};"
        "})();"
    )

    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no'>"
        "<title>Zero-Box Telegram Mini App — Live Whale Radar &amp; 6 Consumer Apps</title>"
        "<script src='https://telegram.org/js/telegram-web-app.js'></script>"
        f"<style>{SHARED_CSS}</style></head><body><div class='wrap' style='max-width:680px'>"
        "<nav class='top'><a class='brand' href='/app/tg-miniapp'>Zero-Box Mini App</a>"
        "<div class='nav-links'><a href='/app'>Web Hub</a><a href='/app/creatives'>Ad Creatives</a>"
        "<a href='/api/species/telegram/status'>Bot Setup</a></div></nav>"
        "<div class='hero' style='padding:14px 0 8px'>"
        "<span class='pill'>Telegram Mini App · Live Hyperliquid &amp; Consumer Suite</span>"
        "<h1 style='font-size:24px'>Live Hyperliquid Whale Radar + 6 Instant C-End Apps</h1>"
        "<div id='tg-sdk-status' class='surf' style='font-size:12px;margin-bottom:10px'>Initializing Telegram WebApp SDK...</div>"
        "</div>"
        "<div class='kpi-row'>"
        f"<div class='kpi'><div class='lbl'>Live Whales</div><div class='val'>{len(whales)}</div></div>"
        f"<div class='kpi'><div class='lbl'>Base Aave APY</div><div class='val'>{html_lib.escape(apy_str)}</div></div>"
        "<div class='kpi'><div class='lbl'>Settlement</div><div class='val' style='font-size:15px'>Card / Base USDC</div></div>"
        "</div>"
        "<div class='panel' style='margin-bottom:14px'>"
        "<div style='display:flex;justify-content:space-between;align-items:center;margin-bottom:8px'>"
        "<h3 style='margin:0'>Live Hyperliquid Top-PnL Whales</h3>"
        "<button type='button' class='btn sm' onclick='window.__tgQuickCheckout(\"whale-copy-radar\",19)'>Alerts $19/mo</button>"
        "</div>"
        f"{whales_html}"
        "<div id='tg-pay-status' class='mut' style='margin-top:6px'></div>"
        "</div>"
        "<h2 style='margin-top:16px'>All 6 Live Consumer Mini Apps</h2>"
        f"<div class='grid2'>{''.join(app_cards)}</div>"
        f"<div class='surf' style='margin-top:16px;font-size:12px'><strong>Live Pulse Lead:</strong> {top_ev}<br>"
        f"<strong>Base USDC Pay-To:</strong> <code>{BASE_PAY_TO}</code> · "
        f"<strong>Webhook:</strong> <code>{html_lib.escape(public_base_url.rstrip('/'))}/telegram/webhook</code></div>"
        f"</div><script>{tg_script}</script></body></html>\n"
    )


__all__ = [
    "get_telegram_binding_status",
    "handle_telegram_webhook",
    "render_telegram_miniapp_html",
]
