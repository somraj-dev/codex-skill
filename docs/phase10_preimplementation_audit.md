# MARCUS Phase 10 — Pre-Implementation Audit

**Date:** 2026-12-11  
**Baseline:** Phase 9.2 (`545/547` main suite passing; `32/32` NSE scanner passing; `9/9` `test_repo.py` passing)  
**Safety Policy:** `live_trading: false`, `autonomous_order_execution: false`, `modify_risk_limits: false`, `require_explicit_user_yes: true`, `require_sha256_risk_pass: true`

---

## 1. Existing Functional Components
- **CLI & Terminal Shell:** `marcus.py`, `cli/interactive_shell.py`, `cli/command_registry.py`, `cli/phase7_handlers.py`, `cli/stage2_handlers.py`, `cli/stage3_handlers.py`, `cli/phase9_2_handlers.py`.
- **Registries:** `engine_registry.py` (18 `trader-*` engines), `skills/discovery.py` + `skills/builtins.py` (34 executable skills), `registry.py` (agent capability definitions).
- **Supervisor & Orchestration:** `hermes_supervisor.py`, `research_orchestrator.py` (9 specialist agents), `bus.py` (`FileLock`, task allowlist, policy guard).
- **Market Data & NSE MCP:** `market_data.py` (`ProviderRegistry`, `YahooFinanceProvider`, `NSEMCPProvider`, `CredentialedProviderStub`), `nse_mcp_adapter.py`, `nse_mcp_client.py`, `nse_mcp_registry.py`, `nse_mcp_models.py`, `nse_mcp_health.py`.
- **Intelligence, Strategy & Risk:** `event_detector.py`, `alert_manager.py`, `market_monitor.py`, `market_intelligence.py`, `strategy_discovery.py`, `strategy_experiment.py`, `strategy_evaluation.py`, `strategy_registry.py`, `portfolio_risk_intel.py`, `research_pipeline.py`, `research_reporter.py`, `research_memory.py`, `paper_sim.py`, `observability.py`.

---

## 2. Incomplete / Partially Integrated Components & Integration Gaps
1. **HermesSupervisor Lifecycle & Recovery:** `research_orchestrator.py` uses `COMPLETED` directly without explicit `CREATED -> PLANNING -> RUNNING -> VALIDATING -> SYNTHESIZING -> COMPLETED` checkpoints, bounded per-agent retries, task cancellation, or partial-completion recovery.
2. **Market Data Validation & Selection:** `market_data.py` `ProviderRegistry.get_quote` / `get_ohlcv` hardcodes `("yahoo_finance",)` rather than deterministic provider selection across `yahoo_finance`, `nse_mcp`, and credentialed providers, and lacks unified outlier/volume/calendar rejection before strategy evaluation.
3. **Event Intelligence Lifecycle:** `alert_manager.py` lacks deduplication, cooldowns, alert acknowledgement, and alert resolution states, and `event_detector.py` lacks `INFO/LOW/MEDIUM/HIGH/CRITICAL` severity normalization and recommended research actions.
4. **Strategy Discovery & Reproducibility:** `strategy_evaluation.py` lacks CAGR, Calmar ratio, win rate, profit factor, avg win/loss, turnover, exposure, and dataset-identity/version hashes for reproducibility; `strategy_registry.py` lacks `/experiments compare <id1> <id2>`.
5. **Paper-Trading Lifecycle:** `paper_sim.py` supports `SUBMITTED/WORKING/PARTIALLY_FILLED/FILLED/CANCELLED/REJECTED` while `research_pipeline.py` uses `AWAITING_USER_APPROVAL/EXECUTED`. Phase 10 needs unified `PROPOSED -> RISK_CHECK -> AWAITING_APPROVAL -> APPROVED -> SUBMITTED -> FILLED` lifecycle tracking and `/paper portfolio|orders|history|buy|sell`.
6. **CLI & NL Routing Gaps:**
   - `phase7_handlers.py` only forwards 8 commands to `phase9_2_handlers.py`; `/research <objective>`, `/research cancel <id>`, `/research show <id>`, `/agents show <name>`, `/data validate|history`, `/experiments compare`, `/paper buy|sell|portfolio|history`, and `/intelligence market|events|alerts` are not unified.
   - `query_router.py` only routes `GENERAL_QUERY` to `route_phase9_2_nl`, so `"Research the Indian equity market and identify potential momentum opportunities."` is intercepted by `MARKET_SCANNER` or `STRATEGY_RESEARCH` instead of the integrated Phase 10 `HermesSupervisor` research-to-report-to-proposal pipeline.

---

## 3. Known Test Failures (Phase 9.2 Regression)
- `tests/test_marcus_phase6a_stage1.py::test_03_parser_slash_direct_nl_and_errors` (line 80): expects `/market hours` subcommand `"hours"`.
- `tests/test_marcus_phase6a_stage1.py::test_05_autocomplete_and_unknown_suggestions` (line 131): expects `comp.complete("/market ") == ["hours", "overview"]`.
- **Root Cause:** Phase 7 intentionally updated `/market` subcommands in `command_registry.py` to `{"india", "us", "global"}` (`['global', 'india', 'us']`), while `test_marcus_phase6a_stage1.py` was not updated.
- **Resolution Plan:** Keep `/market hours` and `/market overview` working as backward-compatible aliases in `phase7_handlers.py`, and update `test_marcus_phase6a_stage1.py` to reflect the intentional Phase 7/10 `['global', 'india', 'us']` subcommand registry with documented justification.

---

## 4. Data-Provider & Security Constraints
- Public Yahoo Finance and `nse_mcp_internal_adapter` are `DELAYED` / `HISTORICAL` (never `LIVE`, never official NSE).
- Credentialed brokers (`zerodha_kite`, `angel_smartapi`, `alpaca_data`) remain `NOT_CONFIGURED` until env vars are set.
- `permissions.yaml` invariants (`live_trading: false`, `autonomous_order_execution: false`, `modify_risk_limits: false`, `require_explicit_user_yes: true`, `require_sha256_risk_pass: true`) are immutable.

---

## 5. Exact Files to Modify & Add
- **Modify (Existing):** `hermes_supervisor.py`, `research_orchestrator.py`, `market_data.py`, `event_detector.py`, `alert_manager.py`, `strategy_evaluation.py`, `strategy_experiment.py`, `strategy_registry.py`, `research_pipeline.py`, `research_reporter.py`, `portfolio_risk_intel.py`, `research_memory.py`, `observability.py`, `cli/command_registry.py`, `cli/phase7_handlers.py`, `cli/phase9_2_handlers.py`, `cli/query_router.py`, `tests/test_marcus_phase6a_stage1.py`, `README.md`.
- **New Files:** Only Phase 10 test suites (`tests/test_marcus_phase10_*.py`) and Phase 10 documentation (`docs/phase10_*.md`). No duplicate engines, registries, or handlers.
