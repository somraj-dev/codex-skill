# trader-data — Unified Market Data Layer (US & NSE India)

Zero-dependency Python 3.8+ market data abstraction and shared versioned data contracts for **US (`America/New_York`)** and **Indian NSE (`Asia/Kolkata`)** markets.

## Files
- `contracts.py`: Shared versioned (`1.0.0`) JSON contract builders (`ohlcv_series`, `data_quality_report`, `quant_signal`, `strategy_config`, `backtest_result`, `portfolio_snapshot`, `journal_entry`, `regime_state`), symbol normalization, and DST-aware ET / IST timezone conversion.
- `schemas/`: JSON Schema definitions for `ohlcv_series` and `data_quality_report`.
- `data.py`: Provider abstraction (`yahoo`, `stooq`, `alpaca`, `tradingview` fallback, `offline`), deduplication, missing-candle detection, freshness validation, and corporate-action adjustment.
- `config.example.json`: Default provider order, freshness limits, and overview watchlists.

## CLI Examples (PowerShell)

```powershell
# Overview across US & NSE
python trader-data/data.py overview --market all

# Fetch NSE stock with auto .NS suffix & IST normalization
python trader-data/data.py fetch RELIANCE --market nse --interval 5m --range 5d --write --json

# Fetch US stock with corporate-action adjustment
python trader-data/data.py fetch AAPL --market us --interval 1d --range 1y --adjusted --json

# Data-quality audit
python trader-data/data.py quality AAPL --market us --interval 5m --json
```
