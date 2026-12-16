# MARCUS Phase 10 — Data Validation & Freshness

## OHLCV Validation (`validate_ohlcv_dataset`)
- Validates non-null finite numeric OHLC values, positive prices, non-negative volume, `high >= max(open, close, low)`, `low <= min(open, close, high)`, duplicate timestamps, out-of-order timestamps, missing intraday intervals, and date ranges.
- **Outlier Policy:** Suspicious single-bar price jumps (`>= outlier_pct`, default `50%`) are **preserved** in `clean_bars` (never silently deleted or altered) and recorded in `outliers` + `warnings`, marking the dataset `DEGRADED`.
- **States:** `VALID`, `VALID_WITH_WARNINGS`, `DEGRADED`, `INVALID`, `INSUFFICIENT_DATA`.

## Session-Aware Freshness (`evaluate_data_freshness`)
- Distinguishes `LIVE`, `DELAYED`, `HISTORICAL`, `CACHED`, `STALE`, `UNKNOWN`.
- Accounts for NSE/BSE (IST 09:15–15:30) and US (ET 09:30–16:00) market hours, weekends, and configurable holidays so closed-market periods are not falsely marked stale.
