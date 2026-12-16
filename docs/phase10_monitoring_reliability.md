# MARCUS Phase 10 — Stage 6 Operational Monitoring Reliability

**Module:** `agents/hermes/market_monitor.py` (`MarketMonitor`)  
**CLI:** `marcus monitor status | history | start | stop | pause | resume | add | remove`  
**Slash Commands:** `/monitor [status|history|start|stop|pause|resume|add|remove]`

## 1. Addressing the Stage 3 Monitoring Limitation

`MarketMonitor` now persists observable execution evidence and distinguishes five operational states:
- `configured`: `bool(targets)`
- `process_active`: `bool(self._thread and self._thread.is_alive())`
- `evaluation_executed`: `bool(last_attempted_eval_at or last_run_at)`
- `data_fetched`: `bool(last_successful_data_at)`
- `evaluation_completed`: `bool(last_successful_eval_at)`

A configured but inactive monitor explicitly reports `process_active: False` and `running: False`.

## 2. Persisted Fields & History

- `monitor_state.json`: `monitor_instance_id`, `started_at`, `stopped_at`, `heartbeat_at`, `last_attempted_eval_at`, `last_successful_eval_at`, `last_successful_data_at`, `eval_duration_ms`, `next_scheduled_eval_at`, `error_history`, and `trading_enabled: false`.
- `monitor_history.json`: Append-front bounded log (`entries`, max 200) written atomically (`tmp` + `fsync` + `os.replace`) recording `START`, `STOP`, `EVALUATION_CYCLE`, and `RECOVERED_FROM_INTERRUPTION`.
- `MarketMonitor.recover()`: Detects stale `running=True` without an active thread after process interruption, resets `running=False`, sets `recovered_at`, and records `RECOVERED_FROM_INTERRUPTION` in `monitor_history.json`.
- Overlapping evaluation cycles are prevented via non-blocking `self._eval_lock.acquire(blocking=False)`.
