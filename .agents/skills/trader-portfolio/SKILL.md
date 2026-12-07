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

## Inputs & Outputs

| Artifact | Role |
| --- | --- |
| `trader/portfolio.json` | Account cash and open holdings (`positions` or `holdings`). |
| `trader/prices.json` | Latest market prices for unrealized P&L valuation. |
| `trader/state/broker.json` | Realized P&L history from logged fills/exits. |
| `trader/config.json` | Account budget, `max_position_pct`, and `cash_buffer_pct`. |
| `trader/data/*.json` | Optional `ohlcv_series` files for volatility, beta, drawdown, and correlation. |

## Metrics & Stress Scenarios

- **Exposure & Concentration:** Sector weights, market weights (`us` vs `nse`), HHI concentration index, and breach warnings against `max_single_position_pct`, `max_sector_pct`, and `min_cash_buffer_pct`.
- **Historical Risk:** Annualized portfolio volatility, maximum drawdown (%), beta vs `SPY` (US) or `^NSEI` (NSE), and pairwise return correlation matrix.
- **Stress Scenarios (`stress-test`):** Deterministic shocks for `-5%` market drop, `-10%` market drop, `-15%` largest position drop, and `2x` volatility spike.

## Safety

- Read-only analytics; never places orders, modifies `trader/portfolio.json`, or loosens risk limits.
- Education and tooling, not financial advice.

## Error Handling

- **Exit code `0`**: Portfolio overview, exposure, or stress test completed.
- **Exit code `1`**: Invalid portfolio/config JSON or unexpected runtime error.
