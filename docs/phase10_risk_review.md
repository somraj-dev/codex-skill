# MARCUS Phase 10 — Deterministic Research Risk Review

`evaluate_research_risk()` (`agents/hermes/research_pipeline.py`) evaluates OOS trades, OOS Sharpe, max drawdown, consecutive losses, 3x execution-cost fragility, parameter stability, data freshness/quality, and agent contradictions to produce:
- `RESEARCH_APPROVED`
- `RESEARCH_CONDITIONAL`
- `RESEARCH_REJECTED`
- `INSUFFICIENT_EVIDENCE`

All outcomes enforce `research_only: true` and `execution_authorized: false`.
