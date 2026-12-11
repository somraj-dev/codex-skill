# Marcus Phase 3 — Known Limitations & Scope Boundaries

This document records the formal methodological and architectural limitations of Marcus Phase 3. Phase 3 outputs are strictly for **controlled quantitative research and paper-candidate evaluation** under `agents/hermes/permissions.yaml` (`live_trading: false`, `autonomous_order_execution: false`, `modify_risk_limits: false`).

---

## 1. i.i.d. Trade-Sequence Bootstrap

> **Current robustness bootstrap uses i.i.d. resampling of realized trade P&Ls and does not preserve serial dependence between consecutive trades. Its output must not be represented as a complete model of temporal trading risk.**

- **Implementation:** `agents/hermes/phase3_robustness.py` (`_bootstrap_trades`) performs seeded independent and identically distributed (i.i.d.) resampling **with replacement** over realized trade `net_pnl` values.
- **Methodological impact:**
  - Consecutive trade dependencies, volatility clustering, and regime-driven winning/losing streaks are not preserved.
  - Trade clustering and serial correlation can cause i.i.d. bootstrap confidence intervals (`p5_pnl`, `positive_pct`) to understate temporal drawdown risk.
- **Interpretation:** Bootstrap metrics are labeled `estimated_bootstrap` (separate from `measured_metrics`) and serve only as a supplementary stability check, never as proof of future profitability or a complete model of temporal risk.
- **Future work:** Block bootstrap or another time-dependence-aware resampling method.

---

## 2. Single-Symbol OHLCV Backtesting

> **Current Phase 3 backtesting evaluates single-symbol OHLCV strategies. It does not establish multi-asset portfolio performance, cross-asset diversification, portfolio-level capital allocation, or portfolio-level risk.**

- **Implementation:** `agents/hermes/phase3_validation.py` delegates causal bar-by-bar simulation to `trader-backtest/backtest.py` (`run_backtest_on_bars`), which simulates one symbol's OHLCV series at a time.
- **Scope exclusions:**
  - Does not establish multi-asset portfolio performance.
  - Does not model cross-asset correlation or diversification benefits.
  - Does not perform portfolio-level capital allocation across concurrent positions.
  - Does not compute portfolio-level drawdown or integrated multi-asset portfolio risk.
- **Candidate scope:** Qualified paper candidates (`CAND-*`) are explicitly tagged `scope: "single_symbol_ohlcv"` and `mode: "PAPER_CANDIDATE_ONLY"`, and remain gated by `trader-risk/check.py` before any paper simulation.
- **Future work:** A multi-asset portfolio-level backtesting and risk framework.
