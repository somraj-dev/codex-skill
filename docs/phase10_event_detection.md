# MARCUS Phase 10 — Event Detection & Confidence

## Event Categories
- `PRICE`: `PRICE_ANOMALY`, `LARGE_GAP`, `BREAKOUT`, `BREAKDOWN`
- `VOLUME`: `UNUSUAL_VOLUME`
- `VOLATILITY`: `VOLATILITY_EXPANSION`, `VOLATILITY_CONTRACTION`
- `MARKET`: `CORRELATION_SHIFT`
- `DATA_QUALITY`: `PROVIDER_DISCONNECTED`, `INVALID_OHLCV_DATASET`, `STALE_MARKET_DATA`, `INSUFFICIENT_HISTORY`, `DATA_QUALITY_DEGRADED`

## Severity vs. Confidence Separation
- **Severity:** `INFO`, `LOW`, `MEDIUM`, `HIGH`, `CRITICAL` (magnitude of market move or data disruption).
- **Confidence (`compute_confidence`):** `LOW`, `MEDIUM`, `HIGH` (based on dataset `validation_status`, `freshness_status`, `bar_count`, and multi-observation support). `INVALID` and `STALE` datasets never emit normal market signals.
