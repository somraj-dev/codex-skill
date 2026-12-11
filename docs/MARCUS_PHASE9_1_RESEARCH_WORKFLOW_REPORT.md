# MARCUS Phase 9.1 — Research Workflow Report

- **Entry Point:** `HermesSupervisor.run_research_workflow(objective, symbols=..., strategy=...)` and `/research <objective>`.
- **Pipeline:** Objective -> Universe Selection -> Data Retrieval & Quality Validation -> Regime (`phase4_regime`) + EWMA Vol (`trader-quant`) -> Causal Backtest (`trader-backtest` with commission & slippage) -> Portfolio Risk (`phase4_risk`) -> Critic Review -> Persistent Memory (`trader/state/research_memory.json`) & Handoffs (`trader/state/handoffs.jsonl`).
- **Live NSE Run Verified (`RES-F9958465`):** `RELIANCE.NS` (+3.21%, Sharpe 1.092), `TCS.NS` (+14.35%, Sharpe 1.549), `INFY.NS` (-2.91%, Sharpe -0.28), `HDFCBANK.NS` (+1.95%, Sharpe 0.35) on 126 live Yahoo Finance daily bars.
- **Offline Deterministic E2E Verified:** `test_marcus_phase9_1_research_e2e.py` passes.
