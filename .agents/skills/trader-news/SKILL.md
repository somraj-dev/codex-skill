---
name: trader-news
description: >-
  Monitors breaking news and SEC EDGAR 8-K filings for watched tickers, showing
  only new items since the last check in New York time alongside each stock's
  percent move from yesterday's close. Tags items (earnings, analyst, deal,
  halt, regulatory, macro, legal, capital, people, risk) and flags material
  8-K items. Use when the user asks for news on a ticker, why a stock is moving,
  watchlist news, pre-market briefing, or SEC 8-K checks after $trader-scanner.
metadata:
  author: somraj-dev
  version: "2.0.0"
  upstream: "Jakeschincariol/day-trader-skill"
---

# trader-news

Before acting on a chart setup, check for scheduled earnings, trading halts,
offerings, lawsuits, or SEC filings that can gap a stock past any stop. This
skill pulls Yahoo Finance headline RSS, Yahoo quote moves vs. prior close, and
SEC EDGAR Atom feeds, deduplicating items across runs.

## Script & Relative Paths

- Script path from repository root: `trader-news/news.py`
- Script path relative to this `SKILL.md`: `../../../trader-news/news.py`

```powershell
python trader-news/news.py                             # watchlist + plan + portfolio tickers
python trader-news/news.py --tickers TSLA NVDA --hours 12
python trader-news/news.py --no-sec --json
python trader-news/news.py --tickers TSLA --all --hours 72
```

SEC EDGAR requires a User-Agent (`"Your Name you@example.com"`). Set it via
`SEC_USER_AGENT` in Windows PowerShell (`$env:SEC_USER_AGENT="Your Name you@example.com"`),
`"sec_user_agent"` in `trader/config.json`, or `--user-agent`. Without it, SEC
filings are skipped with a notice.

## Inputs and Outputs

| Artifact / Feed | Role |
| --- | --- |
| `--tickers` or `trader/watchlist.json` | Target tickers (from `$trader-scanner`). |
| `trader/plan.json` | Active trade plan ticker (from `$trader-exit`). |
| `trader/portfolio.json` | Held positions (from `$trader-broker`). |
| Yahoo RSS & Chart JSON | Unofficial free feeds; quotes can lag. |
| SEC EDGAR Atom feed | Default `8-K` (`--forms 8-K,10-Q` for more). |
| `trader/state/news.json` | Persists seen items (30 days) and ticker CIK cache. |

## Execution Workflow

1. Run `python trader-news/news.py` (use `--dry-run` to inspect without updating state, `--all` to show previously seen items, `--json` for structured data).
2. Inspect `!`-marked SEC 8-K items first (2.02 earnings, 5.02 officer change, 2.06 impairment, 3.01 delisting, 4.02 non-reliance, 1.03 bankruptcy, 1.05 cyber incident), plus items tagged `earnings`, `halt`, `legal`, `regulatory`, or `risk`, and any `MOVING` ticker (>= 3% move, configurable with `--move-pct`).
3. Summarize per ticker: what occurred, source and link, price move vs. prior close, and impact on the setup (e.g., upcoming earnings gap risk).
4. Hand off clean candidates to `$trader-entry` before `$trader-exit`.

## Error Handling

- **Exit code `0`**: New items or price moves reported.
- **Exit code `1`**: Nothing new since last check, no tickers found, or network/input error.
- **Missing SEC User-Agent**: Script skips SEC feeds with a warning note instead of crashing; prompt the user to set `SEC_USER_AGENT` or `trader/config.json`.
- **Paywalled links**: Never summarize a story you could not read; state clearly that the link is paywalled.

## Rules & What It Never Does

- Headlines are leads, not facts. Filings override headlines if they conflict.
- Never invent or embellish a story, quote, or number; report empty tickers plainly.
- Never predict price direction from news, never trade on news, and never exceed SEC's 10 req/sec limit.

## Safety

- Education and tooling, not financial advice. This skill only reads and reports public data.
- Paper trading by default (`"paper": true`).
- Nothing places an order except `$trader-broker` after `$trader-risk` passes that exact order and the user gives an explicit `"yes"`.
