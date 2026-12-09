#!/usr/bin/env python3
"""Engine 3C: 50-Language SEO/GEO Matrix Generator, Sitemap Builder & ROAS Gate G-41 Compounder (`deploy_50lang_matrix.py`).

Wires together:
  1. 50-language localized SEO/GEO landing generator (`FIFTY_GLOBAL_LOCALES`) with full
     `hreflang`, canonical URLs, JSON-LD `WebApplication` schema, RTL support, and instant
     1-tap launch into each live interactive app + live Creem/Base USDC checkout.
  2. Real XML `sitemap.xml` generator covering `/app`, all 6 `/app/<slug>`, and all 300
     `/app/<slug>/<lang>` URLs (`307` total live URLs) on `https://zerobox.fastmesh.dev`.
  3. Live IndexNow ping helper (`9bb936491313c0e821866b6ea085afd7`).
  4. Creem / Base USDC attribution webhook & `species_roas.sqlite3` evaluator enforcing:
       - `48h` kill-switch (`age_hours >= 48.0` and zero revenue or `ROAS < 1.0` -> `KILLED`)
       - `ROAS >= 1.5` auto-scale trigger referencing Gate `G-41` (`100%` daily net-profit
         reinvestment mutation payloads for Meta/TikTok/Google Ads APIs + automatic 50-lang deploy).
"""
from __future__ import annotations

from datetime import datetime, timezone
import html as html_lib
import json
import os
from pathlib import Path
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
import urllib.parse

CARD_ROOT = Path(__file__).resolve().parents[2]
if str(CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(CARD_ROOT))

from net_pipe import fetch_url_with_receipt
from roas_compounder_50lang import (
    DEFAULT_ROAS_DB,
    FIFTY_GLOBAL_LOCALES,
    ensure_species_registered,
    evaluate_species_roas,
)

from .apps import SPECIES_BRAND_LABELS, SPECIES_BY_SLUG, SPECIES_CATALOG
from .apps.shared_ui import SHARED_CSS
from .creem_usdc_rail import (
    PUBLIC_BASE_URL,
    create_live_checkout,
    process_creem_webhook,
    verify_base_usdc_tx_and_unlock,
)

INDEXNOW_KEY = os.environ.get("FASTMESH_INDEXNOW_KEY", "9bb936491313c0e821866b6ea085afd7")
RTL_LOCALES = frozenset({"ar", "ur", "he", "fa"})
GATE_G41_ID = "G-41"

LOCALES_BY_CODE: Dict[str, Tuple[str, str, str, str]] = {
    row[0]: row for row in FIFTY_GLOBAL_LOCALES
}

# Native localized UI labels & CTAs for top global languages
LOCALE_OPEN_APP_LABEL: Dict[str, str] = {
    "en": "Try Free in Browser",
    "zh": "立即免费在线体验",
    "es": "Probar Gratis en el Navegador",
    "hi": "ब्राउज़र में मुफ़्त आज़माएं",
    "ar": "جرّب مجاناً في المتصفح",
    "pt": "Testar Grátis no Navegador",
    "ja": "ブラウザで無料体験する",
    "ko": "브라우저에서 무료 체험",
    "de": "Kostenlos im Browser testen",
    "fr": "Essayer gratuitement en ligne",
    "ru": "Попробовать бесплатно",
    "tr": "Tarayıcıda Ücretsiz Dene",
    "vi": "Dùng thử miễn phí ngay",
    "it": "Prova gratis nel browser",
    "th": "ทดลองใช้ฟรีในเบราว์เซอร์",
    "pl": "Wypróbuj za darmo",
    "id": "Coba Gratis di Browser",
    "nl": "Gratis proberen in browser",
}

TOP12_UI_LABELS: Dict[str, Dict[str, str]] = {
    "en": {
        "more_apps": "More Apps",
        "onetime_note": "One-time pass — no auto-renewal. Card, Apple Pay, Google Pay & USDC supported.",
        "lang_label": "Languages:",
        "opening_checkout": "Opening secure checkout...",
    },
    "zh": {
        "more_apps": "更多应用",
        "onetime_note": "一次性买断解锁，绝不自动续费。支持银行卡、Apple Pay、Google Pay 与 USDC。",
        "lang_label": "语言切换：",
        "opening_checkout": "正在打开安全结账页面...",
    },
    "es": {
        "more_apps": "Más Apps",
        "onetime_note": "Pago único sin renovación automática. Tarjeta, Apple Pay, Google Pay y USDC.",
        "lang_label": "Idiomas:",
        "opening_checkout": "Abriendo pago seguro...",
    },
    "ja": {
        "more_apps": "他のアプリ",
        "onetime_note": "買い切りパス（自動更新なし）。カード、Apple Pay、Google Pay、USDC対応。",
        "lang_label": "言語:",
        "opening_checkout": "安全な決済ページを開いています...",
    },
    "ko": {
        "more_apps": "더 많은 앱",
        "onetime_note": "1회 결제 패스(자동 갱신 없음). 카드, Apple Pay, Google Pay, USDC 지원.",
        "lang_label": "언어:",
        "opening_checkout": "안전한 결제 페이지를 여는 중...",
    },
    "de": {
        "more_apps": "Weitere Apps",
        "onetime_note": "Einmalzahlung ohne automatische Verlängerung. Karte, Apple Pay, Google Pay & USDC.",
        "lang_label": "Sprachen:",
        "opening_checkout": "Sicherer Checkout wird geöffnet...",
    },
    "fr": {
        "more_apps": "Autres apps",
        "onetime_note": "Paiement unique sans renouvellement automatique. Carte, Apple Pay, Google Pay & USDC.",
        "lang_label": "Langues :",
        "opening_checkout": "Ouverture du paiement sécurisé...",
    },
    "pt": {
        "more_apps": "Mais Apps",
        "onetime_note": "Pagamento único sem renovação automática. Cartão, Apple Pay, Google Pay e USDC.",
        "lang_label": "Idiomas:",
        "opening_checkout": "Abrindo pagamento seguro...",
    },
    "ar": {
        "more_apps": "تطبيقات أخرى",
        "onetime_note": "دفع لمرة واحدة بدون تجديد تلقائي. يدعم البطاقات وApple Pay وGoogle Pay وUSDC.",
        "lang_label": "اللغات:",
        "opening_checkout": "جارٍ فتح صفحة الدفع الآمن...",
    },
    "hi": {
        "more_apps": "अन्य ऐप्स",
        "onetime_note": "एक बार का भुगतान — कोई ऑटो-रिन्यूअल नहीं। कार्ड, Apple Pay, Google Pay और USDC समर्थित।",
        "lang_label": "भाषाएँ:",
        "opening_checkout": "सुरक्षित चेकआउट खुल रहा है...",
    },
    "vi": {
        "more_apps": "Ứng dụng khác",
        "onetime_note": "Thanh toán một lần — không tự động gia hạn. Hỗ trợ Thẻ, Apple Pay, Google Pay & USDC.",
        "lang_label": "Ngôn ngữ:",
        "opening_checkout": "Đang mở trang thanh toán bảo mật...",
    },
    "id": {
        "more_apps": "Aplikasi Lain",
        "onetime_note": "Bayar sekali — tanpa perpanjangan otomatis. Mendukung Kartu, Apple Pay, Google Pay & USDC.",
        "lang_label": "Bahasa:",
        "opening_checkout": "Membuka pembayaran aman...",
    },
}

# Genuine native localized headlines, descriptions & CTAs for the top 12 global languages × all 6 consumer apps
LOCALIZED_SPECIES_COPY: Dict[str, Dict[str, Dict[str, str]]] = {
    "en": {
        "ai-glow-remix": {
            "headline": "Turn Any Selfie Into a Cinema-Grade Studio Portrait",
            "description": "Preview luxury film lighting in seconds with an interactive Before/After wipe slider, then download clean HD portraits and CapCut/Premiere .CUBE 3D LUTs.",
            "cta": "Unlock HD Portrait Pack",
        },
        "sub-bleed-killer": {
            "headline": "Expose Hidden Subscriptions & Send Statutory Refund Letters",
            "description": "Drop any bank CSV locally in your browser (zero server upload) to uncover forgotten recurring charges, quiet price hikes, and send formal refund demands.",
            "cta": "Unlock Refund Letter Kit",
        },
        "whale-copy-radar": {
            "headline": "Track Hyperliquid's Top-PnL Whales & Open Perp Positions Live",
            "description": "Search and sort top mainnet Hyperliquid wallets, size proportional mirror positions, and receive instant email or Discord alerts when whales move.",
            "cta": "Unlock All 25 Whales & Alerts",
        },
        "pulse-arena-pool": {
            "headline": "Live Polymarket Odds Edge, 1/4 Kelly & Parlay Builder",
            "description": "Analyze high-volume Polymarket markets with clean binary share math, exact expected value, bankroll Kelly sizing, and a 2-to-5 leg independent parlay builder.",
            "cta": "Unlock Edge & Parlay Pass",
        },
        "yield-card-arb": {
            "headline": "See How Much Yield & Fee Cash You Leave on the Table Each Year",
            "description": "Compare live Base Aave V3 USDC yield, Hyperliquid perpetual funding rates, and cashback cards in 5 seconds and export your personal switching plan.",
            "cta": "Unlock Personal Switching Plan",
        },
        "twist-drama-unlock": {
            "headline": "SILK & LEDGER: Interactive Neo-Noir Micro-Drama",
            "description": "Play Chapters 1–3 free with branching choices that reshape every scene, then unlock Chapters 4–5 and write personalized AI finales from your exact path.",
            "cta": "Unlock Full Season 1",
        },
    },
    "zh": {
        "ai-glow-remix": {
            "headline": "3秒把普通自拍变成电影级光影大片",
            "description": "上传照片即可在线预览东京霓虹、胶片人像等电影质感，支持前后对比滑块，解锁无水印高清人像与剪映/Premiere .CUBE 3D LUT 调色文件。",
            "cta": "解锁高清无水印套装",
        },
        "sub-bleed-killer": {
            "headline": "本地扫描隐形扣费订阅，一键生成法定退款函",
            "description": "账单 CSV 仅在本地浏览器解析（绝不上传服务器），3秒找出遗忘续费与悄悄涨价项目，并生成可直发商家的法定取消与退款通知函。",
            "cta": "解锁退款函工具包",
        },
        "whale-copy-radar": {
            "headline": "实时追踪 Hyperliquid 顶级盈利巨鲸持仓与异动提醒",
            "description": "按 24h/7d 盈亏实时筛选 Hyperliquid 主网巨鲸仓位，一键换算跟单仓位比例，并开通邮件与 Discord 巨鲸开平仓提醒。",
            "cta": "解锁全部 25 位巨鲸与提醒",
        },
        "pulse-arena-pool": {
            "headline": "Polymarket 实时赔率优势、1/4 凯利仓位与串关计算器",
            "description": "基于零抽水二元期权数学实时测算期望收益（EV）与最优凯利下注额，支持 2–5 场独立事件自定义串关组合与导出。",
            "cta": "解锁专业优势扫描与串关",
        },
        "yield-card-arb": {
            "headline": "5秒算清银行活期、链上收益与返现卡每年少赚多少钱",
            "description": "实时对比 Base 链 Aave V3 USDC 收益、Hyperliquid 资金费率与高返现卡片，一键生成个人资金迁移方案与费率对比表。",
            "cta": "解锁个人收益切换方案",
        },
        "twist-drama-unlock": {
            "headline": "《丝绸与账本》互动悬疑微短剧 · 三选一改写命运",
            "description": "免费畅玩前 3 章高能分支剧情，每个决定实时改变张力与信任值；解锁第 4–5 章终极反转与专属定制大结局。",
            "cta": "解锁完整第一季",
        },
    },
    "es": {
        "ai-glow-remix": {
            "headline": "Convierte cualquier selfie en un retrato de estudio cinematográfico",
            "description": "Previsualiza iluminación de cine con deslizador Antes/Después en segundos y descarga retratos HD sin marca de agua más LUTs .CUBE para CapCut y Premiere.",
            "cta": "Desbloquear Pack HD",
        },
        "sub-bleed-killer": {
            "headline": "Detecta suscripciones ocultas y envía cartas legales de reembolso",
            "description": "Analiza tu extracto bancario CSV localmente en tu navegador (sin subir datos) para exponer cobros recurrentes olvidados y generar reclamos formales de cancelación.",
            "cta": "Desbloquear Kit de Reembolso",
        },
        "whale-copy-radar": {
            "headline": "Rastrea ballenas de Hyperliquid y posiciones abiertas en vivo",
            "description": "Filtra y ordena las carteras más rentables de Hyperliquid, calcula tu tamaño proporcional de copia y activa alertas instantáneas por correo o Discord.",
            "cta": "Desbloquear 25 Ballenas y Alertas",
        },
        "pulse-arena-pool": {
            "headline": "Calculadora de ventaja Polymarket, 1/4 Kelly y Parlays",
            "description": "Evalúa mercados en vivo con pagos binarios exactos, valor esperado (EV), tamaño óptimo de bankroll y constructor independiente de combinadas de 2 a 5 selecciones.",
            "cta": "Desbloquear Pase Pro",
        },
        "yield-card-arb": {
            "headline": "Calcula cuánto rendimiento y reembolso pierdes cada año",
            "description": "Compara en 5 segundos el rendimiento de Aave V3 USDC en Base, las tasas de financiamiento de Hyperliquid y tarjetas con cashback.",
            "cta": "Desbloquear Plan Personal",
        },
        "twist-drama-unlock": {
            "headline": "SILK & LEDGER: Micro-drama interactivo de suspenso",
            "description": "Juega gratis los capítulos 1 al 3 con decisiones que cambian cada escena, luego desbloquea los capítulos 4 y 5 con finales personalizados.",
            "cta": "Desbloquear Temporada 1",
        },
    },
    "ja": {
        "ai-glow-remix": {
            "headline": "自撮りを数秒で映画スタジオ品質のポートレートへ",
            "description": "ビフォー・アフター比較スライダーで映画ライティングを即座にプレビュー。透かしなしHD画像とCapCut・Premiere向け.CUBE 3D LUTをダウンロード。",
            "cta": "HDポートレートパックを解除",
        },
        "sub-bleed-killer": {
            "headline": "隠れたサブスク課金をローカル解析＆正式な返金請求書を作成",
            "description": "銀行・カード明細CSVをブラウザ内で安全に解析（サーバー送信なし）。忘れた定期課金や値上げを特定し、解約・返金通知書を即座に生成します。",
            "cta": "返金レターキットを解除",
        },
        "whale-copy-radar": {
            "headline": "Hyperliquid上位クジラの建玉と損益をリアルタイム追跡",
            "description": "24時間・7日間PnLでトップトレーダーを検索・並び替え。資金に応じたミラーサイズ計算とメール・Discord通知に対応。",
            "cta": "全25クジラ＆通知を解除",
        },
        "pulse-arena-pool": {
            "headline": "Polymarketリアルタイムオッズ分析・1/4ケリー・パーレー作成",
            "description": "ライブ市場の期待値（EV）と最適ベット額を正確に算出し、独立イベントによる2〜5レッグのパーレーを簡単に構築できます。",
            "cta": "プロ分析パスを解除",
        },
        "yield-card-arb": {
            "headline": "預金・カード還元・取引手数料で毎年損している金額を5秒試算",
            "description": "Base上のAave V3 USDC利回り、Hyperliquid資金調達率、高還元カードを一覧比較し、最適な乗り換えプランをCSV出力できます。",
            "cta": "最適切替プランを解除",
        },
        "twist-drama-unlock": {
            "headline": "SILK & LEDGER：選択で運命が変わるインタラクティブ短編ドラマ",
            "description": "第1〜3話は無料プレイ可能。あなたの選択が緊張感と信頼度をリアルタイムに変化させます。第4〜5話とオリジナル結末を今すぐ解放。",
            "cta": "シーズン1全話を解除",
        },
    },
    "ko": {
        "ai-glow-remix": {
            "headline": "평범한 셀카를 몇 초 만에 영화급 스튜디오 화보로",
            "description": "전후 비교 슬라이더로 시네마틱 조명을 바로 미리 보고, 워터마크 없는 HD 인물 사진과 CapCut·Premiere용 .CUBE 3D LUT를 다운로드하세요.",
            "cta": "HD 포트레이트 팩 잠금 해제",
        },
        "sub-bleed-killer": {
            "headline": "숨은 정기구독 요금을 브라우저에서 찾고 환불 요청서 발송",
            "description": "은행 CSV 파일을 서버 업로드 없이 브라우저에서 직접 분석해 잊혀진 구독과 몰래 오른 요금을 찾아내고 공식 해지·환불 통지서를 작성합니다.",
            "cta": "환불 레터 키트 잠금 해제",
        },
        "whale-copy-radar": {
            "headline": "Hyperliquid 상위 수익 고래 포지션 실시간 추적 및 알림",
            "description": "메인넷 상위 트레이더의 24시간·7일 수익과 보유 포지션을 정렬·검색하고, 이메일 및 Discord 실시간 포지션 알림을 받아보세요.",
            "cta": "전체 25 고래 & 알림 해제",
        },
        "pulse-arena-pool": {
            "headline": "Polymarket 실시간 확률 엣지, 1/4 켈리 & 팔레이 빌더",
            "description": "실시간 예측 시장의 기대값(EV)과 1/4 켈리 적정 베팅 금액을 계산하고, 독립 이벤트 기반 2~5폴더 조합 팔레이를 구성하세요.",
            "cta": "프로 엣지 패스 잠금 해제",
        },
        "yield-card-arb": {
            "headline": "예금·카드 캐시백·거래 수수료로 매년 놓치는 수익 5초 계산",
            "description": "Base Aave V3 USDC 이자율, Hyperliquid 펀딩비, 캐시백 카드를 실시간 비교하고 나만의 전환 플랜 CSV를 저장하세요.",
            "cta": "맞춤 수익 전환 플랜 해제",
        },
        "twist-drama-unlock": {
            "headline": "SILK & LEDGER: 선택에 따라 달라지는 인터랙티브 느와르 드라마",
            "description": "1~3화를 무료로 플레이하며 매 순간의 선택으로 전개를 바꾸세요. 4~5화 결말과 나만의 맞춤형 엔딩 스튜디오를 바로 열어보세요.",
            "cta": "시즌 1 전체 잠금 해제",
        },
    },
    "de": {
        "ai-glow-remix": {
            "headline": "Verwandle jedes Selfie in ein Kino-Studioporträt",
            "description": "Teste cineastische Licht-Looks mit Vorher/Nachher-Regler in Sekunden und lade wasserzeichenfreie HD-Porträts sowie .CUBE 3D-LUTs herunter.",
            "cta": "HD-Porträt-Paket freischalten",
        },
        "sub-bleed-killer": {
            "headline": "Versteckte Abos lokal aufspüren & Rückerstattungsbriefe senden",
            "description": "Lade deine Bank-CSV ausschließlich lokal im Browser (kein Upload) hoch, finde ungenutzte Abos und versende rechtlich fundierte Kündigungs- und Erstattungsschreiben.",
            "cta": "Erstattungs-Kit freischalten",
        },
        "whale-copy-radar": {
            "headline": "Top-Whales & offene Positionen auf Hyperliquid live verfolgen",
            "description": "Filtere die profitabelsten Hyperliquid-Wallets nach 24h/7d-PnL, berechne proportionale Positionsgrößen und erhalte E-Mail- oder Discord-Alerts.",
            "cta": "Alle 25 Whales & Alerts freischalten",
        },
        "pulse-arena-pool": {
            "headline": "Polymarket Live-Quoten, 1/4-Kelly-Rechner & Kombi-Builder",
            "description": "Analysiere Live-Märkte mit exaktem Erwartungswert (EV), Bankroll-Sizing nach 1/4 Kelly und einem unabhängigen 2-bis-5-Leg-Kombi-Builder.",
            "cta": "Pro-Edge-Pass freischalten",
        },
        "yield-card-arb": {
            "headline": "Berechne in 5 Sekunden deinen jährlichen Zins- & Gebührenvorteil",
            "description": "Vergleiche live Aave V3 USDC-Renditen auf Base, Hyperliquid-Funding-Rates und Cashback-Karten und exportiere deinen Wechselplan.",
            "cta": "Wechselplan freischalten",
        },
        "twist-drama-unlock": {
            "headline": "SILK & LEDGER: Interaktiver Neo-Noir-Thriller",
            "description": "Spiele Kapitel 1–3 kostenlos mit folgenreichen Entscheidungen und schalte Kapitel 4–5 samt personalisiertem KI-Finale frei.",
            "cta": "Staffel 1 komplett freischalten",
        },
    },
    "fr": {
        "ai-glow-remix": {
            "headline": "Transformez n'importe quel selfie en portrait cinéma de studio",
            "description": "Comparez vos éclairages cinéma Avant/Après en quelques secondes puis téléchargez des portraits HD sans filigrane et vos LUTs 3D .CUBE.",
            "cta": "Débloquer le Pack HD",
        },
        "sub-bleed-killer": {
            "headline": "Démasquez vos abonnements cachés et envoyez vos demandes de remboursement",
            "description": "Analysez votre relevé CSV localement dans votre navigateur (zéro envoi serveur) pour repérer les prélèvements oubliés et générer des lettres formelles.",
            "cta": "Débloquer le Kit Remboursement",
        },
        "whale-copy-radar": {
            "headline": "Suivez en direct les plus grosses baleines Hyperliquid",
            "description": "Triez les portefeuilles les plus rentables par PnL 24h/7j, dimensionnez vos positions miroir et recevez des alertes instantanées par e-mail ou Discord.",
            "cta": "Débloquer les 25 Baleines & Alertes",
        },
        "pulse-arena-pool": {
            "headline": "Cotes Polymarket en direct, 1/4 Kelly et Créateur de Combinés",
            "description": "Calculez vos gains binaires, votre espérance de gain (EV) et vos mises 1/4 Kelly, et construisez des combinés indépendants de 2 à 5 sélections.",
            "cta": "Débloquer le Pass Pro",
        },
        "yield-card-arb": {
            "headline": "Découvrez combien de rendement et de frais vous perdez par an",
            "description": "Comparez en 5 secondes le rendement Aave V3 USDC sur Base, les taux de funding Hyperliquid et les cartes cashback.",
            "cta": "Débloquer le Plan Personnel",
        },
        "twist-drama-unlock": {
            "headline": "SILK & LEDGER : Micro-drame interactif néo-noir",
            "description": "Jouez gratuitement aux chapitres 1 à 3 avec des choix qui transforment l'intrigue, puis débloquez les chapitres 4–5 et des fins sur mesure.",
            "cta": "Débloquer la Saison 1",
        },
    },
    "pt": {
        "ai-glow-remix": {
            "headline": "Transforme qualquer selfie em um retrato de estúdio de cinema",
            "description": "Visualize iluminação cinematográfica com controle Antes/Depois em segundos e baixe retratos HD sem marca d'água e LUTs 3D .CUBE.",
            "cta": "Desbloquear Pacote HD",
        },
        "sub-bleed-killer": {
            "headline": "Descubra assinaturas ocultas e envie cartas formais de reembolso",
            "description": "Analise seu CSV bancário localmente no navegador (sem enviar arquivos ao servidor) para revelar cobranças esquecidas e exigir cancelamento e estorno.",
            "cta": "Desbloquear Kit de Reembolso",
        },
        "whale-copy-radar": {
            "headline": "Acompanhe baleias da Hyperliquid e posições abertas ao vivo",
            "description": "Pesquise e ordene as carteiras mais lucrativas da Hyperliquid, calcule seu tamanho proporcional de espelhamento e receba alertas por e-mail ou Discord.",
            "cta": "Desbloquear 25 Baleias e Alertas",
        },
        "pulse-arena-pool": {
            "headline": "Calculadora Polymarket ao vivo, 1/4 Kelly e Criador de Múltiplas",
            "description": "Calcule retorno binário exato, valor esperado (EV), tamanho de aposta ideal e monte múltiplas independentes de 2 a 5 eventos.",
            "cta": "Desbloquear Passe Pro",
        },
        "yield-card-arb": {
            "headline": "Veja quanto rendimento e cashback você deixa na mesa por ano",
            "description": "Compare em 5 segundos o rendimento do Aave V3 USDC na Base, taxas de funding da Hyperliquid e cartões com cashback.",
            "cta": "Desbloquear Plano Pessoal",
        },
        "twist-drama-unlock": {
            "headline": "SILK & LEDGER: Micro-drama interativo de suspense",
            "description": "Jogue os capítulos 1 a 3 grátis com escolhas que mudam cada cena e desbloqueie os capítulos 4 e 5 com finais personalizados.",
            "cta": "Desbloquear Temporada 1",
        },
    },
    "ar": {
        "ai-glow-remix": {
            "headline": "حوّل أي صورة شخصية إلى بورتريه سينمائي بجودة الاستوديو",
            "description": "عاين الإضاءة السينمائية فوراً مع شريط المقارنة قبل/بعد، ثم نزّل صوراً عالية الدقة بدون علامة مائية وملفات ألوان .CUBE 3D LUT.",
            "cta": "افتح حزمة الصور عالية الدقة",
        },
        "sub-bleed-killer": {
            "headline": "اكشف الاشتراكات المخفية وأرسل خطابات استرداد قانونية فوراً",
            "description": "افحص كشف حسابك بصيغة CSV محلياً داخل المتصفح دون رفع أي بيانات، لكشف الخصومات المتكررة المنسية وإنشاء طلبات إلغاء واسترداد رسمية.",
            "cta": "افتح حزمة خطابات الاسترداد",
        },
        "whale-copy-radar": {
            "headline": "تتبّع حيتان Hyperliquid وصفقاتهم المفتوحة لحظة بلحظة",
            "description": "ابحث ورتّب أعلى المحافظ ربحاً على Hyperliquid، واحسب حجم النسخ المناسب لمحفظتك، وفعّل تنبيهات البريد الإلكتروني أو Discord الفورية.",
            "cta": "افتح جميع الحيتان الـ 25 والتنبيهات",
        },
        "pulse-arena-pool": {
            "headline": "حاسبة احتمالات Polymarket المباشرة وربع كيلي والرهانات المجمعة",
            "description": "حلل الأسواق المباشرة بحساب عائد ثنائي دقيق وقيمة متوقعة (EV) وحجم رهان مثالي، مع منشئ رهانات مجمعة مستقلة من 2 إلى 5 أحداث.",
            "cta": "افتح بطاقة التحليل الاحترافية",
        },
        "yield-card-arb": {
            "headline": "اكتشف كم تخسر سنوياً من العوائد والرسوم خلال 5 ثوانٍ",
            "description": "قارن عوائد Aave V3 USDC على شبكة Base ومعدلات تمويل Hyperliquid وبطاقات الاسترداد النقدي، وصدّر خطة التحويل الخاصة بك.",
            "cta": "افتح خطة التحويل الشخصية",
        },
        "twist-drama-unlock": {
            "headline": "SILK & LEDGER: دراما تفاعلية مشوقة تصنع أحداثها بنفسك",
            "description": "العب الفصول 1 إلى 3 مجاناً بخيارات تغيّر مجرى القصة، ثم افتح الفصلين 4 و5 واستوديو النهايات المخصصة وفق قراراتك.",
            "cta": "افتح الموسم الأول كاملاً",
        },
    },
    "hi": {
        "ai-glow-remix": {
            "headline": "किसी भी सेल्फी को सेकंडों में सिनेमा-ग्रेड स्टूडियो पोर्ट्रेट बनाएं",
            "description": "Before/After स्लाइडर के साथ तुरंत सिनेमा लाइटिंग देखें, फिर बिना वॉटरमार्क के HD पोर्ट्रेट और CapCut/Premiere .CUBE 3D LUT डाउनलोड करें।",
            "cta": "HD पोर्ट्रेट पैक अनलॉक करें",
        },
        "sub-bleed-killer": {
            "headline": "छिपे हुए सब्सक्रिप्शन पकड़ें और औपचारिक रिफंड नोटिस भेजें",
            "description": "अपना बैंक CSV सीधे ब्राउज़र में स्कैन करें (बिना सर्वर अपलोड), भूले हुए सब्सक्रिप्शन और छिपी कीमत बढ़ोतरी पकड़ें और कानूनी रिफंड पत्र बनाएं।",
            "cta": "रिफंड लेटर किट अनलॉक करें",
        },
        "whale-copy-radar": {
            "headline": "Hyperliquid के टॉप व्हेल और लाइव ओपन पोजीशन ट्रैक करें",
            "description": "24 घंटे और 7 दिन के PnL के आधार पर टॉप वॉलेट्स खोजें, अपने बैलेंस के अनुसार मिरर साइज निकालें और तुरंत ईमेल या Discord अलर्ट पाएं।",
            "cta": "सभी 25 व्हेल और अलर्ट अनलॉक करें",
        },
        "pulse-arena-pool": {
            "headline": "लाइव Polymarket ऑड्स एज, 1/4 केली और पार्ले बिल्डर",
            "description": "सटीक बाइनरी पेआउट, एक्सपेक्टेड वैल्यू (EV) और 1/4 केली बेट साइजिंग के साथ लाइव मार्केट्स का विश्लेषण करें और 2 से 5 लेग का स्वतंत्र पार्ले बनाएं।",
            "cta": "प्रो एज पास अनलॉक करें",
        },
        "yield-card-arb": {
            "headline": "5 सेकंड में जानें कि आप हर साल कितना ब्याज और कैशबैक खो रहे हैं",
            "description": "Base Aave V3 USDC यील्ड, Hyperliquid फंडिंग रेट्स और कैशबैक कार्ड्स की लाइव तुलना करें और अपना स्विचिंग प्लान डाउनलोड करें।",
            "cta": "पर्सनल स्विचिंग प्लान अनलॉक करें",
        },
        "twist-drama-unlock": {
            "headline": "SILK & LEDGER: इंटरैक्टिव सस्पेंस माइक्रो-ड्रामा",
            "description": "अध्याय 1–3 मुफ़्त खेलें जहाँ आपका हर फैसला कहानी बदलता है, फिर अध्याय 4–5 और अपनी पसंद का कस्टम अंत अनलॉक करें।",
            "cta": "पूरा सीज़न 1 अनलॉक करें",
        },
    },
    "vi": {
        "ai-glow-remix": {
            "headline": "Biến mọi ảnh selfie thành chân dung studio chuẩn điện ảnh",
            "description": "Xem trước ánh sáng điện ảnh tức thì với thanh trượt Trước/Sau, sau đó tải ảnh HD không watermark và bộ màu .CUBE 3D LUT cho CapCut/Premiere.",
            "cta": "Mở khóa gói ảnh HD",
        },
        "sub-bleed-killer": {
            "headline": "Phát hiện gói đăng ký ẩn & gửi thư yêu cầu hoàn tiền chính thức",
            "description": "Quét tệp CSV ngân hàng ngay trên trình duyệt (không tải lên máy chủ) để tìm các khoản trừ định kỳ bị quên và tạo thư hủy, yêu cầu hoàn tiền hợp lệ.",
            "cta": "Mở khóa bộ thư hoàn tiền",
        },
        "whale-copy-radar": {
            "headline": "Theo dõi cá voi lãi khủng & vị thế mở trực tiếp trên Hyperliquid",
            "description": "Tìm kiếm và sắp xếp các ví Hyperliquid có PnL cao nhất, tính khối lượng sao chép tương ứng và nhận cảnh báo tức thì qua Email hoặc Discord.",
            "cta": "Mở khóa đủ 25 cá voi & cảnh báo",
        },
        "pulse-arena-pool": {
            "headline": "Tính lợi thế tỷ lệ Polymarket, 1/4 Kelly & ghép kèo xiên",
            "description": "Phân tích kèo trực tiếp với công thức trả thưởng nhị phân rõ ràng, giá trị kỳ vọng (EV), quy mô vốn 1/4 Kelly và tạo xiên độc lập 2–5 trận.",
            "cta": "Mở khóa gói Pro",
        },
        "yield-card-arb": {
            "headline": "Tính trong 5 giây số tiền lãi và hoàn tiền bạn bỏ lỡ mỗi năm",
            "description": "So sánh trực tiếp lãi suất Aave V3 USDC trên Base, phí funding Hyperliquid và thẻ hoàn tiền, đồng thời xuất kế hoạch chuyển đổi cá nhân.",
            "cta": "Mở khóa kế hoạch tối ưu",
        },
        "twist-drama-unlock": {
            "headline": "SILK & LEDGER: Phim ngắn tương tác trinh thám kịch tính",
            "description": "Chơi miễn phí Chương 1–3 với các lựa chọn làm xoay chuyển từng cảnh quay, sau đó mở khóa Chương 4–5 cùng cái kết tùy chỉnh của riêng bạn.",
            "cta": "Mở khóa trọn bộ Mùa 1",
        },
    },
    "id": {
        "ai-glow-remix": {
            "headline": "Ubah Selfie Biasa Menjadi Potret Studio Kelas Sinema",
            "description": "Pratinjau pencahayaan film secara instan dengan slider Sebelum/Sesudah, lalu unduh potret HD tanpa watermark dan file warna .CUBE 3D LUT.",
            "cta": "Buka Paket Potret HD",
        },
        "sub-bleed-killer": {
            "headline": "Temukan Langganan Tersembunyi & Kirim Surat Refund Resmi",
            "description": "Pindai file CSV bank secara lokal di browser Anda (tanpa unggah ke server) untuk mengungkap tagihan berulang yang terlupakan dan buat surat pembatalan resmi.",
            "cta": "Buka Kit Surat Refund",
        },
        "whale-copy-radar": {
            "headline": "Lacak Whale Profit Tertinggi & Posisi Aktif Hyperliquid Secara Live",
            "description": "Cari dan urutkan dompet Hyperliquid paling untung berdasarkan PnL 24j/7h, hitung ukuran mirror proporsional, dan aktifkan peringatan Email atau Discord.",
            "cta": "Buka Semua 25 Whale & Alert",
        },
        "pulse-arena-pool": {
            "headline": "Kalkulator Peluang Polymarket Live, 1/4 Kelly & Parlay Builder",
            "description": "Hitung payout biner bersih, Expected Value (EV), ukuran taruhan 1/4 Kelly, dan susun parlay independen 2 hingga 5 event secara cepat.",
            "cta": "Buka Akses Pro",
        },
        "yield-card-arb": {
            "headline": "Hitung Berapa Yield & Cashback yang Hilang Setiap Tahun dalam 5 Detik",
            "description": "Bandingkan yield live Aave V3 USDC di Base, funding rate Hyperliquid, dan kartu cashback lalu ekspor rencana perpindahan pribadi Anda.",
            "cta": "Buka Rencana Pribadi",
        },
        "twist-drama-unlock": {
            "headline": "SILK & LEDGER: Mikro-Drama Interaktif Penuh Plot Twist",
            "description": "Mainkan Bab 1–3 gratis dengan pilihan bercabang yang mengubah tiap adegan, lalu buka Bab 4–5 dan ciptakan akhir cerita versi Anda sendiri.",
            "cta": "Buka Musim 1 Lengkap",
        },
    },
}


def _format_price_badge(tier_usd: int, currency: str) -> str:
    cur = str(currency or "USD").strip().upper()
    if cur == "USD":
        return f"${int(tier_usd)} USD"
    return f"${int(tier_usd)} USD · {cur}"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _today_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def render_localized_species_page(
    slug: str,
    lang_code: str,
    *,
    public_base_url: str = PUBLIC_BASE_URL,
) -> str:
    """Render a GEO/SEO-optimized localized consumer landing page for any of the 6 species × 50 languages."""
    if slug not in SPECIES_BY_SLUG:
        raise KeyError(f"Unknown species slug: {slug}")
    code = str(lang_code or "en").strip().lower()
    if code not in LOCALES_BY_CODE:
        raise KeyError(f"Unsupported locale code: {code}")

    sp = SPECIES_BY_SLUG[slug]
    if sp.get("b2b_flag"):
        raise RuntimeError(f"ZERO_B2B_VIOLATION:{slug}")

    _, lang_name, currency, cta_unlock = LOCALES_BY_CODE[code]
    loc_species = (LOCALIZED_SPECIES_COPY.get(code) or {}).get(slug) or {}
    ui = TOP12_UI_LABELS.get(code) or TOP12_UI_LABELS["en"]

    brand_label = SPECIES_BRAND_LABELS.get(slug) or sp["short_name"]
    headline = loc_species.get("headline") or sp["name"]
    description = loc_species.get("description") or sp["hook"]
    cta_buy = loc_species.get("cta") or cta_unlock
    open_lbl = LOCALE_OPEN_APP_LABEL.get(code, f"{cta_unlock} ({lang_name})")

    base = public_base_url.rstrip("/")
    canonical_url = f"{base}/app/{slug}/{code}"
    live_app_url = f"/app/{slug}?lang={code}&ref=seo_{code}"
    dir_attr = " dir='rtl'" if code in RTL_LOCALES else ""
    tier_usd = int(sp["primary_tier_usd"])
    price_badge = _format_price_badge(tier_usd, currency)

    hreflangs = [
        f"<link rel='alternate' hreflang='x-default' href='{html_lib.escape(base)}/app/{html_lib.escape(slug)}'>"
    ]
    for lc, _, _, _ in FIFTY_GLOBAL_LOCALES:
        hreflangs.append(
            f"<link rel='alternate' hreflang='{html_lib.escape(lc)}' href='{html_lib.escape(base)}/app/{html_lib.escape(slug)}/{html_lib.escape(lc)}'>"
        )

    json_ld = {
        "@context": "https://schema.org",
        "@type": "WebApplication",
        "name": f"{brand_label} — {headline}",
        "applicationCategory": "ConsumerApplication",
        "operatingSystem": "Web, iOS, Android",
        "inLanguage": code,
        "url": canonical_url,
        "description": description,
        "offers": {
            "@type": "Offer",
            "price": str(tier_usd),
            "priceCurrency": "USD",
            "availability": "https://schema.org/InStock",
        },
    }

    sibling_langs = "".join(
        f"<a href='/app/{html_lib.escape(slug)}/{html_lib.escape(lc)}'>{html_lib.escape(ln)}</a>"
        for lc, ln, _, _ in FIFTY_GLOBAL_LOCALES[:20]
    )

    return (
        f"<!doctype html><html lang='{html_lib.escape(code)}'{dir_attr}><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html_lib.escape(brand_label)} ({html_lib.escape(lang_name)}) — {html_lib.escape(headline)}</title>"
        f"<meta name='description' content='{html_lib.escape(description)}'>"
        f"<link rel='canonical' href='{html_lib.escape(canonical_url)}'>"
        f"<meta property='og:title' content='{html_lib.escape(brand_label)} — {html_lib.escape(headline)}'>"
        f"<meta property='og:description' content='{html_lib.escape(description)}'>"
        f"<meta property='og:url' content='{html_lib.escape(canonical_url)}'>"
        "<meta property='og:type' content='website'>"
        f"{''.join(hreflangs)}"
        f"<script type='application/ld+json'>{json.dumps(json_ld, ensure_ascii=False)}</script>"
        f"<style>{SHARED_CSS}</style></head><body><div class='wrap'>"
        "<nav class='top'>"
        f"<a class='brand' href='{html_lib.escape(live_app_url)}'>{html_lib.escape(brand_label)}</a>"
        f"<div class='nav-links'><a href='/app'>{html_lib.escape(ui['more_apps'])}</a></div>"
        "</nav>"
        "<div class='hero'>"
        f"<span class='pill'>{html_lib.escape(lang_name)} · {html_lib.escape(price_badge)}</span>"
        f"<h1>{html_lib.escape(headline)}</h1>"
        f"<p class='lead'>{html_lib.escape(description)}</p>"
        "</div>"
        "<div class='panel'>"
        f"<p style='margin:0 0 12px'><strong>{html_lib.escape(ui['onetime_note'])}</strong></p>"
        "<div style='display:flex;gap:10px;flex-wrap:wrap;margin-top:12px'>"
        f"<a class='btn' href='{html_lib.escape(live_app_url)}'>{html_lib.escape(open_lbl)}</a>"
        f"<button type='button' class='btn sec' onclick='window.__quickCheckout({tier_usd})'>{html_lib.escape(cta_buy)} ({html_lib.escape(price_badge)})</button>"
        "</div>"
        "<div id='loc-status' class='mut' style='margin-top:10px'></div>"
        "</div>"
        f"<div class='lang-bar'><span class='mut'>{html_lib.escape(ui['lang_label'])}</span> {sibling_langs}</div>"
        "<footer class='zb-footer'>"
        "<a href='/app/privacy'>Privacy</a><span>·</span>"
        "<a href='/app/terms'>Terms</a><span>·</span>"
        "<a href='/app/refund'>Refund Policy</a><span>·</span>"
        "<a href='mailto:support@fastmesh.dev'>Support</a>"
        "</footer>"
        "</div>"
        "<script>"
        f"const LOC_OPENING={json.dumps(ui['opening_checkout'])};"
        f"window.__quickCheckout=async function(tier){{const s=document.getElementById('loc-status');"
        "if(s)s.textContent=LOC_OPENING;"
        "try{const r=await fetch('/api/species/checkout',{method:'POST',headers:{'Content-Type':'application/json'},"
        f"body:JSON.stringify({{slug:{json.dumps(slug)},tier_usd:tier,rail:'creem',locale:{json.dumps(code)},source_channel:'seo_{code}'}})}});"
        "const d=await r.json();if(d.ok&&d.checkout_url){"
        f"try{{if(d.order_id)sessionStorage.setItem('zb_last_order_{slug}',String(d.order_id));}}catch(_){{}}"
        "window.location.href=d.checkout_url;}"
        "else if(s){s.textContent='Error: '+(d.error||'unavailable');}}catch(e){if(s)s.textContent='Error: '+e;}};"
        "window.__quickCreem=window.__quickCheckout;"
        "</script></body></html>\n"
    )


def build_50lang_sitemap_xml(
    *,
    public_base_url: str = PUBLIC_BASE_URL,
    species_slugs: Optional[Sequence[str]] = None,
) -> str:
    """Generate valid XML sitemap covering `/app`, all 6 apps, and all 50 localized URLs per app."""
    base = public_base_url.rstrip("/")
    today = _today_iso()
    slugs = list(species_slugs) if species_slugs is not None else [sp["slug"] for sp in SPECIES_CATALOG]
    lines: List[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">',
        f"  <url><loc>{html_lib.escape(base)}/app</loc><lastmod>{today}</lastmod><changefreq>daily</changefreq><priority>1.0</priority></url>",
    ]
    for slug in slugs:
        if slug not in SPECIES_BY_SLUG:
            continue
        lines.append(
            f"  <url><loc>{html_lib.escape(base)}/app/{html_lib.escape(slug)}</loc>"
            f"<lastmod>{today}</lastmod><changefreq>daily</changefreq><priority>0.9</priority></url>"
        )
        for code, _, _, _ in FIFTY_GLOBAL_LOCALES:
            lines.append(
                f"  <url><loc>{html_lib.escape(base)}/app/{html_lib.escape(slug)}/{html_lib.escape(code)}</loc>"
                f"<lastmod>{today}</lastmod><changefreq>weekly</changefreq><priority>0.7</priority></url>"
            )
    lines.append("</urlset>\n")
    return "\n".join(lines)


def deploy_50lang_matrix(
    *,
    out_dir: Path,
    species_slugs: Optional[Sequence[str]] = None,
    public_base_url: str = PUBLIC_BASE_URL,
    db_path: Path = DEFAULT_ROAS_DB,
) -> Dict[str, Any]:
    """Generate full 50-language localized SEO/GEO matrix + `sitemap.xml` on disk & update SQLite."""
    assert len(FIFTY_GLOBAL_LOCALES) == 50
    slugs = list(species_slugs) if species_slugs is not None else [sp["slug"] for sp in SPECIES_CATALOG]
    out_dir.mkdir(parents=True, exist_ok=True)
    ensure_species_registered(slugs, db_path=db_path)

    pages_written = 0
    per_species: Dict[str, int] = {}
    for slug in slugs:
        if slug not in SPECIES_BY_SLUG:
            raise KeyError(f"Unknown species slug: {slug}")
        sp_root = out_dir / slug
        sp_root.mkdir(parents=True, exist_ok=True)
        cnt = 0
        for code, _, _, _ in FIFTY_GLOBAL_LOCALES:
            loc_dir = sp_root / code
            loc_dir.mkdir(parents=True, exist_ok=True)
            html_doc = render_localized_species_page(slug, code, public_base_url=public_base_url)
            (loc_dir / "index.html").write_text(html_doc, encoding="utf-8")
            cnt += 1
            pages_written += 1
        per_species[slug] = cnt

    sitemap_xml = build_50lang_sitemap_xml(public_base_url=public_base_url, species_slugs=slugs)
    sitemap_path = out_dir / "sitemap.xml"
    sitemap_path.write_text(sitemap_xml, encoding="utf-8")

    # Update cloned_locales_count = 50 in species_roas.sqlite3
    import sqlite3

    conn = sqlite3.connect(str(db_path), timeout=15.0)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        for slug in slugs:
            conn.execute(
                "UPDATE species_metrics SET cloned_locales_count = 50, updated_at_utc = ? WHERE slug = ?",
                (_utc_now(), slug),
            )
        conn.commit()
    finally:
        conn.close()

    return {
        "ok": True,
        "generated_at_utc": _utc_now(),
        "zero_b2b_verified": True,
        "species_deployed": len(slugs),
        "locales_per_species": 50,
        "total_localized_pages": pages_written,
        "per_species": per_species,
        "sitemap_path": str(sitemap_path),
        "sitemap_url_count": 1 + len(slugs) * (1 + len(FIFTY_GLOBAL_LOCALES)),
    }


def evaluate_all_species_roas_with_gate_g41(
    *,
    db_path: Path = DEFAULT_ROAS_DB,
    now_epoch: Optional[int] = None,
) -> Dict[str, Any]:
    """Evaluate all 6 pure C-end species for 48h kill-switch and ROAS >= 1.5 Gate G-41 auto-scale."""
    slugs = [sp["slug"] for sp in SPECIES_CATALOG]
    ensure_species_registered(slugs, db_path=db_path, now_epoch=now_epoch)
    rows: List[Dict[str, Any]] = []
    scale_triggers: List[Dict[str, Any]] = []
    killed_slugs: List[str] = []

    for slug in slugs:
        ev = evaluate_species_roas(slug, db_path=db_path, now_epoch=now_epoch)
        gate_g41_triggered = ev["status"] == "SCALE_NEGATIVE_CAC"
        ev["gate_ref"] = GATE_G41_ID
        ev["gate_g41_auto_scale_triggered"] = gate_g41_triggered
        if gate_g41_triggered:
            ev["g41_paid_scale_plan"] = {
                "gate_id": GATE_G41_ID,
                "reinvest_100pct_net_profit_usd": ev["reinvest_next_24h_usd"],
                "auto_clone_50_languages": True,
                "ads_channels": ["meta_ads_api", "tiktok_ads_api", "google_ads_api"],
                "ads_api_ready": bool((ev.get("ads_api") or {}).get("ready_for_automated_paid_scale")),
                "missing_physical_gates": (ev.get("ads_api") or {}).get("missing_physical_gates") or [],
            }
            scale_triggers.append(ev["g41_paid_scale_plan"] | {"slug": slug})
        if ev["status"] == "KILLED":
            killed_slugs.append(slug)
        rows.append(ev)

    return {
        "ok": True,
        "evaluated_at_utc": _utc_now(),
        "zero_b2b_verified": True,
        "gate_ref": GATE_G41_ID,
        "species_count": len(rows),
        "killed_48h_slugs": killed_slugs,
        "scale_g41_triggers": scale_triggers,
        "species_roas": rows,
    }


def evaluate_48h_darwinian_cull(
    *,
    db_path: Path = DEFAULT_ROAS_DB,
    now_epoch: Optional[int] = None,
    scar_log_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run 48h Darwinian ROAS audit across all 6 pure C-end species.

    - Kills any species at `age_hours >= 48.0` with `$0` revenue or `ROAS < 1.0` (zero sunk cost)
    - Flags winners (`ROAS >= 1.5` or organic verified revenue) for 100% net-profit Gate G-41 scaling
    - Optionally appends structured scar JSONL entries for any killed species.
    """
    ev = evaluate_all_species_roas_with_gate_g41(db_path=db_path, now_epoch=now_epoch)
    rows = ev.get("species_roas") or []
    surviving: List[str] = []
    testing: List[str] = []
    culled: List[Dict[str, Any]] = []
    winners: List[Dict[str, Any]] = []

    for r in rows:
        st = str(r.get("status") or "")
        slug = str(r.get("slug") or "")
        if st == "KILLED":
            entry = {
                "slug": slug,
                "age_hours": r.get("age_hours"),
                "spend_usd": r.get("spend_usd"),
                "revenue_usd": r.get("revenue_usd"),
                "clicks": r.get("clicks"),
                "reason": "48h_zero_revenue_or_roas_below_1x",
                "action": "KILL_AND_RECLAIM_COMPUTE",
            }
            culled.append(entry)
        elif st == "SCALE_NEGATIVE_CAC":
            surviving.append(slug)
            winners.append({
                "slug": slug,
                "revenue_usd": r.get("revenue_usd"),
                "net_profit_usd": r.get("net_profit_usd"),
                "reinvest_next_24h_usd": r.get("reinvest_next_24h_usd"),
                "roas": r.get("roas"),
                "gate_id": GATE_G41_ID,
            })
        else:
            surviving.append(slug)
            testing.append(slug)

    if scar_log_path is not None and culled:
        scar_log_path.parent.mkdir(parents=True, exist_ok=True)
        with scar_log_path.open("a", encoding="utf-8") as fh:
            for item in culled:
                fh.write(
                    json.dumps(
                        {
                            "recorded_at_utc": _utc_now(),
                            "engine": "engine3_species",
                            "event": "darwinian_48h_cull",
                            **item,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )

    return {
        "ok": True,
        "audited_at_utc": _utc_now(),
        "zero_b2b_verified": True,
        "gate_ref": GATE_G41_ID,
        "total_species": len(rows),
        "testing_48h_slugs": testing,
        "surviving_slugs": surviving,
        "killed_48h_slugs": [c["slug"] for c in culled],
        "culled_details": culled,
        "scale_winners": winners,
        "scale_g41_triggers": ev.get("scale_g41_triggers") or [],
        "species_roas": rows,
    }


def submit_species_indexnow(
    urls: Sequence[str],
    *,
    public_base_url: str = PUBLIC_BASE_URL,
    indexnow_key: str = INDEXNOW_KEY,
) -> Dict[str, Any]:
    """Submit live `/app/*` URLs to IndexNow (`api.indexnow.org`) using verified fastmesh key."""
    parsed = urllib.parse.urlparse(public_base_url)
    host = parsed.hostname or "zerobox.fastmesh.dev"
    key_loc = f"{public_base_url.rstrip('/')}/{indexnow_key}.txt"
    url_list = [str(u) for u in urls[:100]]
    payload = {
        "host": host,
        "key": indexnow_key,
        "keyLocation": key_loc,
        "urlList": url_list,
    }
    try:
        body_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        rec = fetch_url_with_receipt(
            "https://api.indexnow.org/indexnow",
            method="POST",
            headers={"Content-Type": "application/json; charset=utf-8"},
            body=body_bytes,
            timeout_s=20,
        )
        status = int(rec["http_status"])
        return {
            "ok": status in (200, 202),
            "submitted": len(url_list) if status in (200, 202) else 0,
            "http_status": status,
            "transport": rec.get("transport"),
            "raw_http_sha256": rec.get("raw_http_sha256"),
        }
    except Exception as exc:
        return {"ok": False, "submitted": 0, "http_status": 0, "error": str(exc)[:200]}


def handle_checkout_request(
    payload: Mapping[str, Any],
    *,
    db_path: Path = DEFAULT_ROAS_DB,
    public_base_url: str = PUBLIC_BASE_URL,
) -> Dict[str, Any]:
    """Server-side `POST /api/species/checkout` handler creating live Creem or Base USDC sessions."""
    slug = str(payload.get("slug") or "").strip()
    if slug not in SPECIES_BY_SLUG:
        return {"ok": False, "error": f"unknown_species_slug:{slug}"}
    default_tier = int(SPECIES_BY_SLUG[slug]["primary_tier_usd"])
    tier_usd = int(payload.get("tier_usd") or default_tier)
    rail = str(payload.get("rail") or "creem").strip().lower()
    locale = str(payload.get("locale") or "en").strip().lower()
    if locale not in LOCALES_BY_CODE:
        locale = "en"
    source_channel = str(payload.get("source_channel") or "web_app").strip()[:64]
    buyer_hint = str(payload.get("buyer_hint") or "").strip()[:120]
    try:
        return create_live_checkout(
            slug=slug,
            tier_usd=tier_usd,
            rail=rail,
            source_channel=source_channel,
            locale=locale,
            buyer_hint=buyer_hint,
            db_path=db_path,
            public_base_url=public_base_url,
        )
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def handle_creem_webhook(
    raw_body: bytes,
    headers: Mapping[str, str],
    *,
    db_path: Path = DEFAULT_ROAS_DB,
    secret_override: Optional[str] = None,
    auto_deploy_50lang_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Server-side `POST /api/species/webhook/creem` handler with G-41 ROAS >= 1.5 trigger."""
    res = process_creem_webhook(
        raw_body,
        headers,
        db_path=db_path,
        secret_override=secret_override,
    )
    if res.get("ok") and not res.get("ignored"):
        roas = res.get("roas_state") or {}
        if roas.get("status") == "SCALE_NEGATIVE_CAC":
            res["gate_g41_triggered"] = True
            res["gate_ref"] = GATE_G41_ID
            if auto_deploy_50lang_dir is not None:
                res["matrix_deploy"] = deploy_50lang_matrix(
                    out_dir=auto_deploy_50lang_dir,
                    species_slugs=[str(res["slug"])],
                    db_path=db_path,
                )
    return res


__all__ = [
    "GATE_G41_ID",
    "INDEXNOW_KEY",
    "LOCALES_BY_CODE",
    "build_50lang_sitemap_xml",
    "deploy_50lang_matrix",
    "evaluate_48h_darwinian_cull",
    "evaluate_all_species_roas_with_gate_g41",
    "handle_checkout_request",
    "handle_creem_webhook",
    "render_localized_species_page",
    "submit_species_indexnow",
    "verify_base_usdc_tx_and_unlock",
]
