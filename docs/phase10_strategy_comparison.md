# MARCUS Phase 10 — Strategy Comparison & Ranking

- `StrategyRegistry.compare_experiments(id1, id2)` compares OOS Sharpe, Sortino, Calmar, return, drawdown, and trade count, and warns if `dataset_identity.sha256` or `assumptions` differ.
- `rank_strategy_candidates()` uses composite scoring (`0.45*OOS_Sharpe + 0.25*Calmar + 0.20*min(1, trades/10) - 0.02*MaxDD - 1.0*(not VALIDATED)`) and is explicitly labeled as research ranking, not a trade recommendation.
