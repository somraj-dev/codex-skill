# MARCUS Phase 10 — Market Intelligence

`event_detector.py`, `alert_manager.py`, `market_monitor.py`, and `market_intelligence.py` detect `UNUSUAL_VOLUME`, `PRICE_ANOMALY`, `LARGE_GAP`, `VOLATILITY_EXPANSION`, `VOLATILITY_CONTRACTION`, `BREAKOUT`, `BREAKDOWN`, and `CORRELATION_SHIFT` with normalized severities (`INFO`/`LOW`/`MEDIUM`/`HIGH`/`CRITICAL`), cooldown-based deduplication, and `OPEN -> ACKNOWLEDGED -> RESOLVED` alert lifecycle. Monitoring is polling-based (`POLLING_DELAYED`) and never places trades.
