---
name: trader-journal
description: >-
  Persistent trading journal for US and Indian NSE trades. Records signals,
  plans, risk checks, orders, broker responses, fills, exits, transaction
  costs, and trade outcomes into trader/state/journal.json, and calculates
  expectancy, average R, win rate, profit factor, drawdown, and strategy-level
  performance.
metadata:
  author: somraj-dev
  version: "1.0.0"
---

# trader-journal

Records the complete audit trail and calculates empirical strategy performance.

## Script & Relative Paths

- Script path from repository root: `trader-journal/journal.py`
- Script path relative to this `SKILL.md`: `../../../trader-journal/journal.py`

```powershell
python trader-journal/journal.py sync
python trader-journal/journal.py list --limit 20
python trader-journal/journal.py performance --market all --json
```

## Recorded Stages

- `signal`: Scanner / quant / NSE ORB signal candidates.
- `plan`: Pre-entry stop-loss, target, and `flat_by` plan (`trader/plan.json`).
- `risk`: Pre-trade `PASS`/`BLOCK` verdict and SHA-256 fingerprint (`trader/state/risk.json`).
- `order`: Sized order proposals (`trader/orders.json`).
- `broker` / `fill` / `exit` / `outcome`: Broker responses, fills, exits, commissions, slippage, and realized P&L.

## Performance Metrics (`performance`)

- Win rate (%), gross P&L, transaction costs, net P&L, expectancy (`(win_rate * avg_win) - (loss_rate * avg_loss)`), average R-multiple, profit factor, and maximum drawdown (`$`).
- Breakdown by strategy (`by_strategy`) and by market (`by_market`: `us`, `nse`).

## Safety

- Audit logging and performance analytics only; never places or modifies broker orders.
- Education and tooling, not financial advice.

## Error Handling

- **Exit code `0`**: Journal entry recorded, synced, listed, or performance computed.
- **Exit code `1`**: Invalid symbol, missing required flags, or malformed journal JSON.

## Storage

- Default store: `trader/state/journal.json` (versioned `journal_store` with SHA-256 deduplicated `entry_id`s).
