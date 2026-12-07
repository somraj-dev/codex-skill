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
