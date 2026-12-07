---
name: trader-backtest
description: >-
  General-purpose event-driven strategy backtesting engine for US and Indian
  NSE equities. Supports multi-year bars, commissions, slippage, spread and
  liquidity participation limits, walk-forward out-of-sample testing, parameter
  sensitivity grids, and benchmark comparisons without look-ahead bias.
metadata:
  author: somraj-dev
  version: "1.0.0"
---

# trader-backtest

Causal bar-by-bar backtesting engine (signals at bar `t` close fill at bar `t+1` open).

## Script & Relative Paths

- Script path from repository root: `trader-backtest/backtest.py`
- Script path relative to this `SKILL.md`: `../../../trader-backtest/backtest.py`

```powershell
python trader-backtest/backtest.py run trader-backtest/strategy.example.yaml --json
python trader-backtest/backtest.py walk-forward RELIANCE.NS --market nse --train-bars 60 --test-bars 30
python trader-backtest/backtest.py sensitivity AAPL --param fast_period --values 5,10,20
```

## Disclaimer

Historical backtests and walk-forward simulations do not guarantee future performance.

## Built-In Strategies & Execution Model

- **`sma_cross`**: Fast/slow simple moving average crossover (`fast_period`, `slow_period`).
- **`momentum_breakout`**: Donchian-style prior-bar high breakout with prior-bar low exit (`lookback`, `exit_lookback`).
- **`mean_reversion_zscore`**: Rolling z-score entry/exit (`lookback`, `entry_z`, `exit_z`).
- **Causal Execution:** Signals evaluated at bar `t` close are filled at bar `t+1` open with configurable `slippage_bps`, `spread_bps`, `commission_per_share`, `min_commission`, and `max_volume_participation_pct`.

## Inputs & Outputs

| Artifact | Role |
| --- | --- |
| `trader-backtest/strategy.example.yaml` | Strategy YAML/JSON configuration template. |
| `trader-backtest/config.example.json` | Default capital, slippage, spread, and commission assumptions. |
| `backtest_result` (`--json`) | Versioned (`1.0.0`) metrics, benchmark comparison, trades, and assumptions. |

## Safety

- Research and simulation only; never places live or paper broker orders.
- Static symbol lists carry an explicit survivorship-bias warning.

## Error Handling

- **Exit code `0`**: Backtest, walk-forward, or sensitivity run completed.
- **Exit code `1`**: Missing config/symbol, insufficient bars, or invalid strategy parameters.
