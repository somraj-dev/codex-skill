# MARCUS Phase 10 — Backtest Evaluation & Metrics

`strategy_evaluation.py` reuses `trader-backtest/backtest.py` outputs and computes:
- **Return:** Total return %, CAGR %, benchmark buy-and-hold %, win rate, profit factor.
- **Risk:** Sharpe ratio, Sortino ratio, Calmar ratio, annualized volatility (`periods_per_year=252`), downside deviation, max drawdown %.
- **Trade & Capital:** Total/winning/losing trades, avg win/loss, largest win/loss, max consecutive losses, initial/final/peak capital.
- Safely handles zero-trade and zero-volatility runs (`None` instead of misleading ratios or division-by-zero).
