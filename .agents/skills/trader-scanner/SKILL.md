---
name: trader-scanner
description: >-
  Scans US-listed stocks for day-trading setups including pre-market daily
  setups (20-day closing-high breakout, bull flag, 20-day MA reclaim, oversold,
  oversold bounce) and intraday opening-range breakouts (ORB) on 5-minute bars.
  Builds the US common stock/ADR universe from Nasdaq Trader and writes
  trader/watchlist.json for downstream skills. Use when the user asks to scan
  the market, find setups, check opening-range breakouts, find bull flags or
  oversold stocks, run a pre-market scan, or build a watchlist.
metadata:
  author: somraj-dev
  version: "2.0.0"
  upstream: "Jakeschincariol/day-trader-skill"
---

# trader-scanner

The Chart Scanner is the first stage of a day-trading workflow. It screens public
Nasdaq Trader symbol lists and free Yahoo Finance bar data to surface stocks
matching technical rules. A scan hit means a chart matched a rule, never that a
stock is a buy or a profitable trade.

## Script & Relative Paths

- Script path from repository root: `trader-scanner/scan.py`
- Script path relative to this `SKILL.md`: `../../../trader-scanner/scan.py`

Run commands from the repository root in Windows PowerShell (or POSIX shell):

```powershell
python trader-scanner/scan.py universe                       # -> trader/universe.txt
python trader-scanner/scan.py daily                          # pre-market scan -> trader/watchlist.json
python trader-scanner/scan.py daily --symbols TSLA,NVDA,AMD  # specific tickers, or --watchlist FILE, --limit 200
python trader-scanner/scan.py orb                            # intraday after 9:50 AM ET -> trader/watchlist.json
python trader-scanner/scan.py orb --at 10:15                 # cut clock at 10:15 AM ET
python trader-scanner/scan.py orb --watchlist trader/watchlist.json --json
```

Common flags:
- `--min-price 5` (default) and `--min-volume` (daily `1000000`, orb `0`)
- `--or-minutes 15` (opening range window), `--max-confirm 200` (ORB stage 2 cap; `0` checks all)
- `--now "2026-10-19 10:15"` (New York time) to pin the clock
- `--offline PATH` (saved Yahoo `.json` / `.json.gz` or directory) for offline replay/testing
- `--no-write`, `--show N`, `--json`

## Inputs and Outputs

| Artifact | Role |
| --- | --- |
| `trader/universe.txt` | Written by `universe`: `SYMBOL\|Name` lines read by `daily` and `orb`. |
| `trader/watchlist.json` | Written by `daily` and `orb`: `mode`, `as_of`, `universe`, `scanned`, `failed`, `hits[]`. Read by `$trader-news` and `$trader-entry`. |
| `trader/config.json` | Optional read by `orb`: `no_entries_after` (default `15:30` ET). |

## Setup Rules

### Daily Scan (Pre-Market / Post-Close)
Computed from Yahoo daily closes:
- `breakout_20d`: last close above all 20 prior daily closes.
- `bull_flag`: up > 10% over the 10 sessions before the last 5, then last 5 closes within a 5% range.
- `reclaim_ma20`: prior close below 20-day SMA, last close above it.
- `oversold`: Wilder RSI(14) < 30.
- `oversold_bounce`: RSI(14) < 30 yesterday and closed higher today.

### Opening-Range Breakout (Intraday)
- Opening range covers the first `--or-minutes` (15m: 9:30, 9:35, 9:40 5-minute bars).
- Stage 1 filters via Yahoo spark closes; Stage 2 confirms real highs/lows via Yahoo v8 chart JSON.
- A hit occurs on the first **completed** 5-minute bar closing above the range high.

## Execution Workflow

1. Refresh `universe` weekly (`python trader-scanner/scan.py universe`) if `trader/universe.txt` is missing or stale.
2. Pre-market: run `daily`. Report counts (fetched, liquid, scanned, hits) and top matches by setup.
3. Intraday after 9:50 AM ET: run `orb`. Report usable charts, hit count, hit times, and note that later hits are closer to current price.
4. Let the user pick a ticker, then hand off to `$trader-news` (catalysts/8-Ks) and `$trader-entry` (bar-by-bar trigger). Never choose a ticker on the user's behalf.

## Error Handling

- **Exit code `0`**: Scan completed with hits.
- **Exit code `1`**: Found zero hits, market closed/before 9:50 AM ET/after `no_entries_after`, or network/input error (prints a single plain diagnostic line).
- **Partial results / rate limits**: Yahoo endpoints (`query2` with `query1` fallback and 5s backoff on HTTP 429) are free and unofficial. Always disclose partial counts (e.g., `"Fetched X of Y charts"` or `PARTIAL` when `--max-confirm` skips candidates). Never claim a partial scan covered the whole market.
- **Stale hits**: A scan hit is stale as soon as price moves; re-run before acting.

## Rules & What It Never Does

- Say "matched a rule", never "a buy", "a winner", or "a good trade".
- Never print projected P&L, returns, or profit claims.
- Never place, size, or check an order, never pick stocks for the user, never describe Yahoo bars as live/tick-by-tick, and never promise a setup works.

## Safety

- Education and tooling, not financial advice. A PASS or hit is a rules check, not a recommendation.
- Paper trading by default (`"paper": true`). Going live is strictly the user's decision in their own `trader/config.json`.
- Nothing in this repository places an order except `$trader-broker`, and only when `$trader-risk` passed that exact order today, the user gave an explicit `"yes"` for that single order, and Codex CLI approval is confirmed.
- No options, margin, short selling, or leverage unless explicitly configured and confirmed by the user.
- Broker credentials live in environment variables or local secure config, never in chat or committed files.
