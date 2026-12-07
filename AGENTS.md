# AGENTS.md — Somraj Codex Trading Skills

Repository instructions for OpenAI Codex CLI (`codex`).
Upstream origin: `https://github.com/Jakeschincariol/day-trader-skill` (MIT License, Copyright (c) 2026 Jake Schincariol).
Project home: `https://github.com/somraj-dev/codex-skill`.

---

## 1. Project Architecture

This repository is a Codex CLI-native quantitative day-trading research, planning, risk-management, and paper-first order-ticket system built on **11 modular skills** and **zero-dependency Python 3.8+ standard-library tools**:

- **Skill definitions (`.agents/skills/<skill-name>/`):**
  Each skill directory contains `SKILL.md` (YAML frontmatter + Codex instructions) and `agents/openai.yaml` (UI metadata and invocation policy).
- **Executable Python engines (`trader-<name>/`):**
  Standalone standard-library Python scripts and example configuration templates (`config.example.json`, `targets.example.json`, `alerts.example.json`, `metrics.example.json`).
- **Runtime state workspace (`trader/` — gitignored):**
  All intermediate and state files live under `trader/` in the working directory:
  - `trader/universe.txt`, `trader/watchlist.json`
  - `trader/entry.json`, `trader/plan.json`, `trader/timemachine.json`
  - `trader/config.json`, `trader/orders.json`, `trader/prices.json`, `trader/portfolio.json`
  - `trader/alerts.json`, `trader/metrics.json`
  - `trader/state/{news,alerts,risk,broker,pelosi}.json`, `trader/state/ptr-pdfs/`
- **Configuration & MCP:**
  - `.codex/config.toml`: Project-scoped Codex sandbox and approval policy.
  - `trader-broker/codex_mcp_example.toml`: Codex MCP template for Alpaca & IBKR.
- **Verification (`tests/`):**
  Offline `unittest` suite using real market/SEC/House Clerk fixtures (`tests/fixtures/`).

---

## 2. Skill Discovery & Invocation

Codex CLI discovers project skills automatically from `.agents/skills/*/SKILL.md`.

| Skill | Script | Purpose |
| --- | --- | --- |
| `$trader-scanner` | `trader-scanner/scan.py` | Universe build, daily pre-market scan, intraday ORB scan |
| `$trader-news` | `trader-news/news.py` | Yahoo RSS headlines, daily move %, SEC EDGAR 8-K monitor |
| `$trader-entry` | `trader-entry/entry.py` | Bar-by-bar 1m/5m completed-close entry confirmation |
| `$trader-exit` | `trader-exit/exit.py` | Pre-entry stop-loss, R-multiple target, and `flat_by` planner |
| `$trader-timemachine` | `trader-timemachine/timemachine.py` | 10,000-path Monte Carlo + historical ORB backtest + fan chart |
| `$trader-budget` | `trader-budget/size.py` | Loss/cap/order/cash position sizing + bracket order builder |
| `$trader-risk` | `trader-risk/check.py` | Pre-trade risk gate (`PASS`/`BLOCK` + SHA-256 order fingerprint) |
| `$trader-broker` | `trader-broker/ticket.py` | Ticket display, explicit `"yes"` approval, flatten, fill/order log |
| `$trader-alerts` | `trader-alerts/alerts.py` | NYSE 2026-2027 clock, delayed quotes, one-shot price/time alerts |
| `$trader-analyst` | `trader-analyst/facts.py` | SEC EDGAR XBRL quarterly financials and Item 2.02 8-K summary |
| `$trader-pelosi` | `trader-pelosi/ptr.py` | House Clerk STOCK Act PTR disclosure tracker and PDF parser |
| `$trader-nse-scanner` | `trader-nse-scanner/nse_orb.py` | NSE India 5-minute ORB paper scanner (IST, 2026 NSE holidays) |
| `$trader-data` | `trader-data/data.py` | Unified US & NSE market data abstraction and data-quality reports |
| `$trader-quant` | `trader-quant/quant.py` | Pairs, cointegration, correlation, z-scores, volatility, and factor beta |
| `$trader-backtest` | `trader-backtest/backtest.py` | Causal event-driven backtester with walk-forward and sensitivity |
| `$trader-portfolio` | `trader-portfolio/portfolio.py` | Portfolio exposure, P&L, drawdown, beta, and stress scenarios |
| `$trader-journal` | `trader-journal/journal.py` | Persistent trade journal, expectancy, average R, and profit factor |
| `$trader-regime` | `trader-regime/regime.py` | Advisory US & NSE market regime classification |

---

## 3. Executing Python Scripts (Windows & Cross-Platform)

- Run scripts from the repository root using `python` (Windows PowerShell) or `python3` (macOS/Linux):
  ```powershell
  python trader-scanner/scan.py daily --symbols TSLA,NVDA,AMD
  ```
- All scripts support `--help` and most support `--json`, `--now "YYYY-MM-DD HH:MM"` (New York time), and `--offline PATH` for deterministic offline execution.
- Always check exit codes (`0` = triggered/passed/hits found; `1` = waiting/blocked/nothing new/refused/error).
- Never bypass Python scripts by inventing prices, risk math, or order JSON manually.

---

## 4. Inter-Skill Workflow Pipeline

Skills communicate through files in `trader/`:

```text
$trader-scanner (trader/watchlist.json)
   -> $trader-news (catalysts, 8-Ks, move %)
   -> $trader-entry (trader/entry.json)
   -> $trader-exit (trader/plan.json)
   -> $trader-timemachine (trader/timemachine.json)
   -> $trader-budget (trader/orders.json)
   -> $trader-risk (trader/state/risk.json: PASS/BLOCK + fingerprint)
   -> $trader-broker (ticket.py show -> explicit "yes" -> MCP tool -> result)
   -> $trader-alerts (stop, target, flat-by monitoring via trader/alerts.json)
```

Independent research skills (`$trader-analyst`, `$trader-pelosi`) can run standalone or feed ticker candidates into `$trader-scanner` / `$trader-news`.

---

## 5. Market Data Sources & Constraints

- **Yahoo Finance (`query2` / `query1`, RSS):** Free, unofficial, delayed. Never describe Yahoo quotes or 1m/5m bars as real-time or tick-by-tick. Disclose partial scan results honestly.
- **Nasdaq Trader (`nasdaqtrader.com/dynamic/SymDir`):** Public US equity symbol lists (`nasdaqlisted.txt`, `otherlisted.txt`).
- **Stooq (`stooq.com`):** Secondary quote CSV parser (historical 404s handled gracefully).
- **SEC EDGAR (`data.sec.gov`, `www.sec.gov`):** Requires `SEC_USER_AGENT` env var or `sec_user_agent` in `trader/config.json` (`"Your Name you@example.com"`). Keep below 10 req/sec.
- **House Clerk (`disclosures-clerk.house.gov`):** Public STOCK Act PTR ZIP/PDFs (up to 45-day disclosure delay). Never automate Senate EFD agreement checkboxes (`efdsearch.senate.gov`).
- **Optional MCP Data/Broker Servers:** See `trader-broker/codex_mcp_example.toml`. TradingView MCP is NOT bundled upstream and must not be fabricated.

---

## 6. Error Handling

- Report single-line script errors directly to the user with the exact exit reason.
- On Yahoo HTTP `429` or `5xx`, scripts automatically back off and fall back from `query2` to `query1`. Do not hammer endpoints in tight loops.
- If `trader/config.json` does not exist, initialize it from `trader-budget/config.example.json` only after reviewing every limit with the user.
- Never silently edit orders, loosen risk limits, or widen stops to make a failed check pass.

---

## 7. Testing Procedures

Run the full offline test suite from the repository root after any edit:

```powershell
python -m unittest discover -s tests -v
```

All tests must run completely offline using `tests/fixtures/` and mocked network transports. Do not report a skill or change as working unless the relevant tests pass after the final edit.

---

## 8. Mandatory Trading Safety Rules

1. **Paper trading is the default** (`"paper": true` in `trader/config.json`, `ALPACA_PAPER_TRADE="true"`). Never flip paper mode to live on behalf of the user.
2. **Never place a live or paper order without explicit approval:**
   - `$trader-risk` must `PASS` that exact order today (matching SHA-256 fingerprint).
   - The user must type an explicit `"yes"` for that single order (`ticket.py approve`).
   - Codex CLI tool approval (`approval_policy = "on-request"`) must be confirmed interactively by the user.
3. **Never assume order execution succeeded:** Always verify via broker response or read-only position/order check and record via `ticket.py result`.
4. **Validate every order field:** Symbol (`^[A-Z]{1,5}([.\-][A-Z]{1,2})?$`), exchange/asset eligibility (US stocks/ETFs only unless configured), quantity, price, stop-loss, and target.
5. **Apply risk checks before presenting any trade:** Max loss per trade, daily loss limit, position cap, cash buffer, reward:risk, and entry window.
6. **Distinguish analysis, simulation, and execution:** Clearly separate historical backtests (`$trader-timemachine`), simulated/paper orders, and live orders. Include optional slippage/commission assumptions when evaluating backtests.
7. **Never guarantee profits or predict prices:** Report counts, rules matched, filed numbers, and empirical odds plainly.
8. **Never bypass broker authentication or trading restrictions** (no options, margin, short selling, or PDT bypass unless explicitly configured and confirmed).
9. **Protect secrets:** Keep API keys, tokens, and passwords in OS environment variables or untracked `~/.codex/config.toml` — never in git, `trader/config.json`, or chat.

---

## 9. Code Modification Rules

- Preserve Python 3.8+ compatibility across all `trader-*/*.py` scripts (`test_repo.py` enforces no `zoneinfo`, `match`, PEP 585 `list[`/`dict[`/`tuple[`, `.removeprefix`, or `.removesuffix`).
- Preserve UTF-8 file encodings (`encoding="utf-8"`) and Windows PowerShell path compatibility.
- Do not break existing CLI flags or deterministic seeded outputs (`timemachine.py` default `seed=19`, `slippage_bps=0`, `commission=0`).
- Update/add tests in `tests/` whenever modifying script logic, skill specifications, or safety rules.
