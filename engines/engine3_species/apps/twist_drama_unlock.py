#!/usr/bin/env python3
"""Species #5: TwistFate (`twist-drama-unlock`) — Interactive Micro-Drama + Live LLM Custom Ending Generator.

Pure C-end consumer entertainment impulse app (0% B2B):
  - Mobile-first vertical interactive thriller/romance micro-drama:
    "SILK & LEDGER: The Heir's Double Life"
  - Chapters 1, 2, and 3 are 100% FREE with 3 distinct branching choices per chapter,
    live Tension/Trust/Archetype state tracking, culminating in a high-voltage cliffhanger
  - Chapter 4 triggers seamless 1-tap LIVE Creem ($9/$19/$49) or Base USDC unlock
  - Paid unlock immediately opens Chapters 4-5 + REAL Server-Side Fast LLM Story Continuation
    (`POST /api/species/twist-drama/generate-ending` powered by Gemini 2.5 Flash / Groq / SiliconFlow)
    writing a bespoke 3-scene finale & Season 2 cliffhanger from the player's exact choice history!
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any, Dict, Mapping

from ..ai_provider_client import generate_ai_text
from ..creem_usdc_rail import DEFAULT_ROAS_DB, verify_unlock_token
from .shared_ui import render_app_shell

MAX_DRAMA_AI_GENERATIONS_PER_ORDER = 30

STORY_CHAPTERS = [
    {
        "ch": 1,
        "free": True,
        "title": "Chapter 1 · The Midnight Keycard",
        "scene": (
            "11:47 PM at the glass penthouse overlooking Victoria Harbour. Your estranged half-brother Julian "
            "just collapsed his champagne flute on the marble floor — and slipped a gold vault keycard into your coat pocket "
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
        "title": "Chapter 3 · The Rooftop Ultimatum (Cliffhanger)",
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
    {
        "ch": 4,
        "free": False,
        "title": "Chapter 4 · The Pilot's Mask Drops",
        "scene": (
            "The helicopter pilot pulls off the tinted visor. It's Julian's vanished fiancée, Clara — alive, calm, "
            "and holding the original Swiss escrow ledger. 'Elena never owned the boathouse,' Clara says over the intercom. "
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
        "scene": (
            "6:04 AM. Sunlight breaks pink across the harbor mist. The boardroom doors swing wide, every seat turned toward you. "
            "Your choices across the night have sealed the dynasty's fate — now fire the Live AI Ending Engine below."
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


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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


def generate_paid_drama_ending(
    payload: Mapping[str, Any],
    *,
    db_path: Path = DEFAULT_ROAS_DB,
    llm_generator: Any = None,
) -> Dict[str, Any]:
    """Process `POST /api/species/twist-drama/generate-ending` via real live LLM on verified paid unlock."""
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
    hero_name = str(payload.get("hero_name") or "Alex Lin").strip()[:60] or "Alex Lin"
    rival_fate = str(payload.get("rival_fate") or "exiled in Monaco with zero voting shares").strip()[:160]
    archetype = str(payload.get("archetype") or "Shadow Strategist").strip()[:48]
    tension = max(0, min(100, int(payload.get("tension") or 65)))
    trust = max(0, min(100, int(payload.get("trust") or 50)))
    custom_twist = str(payload.get("custom_twist") or "").strip()[:240]
    lang = str(payload.get("lang") or "en").strip()[:12]
    raw_log = payload.get("choice_log") or []
    choice_lines = [str(item)[:140] for item in (raw_log[:8] if isinstance(raw_log, list) else [])]

    conn = _init_drama_db(db_path)
    try:
        cnt = int(
            conn.execute("SELECT COUNT(*) FROM drama_ai_endings WHERE order_id = ?", (order_id,)).fetchone()[0]
        )
        if cnt >= MAX_DRAMA_AI_GENERATIONS_PER_ORDER:
            return {
                "ok": False,
                "http_status": 429,
                "ai_generated": False,
                "error": f"order_generation_cap_reached:{MAX_DRAMA_AI_GENERATIONS_PER_ORDER}",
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
        provider = str(llm_res.get("provider") or "gemini")
        model = str(llm_res.get("model") or "gemini-2.5-flash")
    else:
        ending_text = (
            f"EPILOGUE (DETERMINISTIC FALLBACK — LIVE LLM TEMPORARILY BUSY) — {hero_name.upper()} ({archetype})\n"
            f"Tension {tension}/100 · Trust {trust}/100\n\n"
            f"By sunrise over Victoria Harbour, {hero_name} sealed the final ledger. Elena was {rival_fate}. "
            + (f"Twist locked: {custom_twist}. " if custom_twist else "")
            + f"Every choice across {len(choice_lines)} turning points sealed the {archetype} canon ending."
        )
        provider = "deterministic_fallback"
        model = "fallback_offline"

    conn = _init_drama_db(db_path)
    try:
        conn.execute(
            """
            INSERT INTO drama_ai_endings (order_id, hero_name, archetype, ai_generated, provider, model, created_at_utc)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (order_id, hero_name, archetype, 1 if ai_ok else 0, provider[:40], model[:64], _utc_now()),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "ok": True,
        "http_status": 200,
        "order_id": order_id,
        "ai_generated": ai_ok,
        "provider": provider,
        "model": model,
        "hero_name": hero_name,
        "archetype": archetype,
        "ending_text": ending_text,
        "sha256": llm_res.get("sha256") or "",
        "llm_error": None if ai_ok else llm_res.get("error"),
    }


def render_twist_drama_unlock(live_bundle: Mapping[str, Any] | None = None, *, lang: str = "en") -> str:
    body_html = (
        "<div class='grid2'>"
        "<div class='panel'>"
        "<div style='display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px'>"
        "<span class='pill' id='drama-ch-pill'>Chapter 1 of 5 · Free Preview</span>"
        "<button type='button' class='btn sec sm' onclick='window.__restartDrama()'>Restart Story</button>"
        "</div>"
        "<h2 id='drama-title' style='margin-top:6px'></h2>"
        "<p id='drama-scene' style='font-size:15px;line-height:1.65;margin:10px 0 14px'></p>"
        "<div id='drama-echo' class='surf' style='display:none;margin-bottom:12px;font-style:italic'></div>"
        "<div id='drama-choices' style='display:grid;gap:9px'></div>"
        "<div id='drama-paywall' class='lock-box' style='display:none'>"
        "<h3 style='margin:0 0 6px'>Cliffhanger Reached — Unlock Full Season (Chapters 4-5 + Live AI Ending Engine)</h3>"
        "<p class='mut' style='margin:0 0 10px'>Your choices built a unique path. Unlock Chapters 4-5 and our real live "
        "Gemini AI story continuation engine to write your bespoke finale + Season 2 cliffhanger in 1 tap.</p>"
        "<button type='button' class='btn full' onclick='window.__openCheckout(9)'>Unlock Full Season + AI Ending ($9)</button>"
        "</div>"
        "</div>"
        "<div class='panel'>"
        "<h3>Your Live Story State</h3>"
        "<div class='kpi-row'>"
        "<div class='kpi'><div class='lbl'>Tension</div><div class='val' id='st-tension'>30</div></div>"
        "<div class='kpi'><div class='lbl'>Trust</div><div class='val' id='st-trust'>50</div></div>"
        "<div class='kpi'><div class='lbl'>Archetype</div><div class='val' id='st-trait' style='font-size:15px'>Undecided</div></div>"
        "</div>"
        "<h3>Choice History</h3>"
        "<ol id='drama-log' class='mut' style='padding-left:18px;min-height:80px'></ol>"
        "<div id='ending-forge' class='surf' style='margin-top:12px'>"
        "<h3>Live AI Custom Ending Forge (Powered by Gemini 2.5 Flash)</h3>"
        "<label class='fld' for='hero-name'>Protagonist Name</label>"
        "<input id='hero-name' value='Alex Lin'>"
        "<label class='fld' for='rival-fate'>Elena's Final Fate</label>"
        "<select id='rival-fate'>"
        "<option value='exiled in Monaco with zero voting shares'>Exiled in Monaco with zero voting shares</option>"
        "<option value='forced to testify live before the harbour tribunal'>Forced to testify live before the tribunal</option>"
        "<option value='redeemed as your uneasy silent ally'>Redeemed as your uneasy silent ally</option>"
        "</select>"
        "<label class='fld' for='custom-twist'>Your Custom Plot Twist Directive (Fed Live to AI Writer)</label>"
        "<input id='custom-twist' placeholder='e.g. Julian fakes his collapse to trap a hidden Swiss banker'>"
        "<button type='button' id='btn-forge-ai-ending' class='btn full' style='margin-top:10px' onclick='window.__forgeCustomEnding()'>Generate Real AI Custom Finale</button>"
        "<div id='custom-ending-meta' class='mut' style='margin-top:8px'></div>"
        "<div id='custom-ending-out' class='surf' style='margin-top:8px;white-space:pre-wrap;display:none'></div>"
        "</div>"
        "</div>"
        "</div>"
    )

    app_script = (
        "(function(){"
        f"const CHAPTERS={json.dumps(STORY_CHAPTERS)};"
        f"const PAGE_LANG={json.dumps(lang)};"
        "let idx=0;let tension=30;let trust=50;let traits={};let log=[];let unlocked=false;"
        "function topTrait(){const ks=Object.keys(traits);if(!ks.length)return 'Undecided';"
        "return ks.sort((a,b)=>traits[b]-traits[a])[0];}"
        "function render(){const ch=CHAPTERS[idx];"
        "document.getElementById('st-tension').textContent=Math.max(0,Math.min(100,tension));"
        "document.getElementById('st-trust').textContent=Math.max(0,Math.min(100,trust));"
        "document.getElementById('st-trait').textContent=topTrait();"
        "document.getElementById('drama-log').innerHTML=log.length?log.map(x=>'<li>'+x+'</li>').join(''):'<li>Make your first choice to shape the plot.</li>';"
        "if(!ch){document.getElementById('drama-ch-pill').textContent='Season Complete · Archetype: '+topTrait();"
        "document.getElementById('drama-title').textContent='Finale Reached — Generate Your Live AI Ending';"
        "document.getElementById('drama-scene').textContent='You completed all 5 chapters of SILK & LEDGER. Run the Live AI Custom Ending Forge to write your bespoke Season 1 finale & Season 2 cliffhanger.';"
        "document.getElementById('drama-choices').innerHTML='';document.getElementById('drama-paywall').style.display='none';return;}"
        "const locked=!ch.free&&!unlocked;"
        "document.getElementById('drama-ch-pill').textContent='Chapter '+ch.ch+' of '+CHAPTERS.length+(ch.free?' · Free Preview':' · Full Season');"
        "document.getElementById('drama-title').textContent=ch.title;"
        "document.getElementById('drama-scene').textContent=locked?'[CLIFFHANGER LOCKED] Chapter 4 picks up the exact second the helicopter visor lifts — unlock the Full Season to play Chapters 4 & 5 and run the live AI Custom Ending Engine.':ch.scene;"
        "document.getElementById('drama-paywall').style.display=locked?'block':'none';"
        "const box=document.getElementById('drama-choices');"
        "if(locked){box.innerHTML='';return;}"
        "box.innerHTML=ch.choices.map((c,ci)=>'<button type=\"button\" class=\"btn sec full\" style=\"justify-content:flex-start;text-align:left\" onclick=\"window.__pickChoice('+ci+')\">'+String.fromCharCode(65+ci)+'. '+c.label+'</button>').join('');}"
        "window.__pickChoice=function(ci){const ch=CHAPTERS[idx];if(!ch)return;const c=ch.choices[ci];if(!c)return;"
        "tension+=c.tension;trust+=c.trust;traits[c.trait]=(traits[c.trait]||0)+1;"
        "log.push('Ch '+ch.ch+': '+c.label+' ('+c.trait+')');"
        "const echo=document.getElementById('drama-echo');echo.style.display='block';echo.textContent=c.echo;"
        "window.__trackClick('drama_ch'+ch.ch);idx+=1;render();};"
        "window.__restartDrama=function(){idx=0;tension=30;trust=50;traits={};log=[];"
        "const echo=document.getElementById('drama-echo');echo.style.display='none';echo.textContent='';render();};"
        "window.__forgeCustomEnding=async function(){"
        "const u=window.__getSpeciesUnlock();if(!unlocked||!u||!u.unlock_token){window.__openCheckout(9);return;}"
        "const btn=document.getElementById('btn-forge-ai-ending');const meta=document.getElementById('custom-ending-meta');const out=document.getElementById('custom-ending-out');"
        "if(btn)btn.disabled=true;if(meta)meta.textContent='Writing your custom finale via live Gemini 2.5 Flash AI...';"
        "try{const r=await fetch('/api/species/twist-drama/generate-ending',{method:'POST',headers:{'Content-Type':'application/json'},"
        "body:JSON.stringify({unlock_token:u.unlock_token,hero_name:(document.getElementById('hero-name').value||'Alex Lin').trim(),"
        "rival_fate:document.getElementById('rival-fate').value,custom_twist:(document.getElementById('custom-twist').value||'').trim(),"
        "archetype:topTrait(),tension:Math.max(0,Math.min(100,tension)),trust:Math.max(0,Math.min(100,trust)),choice_log:log,lang:PAGE_LANG})});"
        "const d=await r.json();"
        "if(r.status===402){window.__openCheckout(9);return;}"
        "if(d.ok&&d.ending_text){out.style.display='block';out.textContent=d.ending_text;"
        "meta.innerHTML=d.ai_generated?('<strong>REAL AI CONTINUATION:</strong> Written live by <code>'+d.model+'</code> ('+d.provider+')'):('Fallback text (live LLM unavailable: '+(d.llm_error||'busy')+')');}"
        "else{meta.textContent='Error: '+(d.error||'generation_failed');}}catch(e){meta.textContent='Network error: '+e;}finally{if(btn)btn.disabled=false;}};"
        "window.__onSpeciesUnlocked=function(){unlocked=true;render();};"
        "render();"
        "})();"
    )

    return render_app_shell(
        slug="twist-drama-unlock",
        title="TwistFate — Interactive Micro-Drama & Live AI Custom Ending Engine",
        badge="Interactive Micro-Drama · Live AI Finale Generator",
        headline="SILK & LEDGER: 3 Choices, 60 Seconds to the Twist",
        lead="Play Chapters 1-3 free with live branching consequences. Unlock Chapters 4-5 + real server-side Gemini 2.5 Flash AI story continuation that writes a bespoke finale from your exact choices.",
        body_html=body_html,
        tiers=(
            (9, "Full Season + AI", "Chapters 4-5 + Live AI"),
            (19, "Director's Cut", "30 Custom AI Endings"),
            (49, "Drama Club Pass", "All Future Seasons"),
        ),
        app_script=app_script,
        lang=lang,
    )
