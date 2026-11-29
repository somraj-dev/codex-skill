# MCP Integrations Guide — Somraj Codex Trading Skills

This document audits the upstream MCP integrations and documents how to configure
external MCP servers in **OpenAI Codex CLI** (`~/.codex/config.toml` or `.codex/config.toml`).

> **Important:** Core scanning, news, SEC filings, entry/exit planning, Monte Carlo
> backtesting, position sizing, risk checking, and local paper order tickets run
> purely on standard-library Python without any MCP server. MCP servers are only
> needed if you want Codex CLI to query a brokerage account, fetch broker snapshots,
> or connect an external market-data/charting provider.

---

## 1. Upstream MCP Audit Findings

| Integration | Upstream Status | Codex Migration Status |
| --- | --- | --- |
| **Alpaca MCP (`alpacahq/alpaca-mcp-server`)** | Present in `trader-broker/claude_desktop_config.example.json` (JSON for Claude Desktop) | **Migrated** to Codex TOML template (`mcp/codex_mcp_example.toml`), paper-only by default, env-var secrets, `prompt` approval on all order-mutating tools |
| **Interactive Brokers (IBKR) MCP** | Documented in `trader-broker/SKILL.md` (`https://api.ibkr.com/v1/api/mcp`) | **Documented** as optional remote MCP server; requires active IBKR brokerage account and interactive `codex mcp login` |
| **TradingView MCP** | **Not present** in upstream repo | **Not fabricated**; integration requirements and boundaries documented below |

---

## 2. Alpaca MCP Server (Paper Trading Default)

Official server: `https://github.com/alpacahq/alpaca-mcp-server` (MIT).

### Prerequisites
1. Create an Alpaca account and generate **Paper Trading** API keys (`PK...`). Paper keys are distinct from live keys.
2. Install [`uv`](https://docs.astral.sh/uv/) on Windows so `uvx` is available in PowerShell:
   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```
3. Store credentials in environment variables (never in git, chat, or `.codex/config.toml`):
   ```powershell
   $env:ALPACA_API_KEY = "your-paper-key"
   $env:ALPACA_SECRET_KEY = "your-paper-secret"
   ```
   To persist across PowerShell sessions on Windows:
   ```powershell
   [Environment]::SetEnvironmentVariable("ALPACA_API_KEY", "your-paper-key", "User")
   [Environment]::SetEnvironmentVariable("ALPACA_SECRET_KEY", "your-paper-secret", "User")
   ```

### Codex CLI Configuration
Copy the `[mcp_servers.alpaca]` block from [`mcp/codex_mcp_example.toml`](codex_mcp_example.toml) into your user config (`%USERPROFILE%\.codex\config.toml`), or register via CLI:

```powershell
codex mcp list
```

Safety settings enforced by the template:
- `ALPACA_PAPER_TRADE = "true"` (paper trading default).
- `default_tools_approval_mode = "prompt"` and explicit `approval_mode = "prompt"` on `place_stock_order`, `cancel_order_by_id`, `replace_order_by_id`, and `close_position`.
- `disabled_tools` blocks `place_option_order`, `place_crypto_order`, `close_all_positions`, `cancel_all_orders`, and option exercise tools unless explicitly enabled by the user.

---

## 3. Interactive Brokers (IBKR) MCP

IBKR publishes a remote MCP endpoint (`https://api.ibkr.com/v1/api/mcp`) that drafts
trade instructions for final confirmation inside your IBKR account.

### Prerequisites
1. An active Interactive Brokers account with API/MCP access enabled.
2. Add `[mcp_servers.ibkr]` from `mcp/codex_mcp_example.toml` into `%USERPROFILE%\.codex\config.toml`.
3. Authenticate via Codex CLI (`codex mcp login ibkr`) — never paste credentials into chat.
4. Set `"broker": "ibkr"` in `trader/config.json`.

---

## 4. TradingView Integration Requirements (Not Bundled Upstream)

The upstream `Jakeschincariol/day-trader-skill` repository **does not include a TradingView MCP server or TradingView API client**. Rather than fabricating an unverified server, here are the technical requirements if you choose to connect an external TradingView MCP or market-data provider:

### Required Capabilities (If Adding a TradingView MCP)
1. **Market Data & Quotes:** Real-time or delayed OHLCV bars (`1m`, `5m`, `1D`) and quote snapshots keyed by `EXCHANGE:SYMBOL` (e.g., `NASDAQ:TSLA`, `NYSE:KO`).
2. **Chart Analysis & Technical Indicators:** Read-only indicator queries (RSI-14, SMA-20, ATR-14, VWAP, opening-range high/low) returning structured JSON with explicit timestamps and exchange timezone (`America/New_York`).
3. **Watchlists:** Read/sync symbol watchlists compatible with `trader/watchlist.json` (`hits[].symbol` format).
4. **Authentication & Security:**
   - Credentials, session cookies, or vendor API tokens MUST be stored strictly in OS environment variables (e.g., `TRADINGVIEW_API_KEY` or `MARKETDATA_API_KEY`) referenced via Codex `env_vars` or `bearer_token_env_var`.
   - Never scrape behind CAPTCHAs or anti-bot walls, and never commit session cookies or credentials.
5. **Codex Safety Boundary:**
   - Any external chart/market-data MCP should remain **read-only** (`enabled_tools` restricted to quote/chart/watchlist queries) and must never bypass `$trader-risk` or `$trader-broker` order gates.

### Alternative Free/Public Data Already Working Out of the Box
Without any TradingView MCP, Somraj Codex Trading Skills already runs end-to-end using:
- **Nasdaq Trader** (`universe` symbol directory)
- **Yahoo Finance** (`daily`, `orb`, `1m`/`5m` entry bars, 60-day Time Machine replays, headlines RSS)
- **SEC EDGAR** (10-Q/10-K XBRL financials, Item 2.02 & 8-K filings)
- **US House Clerk** (STOCK Act PTR disclosures)

---

## 5. Security Checklist

- [ ] No API keys, secrets, or tokens in `.codex/config.toml`, `trader/config.json`, or git history.
- [ ] `ALPACA_PAPER_TRADE = "true"` and `"paper": true` verified before testing orders.
- [ ] `approval_policy = "on-request"` verified in Codex CLI (`/permissions`).
- [ ] Order-mutating MCP tools kept on `prompt` (never `approve`).
