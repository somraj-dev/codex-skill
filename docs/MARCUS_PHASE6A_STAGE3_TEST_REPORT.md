# MARCUS PHASE 6A — STAGE 3 TEST REPORT

- **Execution Date:** `2026-12-10`
- **Previous Baseline:** `530` (`487` original + `6` Stage 1 + `5` Stage 2 + `32` NSE)
- **Stage 3 New Tests:** `5` passed (`45.166s`, exit `0`)
- **Full Main Suite:** `503` passed (`0` failed, `0` errors, `0` skipped, exit `0`)
- **NSE Scanner Suite:** `32` passed (`0.020s`, exit `0`)
- **Combined Unique Total:** **535** — **535 passed**, `0` failures, `0` errors, `0` skipped, exit `0`.

| Suite | Exact Command | Tests | Passed | Failed | Exit Code |
|---|---|---:|---:|---:|---:|
| Stage 3 Unit & Integration | `python -m unittest discover -s tests -p "test_marcus_phase6a_stage3.py" -v` | 5 | 5 | 0 | 0 |
| Stage 2 Unit & Integration | `python -m unittest discover -s tests -p "test_marcus_phase6a_stage2.py" -v` | 5 | 5 | 0 | 0 |
| Stage 1 Unit Suite | `python -m unittest discover -s tests -p "test_marcus_phase6a_stage1.py" -v` | 6 | 6 | 0 | 0 |
| NSE Scanner Suite | `python -m unittest discover -s trader-nse-scanner/tests -t trader-nse-scanner -v` | 32 | 32 | 0 | 0 |
| Full Main Suite | `python -m unittest discover -s tests` | 503 | 503 | 0 | 0 |

## Stage 3 Test Coverage (`tests/test_marcus_phase6a_stage3.py`)

1. `test_01_intent_classification_entities_and_missing_params`: Asset analysis without guessing exchange, `^NSEI`/`^NSEBANK` alias resolution, `MARKET_REGIME`, `PORTFOLIO_RISK`, `CLARIFICATION_REQUIRED`, `UNSUPPORTED_REQUEST` (`BLOCKED`).
2. `test_02_query_router_plan_vs_execution_and_unavailable`: Plan Mode (`PLAN_ONLY`), `UNAVAILABLE` skill (`statistical-arbitrage`), offline `ASSET_ANALYSIS` with provenance, and missing-data `DATA_UNAVAILABLE`.
3. `test_03_multi_agent_orchestration_and_policy_failure`: Multi-agent `market.correlation`, fail-closed `AGENT_UNAVAILABLE` on unsafe permissions, truthful `probe_external_models()`.
4. `test_04_conversation_context_followup_and_shell_commands`: Follow-up pronoun resolution (`"it"` -> `AAPL`), `/clear` context reset, and Stage 3 shell commands (`/doctor`, `/permissions`, `/paper`, `/orders`, `/positions`, `/fills`, `/ledger`, `/reconcile`, `/sessions`, `/summarize`, `/compact`, `/export`).
5. `test_05_hermes_independence_subprocess`: Isolated Python subprocess verifying zero `hermes_bridge` import.
