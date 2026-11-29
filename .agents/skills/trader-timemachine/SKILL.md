---
name: trader-timemachine
description: >-
  Replays a planned day trade (entry, stop, target) 10,000 times via seeded
  Monte Carlo bootstrapping over the stock's prior 60 days of full 5-minute
  sessions and backtests the exact ORB rule on every historical session.
  Supports optional slippage (bps) and commission modeling, plus ASCII fan
  charts. Use when the user asks to simulate a trade, check odds, run Monte
  Carlo or backtest, or after $trader-exit and before $trader-budget.
metadata:
  author: somraj-dev
  version: "2.0.0"
  upstream: "Jakeschincariol/day-trader-skill"
---

# trader-timemachine

The Time Machine sits between planning and capital allocation. It replays the
rest of the session 10,000 times using the stock's own historical 5-minute bar
ratios at the same time of day and tests the exact setup rule across prior
sessions. **Historical replays and Monte Carlo simulations are reality checks,
not predictions or guarantees of future performance.**

## Script & Relative Paths

- Script path from repository root: `trader-timemachine/timemachine.py`
- Script path relative to this `SKILL.md`: `../../../trader-timemachine/timemachine.py`

```powershell
python trader-timemachine/timemachine.py run                    # trader/plan.json, 10,000 replays, seed 19
python trader-timemachine/timemachine.py run --write            # save trader/timemachine.json
python trader-timemachine/timemachine.py run --until 15:55      # stop replays at flat-by time
python trader-timemachine/timemachine.py run --slippage-bps 2 --commission 0.005  # model transaction costs
python trader-timemachine/timemachine.py run --json
python trader-timemachine/timemachine.py chart --from           # ASCII fan chart of saved run
```

Flags: `--replays N`, `--seed N` (default `19`), `--window N` (default `2` bars), `--slippage-bps X` (default `0`), `--commission X` (per-share cost each way, default `0`), `--offline FILE`, `--now "2026-10-19 10:15"`.

## Inputs and Outputs

| Artifact / Feed | Role |
| --- | --- |
| `trader/plan.json` | Plan from `$trader-exit` (or pass `--symbol`, `--date`, `--entry`, `--stop`, `--target`, `--entry-time`). |
| Yahoo chart JSON | 60 days of 5-minute bars (`range=60d&interval=5m`); unofficial, free, can lag. |
| `trader/timemachine.json` | Written with `--write`: `{plan, mc, history}` + verdict. |

## Methodology & Guardrails

1. **Full sessions only:** Drops partial/gap sessions and today's bars; requires >= 20 full 78-bar sessions (5-minute bars only; 1-minute history is too short).
2. **Conservative bar ordering:** Checks stop before target within each simulated/historical bar; if both touch in one bar, counts the stop.
3. **Transaction costs & slippage:** When `--slippage-bps` or `--commission` are supplied, entry/exit/close prices and R-multiples incorporate round-trip costs so odds are not overstated.
4. **Break-even aware verdict:** Compares conditional win rate `p_target / (p_target + p_stop)` against `1 / (1 + R)` (50% at 1R, 33% at 2R, 25% at 3R).
5. **Reproducibility:** Always report the `--seed` used (default `19`).

## Execution Workflow

1. Confirm `trader/plan.json` exists from `$trader-exit` (or pass explicit plan flags).
2. Run `timemachine.py run --write` (include `--until 15:55` when `flat_by` is set; optionally add `--slippage-bps` / `--commission` for realistic friction).
3. Present: four odds (`target first`, `stop first`, `neither`, `green`), median and 5%-95% close range, average R, historical replay summary, exact printed verdict lines, and seed.
4. State plainly if the verdict is a coin flip or disagrees with history, and note once that 60-day history cannot foresee earnings, halts, or news shocks (`$trader-news`).
5. If the user still wants to proceed, hand off to `$trader-budget`.

## Error Handling

- **Exit code `0`**: Simulation completed.
- **Exit code `1`**: Missing plan, < 20 full sessions, 1m plan interval, invalid stop/entry/target order, entry bar missing/not closed yet, or network error (one plain line on stderr).

## Rules & What It Never Does

- Never round a coin flip into an edge or rewrite the printed verdict.
- Never project profits, claim certainty, place orders, size positions, or use unclosed bars.

## Safety

- Education and tooling, not financial advice. A PASS or hit is a rules check, not a recommendation.
- Paper trading by default (`"paper": true`). Going live is strictly the user's decision in their own `trader/config.json`.
- Nothing in this repository places an order except `$trader-broker`, and only when `$trader-risk` passed that exact order today, the user gave an explicit `"yes"` for that single order, and Codex CLI approval is confirmed.
- No options, margin, short selling, or leverage unless explicitly configured and confirmed by the user.
- Broker credentials live in environment variables or local secure config, never in chat.
