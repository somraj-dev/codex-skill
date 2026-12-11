# Somraj Codex Trading Skills

**11 OpenAI Codex CLI skills for quantitative day trading:** scan thousands of US equities, monitor breaking news and SEC 8-K filings, time entries bar by bar, plan stops and targets before entering, replay 10,000 simulated sessions before risking a dollar, size positions to strict loss limits, enforce pre-trade risk gates, and prepare paper-first broker tickets.

> **Upstream Attribution:** Migrated to OpenAI Codex CLI from [Jakeschincariol/day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill) (MIT License, Copyright (c) 2026 Jake Schincariol).
>
> **Repository Home:** [https://github.com/somraj-dev/codex-skill](https://github.com/somraj-dev/codex-skill)

---

## 1. What Somraj Codex Trading Skills Is

Somraj Codex Trading Skills is a **zero-pip-dependency, Python 3.8+ standard-library trading research and execution-safeguard toolkit** built natively for **OpenAI Codex CLI**. Every analytical engine runs locally against free public endpoints (Nasdaq Trader, Yahoo Finance, SEC EDGAR, US House Clerk) and passes structured JSON state inside a gitignored `trader/` workspace folder:

- **No trade goes through until you explicitly approve it.**
- **Paper trading is the default** (`"paper": true`, `ALPACA_PAPER_TRADE = "true"`).
- **Zero fabricated projections:** scans report rule matches, Time Machine reports empirical 60-day Monte Carlo and historical odds, and `$trader-risk` blocks any order violating loss, sizing, reward:risk, or market-window rules.

### The 11 Codex Skills (`.agents/skills/`)

| Skill | Role | What It Does |
| --- | --- | --- |
| `$trader-scanner` | Chart Scanner | Builds the ~5,900-stock US equity universe from Nasdaq Trader and scans daily setups (`breakout_20d`, `bull_flag`, `reclaim_ma20`, `oversold`, `oversold_bounce`) and intraday 5-minute opening-range breakouts (ORB). |
| `$trader-news` | News Monitor | Checks Yahoo Finance RSS headlines, percent move vs. prior close, and SEC EDGAR 8-K filings with deduplication across runs. |
| `$trader-entry` | Entry Timer | Watches a setup bar by bar (1m or 5m) and triggers only on a completed bar close above the opening range or level. |
| `$trader-exit` | Exit Planner | Sets stop-loss (`or-mid`, `or-low`, `price:X`, `pct:X`, `atr:K`), R-multiple target (`2R`, `1R`), and `flat_by` time (`15:55` ET) before entry. |
| `$trader-timemachine` | Time Machine | Replays 10,000 seeded Monte Carlo paths and backtests the exact ORB rule over the stock's prior 60 days of 5m bars (with optional `--slippage-bps` and `--commission`). |
| `$trader-budget` | Budget Manager | Sizes whole shares to the tightest of 4 limits (max loss/trade, position cap, max order, cash buffer) and writes a bracket order proposal. |
| `$trader-risk` | Risk Manager | Validates every proposed order (symbol, stop, loss, R:R, daily loss, trades/day, window, PDT guard, cash) and records SHA-256 fingerprinted `PASS`/`BLOCK` verdicts. |
| `$trader-broker` | Order Executor | Displays `READY` tickets, requires word-for-word `"yes"` confirmation per order, coordinates with broker MCP servers under Codex approval, builds `flatten` exits, and logs fills. |
| `$trader-alerts` | Price Alerts | Tracks the NYSE 2026-2027 calendar/early closes, fetches delayed quotes, and fires one-shot stop, target, percent-move, and flat-by alerts. |
| `$trader-analyst` | Earnings Analyst | Pulls SEC EDGAR XBRL quarterly financials (`10-Q`/`10-K`) and Item 2.02 `8-K` press releases, flagging YoY growth, margins, derived Q4s, and one-offs. |
| `$trader-pelosi` | Congress Tracker | Monitors US House Clerk STOCK Act Periodic Transaction Reports (PTRs), parses PDF rows, and flags disclosure delays and portfolio overlap. |
| `$trader-nse-scanner` | NSE India Scanner | Scans Indian NSE-listed equities (`*.NS`) for 5-minute Opening Range Breakout paper setups with 2026 NSE holiday and IST session validation. |
| `$trader-data` | Market Data Layer | Unified US & NSE OHLCV abstraction (Yahoo, Stooq, optional Alpaca Data API, offline fixtures) with ET/IST normalization and data-quality reports. |
| `$trader-quant` | Quant Research | Momentum, mean reversion, pairs trading, Pearson/Spearman correlation, Engle-Granger cointegration, rolling z-scores, volatility, and factor beta. |
| `$trader-backtest` | Strategy Backtester | Multi-year causal event-driven backtester with commissions, slippage, spread, liquidity caps, walk-forward OOS, and sensitivity grids. |
| `$trader-portfolio` | Portfolio Analytics | Position tracking, sector/market exposure, realized/unrealized P&L, drawdown, volatility, beta, concentration HHI, and stress scenarios. |
| `$trader-journal` | Trading Journal | Persistent trade lifecycle journal calculating expectancy, average R, win rate, profit factor, drawdown, and strategy-level performance. |
| `$trader-regime` | Regime Detector | Advisory market regime detection (trending/ranging, volatility percentile, risk-on/off, breadth) for US (`SPY`) and NSE (`^NSEI`). |

### Quantitative Terminal Command Mapping (US & NSE)

| Terminal Command | Actual Script Command |
| --- | --- |
| `/market overview` | `python trader-data/data.py overview --market all` |
| `/market regime` | `python trader-regime/regime.py overview --market all` |
| `/scan nse` | `python trader-nse-scanner/nse_orb.py --symbols RELIANCE.NS,TCS.NS,INFY.NS` |
| `/scan us` | `python trader-scanner/scan.py daily --symbols TSLA,NVDA,AMD` |
| `/quant pairs AAPL MSFT` | `python trader-quant/quant.py pairs AAPL MSFT` |
| `/backtest strategy.yaml` | `python trader-backtest/backtest.py run trader-backtest/strategy.example.yaml` |
| `/portfolio overview` | `python trader-portfolio/portfolio.py overview --market all` |
| `/portfolio exposure` | `python trader-portfolio/portfolio.py exposure` |
| `/journal performance` | `python trader-journal/journal.py performance --market all` |
| `/risk stress-test` | `python trader-portfolio/portfolio.py stress-test` |

### MARCUS Phase 9.2 & Phase 10 Capabilities

Phase 9.2 & Phase 10 unify MARCUS into a persistent, multi-agent quantitative research and paper-trading terminal: persistent research memory (`/memory`), 9-agent DAG orchestration with lifecycle recovery (`/agents`, `/tasks`, `/research`), read-only NSE MCP connector (`/nse`), event-driven market monitoring (`/monitor`, `/alerts`), OOS strategy discovery & experiment comparison (`/discover`, `/strategies`, `/experiments`), portfolio risk intelligence (`/portfolio`, `/risk report`), research-to-paper pipeline, and observability (`/health`, `/diagnostics`, `/logs`). See [phase10_operations.md](docs/phase10_operations.md) and [phase10_acceptance_report.md](docs/phase10_acceptance_report.md).

---

## 2. Codex CLI Installation

Install OpenAI Codex CLI globally via npm (requires Node.js 18+):

```powershell
npm install -g @openai/codex
codex --version
```

Sign in to your OpenAI / ChatGPT Codex account:

```powershell
codex login
```

---

## 3. Prerequisites

- **OS:** Windows 10/11 (PowerShell 5.1 or PowerShell 7+), macOS, or Linux
- **Python:** Python 3.8 or newer (tested on Python 3.14.3; **no third-party `pip` packages required**)
- **OpenAI Codex CLI:** `codex` installed and authenticated (`codex-cli 0.172.0` verified)
- **Git:** For cloning and version control
- **Optional Tools:**
  - `uv` / `uvx`: Required only if enabling the local Alpaca MCP broker server (`trader-broker/codex_mcp_example.toml`)
  - `pdftotext` (Poppler): Optional for automated text parsing of House Clerk PTR PDFs in `$trader-pelosi`

---

## 4. Windows Setup (PowerShell)

Clone the repository and enter the workspace:

```powershell
git clone https://github.com/somraj-dev/codex-skill.git
cd codex-skill
```

Set your SEC EDGAR User-Agent environment variable (required by SEC for `$trader-news` 8-Ks and `$trader-analyst`):

```powershell
# Current PowerShell session
$env:SEC_USER_AGENT = "Somraj Dev you@example.com"

# Persist across sessions for your Windows user
[Environment]::SetEnvironmentVariable("SEC_USER_AGENT", "Somraj Dev you@example.com", "User")
```

Optional Poppler installation on Windows (for `ptr.py fetch` PDF parsing):

```powershell
winget install oschwartz10612.Poppler
```

---

## 5. Python Setup

Verify Python is available as `python`:

```powershell
python --version
```

All 11 trading engines use only the Python standard library — there is nothing to `pip install`. To run the full offline verification suite:

```powershell
python -m unittest discover -s tests -v
```

---

## 6. How to Install and Discover Skills

Codex CLI discovers skills automatically from `.agents/skills/` inside the repository root.

1. Launch Codex CLI from inside the cloned project directory:
   ```powershell
   cd codex-skill
   codex
   ```
2. Trust the project directory when prompted so Codex loads `.codex/config.toml` (`approval_policy = "on-request"`, `sandbox_mode = "workspace-write"`) and `AGENTS.md`.
3. **(Optional) Global User Installation:** To make the skills available across other directories, copy `.agents/skills/*` into `%USERPROFILE%\.codex\skills\` (note: Python script commands assume the working directory contains `trader-*/`, or invoke scripts by absolute path).

---

## 7. How to Invoke Individual Skills

Inside an interactive `codex` session, invoke any skill explicitly with `$<skill-name>` or describe what you want in natural language:

```text
$trader-scanner run a pre-market daily scan on TSLA,NVDA,AMD
$trader-news check news and 8-Ks for TSLA
$trader-entry check TSLA for an opening-range breakout
$trader-exit plan my stop and 1R target from trader/entry.json
$trader-timemachine run 10000 replays with 2 bps slippage
$trader-budget size this trade for my $5,000 account
$trader-risk check trader/orders.json
$trader-broker show READY tickets
$trader-alerts add alerts from trader/plan.json
$trader-analyst analyze TSLA latest SEC quarterly financials
$trader-pelosi check new House PTR filings for pelosi
```

### Direct Python CLI Reference (Windows PowerShell)

```powershell
python trader-scanner/scan.py universe
python trader-scanner/scan.py daily --symbols TSLA,NVDA,AMD
python trader-scanner/scan.py orb --at 10:15
python trader-news/news.py --tickers TSLA --hours 12
python trader-entry/entry.py check TSLA --setup orb --write
python trader-exit/exit.py plan --stop or-mid --target 1R --write
python trader-timemachine/timemachine.py run --write --slippage-bps 2 --commission 0.005
python trader-budget/size.py --write
python trader-risk/check.py
python trader-broker/ticket.py show
python trader-alerts/alerts.py add --from-plan
python trader-alerts/alerts.py check
python trader-analyst/facts.py TSLA
python trader-pelosi/ptr.py index --member pelosi
```

---

## 8. MCP Configuration

Project defaults live in [`.codex/config.toml`](.codex/config.toml) with:
- `approval_policy = "on-request"`
- `sandbox_mode = "workspace-write"`
- `[sandbox_workspace_write]` `network_access = true`

No broker MCP server or credentials are enabled by default. Copy templates from [`trader-broker/codex_mcp_example.toml`](trader-broker/codex_mcp_example.toml) into `%USERPROFILE%\.codex\config.toml` when connecting Alpaca or Interactive Brokers.

---

## 9. TradingView Integration Prerequisites

The upstream repository **does not include a TradingView MCP server**. Somraj Codex Trading Skills works completely out of the box using free public Nasdaq Trader, Yahoo Finance, SEC EDGAR, and House Clerk data. Any third-party TradingView MCP added later should remain read-only (`enabled_tools` restricted to quotes/charts/watchlists) and store credentials solely in environment variables.

---

## 10. Paper Trading (Default)

Paper trading is enforced by default across the entire system:
- Copy `trader-budget/config.example.json` to `trader/config.json` (gitignored). Verify `"paper": true`.
- In Alpaca MCP configuration (`trader-broker/codex_mcp_example.toml`), `ALPACA_PAPER_TRADE = "true"` is set explicitly, and paper API keys (`$env:ALPACA_API_KEY`, `$env:ALPACA_SECRET_KEY`) are separate from live keys.
- `ticket.py show` clearly labels every order as `PAPER account` vs. `LIVE ACCOUNT, REAL MONEY`.
- Never switch `"paper"` or `ALPACA_PAPER_TRADE` to live unless you have thoroughly tested on paper and explicitly edited your own local config.

---

## 11. Broker Integration

Only `$trader-broker` (`trader-broker/ticket.py`) prepares orders for a broker, and `ticket.py` itself never connects to any brokerage network endpoint. Submitting an order through an external broker MCP server requires **three independent gates**:
1. **`$trader-risk` PASS today:** `trader/state/risk.json` holds a valid `PASS` matching the exact SHA-256 fingerprint of the order.
2. **Explicit per-order user `"yes"`:** `ticket.py approve --index N --reply "yes"` rejects `"ok"`, `"sure"`, `"yes to all"`, questions, or mismatched tickers/quantities.
3. **Interactive Codex CLI tool approval:** `approval_policy = "on-request"` + `approval_mode = "prompt"` on `place_stock_order` / `close_position` / `cancel_order_by_id`.

Supported broker workflows documented in [`trader-broker/codex_mcp_example.toml`](trader-broker/codex_mcp_example.toml):
- **Alpaca MCP (`alpacahq/alpaca-mcp-server`)** via `uvx` (paper default)
- **Interactive Brokers (IBKR)** remote MCP (`https://api.ibkr.com/v1/api/mcp`) with final approval inside IBKR

---

## 12. Risk Management

Before presenting or preparing any trade, `$trader-exit`, `$trader-budget`, and `$trader-risk` enforce:
- **Mandatory protective stop-loss** (`"require_stop": true`, minimum 0.05% spread buffer, rounded away from entry)
- **Per-trade max loss cap** (`"max_loss_per_trade_usd": 50`) using the higher of the plan entry or a fresh (< 15 min) quote
- **Daily loss limit** (`"max_daily_loss_usd": 150`) and **daily trade/order caps** (`"max_trades_per_day": 3`, `"max_orders_per_day": 10`)
- **Minimum reward:risk ratio** (`"min_reward_risk": 1.0`)
- **Position cap & cash buffer** (`"max_position_pct": 75`, `"cash_buffer_pct": 10`)
- **Strict long-only equity defaults** (`"allow_options": false`, `"allow_margin": false`, `"allow_short": false`)
- **Trading window & NYSE 2026-2027 holiday/early-close calendar** (`09:45`-`15:30` ET entries, `15:55` ET `flat_by`)
- **Optional PDT guard** (`"pdt_guard": false` by default; enable if your broker enforces the 3-day-trades-in-5-business-days rule)

---

## 13. Troubleshooting

- **`python3` not found on Windows:** Use `python` instead of `python3` in Windows PowerShell (`python --version`).
- **`SEC filings skipped` or User-Agent error:** Set `$env:SEC_USER_AGENT = "Your Name you@example.com"` or `"sec_user_agent"` in `trader/config.json`.
- **Yahoo HTTP 429 / partial scan results:** Yahoo endpoints are unofficial and rate-limited. Scripts automatically pause and fall back from `query2` to `query1`. Re-run with `--symbols` or `--watchlist` for faster targeted scans.
- **`NOT READY` in `ticket.py show`:** Run `python trader-risk/check.py` after any edit to `trader/orders.json`, or check why `$trader-risk` blocked the order.
- **`pdftotext is not installed` in `ptr.py fetch`:** Install Poppler (`winget install oschwartz10612.Poppler`) or open the saved PDF under `trader/state/ptr-pdfs/` directly.
- **Codex ignores `.codex/config.toml`:** Ensure you opened `codex` inside the `codex-skill` folder and marked the project as trusted.

---

## Disclaimer & License

**Not financial advice.** This software reads public market/regulatory data and performs arithmetic. Most day traders lose money. Past 60-day replays and Monte Carlo odds are simulations, not predictions or guarantees. A stop order is a plan, not a guaranteed fill price.

**MIT License** — Original copyright (c) 2026 Jake Schincariol ([`LICENSE`](LICENSE)). Migrated and adapted for OpenAI Codex CLI by `somraj-dev`.
