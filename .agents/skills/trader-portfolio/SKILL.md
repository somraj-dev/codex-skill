---
name: trader-portfolio
description: >-
  Portfolio analytics and risk intelligence for US and Indian NSE holdings.
  Computes account equity, unrealized and realized P&L, sector and market
  exposure, concentration risk (HHI), max drawdown, annualized volatility,
  beta vs SPY/^NSEI, pairwise correlations, and stress-test scenarios.
metadata:
  author: somraj-dev
  version: "1.0.0"
---

# trader-portfolio

Read-only portfolio risk and exposure analytics over `trader/portfolio.json`, `trader/prices.json`, `trader/state/broker.json`, and optional `trader-data` series.

## Script & Relative Paths

- Script path from repository root: `trader-portfolio/portfolio.py`
- Script path relative to this `SKILL.md`: `../../../trader-portfolio/portfolio.py`

```powershell
python trader-portfolio/portfolio.py overview --market all
python trader-portfolio/portfolio.py exposure --json
python trader-portfolio/portfolio.py stress-test --json
```
