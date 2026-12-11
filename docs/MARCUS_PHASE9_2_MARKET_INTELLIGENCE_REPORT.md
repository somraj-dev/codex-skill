# MARCUS Phase 9.2 — Market Intelligence Report

## Modules
- `agents/hermes/event_detector.py`: Detects `UNUSUAL_VOLUME`, `PRICE_ANOMALY`, `LARGE_GAP`, `VOLATILITY_EXPANSION`, `VOLATILITY_CONTRACTION`, and `CORRELATION_SHIFT` from actual OHLCV bars.
- `agents/hermes/alert_manager.py`: Persists alerts (`trader/state/market_alerts.json`) and configurable thresholds (`trader/state/monitor_config.json`).
- `agents/hermes/market_monitor.py`: Controlled polling monitor (`mode: POLLING_DELAYED`, `trading_enabled: false`). Never claims real-time streaming over delayed feeds.
- `agents/hermes/market_intelligence.py`: Unified `MarketIntelligenceService`.

## Commands
`/monitor`, `/monitor start`, `/monitor stop`, `/alerts`, `/alerts recent`, `/alerts configure`.
