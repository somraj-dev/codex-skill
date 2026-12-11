# MARCUS PHASE 6A — CURRENT STATE AUDIT

- **Date:** 2026-12-10
- **Baseline:** Phase 5 Accepted with Documented Limitations (519 unique passing tests)
- **Purpose:** Inspect existing MARCUS entry points, capabilities, duplications, and gaps before Phase 6A CLI implementation.

---

## 1. Inspected Entry Points & Modules

| Module | Lines | Current Role | Reusable Capabilities | Gaps for Phase 6A |
|---|---:|---|---|---|
| `agents/hermes/marcus.py` | 1604 | Main CLI + `shell` REPL (`argparse` + `handle_shell_line`) | `_Palette` (Windows ANSI), `render_table`, 26+ CLI subcommands, 25+ slash commands | Monolithic file; no centralized command registry, no tab-completion, no `/doctor`, `/config`, `/skills`, `/market`, `/orders`, `/positions`, `/fills`, `/pnl`, `/sessions`, `/export` |
| `agents/hermes/session.py` | 298 | Persistent sessions (`MS-*.json`), `FileLock`, `probe_system_health()` | `new_session`, `load_or_create_session`, `save_session`, `set_mode`, `close_session` | No `list_sessions()`, `export_session()`, `compact_session()`, or terminal appearance config |
| `agents/hermes/nl_router.py` | 473 | Rule-based NL intent router (`analyze_intent`, `execute_intent`) | Blocks live trading, risk-limit edits, GUI requests; routes objectives & reports | Needs broader routing to Phase 4 analytics, market data, skills, and paper-ledger read queries |
| `agents/hermes/registry.py` | 349 | Agent capability registry (`AGENT_DEFINITIONS`, `list_agents`) | Engine availability probing, structured result contract | Needs `/agents info <id>`, `/agents run <id>`, and unified mapping to all 9 Phase 6A agent roles |
| `agents/hermes/runtime.py` | 1110 | Multi-agent workflow (`execute_objective_workflow`, `resume_objective_workflow`) | Research -> Strategy -> Validation -> Risk -> Paper Sim -> Monitoring -> Performance + Phase 4 | Ready for `/research` & `/agents run` |
| `agents/hermes/phase3_loop.py` | 332 | Autonomous strategy research loop (`run_autonomous_research`) | Discovery, optimization, walk-forward, robustness, tournament, Phase 4 intelligence | Ready for `/research`, `/optimize`, `/walkforward`, `/tournament` |
| `agents/hermes/phase4_cli.py` | 330 | Phase 4 CLI handlers (`block-bootstrap`, `portfolio-research`, `regime-report`, `portfolio-risk`) | Clean wrappers for all 4 frozen Phase 4 modules | Ready for `/bootstrap`, `/portfolio`, `/regime`, `/risk`, `/drawdown`, `/allocation` |
| `agents/hermes/paper_sim.py` | 657 | Deterministic paper ledger (`submit_orders`, `step_positions`, `cancel_working_order`, `cmd_status`) | Buy/sell accounting, working-order lifecycle, partial fills, SHA-256 risk gate | Needs read-only CLI inspection handlers for `/orders`, `/positions`, `/fills`, `/ledger`, `/pnl`, `/exposure`, `/reconcile`, `/cancel` |
| `agents/hermes/monitor_loop.py` | 231 | Policy-validated scheduler & JSONL telemetry (`marcus_telemetry.jsonl`) | `load_schedule`, `run_cycle` | Ready for `/logs` |
| `agents/hermes/orchestrator.py` | 376 | Hermes + Codex paper orchestrator | `discover_opportunities`, `run_once` | Optional Hermes path preserved |
| `agents/hermes/integrations.py` | 337 | External Codex & Hermes CLI probe/invocation | `probe_integrations()`, `INTEGRATION_STATES` | Ready for `/tools`, `/mcp`, `/models`, `/doctor` |

---

## 2. Existing 18 Root-Level Engines & Skills

- **18 Engines:** `trader-data`, `trader-scanner`, `trader-nse-scanner`, `trader-news`, `trader-quant`, `trader-regime`, `trader-entry`, `trader-exit`, `trader-timemachine`, `trader-backtest`, `trader-budget`, `trader-risk`, `trader-broker`, `trader-alerts`, `trader-analyst`, `trader-pelosi`, `trader-portfolio`, `trader-journal`.
- **Existing `.agents/skills/*/SKILL.md`:** Codex/Antigravity markdown skill definitions exist, but MARCUS lacks a native Python runtime skill registry (`skills/`) with trust/permission checks and `/skills list|search|info|run`.

---

## 3. Identified Duplication & Consolidation Opportunities

- **Intelligence / Reporting:** `intelligence.py` (`build_report`, `build_performance`, `build_risk_report`, `build_portfolio_view`, `build_journal_view`, `build_backtest_report`, `build_stress_test_report`) overlaps partially with `trader-portfolio/portfolio.py`, `trader-journal/journal.py`, and `phase4_cli.py`. Phase 6A should route commands to the authoritative module without duplicating accounting or analytics logic.
- **CLI Dispatch:** `marcus.py` currently has separate `argparse` subcommands, `_CLI_COMMANDS`, and `if cmd == "/..."` branches in `handle_shell_line()`. Phase 6A will unify these behind a single `cli/command_registry.py`.
