---
name: trader-entry
description: >-
  Watches a setup bar by bar on free Yahoo 1-minute or 5-minute bars and
  signals entry on the first completed bar that CLOSES above the opening-range
  high or a user-specified level, with optional volume confirmation. Reports
  waiting, triggered (time and price), expired, or market closed, and writes
  trader/entry.json for $trader-exit. Long side only; never places orders. Use
  when the user asks when to get in, whether a stock broke its opening range,
  to watch a setup bar by bar, or after $trader-scanner and $trader-news.
metadata:
  author: somraj-dev
  version: "2.0.0"
  upstream: "Jakeschincariol/day-trader-skill"
---

# trader-entry

The Entry Timer turns a chart setup into one objective confirmation: the first
**completed** bar (1-minute or 5-minute) that closes above the opening-range
high or specified level. An intraday wick above the level does not trigger;
in-progress bars are dropped. Remember: day trading loses most people money,
and a clean signal does not change that.

## Script & Relative Paths

- Script path from repository root: `trader-entry/entry.py`
- Script path relative to this `SKILL.md`: `../../../trader-entry/entry.py`

```powershell
python trader-entry/entry.py check TSLA                         # 15m ORB on 5-minute bars
python trader-entry/entry.py check TSLA --write                 # save trader/entry.json
python trader-entry/entry.py check TSLA --setup level --level 371.20
python trader-entry/entry.py check TSLA --interval 1m --min-volume-x 1.5
python trader-entry/entry.py watch TSLA --until 15:30           # bar-by-bar polling until trigger
python trader-entry/entry.py watchlist                          # check every hit in trader/watchlist.json
```

Other flags: `--or-minutes N` (default `15`), `--json`, `--offline FILE` (`.json`, `.json.gz`, or directory), `--now "2026-10-19 10:15"` (New York time). With `--now` or `--offline`, `watch` replays bar by bar without sleeping.

## Inputs and Outputs

| Artifact / Feed | Role |
| --- | --- |
| `trader/watchlist.json` | Scanner hits read by `watchlist` subcommand. |
| `trader/config.json` | Optional `no_entries_before` (`09:45`) and `no_entries_after` (`15:30`) New York time. |
| Yahoo chart endpoint | `range=1d&interval=5m` (or `1m`); unofficial, free, can lag. |
| `trader/entry.json` | Written by `check --write` or triggered `watch`: symbol, setup, status, time, bar, price, level, opening range. |

## Trigger Rules

- **Opening range (`orb`):** High and low of the first 15 minutes (9:30, 9:35, 9:40 5-minute bars, or fifteen 1-minute bars).
- **Level (`level`):** User-provided breakout level (e.g., 20-day high from `$trader-scanner`).
- **Confirmation:** First completed bar after the range that closes strictly above the level (close == level does not trigger).
- **Timestamp & price:** Trigger time is the bar's **close** time (e.g., 10:10 bar closes at `10:15 AM`); price is that bar's close rounded to the cent (e.g., `$364.18`, bar 8).
- **Volume filter:** `--min-volume-x X` requires trigger bar volume >= `X` times average opening-range bar volume.
- **Time window:** No entries before `09:45` or after `15:30` (`12:30` on 1:00 PM early close).

## Execution Workflow

1. Confirm ticker from user (or run `watchlist` after `$trader-scanner`); verify `$trader-news` first.
2. Run `python trader-entry/entry.py check <SYMBOL> --write` and report status in one line (`waiting` + distance, `triggered` + time/price, or `expired`).
3. To monitor continuously, run `entry.py watch <SYMBOL> --until 15:30` in a background session (note: system sleep pauses polling).
4. On trigger, state clearly that **nothing was placed**, note if the trigger is >1 bar old (stale), and hand off to `$trader-exit` to define stop and target BEFORE sizing or placing any order.

## Error Handling

- **Exit code `0`**: Triggered (or at least one watchlist symbol triggered).
- **Exit code `1`**: Waiting, expired, market closed/before open, range forming, no data, or invalid arguments/symbol.
- **Data lag**: Explicitly remind the user that free Yahoo bars can lag and are bar-by-bar, never real-time or tick-by-tick.

## Rules & What It Never Does

- Long side only (longs only in v2; inform the user if they ask for a short).
- One trigger per setup per day; never call an entry early before bar close.
- Never places orders, sizes positions, sets stops, or invokes `$trader-broker` from a background watch.

## Safety

- Education and tooling, not financial advice. A PASS or hit is a rules check, not a recommendation.
- Paper trading by default (`"paper": true`). Going live is strictly the user's decision in their own `trader/config.json`.
- Nothing in this repository places an order except `$trader-broker`, and only when `$trader-risk` passed that exact order today, the user gave an explicit `"yes"` for that single order, and Codex CLI approval is confirmed.
- No options, margin, short selling, or leverage unless explicitly configured and confirmed by the user.
- Broker credentials live in environment variables or local secure config, never in chat.
