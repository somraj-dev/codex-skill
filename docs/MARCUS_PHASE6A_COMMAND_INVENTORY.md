# MARCUS PHASE 6A — COMMAND INVENTORY & BACKEND MAPPING

Status Legend:
- `EXISTING` — Already implemented in `marcus.py` / `phase4_cli.py` (to be registered & unified).
- `WIRE_NEW` — Backend engine/module already exists; needs Phase 6A CLI handler wiring.
- `NEW_CLI` — New CLI/session/registry capability to implement in Phase 6A.
- `EXTERNAL` — Depends on external CLI/MCP/LLM provider; reports real availability or `NOT_CONFIGURED`.
- `UNAVAILABLE` — No backend engine exists yet; returns explicit `NOT IMPLEMENTED` (never faked).

---

## 1. Core

| Command | Aliases | Status | Backend / Implementation Mapping | Required Permission |
|---|---|---|---|---|
| `/help` | `/?`, `/h` | `EXISTING` -> `NEW_CLI` | `cli/help_system.py` + `cli/command_registry.py` (context-aware) | none |
| `/commands` | `/cmds` | `NEW_CLI` | `cli/command_registry.py::list_commands` | none |
| `/status` | — | `EXISTING` | `session.probe_system_health()` | none |
| `/version` | `/ver` | `NEW_CLI` | Repo/contract versions (`registry.CONTRACT_VERSION`, phase freeze baseline) | none |
| `/doctor` | — | `NEW_CLI` | `session.probe_system_health()` + 18-engine check + `permissions.yaml` + `integrations.probe_integrations()` | none |
| `/config` | `/cfg` | `NEW_CLI` | Read-only view of `trader/config.json` (secrets redacted) | none |
| `/settings` | — | `NEW_CLI` | Terminal appearance/width/color settings (`trader/state/cli_settings.json`) | none |
| `/permissions` | `/perms` | `NEW_CLI` | Read-only display of `agents/hermes/permissions.yaml` | none |
| `/approvals` | — | `NEW_CLI` | Pending/recent risk verdicts (`trader/state/risk.json`) & explicit-yes requirement | none |
| `/exit` | `/quit`, `/q` | `EXISTING` | `session.close_session(..., status="closed")` | none |

---

## 2. AI and Sessions

| Command | Aliases | Status | Backend / Implementation Mapping | Required Permission |
|---|---|---|---|---|
| `/ask` | — | `NEW_CLI` | Routes natural-language query to `cli/query_router.py` / `nl_router.py` | `read_market_data` |
| `/plan` | — | `NEW_CLI` | `nl_router.analyze_intent()` dry-run plan without execution | none |
| `/think` | — | `EXTERNAL` | Optional Codex/Hermes reasoning if configured; else explicit `UNAVAILABLE` | none |
| `/explain` | — | `WIRE_NEW` | Explains last backtest/strategy/risk artifact from `phase3_memory` / `memory` | none |
| `/research` | — | `EXISTING` | `phase3_loop.run_autonomous_research()` / `runtime.execute_objective_workflow()` | `run_quant_research` |
| `/analyze` | — | `WIRE_NEW` | Runs `trader-data` + `trader-quant` + `phase4_regime` on a symbol | `read_market_data` |
| `/review` | — | `WIRE_NEW` | Reviews latest strategy/backtest/risk artifacts | `run_quant_research` |
| `/critic` | — | `WIRE_NEW` | Audits overfitting/walk-forward/robustness rejections from `phase3_memory` | `run_quant_research` |
| `/compare` | — | `EXISTING` | `phase3_memory.compare_strategies()` (`strategy compare`) | `run_quant_research` |
| `/summarize` | — | `NEW_CLI` | Summarizes current session history, objectives, and artifacts | none |
| `/compact` | — | `NEW_CLI` | Compacts session history summary in `session.py` | none |
| `/clear` | `/cls` | `EXISTING` | Terminal ANSI clear | none |
| `/new` | — | `NEW_CLI` | `session.new_session()` | none |
| `/resume` | — | `NEW_CLI` | `session.load_or_create_session(resume=True, session_id=...)` | none |
| `/sessions` | — | `NEW_CLI` | Lists persisted sessions in `trader/state/sessions/` | none |
| `/export` | — | `NEW_CLI` | Exports session transcript/summary to JSON or Markdown | none |

---

## 3. Market Intelligence

| Command | Aliases | Status | Backend / Implementation Mapping | Required Permission |
|---|---|---|---|---|
| `/market` | — | `WIRE_NEW` | `trader-data/data.py` market overview + `trader-alerts/alerts.py` market hours | `read_market_data` |
| `/quote` | — | `WIRE_NEW` | `trader-data/data.py` + `trader-alerts/alerts.py` (with provider, tz, freshness, delayed status) | `read_market_data` |
| `/chart` | — | `WIRE_NEW` | Terminal ASCII sparkline / OHLCV summary from `trader-data/data.py` (no GUI) | `read_market_data` |
| `/scanner` | `/scan` | `WIRE_NEW` | `trader-scanner/scan.py` (US) & `trader-nse-scanner/nse_orb.py` (NSE) | `read_market_data` |
| `/watchlist` | — | `WIRE_NEW` | Reads `trader/watchlist.json` | `read_market_data` |
| `/news` | — | `WIRE_NEW` | `trader-news/news.py` (Yahoo RSS + SEC 8-K) | `read_market_data` |
| `/events` | — | `WIRE_NEW` | `trader-analyst/facts.py` + `trader-pelosi/ptr.py` | `read_market_data` |
| `/sector` | — | `WIRE_NEW` | `trader-portfolio/portfolio.py` sector exposure | `read_market_data` |
| `/regime` | — | `EXISTING` | `phase4_cli.run_regime_report_cli()` / `trader-regime/regime.py` | `run_quant_research` |
| `/volatility` | `/vol` | `WIRE_NEW` | `trader-quant/quant.py` realized/EWMA volatility + `phase4_regime` | `run_quant_research` |
| `/correlation` | `/corr` | `WIRE_NEW` | `trader-quant/quant.py` / `phase4_portfolio_research.py` correlation matrix | `run_quant_research` |
| `/breadth` | — | `WIRE_NEW` | `trader-regime/regime.py` breadth indicator | `read_market_data` |
| `/liquidity` | — | `UNAVAILABLE` | No standalone live order-book liquidity engine; returns explicit `NOT IMPLEMENTED` | `read_market_data` |

---

## 4. Quantitative Research

| Command | Aliases | Status | Backend / Implementation Mapping | Required Permission |
|---|---|---|---|---|
| `/strategies` | — | `EXISTING` | `intelligence.build_strategies_performance()` | `run_quant_research` |
| `/strategy` | — | `EXISTING` | `phase3_memory` create/inspect/compare | `run_quant_research` |
| `/backtest` | `/bt` | `EXISTING` | `intelligence.build_backtest_report()` + `trader-backtest/backtest.py` | `run_backtests` |
| `/walkforward` | `/wf` | `EXISTING` | `phase3_validation.run_walkforward()` | `run_backtests` |
| `/montecarlo` | `/mc` | `WIRE_NEW` | `trader-timemachine/timemachine.py` | `run_backtests` |
| `/bootstrap` | `/bb` | `EXISTING` | `phase4_cli.run_block_bootstrap_cli()` | `run_quant_research` |
| `/portfolio` | `/pf` | `EXISTING` | `intelligence.build_portfolio_view()` / `phase4_cli.run_portfolio_research_cli()` | `run_quant_research` |
| `/allocation` | `/alloc` | `WIRE_NEW` | `trader-budget/size.py` / `phase4_portfolio_research.py` | `run_quant_research` |
| `/risk` | — | `EXISTING` | `intelligence.build_risk_report()` / `phase4_cli.run_portfolio_risk_cli()` | `run_quant_research` |
| `/drawdown` | `/dd` | `WIRE_NEW` | `phase4_risk.analyze_portfolio_drawdown()` | `run_quant_research` |
| `/attribution` | — | `WIRE_NEW` | `phase4_regime` contemporaneous & 1-bar-lagged attribution | `run_quant_research` |
| `/factor` | — | `WIRE_NEW` | `trader-quant/quant.py` factor/beta analysis | `run_quant_research` |
| `/alpha` | — | `UNAVAILABLE` | No standalone alpha-decay factor store; returns explicit `NOT IMPLEMENTED` | `run_quant_research` |
| `/optimizer` | `/opt` | `EXISTING` | `phase3_discovery.optimize_strategy_params()` (`optimize`) | `run_backtests` |

---

## 5. Paper Trading (Strictly Paper-Only)

| Command | Aliases | Status | Backend / Implementation Mapping | Required Permission |
|---|---|---|---|---|
| `/paper` | — | `WIRE_NEW` | `paper_sim` status + mode indicator (`PAPER_SIM_ONLY`) | none |
| `/orders` | — | `WIRE_NEW` | Reads `working_orders` from `trader/state/paper_sim_ledger.json` | none |
| `/positions` | `/pos` | `WIRE_NEW` | Reads `positions` from `trader/state/paper_sim_portfolio.json` | none |
| `/fills` | — | `WIRE_NEW` | Reads `fills` from `trader/state/paper_sim_ledger.json` | none |
| `/ledger` | — | `WIRE_NEW` | Summary of `trader/state/paper_sim_ledger.json` | none |
| `/journal` | `/jrn` | `EXISTING` | `intelligence.build_journal_view()` / `trader-journal/journal.py` | none |
| `/cancel` | — | `WIRE_NEW` | `paper_sim.cancel_working_order(order_id)` (with explicit confirmation) | `write_journal_and_logs` |
| `/pnl` | — | `EXISTING` | `intelligence.build_performance()` | none |
| `/exposure` | — | `WIRE_NEW` | `phase4_risk.analyze_portfolio_exposure()` on paper portfolio | none |
| `/reconcile` | — | `WIRE_NEW` | Reconciles `paper_sim_portfolio.json` + `paper_sim_ledger.json` cash/lots/fills | none |

---

## 6. Skills, Agents & Integrations

| Command | Aliases | Status | Backend / Implementation Mapping | Required Permission |
|---|---|---|---|---|
| `/skills` | — | `AVAILABLE` (Stage 2) | `cli/stage2_handlers.py` + `skills/builtins.py` (`list`, `search`, `info`, `run` — 16 skills: 15 `EXECUTABLE`, 1 `UNAVAILABLE`) | per-skill |
| `/agents` | — | `AVAILABLE` (Stage 2) | `cli/stage2_handlers.py` + `registry.py` (`list`, `info`, `run`, `status`, `activity`, `capabilities`) | per-agent |
| `/tools` | — | `NEW_CLI` | Lists 18 `trader-*` engines + availability | none |
| `/mcp` | — | `EXTERNAL` | Probes configured MCP servers (truthful status; never fabricates) | none |
| `/plugins` | — | `EXTERNAL` | Reports installed/configured plugins if any; else empty/none | none |
| `/extensions` | — | `EXTERNAL` | Reports external extensions (`codex`, `hermes`) via `integrations.py` | none |
| `/hooks` | — | `NEW_CLI` | Lists registered CLI/audit hooks (read-only) | none |
| `/models` | — | `EXTERNAL` | Reports available Codex/Hermes model endpoints via `integrations.py` | none |
| `/model` | — | `EXTERNAL` | Shows/selects configured model for optional external delegation | none |

---

## 7. Developer Operations

| Command | Aliases | Status | Backend / Implementation Mapping | Required Permission |
|---|---|---|---|---|
| `/logs` | — | `WIRE_NEW` | Tails `trader/state/marcus_telemetry.jsonl` & `trader/state/audit.jsonl` | none |
| `/debug` | — | `NEW_CLI` | Toggles verbose trace/diagnostics for current CLI session | none |
| `/test` | — | `WIRE_NEW` | Runs targeted/offline `unittest` suite (read-only) | none |
| `/audit` | — | `EXISTING` | `bus.read_audit_events()` | none |
| `/cost` | — | `NEW_CLI` | Summarizes simulated commissions/slippage from `paper_sim_ledger.json` | none |
| `/diff` | — | `WIRE_NEW` | `git status --short` / `git diff --stat` (read-only) | none |
| `/init` | — | `NEW_CLI` | Initializes `trader/state/` directories safely (never overwrites `config.json` or `permissions.yaml`) | `write_journal_and_logs` |
