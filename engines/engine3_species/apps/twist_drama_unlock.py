#!/usr/bin/env python3
"""Species #5: TwistFate (`twist-drama-unlock`) — Interactive 3-Choice Branching Micro-Drama & Custom Ending Unlocker.

Pure C-end consumer entertainment impulse app (0% B2B):
  - Mobile-first vertical interactive thriller/romance micro-drama:
    "SILK & LEDGER: The Heir's Double Life"
  - Chapters 1, 2, and 3 are 100% FREE with 3 distinct branching choices per chapter,
    live Tension/Trust/Archetype state tracking, culminating in a high-voltage cliffhanger
  - Chapter 4 triggers seamless 1-tap LIVE Creem ($9/$19/$49) or Base USDC unlock
  - Paid unlock immediately opens Chapters 4–8 + Custom Ending Forge (choose protagonist
    name, rival fate, and finale twist -> generates personalized finale + shareable story card).
"""
from __future__ import annotations

import json
from typing import Any, Mapping

from .shared_ui import render_app_shell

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
            "Your choices across the night have sealed the dynasty's fate — now forge your permanent custom finale below."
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
        "<h3 style='margin:0 0 6px'>Cliffhanger Reached — Unlock Full Season (Chapters 4-5 + Custom Ending Forge)</h3>"
        "<p class='mut' style='margin:0 0 10px'>Your choices built a unique path. Unlock Chapters 4-5, all alternate twists, "
        "and the Custom Ending Forge instantly with 1-tap Creem Card/Apple Pay or Base USDC.</p>"
        "<button type='button' class='btn full' onclick='window.__openCheckout(9)'>Unlock Full Season Now ($9)</button>"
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
        "<h3>Custom Ending Forge (Unlocks with Full Season)</h3>"
        "<label class='fld' for='hero-name'>Protagonist Name</label>"
        "<input id='hero-name' value='Alex Lin'>"
        "<label class='fld' for='rival-fate'>Elena's Final Fate</label>"
        "<select id='rival-fate'>"
        "<option value='exiled in Monaco with zero voting shares'>Exiled in Monaco with zero voting shares</option>"
        "<option value='forced to testify live before the harbour tribunal'>Forced to testify live before the tribunal</option>"
        "<option value='redeemed as your uneasy silent ally'>Redeemed as your uneasy silent ally</option>"
        "</select>"
        "<button type='button' class='btn sec full' style='margin-top:10px' onclick='window.__forgeCustomEnding()'>Generate Custom Finale Card</button>"
        "<div id='custom-ending-out' class='mut' style='margin-top:10px;white-space:pre-wrap'></div>"
        "</div>"
        "</div>"
        "</div>"
    )

    app_script = (
        "(function(){"
        f"const CHAPTERS={json.dumps(STORY_CHAPTERS)};"
        "let idx=0;let tension=30;let trust=50;let traits={};let log=[];let unlocked=false;"
        "function topTrait(){const ks=Object.keys(traits);if(!ks.length)return 'Undecided';"
        "return ks.sort((a,b)=>traits[b]-traits[a])[0];}"
        "function render(){const ch=CHAPTERS[idx];"
        "document.getElementById('st-tension').textContent=Math.max(0,Math.min(100,tension));"
        "document.getElementById('st-trust').textContent=Math.max(0,Math.min(100,trust));"
        "document.getElementById('st-trait').textContent=topTrait();"
        "document.getElementById('drama-log').innerHTML=log.length?log.map(x=>'<li>'+x+'</li>').join(''):'<li>Make your first choice to shape the plot.</li>';"
        "if(!ch){document.getElementById('drama-ch-pill').textContent='Season Complete · Archetype: '+topTrait();"
        "document.getElementById('drama-title').textContent='Finale Reached — Forge Your Custom Ending';"
        "document.getElementById('drama-scene').textContent='You completed all 5 chapters of SILK & LEDGER. Use the Custom Ending Forge to export your personalized story ending.';"
        "document.getElementById('drama-choices').innerHTML='';document.getElementById('drama-paywall').style.display='none';return;}"
        "const locked=!ch.free&&!unlocked;"
        "document.getElementById('drama-ch-pill').textContent='Chapter '+ch.ch+' of '+CHAPTERS.length+(ch.free?' · Free Preview':' · Full Season');"
        "document.getElementById('drama-title').textContent=ch.title;"
        "document.getElementById('drama-scene').textContent=locked?'[CLIFFHANGER LOCKED] Chapter 4 picks up the exact second the helicopter visor lifts — unlock the Full Season to play Chapters 4 & 5 and forge your custom ending.':ch.scene;"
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
        "window.__forgeCustomEnding=function(){if(!unlocked){window.__openCheckout(9);return;}"
        "const hero=(document.getElementById('hero-name').value||'Alex Lin').trim();"
        "const fate=document.getElementById('rival-fate').value;"
        "const txt='EPILOGUE — '+hero.toUpperCase()+' ('+topTrait()+')\\n'"
        "+'Tension '+Math.max(0,Math.min(100,tension))+'/100 · Trust '+Math.max(0,Math.min(100,trust))+'/100\\n\\n'"
        "+'By sunrise over Victoria Harbour, '+hero+' sealed the final ledger. Elena was '+fate+'. '"
        "+'Every choice you made across '+log.length+' turning points locked in the '+topTrait()+' canon ending.';"
        "document.getElementById('custom-ending-out').textContent=txt;};"
        "window.__onSpeciesUnlocked=function(){unlocked=true;render();};"
        "render();"
        "})();"
    )

    return render_app_shell(
        slug="twist-drama-unlock",
        title="TwistFate — Interactive 3-Choice Micro-Drama & Custom Ending Studio",
        badge="Interactive Micro-Drama · Chapters 1-3 Free",
        headline="SILK & LEDGER: 3 Choices, 60 Seconds to the Twist",
        lead="Play Chapters 1-3 completely free with live branching consequences. Reach the rooftop cliffhanger and unlock the full season + Custom Ending Forge in 1 tap.",
        body_html=body_html,
        tiers=(
            (9, "Full Season", "Chapters 4-5 + Forge"),
            (19, "Director's Cut", "All 6 Secret Endings"),
            (49, "Drama Club Pass", "All Future Seasons"),
        ),
        app_script=app_script,
        lang=lang,
    )
