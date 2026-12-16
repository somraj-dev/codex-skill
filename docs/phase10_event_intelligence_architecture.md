# MARCUS Phase 10 — Event Intelligence Architecture (Stage 3)

## Pipeline
`MARKET DATA (Stage 2) -> EVENT DETECTION -> EVIDENCE VALIDATION -> EVENT CLASSIFICATION -> DEDUPLICATION -> ALERT POLICY -> PERSISTENT ALERT -> TERMINAL NOTIFICATION -> EVENT RESOLUTION`

## Modules Extended
- `agents/hermes/event_detector.py`: Unified event schema (`10.3.0`), `compute_confidence`, `build_event_record`, `detect_bar_events`, `evaluate_market_data_response`, `detect_cross_asset_events`.
- `agents/hermes/alert_manager.py`: Persistent event store (`market_events.json`) + alert store (`market_alerts.json`), deterministic deduplication, severity-aware cooldowns & escalation, lifecycle transitions.
- `agents/hermes/market_monitor.py`: Target management (`add_target`/`remove_target`), `pause`/`resume`, `_eval_lock` overlap guard, Stage 2 `fetch_market_data` consumption, Stage 1 cancellation.
- `agents/hermes/marcus.py`, `cli/phase9_2_handlers.py`, `research_orchestrator.py`, `research_reporter.py`.
