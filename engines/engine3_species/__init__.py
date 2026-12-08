#!/usr/bin/env python3
"""Engine 3: Negative-CAC Pure C-End Viral Cash-Species Factory (`engines/engine3_species`).

STRICT 0% B2B POLICY: Every miner, interactive consumer web app, checkout flow,
50-language landing matrix, and ROAS compounder under this package serves
100% pure consumer / retail trading / entertainment / personal-finance impulses.
"""
from __future__ import annotations

from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from .ai_provider_client import (
    AI_GLOW_STYLES,
    dispatch_statutory_letter_email,
    generate_ai_image_remix,
    generate_ai_text,
    inspect_ai_and_mail_capabilities,
)
from .apps import (
    SPECIES_BY_SLUG,
    SPECIES_CATALOG,
    execute_ai_glow_remix_request,
    execute_sub_bleed_send_letter,
    generate_paid_drama_ending,
    get_ai_glow_hd_download,
    get_paid_drama_chapters,
    get_pro_whale_feed,
    render_species_app,
    render_species_index,
)
from .creative_pack_generator import (
    STATIC_CREATIVES_DIR,
    fetch_tiktok_top_ads_spotlight,
    generate_live_creative_pack,
    load_creative_pack_manifest,
)
from .creem_usdc_rail import (
    BASE_PAY_TO,
    BASE_USDC_CONTRACT,
    CREEM_CHECKOUT_API,
    CREEM_LIVE_PRODUCT_IDS,
    SPECIES_CREEM_PRODUCT_IDS,
    check_order_status,
    create_live_checkout,
    dispatch_paid_whale_alerts,
    fetch_creem_checkout_status,
    parse_usdc_transfer_receipt,
    process_creem_webhook,
    reconcile_pending_creem_orders,
    verify_base_usdc_tx_and_unlock,
    verify_unlock_token,
)
from .deploy_50lang_matrix import (
    GATE_G41_ID,
    build_50lang_sitemap_xml,
    deploy_50lang_matrix,
    evaluate_48h_darwinian_cull,
    evaluate_all_species_roas_with_gate_g41,
    handle_checkout_request,
    handle_creem_webhook,
    render_localized_species_page,
)
from .species_router import handle_species_request, refresh_engine3_live_cache
from .telegram_bot_webhook import (
    get_telegram_binding_status,
    handle_telegram_webhook,
    render_telegram_miniapp_html,
)
from .viral_hook_decompiler import (
    MAX_SWEEP_BAZAAR_BUDGET_MICROS,
    is_pure_c_end_text,
    mine_viral_hooks_bundle,
)

__all__ = [
    "AI_GLOW_STYLES",
    "BASE_PAY_TO",
    "BASE_USDC_CONTRACT",
    "CREEM_CHECKOUT_API",
    "CREEM_LIVE_PRODUCT_IDS",
    "GATE_G41_ID",
    "MAX_SWEEP_BAZAAR_BUDGET_MICROS",
    "SPECIES_BY_SLUG",
    "SPECIES_CATALOG",
    "SPECIES_CREEM_PRODUCT_IDS",
    "STATIC_CREATIVES_DIR",
    "build_50lang_sitemap_xml",
    "check_order_status",
    "create_live_checkout",
    "deploy_50lang_matrix",
    "dispatch_paid_whale_alerts",
    "dispatch_statutory_letter_email",
    "evaluate_48h_darwinian_cull",
    "evaluate_all_species_roas_with_gate_g41",
    "execute_ai_glow_remix_request",
    "execute_sub_bleed_send_letter",
    "fetch_creem_checkout_status",
    "fetch_tiktok_top_ads_spotlight",
    "generate_ai_image_remix",
    "generate_ai_text",
    "generate_live_creative_pack",
    "generate_paid_drama_ending",
    "get_ai_glow_hd_download",
    "get_paid_drama_chapters",
    "get_pro_whale_feed",
    "get_telegram_binding_status",
    "handle_checkout_request",
    "handle_creem_webhook",
    "handle_species_request",
    "handle_telegram_webhook",
    "inspect_ai_and_mail_capabilities",
    "is_pure_c_end_text",
    "load_creative_pack_manifest",
    "mine_viral_hooks_bundle",
    "parse_usdc_transfer_receipt",
    "process_creem_webhook",
    "reconcile_pending_creem_orders",
    "refresh_engine3_live_cache",
    "render_localized_species_page",
    "render_species_app",
    "render_species_index",
    "render_telegram_miniapp_html",
    "verify_base_usdc_tx_and_unlock",
    "verify_unlock_token",
]
