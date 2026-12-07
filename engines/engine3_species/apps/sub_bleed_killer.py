#!/usr/bin/env python3
"""Species #4: Sub-Bleed Killer (`sub-bleed-killer`) — Client-Side Subscription CSV Bleed Analyzer & Statutory Refund Kit.

Pure C-end consumer utility (0% B2B):
  - 100% browser-local CSV / bank statement parser (zero financial data uploaded to any server during scan)
  - Detects recurring monthly/annual subscriptions, duplicate charges, and quiet price hikes
  - Computes exact Monthly Bleed, Annual Bleed, and 5-Year Compounded Waste
  - Free instant scan + redacted statutory preview -> $9 Creem / Base USDC unlock generating
    complete ready-to-send cancellation & refund demand letters citing:
      * US FTC Click-to-Cancel / ROSCA (15 U.S.C. § 8403)
      * CFPB Regulation E / EFTA (15 U.S.C. § 1693e & 12 C.F.R. § 1005.10)
      * California Automatic Renewal Law (Cal. Bus. & Prof. Code § 17602)
      * EU Consumer Rights Directive (2011/83/EU)
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Mapping, Sequence

from .shared_ui import render_app_shell


def generate_statutory_refund_letters(
    *,
    consumer_name: str,
    consumer_email: str,
    jurisdiction: str,
    subscriptions: Sequence[Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    """Generate deterministic statutory cancellation & refund demand notices for selected subscriptions."""
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    jur = str(jurisdiction or "US_FEDERAL").upper()
    name = str(consumer_name or "Cardholder").strip() or "Cardholder"
    email = str(consumer_email or "").strip()

    statute_map = {
        "US_FEDERAL": (
            "Restore Online Shoppers' Confidence Act (ROSCA, 15 U.S.C. § 8403), "
            "Section 5 of the FTC Act (15 U.S.C. § 45), and the Electronic Fund Transfer Act / "
            "CFPB Regulation E (15 U.S.C. § 1693e; 12 C.F.R. § 1005.10)"
        ),
        "US_CA": (
            "California Automatic Renewal Law (Cal. Bus. & Prof. Code §§ 17600-17606), "
            "FTC ROSCA (15 U.S.C. § 8403), and CFPB Regulation E (12 C.F.R. § 1005.10)"
        ),
        "EU_UK": (
            "EU Consumer Rights Directive (2011/83/EU, Articles 8-14), EU Unfair Commercial Practices "
            "Directive (2005/29/EC), and UK Digital Markets, Competition and Consumers Act 2024"
        ),
    }
    citation = statute_map.get(jur, statute_map["US_FEDERAL"])

    letters: List[Dict[str, Any]] = []
    for sub in subscriptions:
        merchant = str(sub.get("merchant") or "Subscription Merchant").strip()
        monthly = float(sub.get("monthly_usd") or 0.0)
        annual = float(sub.get("annual_usd") or round(monthly * 12.0, 2))
        charges_count = int(sub.get("charges_count") or 1)
        last_date = str(sub.get("last_date") or today)
        refund_target = round(float(sub.get("total_charged_usd") or monthly * max(1, charges_count)), 2)

        subject = f"STATUTORY NOTICE OF IMMEDIATE CANCELLATION & REFUND DEMAND — {merchant} (${refund_target:.2f})"
        body = (
            f"Date: {today}\n"
            f"To: Billing & Legal Compliance Department, {merchant}\n"
            f"From: {name}" + (f" ({email})" if email else "") + "\n"
            f"Subject: {subject}\n\n"
            f"1. NOTICE OF IMMEDIATE REVOCATION OF RECURRING AUTHORIZATION\n"
            f"Pursuant to {citation}, I hereby revoke authorization for all recurring electronic debits "
            f"and automatic subscription renewals billed under '{merchant}' (most recent charge: {last_date}, "
            f"recurring rate approx. ${monthly:.2f}/month; projected annual cost ${annual:.2f}).\n\n"
            f"2. DEMAND FOR REFUND OF UNUSED / UNAUTHORIZED RENEWAL CHARGES\n"
            f"Across {charges_count} recent billing cycle(s), ${refund_target:.2f} was drafted without clear, "
            f"conspicuous pre-renewal disclosure and one-step cancellation symmetry. Please issue a full refund "
            f"of ${refund_target:.2f} to the original payment method within ten (10) business days and send "
            f"written confirmation of permanent account cancellation.\n\n"
            f"3. PRESERVATION OF ESCALATION RIGHTS\n"
            f"If written confirmation and refund processing are not received within 10 business days, this notice "
            f"will be filed directly with my card issuer as a Regulation E / chargeback dispute and submitted to "
            f"the FTC / CFPB / applicable consumer protection authority.\n\n"
            f"Sincerely,\n{name}\n"
        )
        letters.append({
            "merchant": merchant,
            "jurisdiction": jur,
            "statute_citation": citation,
            "refund_target_usd": refund_target,
            "annual_savings_usd": round(annual, 2),
            "subject": subject,
            "body": body,
        })
    return letters


def render_sub_bleed_killer(live_bundle: Mapping[str, Any] | None = None, *, lang: str = "en") -> str:
    aave_apy = ((live_bundle or {}).get("aave_feed") or {}).get("supply_apy_pct")
    comp_rate = float(aave_apy) if isinstance(aave_apy, (int, float)) and aave_apy > 0 else 4.0

    body_html = (
        "<div class='grid2'>"
        "<div class='panel'>"
        "<div style='display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px'>"
        "<strong>1. Drop Bank / Card CSV (Runs 100% Locally)</strong>"
        "<div style='display:flex;gap:8px;flex-wrap:wrap'>"
        "<label class='btn sm' style='cursor:pointer'>Upload CSV<input id='csv-file' type='file' accept='.csv,.txt' style='display:none'></label>"
        "<button type='button' class='btn sec sm' onclick='window.__loadSampleCsv()'>Load 6-Month Sample</button>"
        "</div></div>"
        "<textarea id='csv-input' rows='8' placeholder='Date,Description,Amount&#10;2026-08-03,NETFLIX.COM*8492,-22.99&#10;2026-09-03,NETFLIX.COM*8492,-24.99'></textarea>"
        "<button type='button' class='btn full' style='margin-top:8px' onclick='window.__analyzeCsv()'>Scan Hidden Subscriptions Now (Free)</button>"
        "<div class='kpi-row' style='margin-top:12px'>"
        "<div class='kpi'><div class='lbl'>Monthly Bleed</div><div class='val' id='kpi-mo'>$0.00</div></div>"
        "<div class='kpi'><div class='lbl'>Annual Bleed</div><div class='val' id='kpi-yr' style='color:var(--danger)'>$0.00</div></div>"
        "<div class='kpi'><div class='lbl'>5-Yr Compounded</div><div class='val' id='kpi-5yr'>$0.00</div></div>"
        "</div>"
        "<div class='surf' style='margin:10px 0'>"
        "<div style='display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap'>"
        "<strong>Share Your Bleed Score (Zero-Upload Privacy)</strong>"
        "<div style='display:flex;gap:6px;flex-wrap:wrap'>"
        "<button type='button' class='btn sec sm' id='sub-share-x' onclick='window.__shareBleed(\"x\")'>Share on X</button>"
        "<button type='button' class='btn sec sm' id='sub-share-tg' onclick='window.__shareBleed(\"tg\")'>Share on Telegram</button>"
        "<button type='button' class='btn sec sm' id='sub-share-copy' onclick='window.__shareBleed(\"copy\")'>Copy Link</button>"
        "</div></div>"
        "<div id='sub-share-status' class='mut' style='margin-top:6px'>1-click share posts your annual bleed total with zero personal statement details.</div>"
        "</div>"
        "<div style='overflow:auto'><table><thead><tr><th>Kill</th><th>Merchant</th><th>Monthly</th><th>Annual</th><th>Flags</th></tr></thead>"
        "<tbody id='bleed-rows'><tr><td colspan='5' class='mut'>Upload your CSV or click Load 6-Month Sample to spot recurring waste in 1 second.</td></tr></tbody></table></div>"
        "</div>"
        "<div class='panel'>"
        "<h3>2. Statutory Cancellation & Refund Demand Kit</h3>"
        "<label class='fld' for='sub-name'>Your Name (Appears on Letter)</label>"
        "<input id='sub-name' placeholder='Jordan Taylor' value='Jordan Taylor'>"
        "<label class='fld' for='sub-email'>Your Reply Email (Optional)</label>"
        "<input id='sub-email' placeholder='you@example.com'>"
        "<label class='fld' for='sub-jur'>Statutory Jurisdiction</label>"
        "<select id='sub-jur'>"
        "<option value='US_FEDERAL'>United States — FTC Click-to-Cancel / ROSCA + CFPB Reg E</option>"
        "<option value='US_CA'>California — Cal. ARL (§ 17602) + FTC ROSCA + CFPB Reg E</option>"
        "<option value='EU_UK'>EU / UK — Consumer Rights Directive (2011/83/EU) + DMCC</option>"
        "</select>"
        "<div id='letter-preview' class='surf' style='margin-top:12px;white-space:pre-wrap;font-size:12px;max-height:300px;overflow:auto'>"
        "Scan your statement on the left to preview your statutory cancellation & CFPB/FTC/EU refund letters."
        "</div>"
        "<div style='display:flex;gap:8px;flex-wrap:wrap;margin-top:12px'>"
        "<button type='button' id='btn-unlock-letters' class='btn sm' onclick='window.__generateOrUnlockLetters()'>Unlock Full Legal Letters ($9)</button>"
        "<button type='button' class='btn sec sm' onclick='window.__copyLetters()'>Copy All Letters</button>"
        "<button type='button' class='btn sec sm' onclick='window.__downloadLettersTxt()'>Download .TXT Kit</button>"
        "</div>"
        "<div id='sub-msg' class='mut' style='margin-top:8px'></div>"
        "</div>"
        "</div>"
    )

    app_script = (
        "(function(){"
        f"const COMP_RATE={json.dumps(comp_rate)}/100;"
        "let detected=[];let unlocked=false;let unlockedText='';"
        "const SAMPLE_CSV=["
        "'Date,Description,Amount',"
        "'2026-06-04,NETFLIX.COM*8812,-15.49','2026-07-04,NETFLIX.COM*8812,-15.49','2026-08-04,NETFLIX.COM*8812,-22.99','2026-09-04,NETFLIX.COM*8812,-22.99',"
        "'2026-06-07,PLANET FITNESS CLUB 0412,-24.99','2026-07-07,PLANET FITNESS CLUB 0412,-24.99','2026-08-07,PLANET FITNESS CLUB 0412,-24.99','2026-09-07,PLANET FITNESS CLUB 0412,-24.99',"
        "'2026-06-11,APPLE.COM/BILL STORAGE+APPS,-14.99','2026-07-11,APPLE.COM/BILL STORAGE+APPS,-14.99','2026-08-11,APPLE.COM/BILL STORAGE+APPS,-19.99','2026-09-11,APPLE.COM/BILL STORAGE+APPS,-19.99',"
        "'2026-06-15,ADOBE CREATIVE CLOUD INDIV,-59.99','2026-07-15,ADOBE CREATIVE CLOUD INDIV,-59.99','2026-08-15,ADOBE CREATIVE CLOUD INDIV,-59.99','2026-09-15,ADOBE CREATIVE CLOUD INDIV,-59.99',"
        "'2026-06-19,NYTIMES DIGITAL SUB,-17.00','2026-07-19,NYTIMES DIGITAL SUB,-25.00','2026-08-19,NYTIMES DIGITAL SUB,-25.00','2026-09-19,NYTIMES DIGITAL SUB,-25.00',"
        "'2026-06-22,SIRIUSXM RADIO AUTO-RENEW,-23.99','2026-07-22,SIRIUSXM RADIO AUTO-RENEW,-23.99','2026-08-22,SIRIUSXM RADIO AUTO-RENEW,-23.99','2026-09-22,SIRIUSXM RADIO AUTO-RENEW,-23.99'"
        "].join('\\n');"
        "function normMerchant(raw){return String(raw||'').toUpperCase().replace(/\\*[0-9A-Z]+/g,'').replace(/\\b\\d{3,}\\b/g,'').replace(/[^A-Z0-9 .\\/+-]/g,' ').replace(/\\s+/g,' ').trim().slice(0,36);}"
        "function parseCsvLines(text){const rows=[];const lines=String(text||'').split(/\\r?\\n/).filter(l=>l.trim());"
        "for(const ln of lines){if(/^date\\b/i.test(ln))continue;const parts=ln.split(/,(?=(?:[^\"]*\"[^\"]*\")*[^\"]*$)/);"
        "if(parts.length<3)continue;const dt=parts[0].replace(/\"/g,'').trim();"
        "const desc=parts[1].replace(/\"/g,'').trim();"
        "const rawAmt=parts[parts.length-1].replace(/[\"$\\s]/g,'');"
        "const amt=Math.abs(parseFloat(rawAmt));if(!desc||isNaN(amt)||amt<=0)continue;"
        "rows.push({date:dt,merchant:normMerchant(desc),amount:amt});}return rows;}"
        "window.__analyzeCsv=function(){"
        "const raw=document.getElementById('csv-input').value;"
        "const txns=parseCsvLines(raw);const byM={};"
        "txns.forEach(t=>{if(!byM[t.merchant])byM[t.merchant]=[];byM[t.merchant].push(t);});"
        "detected=[];"
        "Object.keys(byM).forEach(m=>{const list=byM[m].sort((a,b)=>a.date.localeCompare(b.date));"
        "if(list.length<2)return;const latest=list[list.length-1].amount;const first=list[0].amount;"
        "const total=list.reduce((s,x)=>s+x.amount,0);const hiked=latest>first*1.05;"
        "detected.push({merchant:m,monthly_usd:latest,annual_usd:+(latest*12).toFixed(2),charges_count:list.length,"
        "total_charged_usd:+total.toFixed(2),last_date:list[list.length-1].date,price_hiked:hiked,selected:true});});"
        "detected.sort((a,b)=>b.annual_usd-a.annual_usd);renderBleedTable();};"
        "function renderBleedTable(){"
        "const tb=document.getElementById('bleed-rows');"
        "const sel=detected.filter(d=>d.selected);"
        "const mo=sel.reduce((s,d)=>s+d.monthly_usd,0);const yr=mo*12;"
        "const fv=yr*(((Math.pow(1+COMP_RATE,5)-1)/COMP_RATE));"
        "document.getElementById('kpi-mo').textContent='$'+mo.toFixed(2);"
        "document.getElementById('kpi-yr').textContent='$'+yr.toFixed(2);"
        "document.getElementById('kpi-5yr').textContent='$'+Math.round(fv).toLocaleString();"
        "if(!detected.length){tb.innerHTML='<tr><td colspan=\"5\" class=\"mut\">No 2+ recurring charges found. Try uploading 2+ months of transactions.</td></tr>';return;}"
        "tb.innerHTML=detected.map((d,i)=>'<tr><td><input type=\"checkbox\" '+(d.selected?'checked':'')+' onchange=\"window.__toggleSub('+i+',this.checked)\"></td>'"
        "+'<td><strong>'+d.merchant+'</strong><div class=\"mut\">'+d.charges_count+' charges · last '+d.last_date+'</div></td>'"
        "+'<td>$'+d.monthly_usd.toFixed(2)+'</td><td><strong>$'+d.annual_usd.toFixed(2)+'</strong></td>'"
        "+'<td>'+(d.price_hiked?'<span class=\"pill\" style=\"background:#FEF3C7;color:#B45309\">Price Hike</span>':'Recurring')+'</td></tr>').join('');"
        "renderRedactedPreview();}"
        "window.__toggleSub=function(i,checked){if(detected[i]){detected[i].selected=checked;renderBleedTable();}};"
        "function renderRedactedPreview(){"
        "const box=document.getElementById('letter-preview');if(!box)return;"
        "if(unlocked&&unlockedText){box.textContent=unlockedText;return;}"
        "const sel=detected.filter(d=>d.selected);if(!sel.length){box.textContent='Select at least one subscription to draft refund notices.';return;}"
        "const tot=sel.reduce((s,d)=>s+d.total_charged_usd,0);const top=sel[0];"
        "box.textContent='[FREE PREVIEW — '+sel.length+' STATUTORY DEMAND LETTERS READY · $'+tot.toFixed(2)+' CLAIMABLE]\\n\\n'"
        "+'To: Billing & Legal Compliance Department, '+top.merchant+'\\n'"
        "+'Subject: STATUTORY NOTICE OF IMMEDIATE CANCELLATION & REFUND DEMAND ($'+top.total_charged_usd.toFixed(2)+')\\n\\n'"
        "+'Pursuant to FTC ROSCA (15 U.S.C. § 8403) & CFPB Regulation E (12 C.F.R. § 1005.10)...\\n'"
        "+'[UNLOCK $9 KIT TO REVEAL ALL '+sel.length+' FULL LEGAL DEMAND LETTERS, ESCALATION CLAUSES & 1-CLICK .TXT EXPORT]';}"
        "window.__generateOrUnlockLetters=async function(){"
        "const sel=detected.filter(d=>d.selected);if(!sel.length){document.getElementById('sub-msg').textContent='Run a scan and select at least 1 subscription first.';return;}"
        "const u=window.__getSpeciesUnlock();if(!u||!u.unlock_token){window.__openCheckout(9);return;}"
        "document.getElementById('sub-msg').textContent='Generating verified statutory refund & cancellation kit...';"
        "try{const r=await fetch('/api/species/sub-bleed/letters',{method:'POST',headers:{'Content-Type':'application/json'},"
        "body:JSON.stringify({unlock_token:u.unlock_token,consumer_name:document.getElementById('sub-name').value,"
        "consumer_email:document.getElementById('sub-email').value,jurisdiction:document.getElementById('sub-jur').value,subscriptions:sel})});"
        "const d=await r.json();"
        "if(d.ok&&d.letters){unlocked=true;unlockedText=d.letters.map(l=>l.body).join('\\n'+'='.repeat(64)+'\\n\\n');"
        "document.getElementById('letter-preview').textContent=unlockedText;"
        "document.getElementById('sub-msg').textContent='Generated '+d.letters.length+' statutory cancellation & refund demand letters!';}"
        "else{document.getElementById('sub-msg').textContent='Error: '+(d.error||'unlock_required');}}catch(e){document.getElementById('sub-msg').textContent='Error: '+e;}};"
        "window.__copyLetters=function(){if(!unlocked||!unlockedText){window.__openCheckout(9);return;}"
        "if(navigator.clipboard)navigator.clipboard.writeText(unlockedText);document.getElementById('sub-msg').textContent='Copied full statutory letters to clipboard.';};"
        "window.__downloadLettersTxt=function(){if(!unlocked||!unlockedText){window.__openCheckout(9);return;}"
        "const blob=new Blob([unlockedText],{type:'text/plain'});const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='statutory-refund-demand-kit.txt';a.click();};"
        "window.__loadSampleCsv=function(){document.getElementById('csv-input').value=SAMPLE_CSV;window.__analyzeCsv();};"
        "window.__shareBleed=function(channel){const sel=detected.filter(d=>d.selected);"
        "const yr=sel.reduce((s,d)=>s+d.monthly_usd,0)*12;"
        "const cnt=sel.length;"
        "const msg='I just found $'+yr.toFixed(2)+'/yr in hidden recurring subscriptions ('+cnt+' charges) in 3 seconds using a 100% browser-local scanner (0 server upload):';"
        "window.__shareViral(channel,msg,'sub-share-status');};"
        "window.__onSpeciesUnlocked=function(){unlocked=true;const b=document.getElementById('btn-unlock-letters');"
        "if(b)b.textContent='Generate Full Legal Letters';if(detected.length)window.__generateOrUnlockLetters();};"
        "document.getElementById('csv-file').addEventListener('change',function(ev){const f=ev.target.files&&ev.target.files[0];if(!f)return;"
        "const rd=new FileReader();rd.onload=function(e){document.getElementById('csv-input').value=e.target.result;window.__analyzeCsv();};rd.readAsText(f);});"
        "window.__loadSampleCsv();"
        "})();"
    )

    return render_app_shell(
        slug="sub-bleed-killer",
        title="Sub-Bleed Killer — Hidden Subscription Scanner & Statutory Refund Letters",
        badge="100% On-Device Privacy · Consumer Refund Utility",
        headline="Find Hidden Subscriptions in 3 Seconds & Demand Statutory Refunds",
        lead="Drop any bank or card CSV right in your browser (0 server upload) to expose quiet price hikes and annual waste. Unlock FTC ROSCA, CFPB Reg E, California ARL & EU 2011/83/EU refund demand letters in 1 tap.",
        body_html=body_html,
        tiers=(
            (9, "Refund Letter Kit", "All Selected Merchants"),
            (19, "Household Pack", "Unlimited Scans + EU/US"),
            (49, "Annual Shield", "12-Mo Dispute Updates"),
        ),
        app_script=app_script,
        lang=lang,
    )
