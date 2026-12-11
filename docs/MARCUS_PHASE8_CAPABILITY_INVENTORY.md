# MARCUS PHASE 8 — CAPABILITY INVENTORY

- **Date:** `2026-12-11`
- **Repository Baseline:** `543` unique passing tests (`511` main + `32` NSE scanner)

---

## 1. Discovered `.agents/skills/` (18 Codex-Format Skills)

Every directory under `.agents/skills/` contains `SKILL.md` and `agents/openai.yaml`, backed by its corresponding root-level `trader-*` engine:

| Skill Name (`.agents/skills/`) | Backing Engine Script | Operational Status |
|---|---|---|
| `trader-alerts` | `trader-alerts/alerts.py` | Operational (offline/delayed quotes & NYSE clock) |
| `trader-analyst` | `trader-analyst/facts.py` | Operational (SEC EDGAR XBRL / offline) |
| `trader-backtest` | `trader-backtest/backtest.py` | Operational (event-driven, walk-forward, sensitivity) |
| `trader-broker` | `trader-broker/ticket.py` | Operational (paper ticket / explicit `"yes"` approval) |
| `trader-budget` | `trader-budget/size.py` | Operational (position sizing & bracket builder) |
| `trader-data` | `trader-data/data.py` | Operational (Yahoo/Stooq/offline OHLCV + quality report) |
| `trader-entry` | `trader-entry/entry.py` | Operational (1m/5m completed-bar ORB entry) |
| `trader-exit` | `trader-exit/exit.py` | Operational (stop-loss, R-multiple target, `flat_by`) |
| `trader-journal` | `trader-journal/journal.py` | Operational (persistent trade journal & metrics) |
| `trader-news` | `trader-news/news.py` | Operational (Yahoo RSS & SEC 8-K monitor) |
| `trader-nse-scanner` | `trader-nse-scanner/nse_orb.py` | Operational (NSE 5m ORB paper scanner, IST) |
| `trader-pelosi` | `trader-pelosi/ptr.py` | Operational (House Clerk PTR tracker) |
| `trader-portfolio` | `trader-portfolio/portfolio.py` | Operational (equity, exposure, HHI, beta, stress) |
| `trader-quant` | `trader-quant/quant.py` | Operational (pairs, cointegration, EWMA vol, factors) |
| `trader-regime` | `trader-regime/regime.py` | Operational (Kaufman ER, vol regime, breadth) |
| `trader-risk` | `trader-risk/check.py` | Operational (authoritative SHA-256 pre-trade gate) |
| `trader-scanner` | `trader-scanner/scan.py` | Operational (US daily & intraday ORB scanner) |
| `trader-timemachine` | `trader-timemachine/timemachine.py` | Operational (10,000-path Monte Carlo + ORB backtest) |

---

## 2. Registered MARCUS Agents (`agents/hermes/registry.py`) — 7 Agents

`supervisor_agent`, `research_agent`, `strategy_agent`, `validation_agent`, `risk_agent`, `execution_monitoring_agent`, `performance_audit_agent` — all `AVAILABLE` locally without Hermes.

---

## 3. Built-in Python Quantitative Skills (`agents/hermes/skills/builtins.py`) — 16 Skills

- **15 `EXECUTABLE`:** `market-regime-analysis`, `technical-analysis`, `volatility-analysis`, `pairs-trading`, `momentum-research`, `mean-reversion`, `backtest-analysis`, `walk-forward-validation`, `monte-carlo-validation`, `portfolio-optimization`, `portfolio-risk-analysis`, `drawdown-analysis`, `execution-quality-analysis`, `market-scanning`, `trade-journal-analysis`.
- **1 `UNAVAILABLE`:** `statistical-arbitrage` (no standalone stat-arb portfolio engine).

---

## 4. External Model & MCP Integrations

- **Codex CLI / Hermes CLI:** Probed truthfully via `integrations.probe_codex_status()` and `integrations.probe_hermes_status()`. Optional; local deterministic workflows operate without them.
- **MCP Servers:** None connected in offline environment (`NONE_CONFIGURED`).
