---
name: trader-alerts
description: >-
  Monitors NYSE market hours (2026-2027 holidays and 1:00 PM early closes),
  delayed quotes (Yahoo chart JSON, Stooq CSV), and one-shot price, percent-move,
  time, and opening-bell alerts. Converts trader/plan.json into stop, target,
  and flat-by-close alerts and writes trader/prices.json for sizing and risk
  checks. Use when the user asks to set price alerts, watch stops/targets,
  check market hours, fetch quotes, or right after $trader-exit writes a plan.
metadata:
  author: somraj-dev
  version: "2.0.0"
  upstream: "Jakeschincariol/day-trader-skill"
---

# trader-alerts

Price Alerts watches price levels and the New York clock so the user does not
have to stare at a chart. Alerts are informational only: ringing an alert never
places, modifies, or cancels an order.

## Script & Relative Paths

- Script path from repository root: `trader-alerts/alerts.py`
- Script path relative to this `SKILL.md`: `../../../trader-alerts/alerts.py`

```powershell
python trader-alerts/alerts.py clock                          # NYSE status and next open
python trader-alerts/alerts.py add --from-plan                # stop, target, flat-by from trader/plan.json
python trader-alerts/alerts.py add --opening-bell
python trader-alerts/alerts.py add --symbol TSLA --stop 358.32
python trader-alerts/alerts.py add --symbol TSLA --target 370.04
python trader-alerts/alerts.py add --at 15:55 --label "flat by close" --before-close
python trader-alerts/alerts.py add --symbol KO --pct 3
python trader-alerts/alerts.py check                          # exit 0 if at least one alert rang
python trader-alerts/alerts.py quote TSLA --write             # -> trader/prices.json
python trader-alerts/alerts.py quote --holdings --write       # portfolio + plan tickers
python trader-alerts/alerts.py list
python trader-alerts/alerts.py reset tsla-plan-stop
```

Flags: `--now "2026-10-19 15:55"` (New York time), `--offline DIR` (offline quote fixtures).

## Inputs and Outputs

| Artifact | Role |
| --- | --- |
| `trader/plan.json` | Trade plan read by `add --from-plan` (from `$trader-exit`). |
| `trader/alerts.json` | Alert rule definitions (template: `trader-alerts/alerts.example.json`). |
| `trader/state/alerts.json` | Tracks fired rules so each rings once per trigger/day. |
| `trader/prices.json` | Latest quotes with timestamps, read by `$trader-budget` and `$trader-risk` (must be < 15m old). |
| `trader/portfolio.json` | Held tickers read by `quote --holdings`. |

## Execution Workflow

1. Right after `$trader-exit` writes `trader/plan.json`, run `add --from-plan` and confirm the three alerts (stop, target, flat-by time) to the user.
2. Run `check` periodically while a trade is open (or use `quote TSLA --write` before `$trader-risk` if price moved).
3. When a stop/target alert rings, tell the user in one line and note that if a bracket order is open, they should check broker status via read-only tools and record fills in `$trader-broker`.
4. When a "flat by close" time alert rings, guide the user through `$trader-broker` `flatten` -> `$trader-risk` -> explicit `"yes"`. Never act without approval.

## Error Handling

- **Exit code `0`**: Alert(s) triggered (`check`), or command succeeded (`clock` open, `add`, `quote`, `list`).
- **Exit code `1`**: Nothing rang on `check`, market closed on `clock`, invalid ticker/rule, or quote fetch failed.
- **Delayed / unavailable quotes**: Yahoo Finance and Stooq are free, unofficial, and delayed (Stooq returned 404 in Oct 2026; parser retained). Never claim quotes are real-time. If both fail, obtain a snapshot from the broker MCP server (if configured) and record `{"as_of": "...Z", "prices": {"TICKER": PRICE}}` in `trader/prices.json`.
- **Calendar limits**: NYSE holidays and 1:00 PM early closes cover 2026-2027; for other years the tool warns that holidays are unknown.

## Safety

- Education and tooling, not financial advice. A PASS is a rules check, not a recommendation.
- Paper trading by default (`"paper": true`). Going live is the user's own decision in their own `trader/config.json`.
- Nothing in this repository places an order except `$trader-broker`, and only when `$trader-risk` passed that exact order today, the user gave an explicit `"yes"` for that single order, and Codex CLI approval is confirmed.
- No options, margin, short selling, or leverage unless explicitly configured and confirmed by the user.
- Broker credentials live in environment variables or local secure config, never in chat.
