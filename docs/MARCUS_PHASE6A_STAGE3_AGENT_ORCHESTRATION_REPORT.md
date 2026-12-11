# MARCUS PHASE 6A — STAGE 3 AGENT ORCHESTRATION REPORT

- **Module:** `agents/hermes/cli/agent_orchestrator.py`

## 1. Agent Discovery & Selection

- Queries `registry.list_agents(permissions_path=...)` in real time.
- Verifies engine file presence and `permissions.yaml` policy safety (`LOCKED` / `UNAVAILABLE` / `AVAILABLE`).
- If any required agent is unavailable or policy-locked, `run_workflow()` fails closed with `status="AGENT_UNAVAILABLE"`.

## 2. Verified Multi-Agent Workflows

- `orchestrator.asset_analysis` / `market.regime` / `market.volatility`: `research_agent` + `strategy_agent` -> `trader-data` + `phase4_regime` + `trader-quant`.
- `market.correlation`: `research_agent` + `strategy_agent` -> `trader-quant.analyze_pairs`.
- `risk.portfolio` / `risk.drawdown`: `risk_agent` + `performance_audit_agent` -> `intelligence` + `phase4_risk`.
- `paper.status` / `paper.orders` / `paper.positions` / `paper.pnl` / `paper.reconcile`: `execution_monitoring_agent` + `performance_audit_agent` -> `paper_sim` state + `intelligence`.
- `probe_external_models()`: Truthfully calls `integrations.probe_codex_status()` and `integrations.probe_hermes_status()` without fabricating connectivity.
