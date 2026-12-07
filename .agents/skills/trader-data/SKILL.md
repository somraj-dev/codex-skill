---
name: trader-data
description: >-
  Unified market data abstraction for US equities and Indian NSE equities/indices
  supporting Yahoo Finance, Stooq, optional Alpaca Data API (via env vars),
  TradingView capability fallback, and offline fixtures. Normalizes UTC and market
  timestamps (America/New_York and Asia/Kolkata), validates freshness, detects
  missing or duplicate candles, applies corporate-action adjustments when
  supported, and produces versioned ohlcv_series and data_quality_report JSONs.
metadata:
  author: somraj-dev
  version: "1.0.0"
---

# trader-data

Unified, zero-dependency market data layer for **US (`America/New_York`)** and **NSE India (`Asia/Kolkata`)** markets. Never labels delayed public feeds as real-time and never fabricates quotes.

## Script & Relative Paths

- Script path from repository root: `trader-data/data.py`
- Script path relative to this `SKILL.md`: `../../../trader-data/data.py`

```powershell
# Market overview (maps to /market overview)
python trader-data/data.py overview --market all
python trader-data/data.py overview --market nse

# Fetch & normalize US or NSE data
python trader-data/data.py fetch AAPL --market us --interval 1d --range 1mo --adjusted --write --json
python trader-data/data.py fetch RELIANCE --market nse --interval 5m --range 5d --write --json

# Inspect data quality (missing bars, duplicates, freshness)
python trader-data/data.py quality RELIANCE.NS --market nse --interval 5m --json
```

## Capabilities & Honest Attribution

- **Yahoo Finance (`yahoo`)**: Delayed US & NSE (`*.NS`, `^NSEI`, `^NSEBANK`) intraday/daily OHLCV + splits/dividends (`data_class: "delayed"`).
- **Stooq (`stooq`)**: Secondary daily CSV fallback (`data_class: "delayed"`).
- **Alpaca Data API (`alpaca`)**: Optional US-only bars using `ALPACA_API_KEY` & `ALPACA_SECRET_KEY` env vars (`data_class: "paper_api"`). Never prints credentials.
- **TradingView (`tradingview`)**: Honest fallback to `yahoo` when requested in Python CLI (TradingView MCP is Node-only).
- **Offline (`offline`)**: Deterministic fixture loader for reproducible research and testing.

## Safety & Data Integrity

- Delayed data is always labeled `"delayed"`, `"end_of_day"`, `"paper_api"`, or `"offline_fixture"`—never `"real_time"`.
- Missing candles, duplicate timestamps, invalid OHLC rows, and stale quotes are explicitly flagged in `quality`.

## Supported Markets & Timezones

- **US Equities (`--market us`):** Normalized to `America/New_York` (ET, DST-aware) and UTC. Regular session missing-candle detection covers `09:30`-`16:00` ET.
- **NSE India (`--market nse`):** Normalized to `Asia/Kolkata` (`+05:30` IST) and UTC. Automatically appends `.NS` for Indian equities (while preserving `^NSEI`, `^NSEBANK`). Regular session missing-candle detection covers `09:15`-`15:30` IST.

## Output Contracts

- `ohlcv_series` (`trader-data/schemas/ohlcv_series.schema.json`): Versioned (`1.0.0`) normalized bars, provider attribution, `data_class`, corporate actions (`splits`, `dividends`), and fallback chain.
- `data_quality_report` (`trader-data/schemas/data_quality_report.schema.json`): Counts of raw/clean bars, duplicate timestamps removed, invalid OHLC bars dropped, missing intervals, and freshness status.

## Error Handling

- **Exit code `0`**: Data fetched and normalized successfully.
- **Exit code `1`**: All providers failed or zero valid bars remained.
