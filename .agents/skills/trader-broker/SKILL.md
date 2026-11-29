---
name: trader-broker
description: >-
  Prepares order tickets from trader/orders.json after $trader-risk passes,
  captures explicit per-order user confirmation ("yes") via ticket.py approve,
  builds end-of-day flatten sell tickets, and logs fills/outcomes in
  trader/state/broker.json and trader/portfolio.json. Coordinates with
  external broker MCP servers (e.g., Alpaca MCP, paper trading by default) only
  after all safety gates pass. Use when placing, approving, logging, or
  flattening orders, or setting up paper trading.
metadata:
  author: somraj-dev
  version: "2.0.0"
  upstream: "Jakeschincariol/day-trader-skill"
---

# trader-broker

The Order Executor is the strictest skill in the pack. `ticket.py` itself
**never talks to a broker API**; it renders human-readable tickets, enforces
SHA-256 fingerprint matching against today's `$trader-risk` PASS, validates a
word-for-word explicit `"yes"` for one order at a time, builds `flatten` exit
tickets, and logs fills/outcomes.

An order may be sent to an external broker MCP server ONLY when all three gates
hold:
1. **`$trader-risk` passed this exact order today** (matched by fingerprint).
2. **The user typed an explicit `"yes"` for that single order** (`ticket.py approve`).
3. **Codex CLI interactive approval confirmed** (`approval_policy = "on-request"` and MCP tool approval confirmed by the user).

Never assume an order succeeded until confirmed by the broker response or
read-only position/order check.

## Script & Relative Paths

- Script path from repository root: `trader-broker/ticket.py`
- Script path relative to this `SKILL.md`: `../../../trader-broker/ticket.py`

```powershell
python trader-broker/ticket.py show
python trader-broker/ticket.py approve --index 1 --reply "yes"
python trader-broker/ticket.py result --index 1 --status placed --broker-id ID --filled-qty 8 --filled-price 364.20
python trader-broker/ticket.py fill --symbol TSLA --side sell --qty 8 --price 370.04
python trader-broker/ticket.py flatten --symbol TSLA --qty 8
python trader-broker/ticket.py log
```

Flag `--now "2026-10-19 10:15"` pins New York time.

## Inputs and Outputs

| Artifact | Role |
| --- | --- |
| `trader/orders.json` | Proposed orders (`$trader-budget` or `ticket.py flatten`). |
| `trader/state/risk.json` | Verdicts from `$trader-risk`; only today's `PASS` is `READY`. |
| `trader/state/broker.json` | Audit log of approvals, declines, placements, failures, fills, and daily max loss. |
| `trader/portfolio.json` | Cash and FIFO cost-basis lots updated on fills. |
| `trader/plan.json` | Supplies `flat_by` time for `flatten`. |

## Broker MCP Setup (Codex CLI)

See `trader-broker/codex_mcp_example.toml` for the Codex TOML template:
- **Alpaca MCP (`alpacahq/alpaca-mcp-server`)**: Paper trading by default (`ALPACA_PAPER_TRADE = "true"`). Store `ALPACA_API_KEY` and `ALPACA_SECRET_KEY` in OS environment variables (`$env:ALPACA_API_KEY`, `$env:ALPACA_SECRET_KEY`) or `~/.codex/config.toml` outside git, never in committed files or chat.
- **Interactive Brokers (IBKR)**: Remote MCP (`https://api.ibkr.com/v1/api/mcp`) drafts instructions requiring final user approval in IBKR. Requires `"broker": "ibkr"` in `trader/config.json` and valid IBKR authentication.
- **Tool approval policy:** Never bypass Codex confirmation prompts for order-mutating tools (`place_stock_order`, `cancel_order_by_id`, `replace_order_by_id`, `close_position`). Keep `approval_policy = "on-request"` and per-tool approval set to `"prompt"`.

## Execution Workflow

### Entry Ticket
1. Run `python trader-broker/ticket.py show`. Present ONLY `READY` tickets (never `NOT READY` or `BLOCKED`; send those back to `$trader-risk`).
2. Show **one** ticket at a time and ask: `"Place this order? Reply yes or no."` Never offer batch `"yes to all"`.
3. Run `python trader-broker/ticket.py approve --index N --reply "<exact user reply>"`. If it prints `Not recorded`, ask again; never interpret `"sure"`, `"ok"`, or mismatched tickers/amounts as `"yes"`.
4. Only after `Recorded your yes` AND confirming a broker MCP server is connected and configured (default paper), invoke the broker order tool with the exact JSON payload printed by `ticket.py`.
5. Wait for explicit broker confirmation and immediately log the actual outcome via `ticket.py result --index N --status placed|denied|failed ...`. Never retry a failed order without a fresh `$trader-risk` check and fresh user `"yes"`.

### Flattening Before Market Close
1. Check actual open shares with broker read-only tools (`get_open_position`).
2. Run `python trader-broker/ticket.py flatten --symbol <SYMBOL> --qty <QTY>`.
3. Validate with `$trader-risk` (`python trader-risk/check.py`).
4. Run `ticket.py show`, obtain explicit `"yes"`, cancel any resting bracket stop/target orders if required by the broker (`get_orders` -> `cancel_order_by_id`), execute the flatten sell, and log with `ticket.py result`.

## Error Handling

- **Exit code `0`**: Ticket ready/approved/logged.
- **Exit code `1`**: Not ready, blocked, ambiguous/rejected reply, missing state, or invalid order index. Never bypass a `NOT READY` error.
- **Unconnected MCP server**: If no broker MCP server is configured/authenticated, stop after rendering/logging the local paper ticket and instruct the user to configure MCP using `trader-broker/codex_mcp_example.toml`.

## Rules & What It Never Does

- Never places an order without all three gates, and never places multiple orders from one `"yes"`.
- Never places orders from scheduled/background tasks.
- Never prints, asks for, stores, or commits API keys, tokens, or passwords.
- Never flips `ALPACA_PAPER_TRADE` or `"paper"` to live trading; only the user may do so.
- Never calls `close_all_positions`, `cancel_all_orders`, option, or crypto order tools autonomously.

## Safety

- Education and tooling, not financial advice. A PASS or hit is a rules check, not a recommendation.
- Paper trading by default (`"paper": true`). Going live is strictly the user's decision in their own `trader/config.json`.
- Nothing in this repository places an order except `$trader-broker`, and only when `$trader-risk` passed that exact order today, the user gave an explicit `"yes"` for that single order, and Codex CLI approval is confirmed.
- No options, margin, short selling, or leverage unless explicitly configured and confirmed by the user.
- Broker credentials live in environment variables or local secure config, never in chat.
