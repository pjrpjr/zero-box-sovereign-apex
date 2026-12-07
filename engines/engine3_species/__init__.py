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

from .apps import SPECIES_BY_SLUG, SPECIES_CATALOG, render_species_app, render_species_index
from .creem_usdc_rail import (
    BASE_PAY_TO,
    BASE_USDC_CONTRACT,
    CREEM_CHECKOUT_API,
    CREEM_LIVE_PRODUCT_IDS,
    create_live_checkout,
    parse_usdc_transfer_receipt,
    process_creem_webhook,
    verify_base_usdc_tx_and_unlock,
    verify_unlock_token,
)
from .deploy_50lang_matrix import (
    GATE_G41_ID,
    build_50lang_sitemap_xml,
    deploy_50lang_matrix,
    evaluate_all_species_roas_with_gate_g41,
    handle_checkout_request,
    handle_creem_webhook,
    render_localized_species_page,
)
from .species_router import handle_species_request, refresh_engine3_live_cache
from .viral_hook_decompiler import (
    MAX_SWEEP_BAZAAR_BUDGET_MICROS,
    is_pure_c_end_text,
    mine_viral_hooks_bundle,
)

__all__ = [
    "BASE_PAY_TO",
    "BASE_USDC_CONTRACT",
    "CREEM_CHECKOUT_API",
    "CREEM_LIVE_PRODUCT_IDS",
    "GATE_G41_ID",
    "MAX_SWEEP_BAZAAR_BUDGET_MICROS",
    "SPECIES_BY_SLUG",
    "SPECIES_CATALOG",
    "build_50lang_sitemap_xml",
    "create_live_checkout",
    "deploy_50lang_matrix",
    "evaluate_all_species_roas_with_gate_g41",
    "handle_checkout_request",
    "handle_creem_webhook",
    "handle_species_request",
    "is_pure_c_end_text",
    "mine_viral_hooks_bundle",
    "parse_usdc_transfer_receipt",
    "process_creem_webhook",
    "refresh_engine3_live_cache",
    "render_localized_species_page",
    "render_species_app",
    "render_species_index",
    "verify_base_usdc_tx_and_unlock",
    "verify_unlock_token",
]
