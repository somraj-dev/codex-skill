# MARCUS Phase 9.2 — Multi-Agent Research Report

## Specialist Agents (`agents/hermes/research_orchestrator.py`)
1. `market_intelligence_agent`
2. `fundamental_research_agent`
3. `technical_research_agent`
4. `quantitative_research_agent`
5. `statistical_arbitrage_agent`
6. `risk_intelligence_agent`
7. `portfolio_analyst_agent`
8. `strategy_critic_agent`
9. `research_synthesis_agent`

## Orchestration & Reliability
- **DAG Stages:** Stage 1 (5 independent agents via `ThreadPoolExecutor`) -> Stage 2 (Risk + Portfolio) -> Stage 3 (Strategy Critic) -> Stage 4 (Research Synthesis).
- **Timeouts & Failure Handling:** Each agent executes with `ThreadPoolExecutor` timeout enforcement; failures/timeouts are recorded as `FAILED` / `TIMED_OUT` with `INSUFFICIENT DATA` without crashing synthesis.
- **Contradiction Detection:** `detect_contradictions()` flags `STANCE_CONFLICT` between positive (`BULLISH`/`PASS`) and negative (`BEARISH`/`REJECT`) agents and sets `requires_escalation: true`.
- **Handoffs & Persistence:** Recorded via `HermesSupervisor.record_handoff` and persisted in `ResearchMemoryStore`.
