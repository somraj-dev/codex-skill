---
name: trader-exit
description: >-
  Defines stop-loss and target levels BEFORE entry (longs only) using
  opening-range midpoint, opening-range low, explicit price, percentage, or
  14-bar ATR. Rounds stops down to the cent, computes reward:risk (default 2R),
  enforces minimum 0.05% stop distance and flat-by time (default 15:55 ET), and
  writes trader/plan.json for $trader-timemachine, $trader-budget, and
  $trader-alerts. Use when the user asks to set stop/target, plan an exit, or
  right after $trader-entry triggers.
metadata:
  author: somraj-dev
  version: "2.0.0"
  upstream: "Jakeschincariol/day-trader-skill"
---

# trader-exit

The Exit Planner sets how a trade ends **before the entry** is taken. A stop is
a plan, not a guarantee: a fast market or overnight/intraday gap can fill past
the stop price. Day trading loses most people money, and a neat plan does not
change that.

## Script & Relative Paths

- Script path from repository root: `trader-exit/exit.py`
- Script path relative to this `SKILL.md`: `../../../trader-exit/exit.py`

```powershell
python trader-exit/exit.py plan                          # from trader/entry.json: or-mid stop, 2R target
python trader-exit/exit.py plan --stop or-mid --target 1R --write
python trader-exit/exit.py plan --stop atr:1.5           # requires session bars (Yahoo or --offline)
python trader-exit/exit.py plan --symbol TSLA --entry 364.18 --or-high 362.18 --or-low 354.47
python trader-exit/exit.py show                          # display trader/plan.json
```

Flags: `--flat-by 15:55`, `--json`, `--now "2026-10-19 10:15"`, `--entry PRICE` (plan ahead on waiting entry), `--setup level`, `--offline FILE`.

## Inputs and Outputs

| Artifact | Role |
| --- | --- |
| `trader/entry.json` | Trigger details from `$trader-entry`. |
| `trader/config.json` | Reads `flat_by` (`15:55`) and `min_reward_risk` (`1.0`, warning only here; enforced by `$trader-risk`). |
| Yahoo chart JSON | Fetched only when `--stop atr:K` is used. |
| `trader/plan.json` | Written with `--write`: entry, stop, stop rule, target, target R, risk/share, reward:risk, flat-by time. |

## Stop & Target Rules

| Stop Rule | Definition |
| --- | --- |
| `or-mid` | Opening-range midpoint (default for ORB setups). |
| `or-low` | Opening-range low (wider stop -> smaller share size). |
| `price:X` | Explicit dollar price `X`. |
| `pct:X` | `X` percent below entry. |
| `atr:K` | `K` x 14-bar ATR below entry using session bars up to entry bar. |

- **Rounding:** Long stops round DOWN (away from entry) to the cent (`$358.32`). Risk = entry - stop (`$5.86`). Target = entry + R * risk, rounded half-up to the cent (e.g., 1R = `$370.04`, 2R = `$375.90`).
- **Refusals:** Stop >= entry, target <= entry, risk < 0.05% of entry (too tight to survive the spread), untriggered `entry.json` without `--entry`, shorts (longs only in v2), or entry at/after `flat_by` (`12:55` on 1:00 PM early close).

## Execution Workflow

1. Run right after `$trader-entry` triggers (or with `--entry PRICE` to pre-plan). A `level` setup requires an explicit stop rule; ask the user rather than guessing.
2. Run `python trader-exit/exit.py plan --write` and echo back entry, stop + rule, target + R, risk/share, reward:risk, and `flat_by`.
3. State once that a stop is a plan, not a guarantee.
4. Hand off to `$trader-timemachine` to test the plan, then `$trader-budget` for sizing and `$trader-alerts` to monitor levels.

## Error Handling

- **Exit code `0`**: Valid plan generated (`plan`) or loaded (`show`).
- **Exit code `1`**: Refused plan (invalid stop/target/spread/time) or missing/invalid input file. Report the exact reason and ask the user how to adjust; never loosen a stop automatically.

## Rules & What It Never Does

- Longs only; never move a stop farther from entry once a trade is active.
- Never places orders, never sizes positions, never prints P&L or return projections, and never promises a target will be reached.

## Safety

- Education and tooling, not financial advice. A PASS or hit is a rules check, not a recommendation.
- Paper trading by default (`"paper": true`). Going live is strictly the user's decision in their own `trader/config.json`.
- Nothing in this repository places an order except `$trader-broker`, and only when `$trader-risk` passed that exact order today, the user gave an explicit `"yes"` for that single order, and Codex CLI approval is confirmed.
- No options, margin, short selling, or leverage unless explicitly configured and confirmed by the user.
- Broker credentials live in environment variables or local secure config, never in chat.
