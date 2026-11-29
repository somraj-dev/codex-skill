---
name: trader-budget
description: >-
  Sizes day trades to the user's budget and max loss per trade using
  trader/plan.json and trader/config.json. Computes whole shares constrained by
  max loss, position cap, max order size, and cash buffer, then writes ONE
  bracket order (entry, stop-loss, take-profit) to trader/orders.json. Also
  supports portfolio weights allocation (--weights / --targets). Never places
  orders. Use when sizing a trade, calculating shares, configuring budget
  rules, or after $trader-exit / $trader-timemachine.
metadata:
  author: somraj-dev
  version: "2.0.0"
  upstream: "Jakeschincariol/day-trader-skill"
---

# trader-budget

The Budget Manager converts a trade plan into a proposed order sized strictly
by four limits: max loss per trade, position cap, max order USD, and available
cash after buffer. The stop distance determines share count. It writes a
**proposal only** (`trader/orders.json`); `$trader-risk` validates it and
`$trader-broker` requires explicit approval before anything reaches a broker.

## Script & Relative Paths

- Script path from repository root: `trader-budget/size.py`
- Script path relative to this `SKILL.md`: `../../../trader-budget/size.py`

```powershell
python trader-budget/size.py                                  # dry-run sizing
python trader-budget/size.py --write                          # write trader/orders.json
python trader-budget/size.py --limit --write                  # limit bracket at plan entry
python trader-budget/size.py --limit 364.00 --json
python trader-budget/size.py --weights AAPL=40,KO=60 --config split.json
```

Flags: `--now "2026-10-19 10:15"` (New York time), `--targets FILE` (`trader-budget/targets.example.json`), `--whole-shares`, `--prices trader/prices.json`.

## Inputs and Outputs

| Artifact | Role |
| --- | --- |
| `trader/config.json` | Risk/budget parameters (template: `trader-budget/config.example.json`). |
| `trader/plan.json` | Trade plan from `$trader-exit`. |
| `trader/prices.json` | Optional fresh quote (< 15m old) from `$trader-alerts`; higher price increases risk/share and shrinks size. |
| `trader/portfolio.json` | Optional live/paper cash balance from `$trader-broker`. |
| `trader/orders.json` | Proposed bracket order written with `--write`. |

## Execution Workflow

1. **Initialize config once:** If `trader/config.json` does not exist, copy `trader-budget/config.example.json` to `trader/config.json` and confirm each parameter with the user (`budget`, `cash_buffer_pct`, `max_loss_per_trade_usd`, `max_position_pct`, `max_order_usd`, `min_order_usd`, `max_daily_loss_usd`, `max_trades_per_day`, `min_reward_risk`, `blocked`, `"paper": true`). Never size unallocated funds.
2. **Compute size:** Run `python trader-budget/size.py --write`. Whole shares only (Alpaca brackets require whole shares).
3. **Report transparently:** Show all four limits, which limit bound the size, share count, dollar notional, and max loss at the stop. Note that a stop is not a guarantee against slippage.
4. **Hand off:** Direct the user to `$trader-risk` to run pre-trade checks.

## Error Handling

- **Exit code `0`**: Order sized (and written if `--write`).
- **Exit code `1`**: Refused (0 shares fit `max_loss_per_trade_usd`, below `min_order_usd`, reward:risk < `min_reward_risk`, stale/wrong-day plan, blocked ticker, short plan, or invalid config). Report the exact refusal reason; never shrink a stop or raise a limit to force a trade.

## Rules & What It Never Does

- Proposals only; never calls a broker tool, never projects profits, and never sizes options, margin, or short positions unless explicitly configured.
- In weights mode (`--weights` / `--targets`), outputs unstopped buys (blocked by `$trader-risk` while `require_stop: true`; use a separate `--config` for long-term portfolios).

## Safety

- Education and tooling, not financial advice. A PASS or hit is a rules check, not a recommendation.
- Paper trading by default (`"paper": true`). Going live is strictly the user's decision in their own `trader/config.json`.
- Nothing in this repository places an order except `$trader-broker`, and only when `$trader-risk` passed that exact order today, the user gave an explicit `"yes"` for that single order, and Codex CLI approval is confirmed.
- No options, margin, short selling, or leverage unless explicitly configured and confirmed by the user.
- Broker credentials live in environment variables or local secure config, never in chat.
