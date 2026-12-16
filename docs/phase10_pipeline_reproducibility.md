# MARCUS Phase 10 — Pipeline Reproducibility & Stage 4 Metric Audit

## Stage 4 Metric Audit Findings
- `trader-backtest/backtest.py` initializes `peak = init_cap` for drawdown, computes `gross_win / gross_loss` (`None` when `gross_loss == 0`) for profit factor, and uses `ann_f` consistently for Sharpe/Sortino.
- Minimal Stage 5 fix applied in `strategy_evaluation.py` (`win_rate` fallback to `win_rate_pct`) so `backtest.py` win-rate metrics propagate cleanly.

## Reproducibility
Every pipeline run preserves `pipeline_version`, `strategy_id`, `candidate.version`, `params`, `dataset_identity` SHA-256, `provider`, `freshness`, `related_event_ids`, `experiment_id`, and `report_paths`.
