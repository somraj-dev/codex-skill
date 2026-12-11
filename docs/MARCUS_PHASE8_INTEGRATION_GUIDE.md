# MARCUS PHASE 8 — INTEGRATION & USER GUIDE

## 1. Conversational & Research Usage
- `/ask hello` -> natural greeting without trading-intent errors.
- `/ask What is statistical arbitrage?` -> `LOCAL_KNOWLEDGE_FALLBACK` explanation (clearly discloses when no external LLM is connected).
- `Find opportunities in the Indian equity market.` -> routes to `MARKET_SCANNER` (`NSE`).
- `Research momentum strategies for NSE equities...` -> routes to `orchestrator.strategy_research` (`research_agent`, `strategy_agent`, `validation_agent`, `risk_agent`).

## 2. Skills, Agents & Tools
- `/skills list` / `/skills status` / `/skills validate <name>` / `/skills run <name>`
- `/agents list` / `/agents status` / `/agents tasks`
- `/tools` / `/tools search <q>` / `/tools info <name>` / `/mcp status`

## 3. Safety Invariants (`agents/hermes/permissions.yaml`)
`live_trading: false`, `autonomous_order_execution: false`, `modify_risk_limits: false`, `require_explicit_user_yes: true`, `require_sha256_risk_pass: true`.
