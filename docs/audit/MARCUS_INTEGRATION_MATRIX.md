# MARCUS — INTEGRATION MATRIX

## 1. End-to-End Execution Paths

| Workflow | Entrypoint | Orchestrator / Router | Downstream Engines | State / Output | Status |
|---|---|---|---|---|---|
| Terminal Shell & NL Routing | `marcus.py shell` | `nl_router.py` / `session.py` | `intelligence.py`, `bus.py`, `memory.py` | `trader/state/sessions/` | `VERIFIED` |
| Multi-Agent Objective | `marcus.py objective` | `runtime.py` | `trader-{data,quant,regime,backtest,budget,risk,portfolio}`, `paper_sim.py` | `tasks.json`, `paper_sim_*.json`, `lineage.json` | `VERIFIED` |
| Phase 3 Research Loop | `marcus.py research` | `phase3_loop.py` | `phase3_{discovery,validation,robustness,memory}`, `trader-risk/check.py` | `trader/state/phase3/*.json` | `VERIFIED` |
| Phase 4 Research CLI | `marcus.py {block-bootstrap,portfolio-research,regime-report,portfolio-risk}` | `phase4_cli.py` | `phase4_{bootstrap,portfolio_research,regime,risk}` | JSON / terminal report | `VERIFIED` |
| Paper Fill Simulation | `runtime.py` / `paper_sim.py` | `paper_sim.py` | `trader-risk/check.py` (SHA-256), `trader-journal` | `paper_sim_portfolio.json`, `paper_sim_ledger.json` | `PARTIAL` (long-only market fills; working limit orders never fill) |
| Continuous Monitor Loop | `monitor_loop.py` | `monitor_loop.py` | `bus.py`, `paper_sim.py`, `hermes_bridge.py` | `marcus_telemetry.jsonl` | `STANDALONE` (not in `marcus.py`) |

## 2. Disconnected / Unwired Components
- **Phase 4 -> Phase 2/3/5:** `runtime.py`, `phase3_loop.py`, and `paper_sim.py` do not consume `phase4_bootstrap.py`, `phase4_portfolio_research.py`, `phase4_regime.py`, or `phase4_risk.py`.
- **9 Root Engines:** `trader-scanner`, `trader-news`, `trader-entry`, `trader-exit`, `trader-timemachine`, `trader-broker`, `trader-alerts`, `trader-analyst`, `trader-pelosi` are not invoked by `runtime.py` (used via Codex skills).
