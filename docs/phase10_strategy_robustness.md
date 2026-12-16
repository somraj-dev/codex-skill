# MARCUS Phase 10 — Strategy Robustness

- **IS/OOS Separation:** Chronological 70%/30% split (minimum 20 IS bars, 15 OOS bars).
- **Walk-Forward:** `phase3_validation.run_walkforward` when `bars >= 60`.
- **Parameter Sensitivity (`run_parameter_sensitivity`):** Perturbs `lookback` / `fast` / `slow` and flags `unstable=True` when Sharpe spread > `1.5`.
- **Execution Sensitivity (`run_execution_sensitivity`):** Tests 1x, 2x, 3x commission and slippage and flags `cost_fragile=True` if positive returns flip negative.
