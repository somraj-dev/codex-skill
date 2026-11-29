---
name: trader-nse-scanner
description: >-
  NSE India five-minute Opening Range Breakout paper scanner. Analyses
  NSE-listed symbols using Yahoo Finance intraday candles, validates market
  sessions and NSE 2026 holidays (IST), checks breakout and 1.5x volume
  conditions, and records each paper buy candidate once per symbol per trading
  date. Use when the user asks to scan NSE stocks, Indian market ORB setups, or
  NSE intraday breakout candidates.
metadata:
  author: somraj-dev
  version: "2.0.0"
  upstream: "Jakeschincariol/day-trader-skill"
---

# trader-nse-scanner

Scans Indian National Stock Exchange (NSE) equities for five-minute
Opening Range Breakout (ORB) paper-trading candidates. It is separate from
`$trader-scanner`, which handles US-listed equities.

## Script & Relative Paths

- Script path from repository root: `trader-nse-scanner/nse_orb.py`
- Script path relative to this `SKILL.md`: `../../../trader-nse-scanner/nse_orb.py`

```powershell
python trader-nse-scanner/nse_orb.py --help
python trader-nse-scanner/nse_orb.py
python trader-nse-scanner/nse_orb.py --symbols RELIANCE.NS,TCS.NS,INFY.NS
python trader-nse-scanner/nse_market.py
```

## Market Rules & Modules

- **Exchange & Timezone:** National Stock Exchange of India (NSE), `Asia/Kolkata` (IST)
- **Regular Session:** `09:15` to `15:30` IST
- **Opening Range:** First three completed 5-minute candles (`09:15`, `09:20`, `09:25` IST)
- **Confirmation:** Completed 5-minute candle closing above opening-range high with >= `1.5x` prior post-OR average volume (minimum 3 prior candles), and candle age <= 15 minutes.
- **Modules:** `nse_orb.py` (scanner), `nse_holidays.py` (2026 NSE holidays), `nse_market.py` (IST clock), `nse_signal_store.py` (once-per-day dedup in `nse_signal_history.json`).

## Error Handling

- Skips fetching on weekends, NSE 2026 holidays, pre-market (< `09:15` IST), during opening range (< `09:30` IST), or after close (>= `15:30` IST).
- Rejects stale (> 15m), incomplete, duplicate, future, or invalid OHLC candles cleanly.

## Safety

- Education and tooling, not financial advice. A paper buy candidate is a rules match, not a recommendation.
- Paper trading only; this skill never places live or broker orders.
- Yahoo Finance endpoints are free, unofficial, and can lag.
