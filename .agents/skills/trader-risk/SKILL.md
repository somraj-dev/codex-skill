---
name: trader-risk
description: >-
  Enforces pre-trade risk limits on every proposed order in trader/orders.json
  before $trader-broker can display or submit it. Checks symbol validity, order
  format, stop-loss presence, max loss per trade (against fresh price or limit
  price), reward:risk minimum, daily loss limit, max trades/orders per day,
  entry time window, NYSE calendar, position cap, cash buffer, PDT guard, and
  duplicates. Always allows exits that reduce holdings. Writes fingerprinted
  PASS/BLOCK verdicts to trader/state/risk.json. Use before $trader-broker or
  when checking trade safety.
metadata:
  author: somraj-dev
  version: "2.0.0"
  upstream: "Jakeschincariol/day-trader-skill"
---

# trader-risk

The Risk Manager is the mandatory gate between order proposals and `$trader-broker`.
A `BLOCK` is final for that order: `$trader-broker` will not mark it `READY`
or ask for approval. Exits that reduce an existing holding are never blocked by
daily limits or entry windows (checked only for format, asset class, and short
restrictions).

## Script & Relative Paths

- Script path from repository root: `trader-risk/check.py`
- Script path relative to this `SKILL.md`: `../../../trader-risk/check.py`

```powershell
python trader-risk/check.py                           # checks trader/ files -> trader/state/risk.json
python trader-risk/check.py --json
python trader-risk/check.py --no-write                # inspect without recording verdicts
python trader-risk/check.py --now "2026-10-19 10:15"  # pin New York time
```

## Inputs and Outputs

| Artifact | Role |
| --- | --- |
| `trader/orders.json` | Proposed orders from `$trader-budget` or `$trader-broker` `flatten`. |
| `trader/config.json` | Risk rules (template: `trader-budget/config.example.json`). |
| `trader/portfolio.json` | Cash and positions (defaults to fresh account with `budget` if absent). |
| `trader/prices.json` | Fresh quote (< 15m old) used to avoid understating market-order risk. |
| `trader/state/broker.json` | Today's logged entries, losses, duplicates, and PDT day-trade count. |
| `trader/state/risk.json` | Fingerprinted `PASS` / `BLOCK` verdicts read by `$trader-broker`. |

## Enforced Checks

- **Format & Asset:** Valid US equity/ETF symbol (`^[A-Z]{1,5}([.\-][A-Z]{1,2})?$`), valid side/type/TIF, bracket whole-share + stop/target legs, no options (`allow_options: false`), no crypto.
- **Short & Blocked:** No selling beyond holdings (`allow_short: false`), no tickers in `blocked`.
- **Sizing & Cash:** Between `min_order_usd` and `max_order_usd`, <= `max_position_pct`, preserves `cash_buffer_pct`, no margin (`allow_margin: false`).
- **Stop, Loss & R:R:** Stop required (`require_stop: true`) on the protective side; `qty * (entry - stop) <= max_loss_per_trade_usd`; reward:risk >= `min_reward_risk`.
- **Daily Limits & Window:** Cumulative max loss <= `max_daily_loss_usd`, trades <= `max_trades_per_day`, orders <= `max_orders_per_day`, NYSE trading day within `no_entries_before`..`no_entries_after` (adjusted for 1:00 PM early close), optional `pdt_guard`, and duplicate prevention.

## Execution Workflow

1. Refresh the quote first if price may have moved (`python trader-alerts/alerts.py quote <SYMBOL> --write`).
2. Run `python trader-risk/check.py`.
3. Report each order plainly: PASS/BLOCK, max loss at stop, reward:risk, daily budget used, and any warnings (e.g., `LIVE ACCOUNT`, stale quote, early close).
4. For a `BLOCK`, explain the exact violation and user options (fewer shares, wait for window, skip trade). Never weaken limits or edit an order to force a pass.
5. Note that editing `trader/orders.json` invalidates the SHA-256 order fingerprint and requires re-running `check.py`.

## Error Handling

- **Exit code `0`**: Every order passed.
- **Exit code `1`**: At least one order blocked, or missing/invalid `orders.json` / `config.json`.

## Rules & What It Never Does

- A `PASS` only permits `$trader-broker` to display the ticket; it is never an approval or recommendation.
- Never places orders, edits orders to pass, loosens limits, or blocks an exit that reduces holdings.

## Safety

- Education and tooling, not financial advice. A PASS or hit is a rules check, not a recommendation.
- Paper trading by default (`"paper": true`). Going live is strictly the user's decision in their own `trader/config.json`.
- Nothing in this repository places an order except `$trader-broker`, and only when `$trader-risk` passed that exact order today, the user gave an explicit `"yes"` for that single order, and Codex CLI approval is confirmed.
- No options, margin, short selling, or leverage unless explicitly configured and confirmed by the user.
- Broker credentials live in environment variables or local secure config, never in chat.
