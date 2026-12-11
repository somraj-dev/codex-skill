# MARCUS PHASE 8 — COMMAND BACKEND MATRIX

| Command | Handler | Backend Service / Engine | Status |
|---|---|---|---|
| `/help`, `/commands`, `/version`, `/theme`, `/settings` | `help_system.py`, `phase7_handlers.py` | `CommandRegistry`, `cli_settings.json` | `STATIC_PRESENTATION` / `REAL_INTEGRATION` |
| `/ask`, `/plan` | `stage3_handlers.py` | `intent_classifier.py`, `query_router.py`, `agent_orchestrator.py` | `REAL_INTEGRATION` |
| `/skills` | `stage2_handlers.py` | `skills/discovery.py` + `skills/builtins.py` | `REAL_INTEGRATION` |
| `/agents` | `stage2_handlers.py` | `registry.py`, `bus.py`, `intelligence.py` | `REAL_INTEGRATION` |
| `/tools`, `/mcp` | `phase7_handlers.py` | `cli/tool_registry.py` | `REAL_INTEGRATION` |
| `/scanner`, `/market`, `/quote`, `/chart` | `service_adapters.py`, `phase7_handlers.py` | `trader-nse-scanner/nse_market.py`, `trader-data/data.py` | `REAL_INTEGRATION` |
| `/analyze`, `/volatility`, `/correlation` | `service_adapters.py` | `phase4_regime.py`, `trader-quant/quant.py` | `REAL_INTEGRATION` |
| `/strategies`, `/strategy`, `/backtest`, `/walkforward`, `/optimizer` | `marcus.py` | `phase3_memory.py`, `phase3_validation.py`, `phase3_discovery.py`, `trader-backtest` | `REAL_INTEGRATION` |
| `/portfolio`, `/risk`, `/drawdown`, `/exposure`, `/attribution` | `marcus.py`, `phase7_handlers.py`, `service_adapters.py` | `intelligence.py`, `phase4_risk.py`, `phase4_portfolio_research.py` | `REAL_INTEGRATION` |
| `/paper`, `/orders`, `/positions`, `/fills`, `/ledger`, `/pnl`, `/reconcile`, `/cancel` | `stage3_handlers.py`, `phase7_handlers.py` | `paper_sim.py` (`paper_sim_portfolio.json`, `paper_sim_ledger.json`) | `REAL_INTEGRATION` |
| `/review`, `/critic`, `/explain` | `service_adapters.py` | `phase3_memory.py`, `intelligence.py` | `REAL_INTEGRATION` |
| `/news`, `/events` | `service_adapters.py` | `trader-news/news.py`, `trader-analyst/facts.py` (requires network/SEC UA) | `PARTIAL_INTEGRATION` |
| `/liquidity`, `/alpha` | `phase7_handlers.py` | None | `UNAVAILABLE` |
