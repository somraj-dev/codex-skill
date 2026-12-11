# MARCUS PHASE 6A — STAGE 3 QUERY ROUTING REPORT

- **Modules:** `agents/hermes/cli/intent_classifier.py`, `agents/hermes/cli/query_router.py`, `agents/hermes/cli/session_manager.py`

## 1. Intent Classification Coverage

Supports structured classification across all 7 categories (A–G):
- **Market Intelligence:** `MARKET_OVERVIEW`, `ASSET_QUOTE`, `ASSET_ANALYSIS`, `MARKET_REGIME`, `MARKET_SCANNER`, `SECTOR_ANALYSIS`, `VOLATILITY_ANALYSIS`, `CORRELATION_ANALYSIS`, `MARKET_BREADTH`, `MARKET_NEWS`
- **Quantitative Research:** `STRATEGY_RESEARCH`, `STRATEGY_CREATION`, `STRATEGY_REVIEW`, `BACKTEST`, `WALK_FORWARD`, `MONTE_CARLO`, `BOOTSTRAP`, `FACTOR_ANALYSIS`, `ALPHA_RESEARCH`, `STATISTICAL_ANALYSIS`
- **Portfolio & Risk:** `PORTFOLIO_ANALYSIS`, `PORTFOLIO_OPTIMIZATION`, `DRAWDOWN_ANALYSIS`, `PERFORMANCE_ATTRIBUTION`, `PORTFOLIO_RISK`, `RISK_ANALYSIS`
- **Paper Trading:** `PAPER_ACCOUNT_STATUS`, `PAPER_ORDER_STATUS`, `PAPER_POSITION_STATUS`, `PAPER_ORDER_SUBMISSION`, `PAPER_ORDER_CANCELLATION`, `PAPER_PNL`, `PAPER_RECONCILIATION`
- **System & General:** `SKILL_DISCOVERY`, `AGENT_DISCOVERY`, `SYSTEM_DIAGNOSTICS`, `HELP_REQUEST`, `QUANT_EDUCATION`, `EXPLANATION`, `CLARIFICATION_REQUIRED`, `UNSUPPORTED_REQUEST`

## 2. Plan vs Execution Mode & Provenance

- `mode="PLAN"` (or `/plan <objective>` or unapproved state-changing intents) returns an 8-part execution plan (`PLAN_ONLY`) without modifying state.
- `mode="EXECUTION"` executes read-only analytical/inspection workflows and attaches explicit data provenance (`SYNTHETIC_FIXTURE`, `OFFLINE_FILE`, or `UNAVAILABLE`). Missing symbols return `CLARIFICATION_REQUIRED`; unavailable skills (`statistical-arbitrage`) return `UNAVAILABLE`.
