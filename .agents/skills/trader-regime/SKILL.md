---
name: trader-regime
description: >-
  Market regime detection for US (SPY) and Indian NSE (^NSEI) markets.
  Identifies trending vs. ranging markets (Kaufman Efficiency Ratio), high vs.
  low volatility percentiles, risk-on vs. risk-off sentiment, and market
  breadth. Strictly advisory; never alters risk limits automatically.
metadata:
  author: somraj-dev
  version: "1.0.0"
---

# trader-regime

Advisory market regime classifier. Outputs `regime_state` (`auto_modify_risk: false`).

## Script & Relative Paths

- Script path from repository root: `trader-regime/regime.py`
- Script path relative to this `SKILL.md`: `../../../trader-regime/regime.py`

```powershell
python trader-regime/regime.py overview --market all
python trader-regime/regime.py detect --market nse --json
```

## Regime Classifications

- **Trend Regime:** `TRENDING_UP`, `TRENDING_DOWN`, or `RANGING` using 20-bar Kaufman Efficiency Ratio (`er_trending_threshold = 0.30`) and 20/50 SMA alignment.
- **Volatility Regime:** `HIGH_VOL` (>= 75th percentile), `NORMAL_VOL`, or `LOW_VOL` (<= 25th percentile) of rolling 20-day annualized realized volatility.
- **Risk Sentiment & Breadth:** `RISK_ON`, `NEUTRAL`, or `RISK_OFF` combining benchmark trend, volatility regime, and optional basket breadth (`% > 20-SMA`).

## Safety

- Strictly advisory (`auto_modify_risk: false`): **never** alters `trader/config.json`, position sizing, or `$trader-risk` limits automatically.
- Education and tooling, not financial advice.

## CLI Reference & Output Fields

| Subcommand | Key Flags | Primary Output Fields |
| --- | --- | --- |
| `detect` | `--market us\|nse`, `--benchmark`, `--breadth`, `--offline`, `--json` | `trend_regime`, `vol_regime`, `risk_sentiment`, `trend_strength_er`, `realized_vol_20d_pct`, `vol_percentile`, `breadth_above_sma20_pct` |
| `overview` | `--market us\|nse\|all`, `--range`, `--offline`, `--json` | `regimes` list for US (`SPY`) and NSE (`^NSEI`) |

## Error Handling

- **Exit code `0`**: Regime state classified successfully.
- **Exit code `1`**: Insufficient bars (< 25) or fetch failure.

## Output Contract

- `regime_state` (`schema_version: "1.0.0"`): Includes `as_of`, `market`, `benchmark`, `trend_regime`, `vol_regime`, `risk_sentiment`, `metrics`, and `auto_modify_risk: false`.
