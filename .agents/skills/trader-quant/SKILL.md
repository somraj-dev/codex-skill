---
name: trader-quant
description: >-
  Quantitative research engine for US and Indian NSE equities. Computes
  momentum, mean reversion, pairs trading, Pearson/Spearman correlation, OLS
  hedge ratio, Engle-Granger cointegration tests, rolling z-scores, realized
  and EWMA volatility, beta estimation, factor exposure, and advisory signals.
metadata:
  author: somraj-dev
  version: "1.0.0"
---

# trader-quant

Advisory quantitative research engine. Outputs `quant_signal` contracts without placing orders.

## Script & Relative Paths

- Script path from repository root: `trader-quant/quant.py`
- Script path relative to this `SKILL.md`: `../../../trader-quant/quant.py`

```powershell
python trader-quant/quant.py pairs AAPL MSFT
python trader-quant/quant.py pairs RELIANCE TCS --market nse
python trader-quant/quant.py signal TSLA
python trader-quant/quant.py factors RELIANCE.NS --benchmark ^NSEI --json
```

## Quantitative Methods

- **Pairs Trading & Cointegration (`pairs`):** Aligns two US or NSE series, computes Pearson & Spearman return correlations, fits OLS hedge ratio (`alpha`, `beta`, `R2`), runs an Engle-Granger-style residual ADF-1 test against the `-2.86` 5% critical value, estimates mean-reversion half-life, and outputs rolling spread z-scores (`LONG_SPREAD`, `SHORT_SPREAD`, `NEUTRAL`).
- **Momentum & Mean Reversion (`signal`):** 20-bar momentum, rolling z-score, realized volatility, and EWMA volatility (`lambda = 0.94`).
- **Factor Exposure (`factors`):** OLS beta, annualized alpha (%), `R2`, and idiosyncratic volatility vs `SPY` (US) or `^NSEI` (NSE).

## Safety

- Strictly advisory statistical research (`advisory_only: true`); never places orders or bypasses `$trader-risk` / `$trader-broker`.
- Education and tooling, not financial advice. Historical statistical relationships can break down.

## CLI Reference & Output Fields

| Subcommand | Key Flags | Primary Output Fields |
| --- | --- | --- |
| `pairs A B` | `--market us\|nse`, `--lookback`, `--entry-z`, `--offline`, `--json` | `pearson_return_corr`, `spearman_return_corr`, `hedge_ratio_beta`, `spread_zscore`, `cointegration` (`t_stat`, `cointegrated_5pct`, `half_life_bars`) |
| `signal SYMBOL` | `--market us\|nse`, `--lookback`, `--offline`, `--json` | `direction`, `momentum_20bar_pct`, `rolling_zscore`, `realized_vol_pct`, `ewma_vol_pct` |
| `factors SYMBOL` | `--benchmark`, `--market us\|nse`, `--offline`, `--json` | `beta`, `annualized_alpha_pct`, `r_squared`, `idiosyncratic_vol_pct`, `momentum_20bar_pct` |

## Error Handling

- **Exit code `0`**: Statistical computation completed.
- **Exit code `1`**: Insufficient aligned bars, zero-variance input, or fetch failure.
