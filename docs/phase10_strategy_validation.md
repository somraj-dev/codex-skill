# MARCUS Phase 10 — Strategy Validation Rules

`validate_strategy_candidate(candidate, bars=..., dataset_validation_status=...)` checks:
- Symbol validity
- Supported market (`us`, `nse`, `bse`) and timeframe (`1d`, `1wk`, `5m`, `15m`, `1h`)
- Exchange/market compatibility
- Parameter ranges (`lookback > 0`, `fast < slow`)
- Stage 2 `dataset_validation_status` (`INVALID` / `INSUFFICIENT_DATA` rejected)
- Minimum historical bars (`min_bars`, default `40`)
