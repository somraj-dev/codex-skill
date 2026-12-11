# Marcus Phase 4 — Task 4.4: Portfolio Risk Research

**Module:** `agents/hermes/phase4_risk.py`
**Tests:** `tests/test_marcus_phase4_risk.py`
**Dependencies:** Python 3.8+ standard library; optional read-only integration with `phase4_bootstrap.py`, `phase4_portfolio_research.py`, and `phase4_regime.py`.
**Mode:** `RESEARCH_ONLY` (never executes orders, authorizes trades, modifies risk limits, or bypasses `trader-risk/check.py`).

---

## 1. Public API

- `analyze_portfolio_drawdown(equity_curve, dates=None, min_observations=2)`
- `analyze_portfolio_exposure(weights, weight_kind="target_weights", exposure_history=None)`
- `analyze_portfolio_concentration(weights, categories=None)`
- `analyze_portfolio_scenarios(weights, scenarios, missing_shock_policy="reject", historical_returns=None)`
- `analyze_portfolio_risk(...)`

---

## 2. Mathematical Definitions & Conventions

### A. Drawdown & Recovery
- `running_peak[t] = max(equity[0], ..., equity[t])`
- `drawdown[t] = (running_peak[t] - equity[t]) / running_peak[t]`
- `recovery_status`: `"NEW_HIGH"` (`max_drawdown == 0.0`), `"RECOVERED"` (`current_drawdown == 0.0` after prior drawdown), `"ACTIVE_UNRECOVERED"` (`current_drawdown > 0.0`).
- Each episode records `peak_index`, `trough_index`, `recovery_index` (`None` if unrecovered), `drawdown_duration_bars` (`trough - peak`), `recovery_duration_bars` (`recovery - trough` or `None`), and `underwater_duration_bars`.

### B. Exposure
- `gross_exposure = sum(abs(weight_i))`
- `net_exposure = sum(weight_i)`
- `long_exposure = sum(max(weight_i, 0))`
- `short_exposure = sum(abs(min(weight_i, 0)))`
- `weight_kind` explicitly distinguishes `"target_weights"` from `"actual_holdings"`. Weights are not assumed to sum to `1.0`.

### C. Concentration
- Normalized using `"absolute_exposure_shares"`: `share_i = abs(weight_i) / gross_exposure`.
- `HHI = sum(share_i ** 2)` and `effective_holdings = 1 / HHI`.
- For portfolios with short positions (`short_exposure > 0`), `long_concentration` and `short_concentration` are reported separately in addition to aggregate absolute-share concentration.
- Zero gross exposure returns `status: "ZERO_EXPOSURE"` with `hhi: None` and `effective_holdings: None`.
- Category concentration is computed only when `categories` is explicitly provided; unmapped symbols are listed in `missing_categories`.

### D. Scenario & Stress Analysis
- `scenario_portfolio_return = sum(weight_i * shock_i)` over covered symbols.
- Missing shocks are **never** silently replaced with `0.0`:
  - `missing_shock_policy="reject"` (default): marks incomplete scenarios as `status: "INCOMPLETE_COVERAGE"` with `portfolio_return: None`.
  - `missing_shock_policy="partial_coverage"`: marks `status: "PARTIAL_COVERAGE"` and reports `coverage_ratio` and `missing_symbols`.

---

## 3. Research-Only Safety Boundary
`phase4_risk.py` performs retrospective and hypothetical risk research only. It does not place live or paper orders, alter `trader/config.json` or `agents/hermes/permissions.yaml`, or bypass `trader-risk/check.py`.

---

## 4. Verification Commands
```powershell
python -m unittest discover -s tests -p "test_marcus_phase4_risk.py" -v
python -m unittest discover -s tests -p "test_marcus_phase4_bootstrap.py" -v
python -m unittest discover -s tests -p "test_marcus_phase4_portfolio_research.py" -v
python -m unittest discover -s tests -p "test_marcus_phase4_regime.py" -v
python -m unittest discover -s tests
python -m unittest discover -s trader-nse-scanner/tests -t trader-nse-scanner -v
```
