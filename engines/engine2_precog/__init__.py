"""Engine 2: Global Causal Pre-Cognition Cannon package exports."""
from __future__ import annotations

from .detonator_bundle import (
    build_locked_detonation_bundle,
    generate_repro_script,
    handle_precog_request,
    render_precog_explorer_html,
    validate_fill_receipt,
)
from .live_exec_signers import (
    EIP712Signer,
    HyperliquidLiveAdapter,
    PolymarketCLOBAdapter,
    USOptionsBrokerAdapter,
    audit_live_execution_rails,
    format_occ_option_symbol,
    keccak256,
    kelly_capped_allocation,
    private_key_to_address,
    stage_live_order_from_anomaly,
    verify_flash_arb_contract,
)
from .z3_bulk_precog import (
    DEFAULT_VERIFIED_STATE_PATH,
    extract_compact_xbrl_facts,
    fetch_sec_bulk_facts_50plus,
    fetch_sec_form4_insider_batch,
    offload_z3_batch_to_daytona,
    parse_sec_form4_xml,
    request_rfc3161_timestamp,
    run_z3_bulk_precog,
    scan_uspto_ptab_invalidations,
    verify_sec_gaap_z3_smt,
)

__all__ = [
    "DEFAULT_VERIFIED_STATE_PATH",
    "EIP712Signer",
    "HyperliquidLiveAdapter",
    "PolymarketCLOBAdapter",
    "USOptionsBrokerAdapter",
    "audit_live_execution_rails",
    "build_locked_detonation_bundle",
    "extract_compact_xbrl_facts",
    "fetch_sec_bulk_facts_50plus",
    "fetch_sec_form4_insider_batch",
    "format_occ_option_symbol",
    "generate_repro_script",
    "handle_precog_request",
    "keccak256",
    "kelly_capped_allocation",
    "offload_z3_batch_to_daytona",
    "parse_sec_form4_xml",
    "private_key_to_address",
    "render_precog_explorer_html",
    "request_rfc3161_timestamp",
    "run_z3_bulk_precog",
    "scan_uspto_ptab_invalidations",
    "stage_live_order_from_anomaly",
    "validate_fill_receipt",
    "verify_flash_arb_contract",
    "verify_sec_gaap_z3_smt",
]
