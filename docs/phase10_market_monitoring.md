# MARCUS Phase 10 — Market Monitoring

`MarketMonitor` (`agents/hermes/market_monitor.py`):
- Uses Stage 2 `ProviderRegistry.fetch_market_data()` and `evaluate_market_data_response()`.
- Supports `add_target`, `remove_target`, `pause`, `resume`, `start`, `stop`, and `status`.
- Prevents overlapping evaluation runs via non-blocking `_eval_lock`.
- Respects Stage 1 `PersistentTaskRegistry.is_cancel_requested(task_id)`.
- Never places trades (`trading_enabled: false`) and discloses `mode: POLLING_DELAYED`.
