# MARCUS PHASE 6A — STAGE 3 INTENT INVENTORY

| Category | Intents | Primary Backend / Skill / Command |
|---|---|---|
| A. Market Intelligence | `MARKET_OVERVIEW`, `ASSET_QUOTE`, `ASSET_ANALYSIS`, `MARKET_REGIME`, `MARKET_SCANNER`, `SECTOR_ANALYSIS`, `VOLATILITY_ANALYSIS`, `CORRELATION_ANALYSIS`, `MARKET_BREADTH`, `MARKET_NEWS` | `trader-data`, `trader-scanner`, `trader-nse-scanner`, `trader-news`, `phase4_regime`, `trader-quant` (`market-regime-analysis`, `technical-analysis`, `volatility-analysis`, `market-scanning`) |
| B. Quantitative Research | `STRATEGY_RESEARCH`, `STRATEGY_CREATION`, `STRATEGY_REVIEW`, `BACKTEST`, `WALK_FORWARD`, `MONTE_CARLO`, `BOOTSTRAP`, `FACTOR_ANALYSIS`, `ALPHA_RESEARCH`, `STATISTICAL_ANALYSIS` | `runtime.py`, `phase3_loop.py`, `trader-backtest`, `phase3_validation`, `phase4_bootstrap`, `trader-quant` (`alpha-research` / `statistical-arbitrage` -> `UNAVAILABLE`) |
| C. Portfolio Intelligence | `PORTFOLIO_ANALYSIS`, `PORTFOLIO_ALLOCATION`, `PORTFOLIO_OPTIMIZATION`, `EXPOSURE_ANALYSIS`, `DRAWDOWN_ANALYSIS`, `PERFORMANCE_ATTRIBUTION`, `CORRELATION_RISK` | `intelligence.build_portfolio_view`, `phase4_portfolio_research`, `phase4_risk`, `phase4_regime` |
| D. Risk Intelligence | `RISK_ANALYSIS`, `POSITION_RISK`, `PORTFOLIO_RISK`, `RISK_VALIDATION`, `SCENARIO_ANALYSIS` | `phase4_risk`, `intelligence.build_risk_report`, `trader-risk/check.py` |
| E. Paper Trading | `PAPER_ACCOUNT_STATUS`, `PAPER_ORDER_STATUS`, `PAPER_POSITION_STATUS`, `PAPER_ORDER_SUBMISSION`, `PAPER_ORDER_CANCELLATION`, `PAPER_PNL`, `PAPER_RECONCILIATION` | `paper_sim.py` (read-only status/reconciliation; submission/cancellation require explicit confirmation & SHA-256 `PASS`) |
| F. System Operations | `SYSTEM_STATUS`, `SYSTEM_DIAGNOSTICS`, `SKILL_DISCOVERY`, `AGENT_DISCOVERY`, `SESSION_MANAGEMENT`, `HELP_REQUEST` | `session.probe_system_health`, `stage2_handlers`, `cli/help_system.py`, `cli/session_manager.py` |
| G. General & Safety | `TRADING_EDUCATION`, `QUANT_EDUCATION`, `EXPLANATION`, `GENERAL_QUERY`, `CLARIFICATION_REQUIRED`, `UNSUPPORTED_REQUEST` | Safe educational / explanation / clarification / refusal responses |
