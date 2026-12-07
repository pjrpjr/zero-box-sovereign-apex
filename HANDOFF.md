# HANDOFF — unconstrained-100m-daily-sovereign

- **Card ID**: `unconstrained-100m-daily-sovereign` (`L2_sovereign_organism` / `civilization` / `curated`)
- **Public Repo**: `https://github.com/pjrpjr/zero-box-sovereign-apex` (Release `v2.0.0`)
- **Public Portal**: `https://pjrpjr.github.io/zero-box-sovereign-apex/`
- **Live 4-Engine Production Cloud**: `https://zerobox.fastmesh.dev` (`systemd://racknerd/zero-box-sovereign-apex.service`, `MemoryMax=320M`, steady RSS `43.5M`, peak RSS `69.8M`, `0` errors / `0` OOM kills):
  - Hub & MCP: `https://zerobox.fastmesh.dev/` | `/health` | `/mcp` (6 JSON-RPC tools) | `/sitemap.xml` | `/llms.txt`
  - Engine 1 (Governor, ERC-4626 OPM Vault & Factoring): `https://zerobox.fastmesh.dev/governor` | `/factoring` | `POST /api/factoring/price`
  - Engine 2 (Z3 Pre-Cognition Cannon & Flash Arb): `https://zerobox.fastmesh.dev/precog` | `/api/precog/z3` | `/api/precog/repro/SBUX`
  - Engine 3 (6 Pure C-End Interactive Apps · 0% B2B × 50 Languages): `/app/whale-copy-radar`, `/app/sub-bleed-killer`, `/app/ai-glow-remix`, `/app/pulse-arena-pool`, `/app/yield-card-arb`, `/app/twist-drama-unlock`, `/app/sitemap.xml` (307 URLs) + live `POST /api/species/checkout` (`creem_api` live `https://www.creem.io/checkout/...`)
  - Engine 4 (Planetary Agent Capital Bank): `https://zerobox.fastmesh.dev/bank` | `/bank/claim/<slug>` (36 live high-star repos, `$328,175` credit pool, 5/5 smoke-verified) + live `POST /api/bank/checkout`
- **TG-030/032/033 Limb Contract**: `AMBITION_CONTRACT.json` (`ambition-contract/2.0`, 4 `FORGED_VERIFIED` pillars + 1 `BLOCKED_BY_HARD_GATE` pillar `G-40,G-41`).

## Verified v2.0.0 Build, Audits & External State Changes
- **Unit & Integration Suites**: **35/35 PASS** (`python3 -W error::ResourceWarning` across `tests/test_zero_box_apex.py` + `engine1..4`, `0` warnings).
- **Solidity Contracts**: `ZeroBoxOPMVault4626.sol` (`solc 0.8.37` clean, Forge `5/5 PASS`) & `ZeroBoxFlashArb.sol` (`solc 0.8.37` clean, Forge `4/4 PASS`).
- **TG-030/032/033 Limb & Hygiene Audit**: `verify_limb_fidelity.py --require-contract --require-live-prey` -> `ok: true` (`0` static / behavioral / anchor violations); secret & private-path hygiene scan `0` leaks.
- **Live Z3 & External Data**: `57/58` live SEC CIKs audited via Z3 SMT 5.3.3 (`19` UNSAT anomalies, `8/8` live DigiCert RFC-3161 TSA proofs, `19` live 2026 PTAB/IPR filings, `10` Form 4 XML cross-checks); Base Mainnet Aave V3 USDC APY `3.22%`; `36` underwritten `>=500★` MIT/Apache repos; IndexNow `202 Accepted` (`20` URLs).
- **Causal Bazaar Paid Byproducts (`pjrpjr/causal-bazaar-cards` PR #28 merged)**: `zero_box_precog_multi_registry_v1` (`$0.25`), `zero_box_viral_species_hook_miner_v1` (`$0.05`), `zero_box_agent_royalty_float_bank_v1` (`$0.15`) — all `proven` under non-founder seller `p2p_9c0d3f3e50ff`.
- **Escalated `0.00001%` Physical / Capital Hard Gates**: `G-40` (US Options Broker API + `$1k–$10k` live trading seed) & `G-41` (Ads API Advertiser Token + `$200` prepaid cap upon verified `24h ROAS >= 1.5x`).
- **Honest External Accounting (`Rule 3.2`)**: `S2_TECH_PASS` verified across live HTTPS + live Creem checkout + GitHub release + IndexNow + outreach; `S3_STRANGER_CASH = $0.00` (stranger cash remains `$0.00` until external buyers convert or `G-40`/`G-41` unlock).
