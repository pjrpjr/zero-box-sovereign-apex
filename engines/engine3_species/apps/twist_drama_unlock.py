#!/usr/bin/env python3
"""Species #5: TwistFate (`twist-drama-unlock`) — Interactive Neo-Noir Micro-Drama & Custom AI Ending Studio.

Pure C-end consumer entertainment impulse app:
  - Mobile-first vertical interactive thriller/romance micro-drama:
    "SILK & LEDGER: The Heir's Double Life"
  - Chapters 1, 2, and 3 are 100% FREE with 3 distinct branching choices per chapter,
    dynamic opening reactions to prior choices, live Tension/Trust/Archetype meters,
    and choice-matched Chapter 4 cliffhanger teasers
  - Chapters 4 & 5 are NEVER embedded in public HTML — they are delivered strictly by
    `get_paid_drama_chapters()` (`POST /api/species/twist-drama/chapters`) after verified
    Creem ($9/$19/$49) or Base Mainnet USDC payment
  - Paid unlock restores exact story state from `localStorage` (`zb_twist_state_v1`),
    drops the player straight into Chapter 4, and unlocks the Custom AI Ending Studio
    (`POST /api/species/twist-drama/generate-ending`) with honest tier generation caps
    ($9 = 10 endings, $19 = 30 endings + script export, $49 = 100 endings).
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, Mapping

from ..ai_provider_client import generate_ai_text
from ..creem_usdc_rail import DEFAULT_ROAS_DB, verify_unlock_token
from .shared_ui import render_app_shell

MAX_DRAMA_AI_GENERATIONS_PER_ORDER = 30
TIER_AI_GENERATION_CAPS: Dict[int, int] = {
    9: 10,
    19: 30,
    49: 100,
}

FREE_CHAPTERS: List[Dict[str, Any]] = [
    {
        "ch": 1,
        "free": True,
        "title": "Chapter 1 · The Midnight Keycard",
        "openers": [],
        "scene": (
            "11:47 PM at the glass penthouse overlooking Victoria Harbour. Your estranged half-brother Julian "
            "just shattered his champagne flute on the marble floor — and slipped a gold vault keycard into your coat pocket "
            "before security tackled him. Seconds later, your phone buzzes from an unknown number: 'Walk out the service lift "
            "with that card and you inherit everything. Hand it to Elena and you vanish tonight.'"
        ),
        "choices": [
            {
                "label": "Slip into the service lift with the gold keycard",
                "trait": "Shadow Strategist",
                "tension": 18,
                "trust": -10,
                "echo": "You vanish behind brushed steel doors as alarms flare above. The keycard hums warm against your palm.",
            },
            {
                "label": "Confront Elena in the ballroom before security sweeps the floor",
                "trait": "Ruthless",
                "tension": 24,
                "trust": -18,
                "echo": "Elena's smile freezes the instant you place your hand over your pocket. She knows Julian picked you.",
            },
            {
                "label": "Stay beside Julian's stretcher and whisper for the real passphrase",
                "trait": "Empath",
                "tension": 14,
                "trust": 22,
                "echo": "Through trembling lips, Julian mouths three digits — '4-0-9' — and squeezes your wrist before the doors shut.",
            },
        ],
    },
    {
        "ch": 2,
        "free": True,
        "title": "Chapter 2 · The Second Will",
        "openers": [
            "The service lift drops straight to Level B3 on Julian's private override. Your coat is still dry from the penthouse, and the gold keycard opens the biometric vault before security even sweeps the lobby.",
            "Elena's cold stare is still burning into your back as you cut past the ballroom flank and take the freight stairwell two steps at a time. She knows you have the gold keycard — you have less than four minutes before her guards seal the basement.",
            "Julian's whispered code — 4-0-9 — unlocks the concealed sub-basement override without tripping a single silent alarm. His pulse was faint, but his trust bought you a clean head start.",
        ],
        "scene": (
            "Inside the private sub-basement vault, two velvet folders sit beside a live ticker screen. "
            "Folder A holds the family's true signature bearer shares; Folder B is a forged confession bearing YOUR handwriting "
            "dated tomorrow morning. Footsteps echo down the concrete stairwell — two guards and someone wearing Elena's cedar perfume."
        ),
        "choices": [
            {
                "label": "Swap the folders and photograph the forged confession for leverage",
                "trait": "Shadow Strategist",
                "tension": 20,
                "trust": 6,
                "echo": "Your camera shutter clicks silently. Tomorrow morning, Elena's own trap snaps shut on her boardroom table.",
            },
            {
                "label": "Burn the forged confession right in the silver ashtray and hold the vault door",
                "trait": "Ruthless",
                "tension": 28,
                "trust": -12,
                "echo": "Smoke curls toward the ceiling sensor as the stairwell door swings open — you meet Elena's gaze without blinking.",
            },
            {
                "label": "Unlock the emergency side tunnel and send Julian's attorney the live feed",
                "trait": "Empath",
                "tension": 15,
                "trust": 20,
                "echo": "The attorney picks up on the first ring: 'Keep recording for ninety seconds — I am already inside the lobby.'",
            },
        ],
    },
    {
        "ch": 3,
        "free": True,
        "title": "Chapter 3 · The Rooftop Ultimatum",
        "openers": [
            "Your phone now holds encrypted proof of Elena's forgery, and the true bearer shares are zipped tight inside your jacket. As you burst onto the roof, Elena still believes she holds the only leverage.",
            "Ash still clings to your cuff from the burned confession. Elena's guards fell back from the vault smoke alarm, forcing her to drag the endgame up into the storm.",
            "Julian's attorney already has the vault livestream rolling in the lobby below, locking in witnesses — but Elena cut off the elevator bank and cornered you on the open roof.",
        ],
        "scene": (
            "Rain lashes the helipad at 1:12 AM. The turbine roars to life. Elena steps out from behind the rotor wash "
            "holding a satellite phone — on the screen is a live video of the person you trusted most locked inside the harbor boathouse. "
            "'Drop the bearer shares onto the deck,' Elena shouts over the wind, 'or the helicopter leaves with the only key.'"
        ),
        "choices": [
            {
                "label": "Toss a decoy envelope into the rotor wash and sprint for the chopper door",
                "trait": "Ruthless",
                "tension": 25,
                "trust": -5,
                "echo": "Paper explodes across the wet tarmac as you grab the fuselage rail — and freeze when you see who is actually flying the chopper...",
            },
            {
                "label": "Trigger the silent harbor-police beacon hidden inside Julian's gold keycard",
                "trait": "Shadow Strategist",
                "tension": 20,
                "trust": 15,
                "echo": "Blue strobe lights ignite across the water below — and Elena's phone rings with a voice you thought died three years ago...",
            },
            {
                "label": "Offer Elena a 50/50 ceasefire to buy sixty seconds for the boathouse rescue",
                "trait": "Empath",
                "tension": 16,
                "trust": 18,
                "echo": "Elena lowers the phone half an inch — then her eyes widen as the boathouse lights suddenly cut to black...",
            },
        ],
    },
]

PAID_CHAPTERS: List[Dict[str, Any]] = [
    {
        "ch": 4,
        "free": False,
        "title": "Chapter 4 · The Pilot's Mask Drops",
        "openers": [
            "Rain whips across your face as you haul yourself onto the skids — and the pilot pulls off the tinted visor with a steady hand.",
            "Harbor patrol searchlights slice through the squall as the chopper drops two feet off the deck; the voice on Elena's phone cracks across the cockpit intercom, and the pilot lifts the tinted visor.",
            "Elena stares in disbelief at the dead video feed in her palm. Overhead, the chopper swings its nose light across the pad, the side door slides wide, and the pilot lifts the tinted visor.",
        ],
        "scene": (
            "It's Julian's vanished fiancée, Clara — alive, calm, and holding the original Swiss escrow ledger. "
            "'Elena never owned the boathouse,' Clara says over the intercom. "
            "'I moved everyone out twenty minutes ago. Now decide whether we bankrupt Elena quietly or live on the morning bell.'"
        ),
        "choices": [
            {
                "label": "Release the Swiss escrow audit right at the 9:30 AM opening bell",
                "trait": "Shadow Strategist",
                "tension": 18,
                "trust": 12,
                "echo": "Markets reprice in forty seconds flat. Elena's leveraged syndicate collapses before her lawyers finish coffee.",
            },
            {
                "label": "Force Elena into a private buyout of every family asset at 10 cents on the dollar",
                "trait": "Ruthless",
                "tension": 22,
                "trust": -4,
                "echo": "Elena signs with shaking fingers inside the cabin while the harbor lights fade beneath you.",
            },
            {
                "label": "Turn the entire ledger over to Julian and Clara to rebuild the house together",
                "trait": "Empath",
                "tension": -10,
                "trust": 28,
                "echo": "For the first time in a decade, the vault doors open in daylight — with no shadows left in the ledger.",
            },
        ],
    },
    {
        "ch": 5,
        "free": False,
        "title": "Chapter 5 · Dawn Over the Harbour (Season Finale)",
        "openers": [
            "Pre-market alerts are already lighting up every terminal in Central. Elena's leveraged syndicate has minutes left before the opening bell erases her voting bloc.",
            "The signed buyout term sheet sits crisp inside your leather folio, wet ink sealing the quietest hostile takeover Hong Kong has seen in a decade.",
            "Julian rests against the glass wall beside Clara, pale but smiling for the first time in years, the three brass vault keys resting together on the table.",
        ],
        "scene": (
            "6:04 AM. Sunlight breaks pink across the harbor mist. The boardroom doors swing wide, every seat turned toward you. "
            "Your choices across the night have sealed the dynasty's fate — make your final call, then launch the Custom AI Ending Studio below."
        ),
        "choices": [
            {
                "label": "Claim the Head Chair and rewrite the family charter",
                "trait": "Ruthless",
                "tension": 5,
                "trust": 10,
                "echo": "The gavel falls once. Every old debt is canceled; a new era begins under your name.",
            },
            {
                "label": "Liquidate the empire into a sovereign foundation and disappear to Kyoto",
                "trait": "Shadow Strategist",
                "tension": -15,
                "trust": 15,
                "echo": "No paparazzi, no boardroom chains — only freedom, silence, and a ledger nobody can ever forge again.",
            },
            {
                "label": "Reunite with Julian and Clara on the pier as equal partners",
                "trait": "Empath",
                "tension": -20,
                "trust": 30,
                "echo": "The three keys lock together into one. The storm has passed.",
            },
        ],
    },
]

# Full chapter list kept strictly backend-side; public HTML only receives FREE_CHAPTERS.
STORY_CHAPTERS: List[Dict[str, Any]] = FREE_CHAPTERS + PAID_CHAPTERS

# Choice-matched Chapter 4 locked teasers (indexed by Chapter 3 choice 0/1/2) — zero plot spoilers!
CH4_LOCKED_TEASERS: List[str] = [
    (
        "Chapter 4 picks up the exact heartbeat your fingers lock onto the fuselage rail and the pilot reaches "
        "for the tinted visor — revealing the one person nobody in Victoria Harbour expected to see alive. "
        "Unlock Full Season 1 to continue Chapters 4 & 5 and write your personalized AI finale."
    ),
    (
        "Chapter 4 picks up the exact heartbeat blue patrol strobes sweep the helipad and the 'dead' voice on "
        "Elena's satellite phone cuts over the cockpit intercom, calling your name from behind the hovering glass. "
        "Unlock Full Season 1 to continue Chapters 4 & 5 and write your personalized AI finale."
    ),
    (
        "Chapter 4 picks up the exact heartbeat the boathouse video snaps to black, Elena drops the satellite phone, "
        "and the helicopter spotlight swings onto the hidden ally who already beat her to the rescue. "
        "Unlock Full Season 1 to continue Chapters 4 & 5 and write your personalized AI finale."
    ),
]
CH4_LOCKED_TEASER_DEFAULT = (
    "Chapter 4 picks up the exact second the rooftop standoff shatters and the hidden architect behind tonight's "
    "twist steps into the floodlights. Unlock Full Season 1 to continue Chapters 4 & 5 and write your personalized AI finale."
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _tier_generation_cap(tier_usd: int) -> int:
    tier = int(tier_usd)
    if tier >= 49:
        return TIER_AI_GENERATION_CAPS[49]
    if tier >= 19:
        return TIER_AI_GENERATION_CAPS[19]
    return TIER_AI_GENERATION_CAPS[9]


def _parse_bounded_metric(value: Any, default: int) -> int:
    """Parse an integer score in [0, 100] while preserving valid 0 values."""
    if value is None or value == "" or isinstance(value, bool):
        return default
    try:
        return max(0, min(100, int(value)))
    except (TypeError, ValueError):
        return default


def _init_drama_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS drama_ai_endings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id TEXT NOT NULL,
            hero_name TEXT NOT NULL,
            archetype TEXT NOT NULL,
            ai_generated INTEGER NOT NULL,
            provider TEXT NOT NULL,
            model TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def get_paid_drama_chapters(
    unlock_token: str,
    *,
    db_path: Path = DEFAULT_ROAS_DB,
) -> Dict[str, Any]:
    """Serve Chapters 4 & 5 strictly from the backend after verifying a paid unlock token."""
    tok = str(unlock_token or "").strip()
    ver = verify_unlock_token(tok, slug="twist-drama-unlock", db_path=db_path)
    if not ver.get("valid"):
        return {
            "ok": False,
            "http_status": 402,
            "error": "payment_required",
            "reason": str(ver.get("reason") or "invalid_unlock_token"),
            "checkout_endpoint": "/api/species/checkout",
            "price_usd": 9,
        }

    order_id = str(ver["order_id"])
    tier_usd = int(ver["tier_usd"])
    cap = _tier_generation_cap(tier_usd)

    conn = _init_drama_db(db_path)
    try:
        used = int(
            conn.execute(
                "SELECT COUNT(*) FROM drama_ai_endings WHERE order_id = ? AND ai_generated = 1",
                (order_id,),
            ).fetchone()[0]
        )
    finally:
        conn.close()

    return {
        "ok": True,
        "http_status": 200,
        "order_id": order_id,
        "tier_usd": tier_usd,
        "generations_used": used,
        "generations_cap": cap,
        "generations_remaining": max(0, cap - used),
        "script_export_enabled": tier_usd >= 19,
        "chapters": copy.deepcopy(PAID_CHAPTERS),
    }


def generate_paid_drama_ending(
    payload: Mapping[str, Any],
    *,
    db_path: Path = DEFAULT_ROAS_DB,
    llm_generator: Any = None,
) -> Dict[str, Any]:
    """Process `POST /api/species/twist-drama/generate-ending` on verified paid unlock with tier caps."""
    tok = str(payload.get("unlock_token") or "").strip()
    ver = verify_unlock_token(tok, slug="twist-drama-unlock", db_path=db_path)
    if not ver.get("valid"):
        return {
            "ok": False,
            "http_status": 402,
            "ai_generated": False,
            "error": f"payment_required:{ver.get('reason')}",
            "checkout_endpoint": "/api/species/checkout",
            "price_usd": 9,
        }

    order_id = str(ver["order_id"])
    tier_usd = int(ver.get("tier_usd") or 9)
    cap = _tier_generation_cap(tier_usd)

    hero_name = str(payload.get("hero_name") or "Alex Lin").strip()[:60] or "Alex Lin"
    rival_fate = str(payload.get("rival_fate") or "exiled in Monaco with zero voting shares").strip()[:160]
    archetype = str(payload.get("archetype") or "Shadow Strategist").strip()[:48]
    raw_tension = payload.get("tension")
    raw_trust = payload.get("trust")
    tension = _parse_bounded_metric(raw_tension, 65) if raw_tension is not None else 65
    trust = _parse_bounded_metric(raw_trust, 50) if raw_trust is not None else 50
    custom_twist = str(payload.get("custom_twist") or "").strip()[:240]
    lang = str(payload.get("lang") or "en").strip()[:12]
    raw_log = payload.get("choice_log") or []
    choice_lines = [str(item)[:140] for item in (raw_log[:8] if isinstance(raw_log, list) else [])]

    conn = _init_drama_db(db_path)
    try:
        cnt = int(
            conn.execute(
                "SELECT COUNT(*) FROM drama_ai_endings WHERE order_id = ? AND ai_generated = 1",
                (order_id,),
            ).fetchone()[0]
        )
        if cnt >= cap:
            return {
                "ok": False,
                "http_status": 429,
                "ai_generated": False,
                "tier_usd": tier_usd,
                "generations_used": cnt,
                "generations_cap": cap,
                "generations_remaining": 0,
                "error": f"order_generation_cap_reached:{cap}",
            }
    finally:
        conn.close()

    system_prompt = (
        "You are a bestselling high-voltage micro-drama screenwriter writing the bespoke finale for "
        "'SILK & LEDGER: The Heir's Double Life' set in Hong Kong / Victoria Harbour. "
        "Write vivid, punchy, cinematic prose (220-320 words) divided into: "
        "1) SCENE VI: THE FINAL TURN, 2) EPILOGUE, and 3) SEASON 2 CLIFFHANGER HOOK. "
        "Weave in the player's exact choices, archetype, tension/trust metrics, rival Elena's fate, and custom twist."
    )
    user_prompt = (
        f"Protagonist: {hero_name}\n"
        f"Dominant Archetype: {archetype}\n"
        f"Final Tension: {tension}/100 | Final Trust: {trust}/100\n"
        f"Elena's Final Fate: {rival_fate}\n"
        f"Player's Exact Choice History:\n- " + ("\n- ".join(choice_lines) if choice_lines else "Completed all 5 chapters") + "\n"
        + (f"Player's Custom Twist Directive: {custom_twist}\n" if custom_twist else "")
        + f"Output language code: {lang}."
    )

    gen_fn = llm_generator or generate_ai_text
    llm_res = gen_fn(
        prompt=user_prompt,
        system_instruction=system_prompt,
        max_tokens=720,
        temperature=0.88,
    )

    ai_ok = bool(llm_res.get("ok") and llm_res.get("ai_generated") and llm_res.get("text"))
    if ai_ok:
        ending_text = str(llm_res["text"]).strip()
        provider = str(llm_res.get("provider") or "ai_writer")
        model = str(llm_res.get("model") or "story-engine")
    else:
        ending_text = (
            f"EPILOGUE (OFFLINE EDITION — NO ENDING CREDIT USED) — {hero_name.upper()} ({archetype})\n"
            f"Tension {tension}/100 · Trust {trust}/100\n\n"
            f"By sunrise over Victoria Harbour, {hero_name} sealed the final ledger. Elena was {rival_fate}. "
            + (f"Twist locked: {custom_twist}. " if custom_twist else "")
            + f"Every choice across {len(choice_lines)} turning points sealed the {archetype} canon ending."
        )
        provider = "deterministic_fallback"
        model = "fallback_offline"

    # Never burn a paid generation credit when the AI call falls back to deterministic offline text.
    used_after = cnt
    if ai_ok:
        conn = _init_drama_db(db_path)
        try:
            conn.execute(
                """
                INSERT INTO drama_ai_endings (order_id, hero_name, archetype, ai_generated, provider, model, created_at_utc)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (order_id, hero_name, archetype, 1, provider[:40], model[:64], _utc_now()),
            )
            conn.commit()
        finally:
            conn.close()
        used_after = cnt + 1

    return {
        "ok": True,
        "http_status": 200,
        "order_id": order_id,
        "tier_usd": tier_usd,
        "ai_generated": ai_ok,
        "credit_charged": ai_ok,
        "generations_used": used_after,
        "generations_cap": cap,
        "generations_remaining": max(0, cap - used_after),
        "provider": provider,
        "model": model,
        "hero_name": hero_name,
        "archetype": archetype,
        "tension": tension,
        "trust": trust,
        "ending_text": ending_text,
        "sha256": llm_res.get("sha256") or "",
        "llm_error": None if ai_ok else llm_res.get("error"),
    }


def render_twist_drama_unlock(live_bundle: Mapping[str, Any] | None = None, *, lang: str = "en") -> str:
    noir_css = (
        "<style>"
        ".tf-shell{display:grid;grid-template-columns:1fr;gap:16px}"
        "@media(min-width:860px){.tf-shell{grid-template-columns:minmax(0,1.45fr) minmax(290px,.95fr);align-items:start}}"
        ".tf-main-col{display:grid;gap:12px}"
        ".tf-side-col{display:grid;gap:14px}"
        ".tf-hud{background:#12131A;border:1px solid #282B3B;border-radius:14px;padding:11px 13px;color:#F3F4F8;"
        "display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;box-shadow:0 10px 28px rgba(7,8,14,.28);transition:border-color .25s,box-shadow .25s}"
        ".tf-hud.tf-pulse{border-color:#E5B84B;box-shadow:0 0 0 2px rgba(229,184,75,.22),0 10px 28px rgba(7,8,14,.32)}"
        ".tf-stat{background:#191B26;border:1px solid #262A3B;border-radius:10px;padding:8px 10px;min-width:0}"
        ".tf-stat-top{display:flex;justify-content:space-between;align-items:center;gap:4px}"
        ".tf-stat-lbl{font-size:10px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:#9CA3B8}"
        ".tf-delta{font-size:11px;font-weight:800;opacity:0;transition:opacity .35s}"
        ".tf-delta.show{opacity:1}"
        ".tf-delta.pos{color:#34D399}.tf-delta.neg{color:#F87171}.tf-delta.hot{color:#FBBF24}"
        ".tf-stat-val{font-size:18px;font-weight:800;color:#F8FAFC;margin-top:2px;line-height:1.2;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}"
        ".tf-stat-arch{font-size:13px;color:#F5C451;padding-top:3px}"
        ".tf-meter{height:5px;background:#262A3B;border-radius:999px;overflow:hidden;margin-top:6px}"
        ".tf-meter-fill{height:100%;border-radius:999px;transition:width .35s ease}"
        ".tf-fill-tension{background:linear-gradient(90deg,#F59E0B,#EF4444)}"
        ".tf-fill-trust{background:linear-gradient(90deg,#059669,#34D399)}"
        ".tf-stage{background:#12131A;border:1px solid #282B3B;border-radius:16px;overflow:hidden;color:#F3F4F8;"
        "box-shadow:0 18px 42px rgba(8,9,16,.34)}"
        ".tf-poster-wrap{position:relative;min-height:185px;background:linear-gradient(135deg,#1C1626 0%,#12131A 60%,#1C1A16 100%);overflow:hidden}"
        ".tf-poster-img{width:100%;height:clamp(185px,28vw,245px);object-fit:cover;object-position:center 22%;display:block;filter:contrast(1.06) saturate(1.05)}"
        ".tf-poster-scrim{position:absolute;inset:0;background:linear-gradient(180deg,rgba(18,19,26,.45) 0%,rgba(18,19,26,.55) 48%,#12131A 100%);"
        "display:flex;flex-direction:column;justify-content:space-between;padding:13px 16px 14px}"
        ".tf-stage-top{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}"
        ".tf-ch-pill{display:inline-flex;align-items:center;font-size:11px;font-weight:800;letter-spacing:.07em;text-transform:uppercase;"
        "color:#F5C451;background:rgba(18,19,26,.82);border:1px solid rgba(245,196,81,.4);padding:4px 10px;border-radius:999px}"
        ".tf-top-actions{display:flex;gap:6px;align-items:center}"
        ".tf-ghost-btn{background:rgba(18,19,26,.78);color:#D5D9E6;border:1px solid #35394D;border-radius:8px;padding:5px 10px;font-size:12px;font-weight:700;cursor:pointer}"
        ".tf-ghost-btn:hover{border-color:#F5C451;color:#FFF}"
        ".tf-kicker{font-size:10px;font-weight:800;letter-spacing:.14em;text-transform:uppercase;color:#F5C451;margin-bottom:4px}"
        ".tf-stage h2{margin:0;font-size:clamp(19px,3vw,24px);line-height:1.2;color:#FFFFFF;letter-spacing:-.015em}"
        ".tf-pips{display:grid;grid-template-columns:repeat(5,1fr);gap:5px;padding:0 16px 12px;background:#12131A}"
        ".tf-pip{height:4px;border-radius:999px;background:#262A3B;transition:background .25s}"
        ".tf-pip.done{background:#E5B84B}.tf-pip.curr{background:#FDE047;box-shadow:0 0 8px rgba(253,224,71,.5)}.tf-pip.paid{background:#34D399}"
        ".tf-body{padding:4px 16px 18px}"
        ".tf-echo{background:#1A1C27;border-left:3px solid #E5B84B;border-radius:0 10px 10px 0;padding:10px 13px;margin:0 0 12px;"
        "font-style:italic;color:#E6D7AC;font-size:13.5px;line-height:1.55}"
        ".tf-opener{background:#171A24;border:1px solid #2A2F42;border-radius:10px;padding:10px 13px;margin:0 0 12px;"
        "color:#CBD5E1;font-size:14px;line-height:1.6}"
        ".tf-scene{font-size:15.5px;line-height:1.72;color:#F1F3F9;margin:0 0 16px}"
        ".tf-choices{display:grid;gap:10px}"
        ".tf-choice{display:flex;align-items:flex-start;gap:11px;width:100%;text-align:left;background:#1A1D29;border:1px solid #30354A;"
        "color:#F5F7FC;border-radius:12px;padding:13px 14px;font:inherit;font-size:14.5px;font-weight:600;line-height:1.42;cursor:pointer;"
        "transition:border-color .16s,background .16s,transform .12s}"
        ".tf-choice:hover{border-color:#E5B84B;background:#222638;transform:translateY(-1px)}"
        ".tf-choice-key{flex:0 0 24px;height:24px;border-radius:7px;background:rgba(229,184,75,.16);border:1px solid rgba(229,184,75,.45);"
        "color:#F5C451;display:inline-flex;align-items:center;justify-content:center;font-size:12px;font-weight:800;margin-top:1px}"
        ".tf-paywall{background:linear-gradient(145deg,#1D1724 0%,#151824 100%);border:1.5px solid #E5B84B;border-radius:14px;padding:16px;margin-top:12px}"
        ".tf-paywall h3{margin:0 0 6px;color:#F5C451;font-size:16px}"
        ".tf-paywall p{margin:0 0 12px;color:#D4D8E6;font-size:14px;line-height:1.55}"
        ".tf-cta{display:inline-flex;align-items:center;justify-content:center;width:100%;background:linear-gradient(90deg,#D4A024,#E5B84B);"
        "color:#101116;border:0;border-radius:10px;padding:12px 16px;font-weight:800;font-size:14.5px;cursor:pointer;transition:filter .15s}"
        ".tf-cta:hover{filter:brightness(1.07)}"
        ".tf-cta:disabled{opacity:.6;cursor:wait}"
        ".tf-tier-row{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:9px}"
        ".tf-tier-chip{background:#1B1E2B;border:1px solid #32374C;color:#E2E6F3;border-radius:9px;padding:9px 10px;font-size:12px;font-weight:700;cursor:pointer;text-align:center}"
        ".tf-tier-chip:hover{border-color:#E5B84B;color:#FFF}"
        ".tf-tier-chip small{display:block;color:#9CA3B8;font-weight:500;font-size:11px;margin-top:2px}"
        ".tf-card{background:#12131A;border:1px solid #282B3B;border-radius:14px;padding:15px;color:#F3F4F8;box-shadow:0 12px 30px rgba(8,9,16,.24)}"
        ".tf-card h3{margin:0 0 8px;color:#FFFFFF;font-size:15px}"
        ".tf-mut{color:#9CA3B8;font-size:12.5px;line-height:1.5}"
        ".tf-log{padding-left:18px;margin:6px 0 0;color:#CBD5E1;font-size:13px;line-height:1.55;min-height:54px}"
        ".tf-log li{margin-bottom:5px}"
        ".tf-share-row{display:flex;gap:7px;flex-wrap:wrap;margin-top:10px}"
        ".tf-share-btn{background:#1C2030;border:1px solid #343A52;color:#E5E7F0;border-radius:8px;padding:7px 11px;font-size:12.5px;font-weight:700;cursor:pointer}"
        ".tf-share-btn:hover{border-color:#E5B84B;color:#F5C451}"
        ".tf-card label.fld{color:#A8B0C6;margin-top:10px}"
        ".tf-card input,.tf-card select{background:#1A1D29;border:1px solid #31364A;color:#F5F7FC}"
        ".tf-card input::placeholder{color:#78809A}"
        ".tf-ending-out{background:#171A25;border:1px solid #34394E;border-radius:10px;padding:13px;margin-top:10px;white-space:pre-wrap;font-size:13.5px;line-height:1.65;color:#EEF1F8}"
        ".tf-badge-unlocked{display:inline-block;background:rgba(16,185,129,.16);color:#34D399;border:1px solid rgba(52,211,153,.4);padding:3px 9px;border-radius:999px;font-size:11px;font-weight:800;margin-bottom:8px}"
        "@media(max-width:520px){.tf-hud{gap:7px;padding:9px 10px}.tf-stat{padding:7px 8px}.tf-stat-val{font-size:16px}.tf-stat-arch{font-size:12px}.tf-tier-row{grid-template-columns:1fr}}"
        "</style>"
    )

    body_html = (
        "<div class='tf-shell'>"
        "<div class='tf-main-col'>"
        # Compact live Tension / Trust / Archetype HUD directly above the chapter card
        "<div id='tf-hud' class='tf-hud' aria-live='polite'>"
        "<div class='tf-stat'>"
        "<div class='tf-stat-top'><span class='tf-stat-lbl'>Tension</span><span id='delta-tension' class='tf-delta'></span></div>"
        "<div class='tf-stat-val'><span id='st-tension'>30</span><span style='font-size:11px;color:#7C849B'>/100</span></div>"
        "<div class='tf-meter'><div id='bar-tension' class='tf-meter-fill tf-fill-tension' style='width:30%'></div></div>"
        "</div>"
        "<div class='tf-stat'>"
        "<div class='tf-stat-top'><span class='tf-stat-lbl'>Trust</span><span id='delta-trust' class='tf-delta'></span></div>"
        "<div class='tf-stat-val'><span id='st-trust'>50</span><span style='font-size:11px;color:#7C849B'>/100</span></div>"
        "<div class='tf-meter'><div id='bar-trust' class='tf-meter-fill tf-fill-trust' style='width:50%'></div></div>"
        "</div>"
        "<div class='tf-stat'>"
        "<div class='tf-stat-top'><span class='tf-stat-lbl'>Archetype</span></div>"
        "<div id='st-trait' class='tf-stat-val tf-stat-arch'>Undecided</div>"
        "<div id='st-progress-note' class='tf-mut' style='font-size:11px;margin-top:3px'>Ch 1 of 5</div>"
        "</div>"
        "</div>"
        # Dark Neo-Noir Interactive Story Stage Card (#12131A)
        "<div id='drama-stage' class='tf-stage'>"
        "<div class='tf-poster-wrap'>"
        "<img class='tf-poster-img' src='/app/creatives/twist-drama-unlock_ad_v1.png' "
        "alt='SILK &amp; LEDGER: The Heir&apos;s Double Life — Neo-Noir Victoria Harbour Thriller' "
        "loading='eager' onerror=\"this.style.display='none'\">"
        "<div class='tf-poster-scrim'>"
        "<div class='tf-stage-top'>"
        "<span class='tf-ch-pill' id='drama-ch-pill'>Chapter 1 of 5 · Free Preview</span>"
        "<div class='tf-top-actions'>"
        "<button type='button' id='btn-jump-ch4' class='tf-ghost-btn' style='display:none' onclick='window.__jumpToChapter4()'>Jump to Ch 4</button>"
        "<button type='button' class='tf-ghost-btn' onclick='window.__restartDrama()'>Restart</button>"
        "</div>"
        "</div>"
        "<div>"
        "<div class='tf-kicker'>SILK &amp; LEDGER · THE HEIR&apos;S DOUBLE LIFE</div>"
        "<h2 id='drama-title'></h2>"
        "</div>"
        "</div>"
        "</div>"
        "<div class='tf-pips' aria-hidden='true'>"
        "<div id='tf-pip-0' class='tf-pip'></div>"
        "<div id='tf-pip-1' class='tf-pip'></div>"
        "<div id='tf-pip-2' class='tf-pip'></div>"
        "<div id='tf-pip-3' class='tf-pip'></div>"
        "<div id='tf-pip-4' class='tf-pip'></div>"
        "</div>"
        "<div class='tf-body'>"
        "<div id='drama-echo' class='tf-echo' style='display:none'></div>"
        "<div id='drama-opener' class='tf-opener' style='display:none'></div>"
        "<p id='drama-scene' class='tf-scene'></p>"
        "<div id='drama-choices' class='tf-choices'></div>"
        "<div id='drama-paywall' class='tf-paywall' style='display:none'>"
        "<h3 id='drama-paywall-title'>Chapter 4 Locked — Unlock Full Season 1</h3>"
        "<p id='drama-paywall-copy'>Your choices locked in a high-stakes path. Unlock Chapters 4 &amp; 5 and the Custom AI Ending Studio in one tap.</p>"
        "<div id='drama-unlock-status' class='tf-mut' style='margin-bottom:10px;display:none'></div>"
        "<button type='button' id='btn-unlock-season' class='tf-cta' onclick='window.__openCheckout(9)'>Unlock Chapters 4–5 + 10 AI Endings ($9)</button>"
        "<div class='tf-tier-row'>"
        "<button type='button' class='tf-tier-chip' onclick='window.__openCheckout(19)'>Director&apos;s Cut · $19<small>30 custom endings + script export</small></button>"
        "<button type='button' class='tf-tier-chip' onclick='window.__openCheckout(49)'>Collector&apos;s Pass · $49<small>100 custom endings (one-time)</small></button>"
        "</div>"
        "<div id='drama-retry-wrap' style='display:none;margin-top:9px'>"
        "<button type='button' class='tf-ghost-btn' style='width:100%' onclick='window.__retryPaidChapters()'>Retry Loading Unlocked Chapters 4 &amp; 5</button>"
        "</div>"
        "<p class='tf-mut' style='margin:10px 0 0'>One-time unlock · Your choices &amp; stats are saved automatically across checkout.</p>"
        "</div>"
        "</div>"
        "</div>"
        "</div>"
        # Side column: Case Dossier + Viral Share + Hidden-Until-Ch4-Unlock Custom AI Ending Studio
        "<div class='tf-side-col'>"
        "<div class='tf-card'>"
        "<h3>Your Case Dossier</h3>"
        "<p class='tf-mut' style='margin:0 0 6px'>Every choice reshapes the next chapter and your final archetype.</p>"
        "<ol id='drama-log' class='tf-log'></ol>"
        "<div style='margin-top:12px;padding-top:12px;border-top:1px solid #262A3B'>"
        "<h3 style='margin-bottom:4px'>Challenge Friends With Your Cliffhanger</h3>"
        "<p class='tf-mut' style='margin:0'>Share your live archetype &amp; Tension/Trust score in 1 tap.</p>"
        "<div class='tf-share-row'>"
        "<button type='button' id='drama-share-x' class='tf-share-btn' onclick='window.__shareDrama(\"x\")'>Share on X</button>"
        "<button type='button' id='drama-share-tg' class='tf-share-btn' onclick='window.__shareDrama(\"tg\")'>Share on Telegram</button>"
        "<button type='button' id='drama-share-copy' class='tf-share-btn' onclick='window.__shareDrama(\"copy\")'>Copy Link</button>"
        "</div>"
        "<div id='drama-share-status' class='tf-mut' style='margin-top:7px'></div>"
        "</div>"
        "</div>"
        # Hidden until Chapter 4 unlock — never spoils Elena's fate on Chapter 1!
        "<div id='ending-forge' class='tf-card' style='display:none'>"
        "<span id='studio-tier-badge' class='tf-badge-unlocked'>Season 1 Unlocked</span>"
        "<h3>Custom AI Ending Studio</h3>"
        "<p id='studio-subtitle' class='tf-mut' style='margin:0 0 8px'>Personalize your protagonist, decide Elena&apos;s final fate, and inject your own plot twist to generate a bespoke Season 1 finale &amp; Season 2 hook.</p>"
        "<div id='ending-credits-meta' class='tf-mut' style='margin-bottom:6px;color:#F5C451'></div>"
        "<label class='fld' for='hero-name'>Protagonist Name</label>"
        "<input id='hero-name' value='Alex Lin' maxlength='60'>"
        "<label class='fld' for='rival-fate'>Elena&apos;s Final Fate</label>"
        "<select id='rival-fate'>"
        "<option value='exiled in Monaco with zero voting shares'>Exiled in Monaco with zero voting shares</option>"
        "<option value='forced to testify live before the harbour tribunal'>Forced to testify live before the tribunal</option>"
        "<option value='redeemed as your uneasy silent ally'>Redeemed as your uneasy silent ally</option>"
        "</select>"
        "<label class='fld' for='custom-twist'>Your Custom Plot Twist</label>"
        "<input id='custom-twist' maxlength='240' placeholder='e.g. Julian staged his collapse to expose a hidden syndicate'>"
        "<button type='button' id='btn-forge-ai-ending' class='tf-cta' style='margin-top:12px' onclick='window.__forgeCustomEnding()'>Write My Custom AI Finale</button>"
        "<button type='button' id='btn-export-script' class='tf-ghost-btn' style='width:100%;margin-top:8px' onclick='window.__exportDramaScript()'>Export Full Script (.txt)</button>"
        "<div id='custom-ending-meta' class='tf-mut' style='margin-top:9px'></div>"
        "<div id='custom-ending-out' class='tf-ending-out' style='display:none'></div>"
        "</div>"
        "</div>"
        "</div>"
    )

    app_script = (
        "(function(){"
        f"const FREE_CHAPTERS={json.dumps(FREE_CHAPTERS)};"
        f"const CH4_TEASERS={json.dumps(CH4_LOCKED_TEASERS)};"
        f"const CH4_TEASER_DEFAULT={json.dumps(CH4_LOCKED_TEASER_DEFAULT)};"
        f"const PAGE_LANG={json.dumps(lang)};"
        "const TOTAL_CHAPTERS=5;"
        "const STATE_KEY='zb_twist_state_v1';"
        "let CHAPTERS=FREE_CHAPTERS.slice();"
        "let idx=0;let tension=30;let trust=50;let traits={};let log=[];let choiceHistory=[];let lastEcho='';let hookFired=false;"
        "let unlocked=false;let paidLoaded=false;let paidLoading=false;let unlockedTierUsd=0;let activeUnlockToken='';"
        "let genCap=10;let genUsed=0;let lastEndingText='';let lastDeltaT=null;let lastDeltaTr=null;"
        "function clampScore(v){return Math.max(0,Math.min(100,Math.round(Number(v)||0)));}"
        "function escHtml(s){return String(s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/\"/g,'&quot;').replace(/'/g,'&#39;');}"
        "function tierCap(usd){const n=Number(usd)||9;if(n>=49)return 100;if(n>=19)return 30;return 10;}"
        "function tierLabel(usd){const n=Number(usd)||9;if(n>=49)return 'Collector\\'s Pass ($49)';if(n>=19)return 'Director\\'s Cut ($19)';return 'Full Season 1 ($9)';}"
        "function topTrait(){const ks=Object.keys(traits);if(!ks.length)return 'Undecided';"
        "return ks.sort((a,b)=>(traits[b]||0)-(traits[a]||0))[0];}"
        "function saveState(){try{localStorage.setItem(STATE_KEY,JSON.stringify({idx:idx,tension:tension,trust:trust,traits:traits,log:log,choiceHistory:choiceHistory,lastEcho:lastEcho,hookFired:hookFired}));}catch(_){}}"
        "function restoreState(){try{const raw=localStorage.getItem(STATE_KEY);if(!raw)return;const s=JSON.parse(raw);if(!s||typeof s!=='object')return;"
        "if(typeof s.idx==='number'&&isFinite(s.idx)&&s.idx>=0)idx=Math.min(TOTAL_CHAPTERS,Math.floor(s.idx));"
        "if(typeof s.tension==='number'&&isFinite(s.tension))tension=s.tension;"
        "if(typeof s.trust==='number'&&isFinite(s.trust))trust=s.trust;"
        "if(s.traits&&typeof s.traits==='object'&&!Array.isArray(s.traits))traits=s.traits;"
        "if(Array.isArray(s.log))log=s.log.map(x=>String(x).slice(0,180)).slice(0,12);"
        "if(Array.isArray(s.choiceHistory))choiceHistory=s.choiceHistory.map(n=>Math.max(0,Math.min(2,Number(n)||0))).slice(0,TOTAL_CHAPTERS);"
        "if(typeof s.lastEcho==='string')lastEcho=s.lastEcho.slice(0,320);"
        "if(typeof s.hookFired==='boolean')hookFired=s.hookFired;}catch(_){}}"
        "function setDeltaBadge(id,val,isTension){const el=document.getElementById(id);if(!el)return;"
        "if(val===null||val===0){el.textContent='';el.className='tf-delta';return;}"
        "el.textContent=(val>0?'+':'')+val;"
        "el.className='tf-delta show '+(isTension?(val>0?'hot':'pos'):(val>0?'pos':'neg'));}"
        "function updateStudioControls(){"
        "const forge=document.getElementById('ending-forge');if(!forge)return;"
        "const canShow=unlocked&&paidLoaded&&idx>=FREE_CHAPTERS.length;"
        "forge.style.display=canShow?'block':'none';"
        "if(!canShow)return;"
        "const badge=document.getElementById('studio-tier-badge');"
        "if(badge)badge.textContent=tierLabel(unlockedTierUsd)+' · Active';"
        "const cred=document.getElementById('ending-credits-meta');"
        "if(cred){const rem=Math.max(0,genCap-genUsed);cred.textContent='Custom endings remaining: '+rem+' of '+genCap;}"
        "const sub=document.getElementById('studio-subtitle');"
        "if(sub){sub.textContent=idx>=TOTAL_CHAPTERS?'Season 1 complete! Personalize your protagonist, Elena\\'s fate, and custom twist to generate your bespoke finale & Season 2 hook.':'Unlocked alongside Chapter 4! Finish Chapter 5 or generate a custom finale right now from your live choices.';}"
        "const expBtn=document.getElementById('btn-export-script');"
        "if(expBtn){expBtn.textContent=unlockedTierUsd>=19?'Export Full Script (.txt)':'Unlock Script Export ($19 Director\\'s Cut)';}}"
        "function renderPips(){for(let i=0;i<TOTAL_CHAPTERS;i++){const el=document.getElementById('tf-pip-'+i);if(!el)continue;"
        "let cls='tf-pip';if(i<idx)cls+=' done';else if(i===idx)cls+=' curr';else if(i>=FREE_CHAPTERS.length&&unlocked&&paidLoaded)cls+=' paid';"
        "el.className=cls;}}"
        "function render(){"
        "const tVal=clampScore(tension);const trVal=clampScore(trust);const arch=topTrait();"
        "document.getElementById('st-tension').textContent=tVal;"
        "document.getElementById('st-trust').textContent=trVal;"
        "document.getElementById('st-trait').textContent=arch;"
        "const bt=document.getElementById('bar-tension');if(bt)bt.style.width=tVal+'%';"
        "const btr=document.getElementById('bar-trust');if(btr)btr.style.width=trVal+'%';"
        "setDeltaBadge('delta-tension',lastDeltaT,true);setDeltaBadge('delta-trust',lastDeltaTr,false);"
        "const progNote=document.getElementById('st-progress-note');"
        "if(progNote){progNote.textContent=idx>=TOTAL_CHAPTERS?'Finale Ready':('Ch '+Math.min(idx+1,TOTAL_CHAPTERS)+' of '+TOTAL_CHAPTERS);}"
        "const jumpBtn=document.getElementById('btn-jump-ch4');"
        "if(jumpBtn){jumpBtn.style.display=(unlocked&&paidLoaded&&idx<FREE_CHAPTERS.length)?'inline-flex':'none';}"
        "document.getElementById('drama-log').innerHTML=log.length?log.map(x=>'<li>'+escHtml(x)+'</li>').join(''):'<li>Make your first choice to shape the plot.</li>';"
        "const echoEl=document.getElementById('drama-echo');"
        "if(echoEl){if(lastEcho){echoEl.style.display='block';echoEl.textContent=lastEcho;}else{echoEl.style.display='none';echoEl.textContent='';}}"
        "renderPips();updateStudioControls();"
        "const openerEl=document.getElementById('drama-opener');"
        "const titleEl=document.getElementById('drama-title');"
        "const pillEl=document.getElementById('drama-ch-pill');"
        "const sceneEl=document.getElementById('drama-scene');"
        "const box=document.getElementById('drama-choices');"
        "const paywall=document.getElementById('drama-paywall');"
        "const retryWrap=document.getElementById('drama-retry-wrap');"
        "if(idx>=TOTAL_CHAPTERS&&unlocked&&paidLoaded){"
        "pillEl.textContent='Season 1 Complete · '+arch;"
        "titleEl.textContent='Season Finale Reached — Launch Your Custom Ending';"
        "if(openerEl){openerEl.style.display='none';openerEl.textContent='';}"
        "sceneEl.textContent='You completed all 5 chapters of SILK & LEDGER as a '+arch+' (Tension '+tVal+'/100, Trust '+trVal+'/100). Use the Custom AI Ending Studio to write your bespoke Season 1 finale & Season 2 cliffhanger.';"
        "box.innerHTML='';paywall.style.display='none';return;}"
        "if(idx>=FREE_CHAPTERS.length&&(!unlocked||!paidLoaded)){"
        "const ch3Pick=choiceHistory.length>=3?choiceHistory[2]:-1;"
        "const teaser=(ch3Pick>=0&&CH4_TEASERS[ch3Pick])?CH4_TEASERS[ch3Pick]:CH4_TEASER_DEFAULT;"
        "pillEl.textContent='Chapter 4 of '+TOTAL_CHAPTERS+' · Cliffhanger Locked';"
        "titleEl.textContent='Chapter 4 · The Rooftop Reveal';"
        "if(openerEl){openerEl.style.display='none';openerEl.textContent='';}"
        "sceneEl.textContent=teaser;"
        "box.innerHTML='';paywall.style.display='block';"
        "const pwTitle=document.getElementById('drama-paywall-title');"
        "const pwCopy=document.getElementById('drama-paywall-copy');"
        "if(pwTitle)pwTitle.textContent='Cliffhanger Reached as '+arch+' — Unlock Chapter 4 Now';"
        "if(pwCopy)pwCopy.textContent='Tension '+tVal+'/100 · Trust '+trVal+'/100. Unlock Chapters 4 & 5 immediately and open the Custom AI Ending Studio tailored to your exact choices.';"
        "const stEl=document.getElementById('drama-unlock-status');"
        "if(paidLoading&&stEl){stEl.style.display='block';stEl.textContent='Payment verified — loading Chapters 4 & 5...';}"
        "if(retryWrap)retryWrap.style.display=(!paidLoading&&window.__getSpeciesUnlock&&window.__getSpeciesUnlock()&&window.__getSpeciesUnlock().unlock_token&&!paidLoaded)?'block':'none';"
        "return;}"
        "const ch=CHAPTERS[idx];if(!ch){idx=0;render();return;}"
        "pillEl.textContent='Chapter '+ch.ch+' of '+TOTAL_CHAPTERS+(ch.free?' · Free Preview':' · Full Season 1');"
        "titleEl.textContent=ch.title;"
        "const prevPick=idx>0?choiceHistory[idx-1]:-1;"
        "const openerText=(ch.openers&&prevPick>=0&&ch.openers[prevPick])?ch.openers[prevPick]:'';"
        "if(openerEl){if(openerText){openerEl.style.display='block';openerEl.textContent=openerText;}else{openerEl.style.display='none';openerEl.textContent='';}}"
        "sceneEl.textContent=ch.scene;"
        "paywall.style.display='none';"
        "box.innerHTML=ch.choices.map((c,ci)=>'<button type=\"button\" class=\"tf-choice\" onclick=\"window.__pickChoice('+ci+')\"><span class=\"tf-choice-key\">'+String.fromCharCode(65+ci)+'</span><span>'+escHtml(c.label)+'</span></button>').join('');}"
        "async function loadPaidChapters(rec){"
        "const u=rec||(window.__getSpeciesUnlock&&window.__getSpeciesUnlock());"
        "const tok=u&&u.unlock_token?String(u.unlock_token).trim():'';"
        "if(!tok)return;"
        "if(paidLoaded){unlocked=true;render();return;}"
        "if(paidLoading)return;"
        "paidLoading=true;render();"
        "const stEl=document.getElementById('drama-unlock-status');"
        "try{"
        "const r=await fetch('/api/species/twist-drama/chapters',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({unlock_token:tok})});"
        "const d=await r.json();"
        "if(r.ok&&d.ok&&Array.isArray(d.chapters)&&d.chapters.length){"
        "CHAPTERS=FREE_CHAPTERS.concat(d.chapters);"
        "unlocked=true;paidLoaded=true;activeUnlockToken=tok;"
        "unlockedTierUsd=Number(d.tier_usd||(u&&u.tier_usd)||9);"
        "genCap=typeof d.generations_cap==='number'?d.generations_cap:tierCap(unlockedTierUsd);"
        "genUsed=typeof d.generations_used==='number'?d.generations_used:0;"
        "const params=new URLSearchParams(window.location.search);"
        "if(idx<FREE_CHAPTERS.length&&choiceHistory.length>=FREE_CHAPTERS.length){idx=FREE_CHAPTERS.length;saveState();}"
        "else if(idx===0&&choiceHistory.length===0&&params.get('order_id')){idx=FREE_CHAPTERS.length;saveState();}"
        "if(stEl){stEl.style.display='none';stEl.textContent='';}"
        "render();"
        "if(idx===FREE_CHAPTERS.length){const stg=document.getElementById('drama-stage');if(stg&&stg.scrollIntoView)stg.scrollIntoView({behavior:'smooth',block:'start'});}"
        "}else if(r.status===402){"
        "unlocked=false;paidLoaded=false;"
        "if(stEl){stEl.style.display='block';stEl.textContent='Unlock token expired or invalid — complete checkout to unlock Chapters 4 & 5.';}"
        "}else{"
        "if(stEl){stEl.style.display='block';stEl.textContent='Could not load Chapters 4 & 5 right now ('+(d.error||'temporary_error')+'). Tap Retry below.';}"
        "}"
        "}catch(e){"
        "if(stEl){stEl.style.display='block';stEl.textContent='Connection interrupted while loading Chapters 4 & 5. Tap Retry below.';}"
        "}finally{paidLoading=false;render();}}"
        "window.__pickChoice=function(ci){const ch=CHAPTERS[idx];if(!ch)return;const c=ch.choices[ci];if(!c)return;"
        "const prevT=clampScore(tension);const prevTr=clampScore(trust);"
        "tension=clampScore(tension+c.tension);trust=clampScore(trust+c.trust);"
        "lastDeltaT=tension-prevT;lastDeltaTr=trust-prevTr;"
        "traits[c.trait]=(traits[c.trait]||0)+1;"
        "choiceHistory[idx]=ci;"
        "log.push('Ch '+ch.ch+': '+c.label+' ('+c.trait+')');"
        "lastEcho=c.echo;"
        "const hud=document.getElementById('tf-hud');if(hud){hud.classList.remove('tf-pulse');void hud.offsetWidth;hud.classList.add('tf-pulse');}"
        "if(typeof window.__trackClick==='function')window.__trackClick('drama_ch'+ch.ch);"
        "if(ch.ch===3&&!hookFired){hookFired=true;if(typeof window.__postSpeciesEvent==='function'){"
        "const src=(typeof window.__getRefChannel==='function'&&window.__getRefChannel())||'drama_ch3_cliffhanger';"
        "window.__postSpeciesEvent('hook_complete',src,topTrait()+':T'+tension+':R'+trust);}}"
        "idx+=1;saveState();render();};"
        "window.__restartDrama=function(){idx=0;tension=30;trust=50;traits={};log=[];choiceHistory=[];lastEcho='';hookFired=false;lastDeltaT=null;lastDeltaTr=null;"
        "saveState();render();};"
        "window.__jumpToChapter4=function(){if(!unlocked||!paidLoaded)return;idx=FREE_CHAPTERS.length;saveState();render();};"
        "window.__retryPaidChapters=function(){loadPaidChapters(window.__getSpeciesUnlock&&window.__getSpeciesUnlock());};"
        "window.__shareDrama=function(channel){"
        "const arch=topTrait();const t=clampScore(tension);const tr=clampScore(trust);"
        "const stage=idx>=TOTAL_CHAPTERS?'Season 1 Finale':(idx>=FREE_CHAPTERS.length?'Chapter 4 Cliffhanger':'Chapter '+(idx+1));"
        "const msg='I just hit the '+stage+' of SILK & LEDGER as a '+arch+' (Tension '+t+'/100 · Trust '+tr+'/100). Can you survive the rooftop twist?';"
        "if(typeof window.__shareViral==='function'){window.__shareViral(channel,msg,'drama-share-status');}};"
        "window.__forgeCustomEnding=async function(){"
        "const u=window.__getSpeciesUnlock&&window.__getSpeciesUnlock();const tok=(u&&u.unlock_token)||activeUnlockToken;"
        "if(!unlocked||!paidLoaded||!tok){window.__openCheckout(9);return;}"
        "const btn=document.getElementById('btn-forge-ai-ending');const meta=document.getElementById('custom-ending-meta');const out=document.getElementById('custom-ending-out');"
        "if(btn)btn.disabled=true;if(meta)meta.textContent='Writing your personalized Season 1 finale & Season 2 hook...';"
        "try{const r=await fetch('/api/species/twist-drama/generate-ending',{method:'POST',headers:{'Content-Type':'application/json'},"
        "body:JSON.stringify({unlock_token:tok,hero_name:(document.getElementById('hero-name').value||'Alex Lin').trim(),"
        "rival_fate:document.getElementById('rival-fate').value,custom_twist:(document.getElementById('custom-twist').value||'').trim(),"
        "archetype:topTrait(),tension:clampScore(tension),trust:clampScore(trust),choice_log:log,lang:PAGE_LANG})});"
        "const d=await r.json();"
        "if(r.status===402){window.__openCheckout(9);return;}"
        "if(typeof d.generations_used==='number')genUsed=d.generations_used;"
        "if(typeof d.generations_cap==='number')genCap=d.generations_cap;"
        "updateStudioControls();"
        "if(d.ok&&d.ending_text){lastEndingText=d.ending_text;out.style.display='block';out.textContent=d.ending_text;"
        "const rem=Math.max(0,genCap-genUsed);"
        "meta.innerHTML=d.ai_generated?('<strong>Custom Finale Ready</strong> · '+rem+' of '+genCap+' custom endings remaining'):('Offline preview generated (high traffic — 0 ending credits used; tap again to retry)');}"
        "else if(r.status===429){meta.textContent='You have used all '+genCap+' custom endings included in your pass. Upgrade your pass for more custom endings.';}"
        "else{meta.textContent='Could not generate ending: '+(d.error||'please_retry');}}catch(e){meta.textContent='Network error: '+e;}finally{if(btn)btn.disabled=false;}};"
        "window.__exportDramaScript=function(){"
        "if(!unlocked||!paidLoaded||unlockedTierUsd<19){"
        "const meta=document.getElementById('custom-ending-meta');"
        "if(meta)meta.textContent='Full screenplay export is included in Director\\'s Cut ($19) and Collector\\'s Pass ($49).';"
        "window.__openCheckout(19);return;}"
        "const hero=(document.getElementById('hero-name').value||'Alex Lin').trim();"
        "const lines=['SILK & LEDGER: THE HEIR\\'S DOUBLE LIFE — PERSONAL SCRIPT EXPORT',"
        "'================================================================',"
        "'Protagonist: '+hero,'Archetype: '+topTrait(),'Tension: '+clampScore(tension)+'/100 | Trust: '+clampScore(trust)+'/100','',"
        "'CHOICE HISTORY:'].concat(log.length?log.map((x,i)=>(i+1)+'. '+x):['(No choices recorded yet)']);"
        "if(lastEndingText){lines.push('','BESPOKE SEASON 1 FINALE:',lastEndingText);}"
        "const blob=new Blob([lines.join('\\n')+'\\n'],{type:'text/plain;charset=utf-8'});"
        "const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='silk-and-ledger-script.txt';a.click();"
        "setTimeout(()=>URL.revokeObjectURL(url),1500);"
        "const meta=document.getElementById('custom-ending-meta');if(meta)meta.textContent='Downloaded silk-and-ledger-script.txt.';};"
        "window.__onSpeciesUnlocked=function(rec){loadPaidChapters(rec);};"
        "restoreState();"
        "render();"
        "const existingUnlock=window.__getSpeciesUnlock&&window.__getSpeciesUnlock();"
        "if(existingUnlock&&existingUnlock.unlock_token){loadPaidChapters(existingUnlock);}"
        "})();"
    )

    return render_app_shell(
        slug="twist-drama-unlock",
        title="TwistFate — SILK & LEDGER Interactive Neo-Noir Thriller",
        badge="Interactive Neo-Noir Thriller · 3 Free Chapters",
        headline="SILK & LEDGER: 3 Choices, 60 Seconds to the Twist",
        lead=(
            "Play Chapters 1-3 free with live branching consequences that reshape every scene. "
            "Unlock Chapters 4-5 + a personalized AI finale forged from your exact choices."
        ),
        body_html=body_html,
        tiers=(
            (9, "Full Season 1", "Chapters 4-5 + 10 personalized AI endings"),
            (19, "Director's Cut", "Chapters 4-5 + 30 custom endings + script export"),
            (49, "Collector's Pass", "Chapters 4-5 + 100 custom endings (one-time)"),
        ),
        app_script=app_script,
        lang=lang,
        extra_head=noir_css,
    )
