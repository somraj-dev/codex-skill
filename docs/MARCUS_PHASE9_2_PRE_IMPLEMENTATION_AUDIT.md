# MARCUS Phase 9.2 — Pre-Implementation Audit

**Date:** 2026-12-11  
**Branch:** `main`  
**Python Compatibility Target:** Python 3.8+ standard-library only (enforced by `tests/test_repo.py`)

---

## 1. Repository & Baseline State

- **Active Workspace:** `c:\Users\HP\codex-skill`
- **Git Status:** `main...origin/main` with existing Phase 2–9.1 implementation files and uncommitted modifications in `agents/hermes/bus.py`, `agents/hermes/hermes_bridge.py`, and `agents/hermes/paper_sim.py`.
- **Safety Policy (`agents/hermes/permissions.yaml`):**
  - `live_trading: false`
  - `autonomous_order_execution: false`
  - `modify_risk_limits: false`
  - `require_explicit_user_yes: true`
  - `require_sha256_risk_pass: true`

---

## 2. Existing Infrastructure & Execution Path Audit

| Component | File | Actual Current Capability | Phase 9.2 Extension Plan |
| --- | --- | --- | --- |
| **Supervisor** | `agents/hermes/hermes_supervisor.py` | 7 `SUPERVISOR_AGENTS`, `submit_bus_task`, `submit_async_task`, `delegate_to_codex`, `run_research_workflow`, simple key-value `save_research_memory` | Extend with 9 specialist research agents, concurrent DAG task orchestration, conflict detection, and structured research memory integration |
| **Integrations & LLM** | `agents/hermes/integrations.py`, `agents/hermes/llm_runtime.py` | Truthful probes for Hermes CLI, Codex CLI, OpenAI/OpenRouter HTTP API; never fabricates connectivity | Reuse for specialist agent LLM attribution and `/health` probes |
| **Market Data** | `agents/hermes/market_data.py` | `MarketDataProvider`, `YahooFinanceProvider`, `CredentialedProviderStub`, TTL cache, ET/IST market hours | Add `NSEMCPProvider` and normalized Indian market schema + freshness/validation checks |
| **Engine Registry** | `agents/hermes/engine_registry.py` | Metadata & safe subprocess runners for all 18 `trader-*` engines | Reuse directly in strategy discovery, portfolio risk, and health probes |
| **Skill Registry** | `agents/hermes/skills/discovery.py`, `agents/hermes/skills/builtins.py` | 34 skills (16 built-in + 18 `.agents/skills/*/SKILL.md`) | Reuse directly for strategy & quant execution |
| **Task Bus** | `agents/hermes/bus.py` | Cross-process `FileLock`, `TASK_ALLOWLIST`, `BLOCKED_PREFIXES`, policy guard | Reuse `FileLock` and allowlist/blocked-prefix patterns |
| **Memory** | `agents/hermes/memory.py`, `agents/hermes/phase3_memory.py` | `sanitize_no_secrets`, atomic writes, SHA-256 checksums, `FileLock` stores | Extend with `research_models.py`, `research_memory.py`, `research_index.py`, `research_retrieval.py` |
| **Paper Trading** | `agents/hermes/paper_sim.py`, `trader-risk/check.py` | Paper ledger/portfolio with SHA-256 risk fingerprint verification | Connect research-to-paper pipeline via explicit user approval; never bypass risk gates |
| **CLI & Routing** | `agents/hermes/cli/command_registry.py`, `phase7_handlers.py`, `interactive_shell.py`, `query_router.py` | Command specs, aliases, subcommands, rendering, NL intent routing | Register Phase 9.2 commands (`/memory`, `/agents`, `/tasks`, `/research`, `/nse`, `/monitor`, `/alerts`, `/discover`, `/strategies`, `/experiments`, `/portfolio`, `/risk`, `/intelligence`, `/health`, `/diagnostics`, `/logs`) |

---

## 3. Pre-Phase 9.2 Test Baseline

| Suite | Command | Result | Notes |
| --- | --- | --- | --- |
| Main Test Suite | `python -m unittest discover -s tests` | **534/536 PASS, 2 FAIL** (58.864s) | Pre-existing failures in `tests/test_marcus_phase6a_stage1.py` (`test_03_parser_slash_direct_nl_and_errors`, `test_05_autocomplete_and_unknown_suggestions`) due to `/market` subcommands changing from `hours`/`overview` to `india`/`us`/`global` in Phase 7. |
| NSE Scanner Suite | `$env:PYTHONPATH="trader-nse-scanner"; python -m unittest discover -s trader-nse-scanner/tests -q` | **32/32 PASS** (0.008s) | Clean baseline. |

---

## 4. Dependency & Implementation Plan

1. **Stage 1 — Persistent Research Memory:** `agents/hermes/research_models.py`, `research_index.py`, `research_retrieval.py`, `research_memory.py`.
2. **Stage 2 — Multi-Agent Research Intelligence:** Extend `hermes_supervisor.py` + `agents/hermes/research_orchestrator.py` with the 9 specialist agents, concurrent execution, conflict detection, and handoff tracking.
3. **Stage 3 — NSE MCP Connector:** Conduct due diligence (`docs/MARCUS_PHASE9_2_NSE_MCP_DUE_DILIGENCE.md`), implement `nse_mcp_models.py`, `nse_mcp_client.py`, `nse_mcp_registry.py`, `nse_mcp_health.py`, `nse_mcp_adapter.py`, integrate into `market_data.py`.
4. **Stage 4 — Continuous Market Intelligence:** `event_detector.py`, `alert_manager.py`, `market_monitor.py`, `market_intelligence.py`.
5. **Stage 5 — Strategy Discovery & Research:** `strategy_registry.py`, `strategy_experiment.py`, `strategy_evaluation.py`, `strategy_discovery.py`.
6. **Stage 6 — Portfolio & Risk Intelligence:** `agents/hermes/portfolio_risk_intel.py` extending `phase4_risk.py` and `trader-portfolio/portfolio.py`.
7. **Stage 7 — Research-to-Paper Pipeline & Reporting:** `agents/hermes/research_pipeline.py` & `agents/hermes/research_reporter.py`.
8. **Stage 8 — Terminal & NL Integration:** Wire commands and NL intents into `command_registry.py`, `phase9_2_handlers.py`, `phase7_handlers.py`, `intent_classifier.py`, `query_router.py`, `interactive_shell.py`.
9. **Stage 9 — Observability, Reliability & Security:** `agents/hermes/observability.py` + `/health`, `/diagnostics`, `/logs` + prompt-injection/read-only MCP security guards.
10. **Stage 10 — Full Regression Testing & Documentation:** Comprehensive categorized test suites (`tests/test_marcus_phase9_2_*.py`) and all 14 required Phase 9.2 documents.
