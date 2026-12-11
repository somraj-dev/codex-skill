# MARCUS Phase 9.2 — Strategy Discovery Report

## Modules
- `agents/hermes/strategy_registry.py`: Stores hypotheses, validated strategies, rejected strategies, and reproducible experiments (`trader/state/phase9_2_strategies.json`).
- `agents/hermes/strategy_experiment.py`: Runs actual `trader-backtest/backtest.py`, `phase3_validation.py` walk-forward, and `phase4_regime.py` with explicit IS/OOS splits and commission/slippage assumptions.
- `agents/hermes/strategy_evaluation.py`: Computes Sortino ratio, buy-and-hold benchmark comparison, OOS trade-count/Sharpe/drawdown gates, and overfitting warnings.
- `agents/hermes/strategy_discovery.py`: Explores `CANDIDATE_GRID` across symbols and persists results to both `StrategyRegistry` and `ResearchMemoryStore`.

## Safeguards
- Rejects datasets with `< 40` bars (`Insufficient bars`).
- Never labels a strategy `VALIDATED` from in-sample performance alone.
