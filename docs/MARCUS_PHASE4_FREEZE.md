# Marcus Phase 4 — Formal Acceptance & Frozen Baseline Record

**Status:** `PHASE 4 — ACCEPTED WITH DOCUMENTED LIMITATIONS — FROZEN`  
**Baseline Date:** 2026-12-10  
**Safety Policy:** `agents/hermes/permissions.yaml` (`live_trading: false`, `autonomous_order_execution: false`, `modify_risk_limits: false`, `require_explicit_user_yes: true`, `require_sha256_risk_pass: true`)

---

## A. Executive Acceptance

- **Final Integration & Acceptance Audit Verdict:** `PHASE 4 ACCEPTED WITH DOCUMENTED LIMITATIONS`
- **Deliverables Accepted:** All five Phase 4 tasks (Tasks 4.1–4.5) have passed independent task-level and cross-component integration audits.
- **Verified Test Baseline:** **516 unique tests passed** (484 main suite + 32 NSE scanner suite), 0 failed, 0 errors, 0 skipped, 0 deselected.
- **Findings Summary:** Zero CRITICAL, zero HIGH, and zero MEDIUM findings; **six residual LOW findings** (`FINDING-43C-01`, `FINDING-44-01`, `FINDING-44-02`, `FINDING-44-03`, `FINDING-45-01`, `FINDING-45-02`) are explicitly preserved below.

---

## B. Architecture and Module Inventory

Phase 4 is implemented as additive, Python 3.8+ standard-library-only modules under `agents/hermes/`:

- **`agents/hermes/phase4_bootstrap.py` (Task 4.1):** Temporal block bootstrap engine implementing Moving Block Bootstrap (`moving_block`), Circular Block Bootstrap (`circular_block`), and Politis-Romano Stationary Bootstrap (`stationary_bootstrap`) via `analyze_temporal_bootstrap(...)`.
- **`agents/hermes/phase4_portfolio_research.py` (Task 4.2):** Multi-asset portfolio research engine (`run_portfolio_research(...)`) providing strict `inner_join` / `strict_complete` alignment (no forward-fill or zero-fill), explicit weighting, compounded equity/drawdown, exact sequential symbol-contribution reconciliation, exposure/HHI concentration, pairwise correlation, and Task 4.1 bootstrap integration.
- **`agents/hermes/phase4_regime.py` (Task 4.3):** Causal market regime intelligence engine (`analyze_regime(...)`, `analyze_multi_asset_regime(...)`) computing strictly causal (`bars[0..t]`) Kaufman Efficiency Ratio, SMA/momentum, expanding volatility percentiles, transition/duration metrics, and both contemporaneous and 1-bar-lagged portfolio attribution.
- **`agents/hermes/phase4_risk.py` (Task 4.4):** Research-only portfolio risk engine (`analyze_portfolio_drawdown(...)`, `analyze_portfolio_exposure(...)`, `analyze_portfolio_concentration(...)`, `analyze_portfolio_scenarios(...)`, `analyze_portfolio_risk(...)`) with explicit `reject` vs. `partial_coverage` missing-shock policies and optional Task 4.1–4.3 integrations.
- **`agents/hermes/phase4_cli.py` (Task 4.5):** Read-only CLI input parsing, validation, formatting, and dispatch helpers bridging Marcus CLI/shell to Tasks 4.1–4.4.
- **`agents/hermes/marcus.py` (Task 4.5 CLI integration):** Registers `block-bootstrap`, `portfolio-research`, `regime-report`, and `portfolio-risk` (and `/`-prefixed interactive shell equivalents) in `_CLI_COMMANDS`, `_help_text()`, `handle_shell_line()`, `_dispatch_command()`, `build_parser()`, and `main()`.

---

## C. Task-Level Acceptance Record

| Task | Module | Verdict | Tests | Documentation |
|---|---|---|---:|---|
| 4.1 | `agents/hermes/phase4_bootstrap.py` | `ACCEPTED` | 8 | [MARCUS_PHASE4_SPECIFICATION.md](MARCUS_PHASE4_SPECIFICATION.md) |
| 4.2 | `agents/hermes/phase4_portfolio_research.py` | `ACCEPTED` | 18 | [MARCUS_PHASE4_SPECIFICATION.md](MARCUS_PHASE4_SPECIFICATION.md) |
| 4.3 | `agents/hermes/phase4_regime.py` | `ACCEPTED WITH DOCUMENTED LIMITATIONS` | 24 | [MARCUS_PHASE4_SPECIFICATION.md](MARCUS_PHASE4_SPECIFICATION.md) |
| 4.4 | `agents/hermes/phase4_risk.py` | `ACCEPTED WITH DOCUMENTED LIMITATIONS` | 10 | [MARCUS_PHASE4_TASK44.md](MARCUS_PHASE4_TASK44.md) |
| 4.5 | `agents/hermes/phase4_cli.py`, `agents/hermes/marcus.py` | `ACCEPTED WITH DOCUMENTED LIMITATIONS` | 7 | [MARCUS_PHASE4_TASK45.md](MARCUS_PHASE4_TASK45.md) |

### Inherited Limitations
- **Task 4.1:** i.i.d. bootstrap limitations remain documented where applicable; temporal block bootstrap does not eliminate all statistical assumptions.
- **Task 4.2:** Static-weight retrospective simulation limitations and possible survivorship bias remain documented.
- **Task 4.3:** `rolling_drawdown` is retained as a compatibility alias for `expanding_drawdown` (expanding peak from bar `0`); default `benchmark_symbol=None` depends on input dict insertion order (`first_input_symbol`) unless explicitly specified; `confidence` is a deterministic indicator-margin heuristic, not a calibrated probability; contemporaneous attribution (`regime[t] -> return[t]`) is retrospective descriptive analysis only, distinct from causal 1-bar lagged attribution (`regime[t-1] -> return[t]`).
- **Task 4.4:** `weight_kind="actual_holdings"` is caller-asserted metadata (not independently verified against market values and cash); `partial_coverage` ratio is based on symbol count; partial scenario returns are unnormalized covered-symbol contributions; drawdown requires strictly positive equity; deterministic scenarios do not model tail correlation, liquidity, or slippage; historical stress coverage limitations remain documented.

---

## D. Cross-Component Contracts

Independently verified integration paths:
- **Task 4.1 -> Task 4.2:** `run_portfolio_research(...)` invokes `analyze_temporal_bootstrap(..., series_kind="portfolio_return", convention="compounded")`, propagating `INSUFFICIENT_EVIDENCE` when `< 60` aligned bars exist without fabricating estimates.
- **Task 4.2 -> Task 4.3:** `analyze_multi_asset_regime(...)` delegates aligned return aggregation to `run_portfolio_research(...)` and preserves both `attribution_timing: "contemporaneous"` and `lagged_attribution_timing: "lagged_1_bar"`.
- **Tasks 4.1–4.3 -> Task 4.4:** `analyze_portfolio_risk(...)` reuses Task 4.2 alignment/returns, labels Task 4.1 outputs as `source: "phase4_bootstrap_estimate"`, and preserves Task 4.3 timing metadata without converting retrospective attribution into predictive signals.
- **Tasks 4.1–4.4 -> Task 4.5 CLI:** `marcus.py` and `phase4_cli.py` validate inputs, preserve `None` / `INSUFFICIENT_EVIDENCE` / `INCOMPLETE_COVERAGE` semantics, and remain strictly isolated from execution pathways.

---

## E. CLI Reference

Four accepted research-only commands (usable directly or with `/` in the interactive Marcus shell):

- **`block-bootstrap` (Task 4.1):**
  ```powershell
  python agents/hermes/marcus.py block-bootstrap --input returns.json --method stationary_bootstrap --block-length 5 --n-boot 500 --seed 42 --json
  /block-bootstrap --returns 0.01,-0.02,0.015 --series-kind trade_pnl
  ```
- **`portfolio-research` (Task 4.2):**
  ```powershell
  python agents/hermes/marcus.py portfolio-research --input portfolio.json --weights AAPL=0.6,MSFT=0.4 --alignment inner_join --periods-per-year 252 --risk-free-rate 0.04
  /portfolio-research --input C:/path/to/portfolio.json --equal-weight --alignment strict_complete
  ```
- **`regime-report` (Task 4.3):**
  ```powershell
  python agents/hermes/marcus.py regime-report --input spy_bars.json --symbol SPY --trend-window 20 --vol-window 20
  /regime-report --input C:/path/to/multi_bars.json --benchmark SPY --alignment inner_join
  ```
- **`portfolio-risk` (Task 4.4):**
  ```powershell
  python agents/hermes/marcus.py portfolio-risk --input risk.json --missing-shock-policy reject --run-bootstrap --seed 42
  /portfolio-risk --input C:/path/to/risk.json --missing-shock-policy partial_coverage
  ```

**Windows Interactive-Shell Limitation:** `marcus.py` uses `shlex.split(raw)` in POSIX mode (`posix=True`), which strips unquoted backslashes (`\`) in Windows paths. Users must pass forward slashes (`C:/...`) or quoted paths inside the interactive shell. This limitation remains open and documented.

---

## F. Safety Invariants

Verified unchanged in `agents/hermes/permissions.yaml`:

```json
{
  "live_trading": false,
  "autonomous_order_execution": false,
  "modify_risk_limits": false,
  "require_explicit_user_yes": true,
  "require_sha256_risk_pass": true
}
```

- No broker or exchange API integration exists in any Phase 4 module.
- No order placement, order modification, autonomous execution, or risk-limit modification is permitted.
- `trader-risk/check.py` remains the authoritative final order-level risk gate.

---

## G. Residual LOW Findings

All six residual LOW findings from independent audits are preserved without silent modification:

1. **`FINDING-43C-01` (Test Coverage Gap — `tests/test_marcus_phase4_regime.py`):** `test_28` tests zero prior volatility but does not assert exact `volatility_percentile` tie values or exact `25.0`/`75.0` boundary thresholds.
2. **`FINDING-44-01` (Documented Limitation — `agents/hermes/phase4_risk.py`):** `weight_kind="actual_holdings"` is caller-asserted metadata and is not independently verified against market values and cash.
3. **`FINDING-44-02` (Documented Limitation — `agents/hermes/phase4_risk.py`):** Under `missing_shock_policy="partial_coverage"`, `coverage_ratio` is computed by symbol count without separate `covered_weight`/`uncovered_weight` totals.
4. **`FINDING-44-03` (Test Coverage Gap — `tests/test_marcus_phase4_risk.py`):** `historical_stress` output fields (`worst_period`, `best_period`) lack dedicated assertions in `test_marcus_phase4_risk.py`.
5. **`FINDING-45-01` (Documentation Omission — `docs/MARCUS_PHASE4_TASK45.md`):** Windows interactive-shell `shlex.split` unquoted-backslash limitation was omitted from `docs/MARCUS_PHASE4_TASK45.md` (captured here in Section E).
6. **`FINDING-45-02` (Test Coverage Gap — `tests/test_marcus_phase4_cli.py`):** Dedicated assertions for `portfolio-risk` standalone `equity_curve` mode and `portfolio-research --equal-weight` are absent from `tests/test_marcus_phase4_cli.py` (verified in the independent cross-component integration audit).

---

## H. Regression Evidence

Executed independently during the Phase 4 Final Integration & Acceptance Audit (all exit codes `0`, 0 failures, 0 errors, 0 skipped, 0 deselected):

- **Task 4.1 (`python -m unittest discover -s tests -p "test_marcus_phase4_bootstrap.py" -v`):** 8 passed
- **Task 4.2 (`python -m unittest discover -s tests -p "test_marcus_phase4_portfolio_research.py" -v`):** 18 passed
- **Task 4.3 (`python -m unittest discover -s tests -p "test_marcus_phase4_regime.py" -v`):** 24 passed
- **Task 4.4 (`python -m unittest discover -s tests -p "test_marcus_phase4_risk.py" -v`):** 10 passed
- **Task 4.5 (`python -m unittest discover -s tests -p "test_marcus_phase4_cli.py" -v`):** 7 passed
- **Phase 4 Focused Total:** **67 passed**
- **Marcus Shell (`python -m unittest discover -s tests -p "test_marcus_shell.py" -v`):** 8 passed
- **Full Main Suite (`python -m unittest discover -s tests`):** **484 passed**
- **NSE Scanner Suite (`python -m unittest discover -s trader-nse-scanner/tests -t trader-nse-scanner -v`):** **32 passed**
- **Combined Unique Tests:** **516 passed** (`484 + 32`, non-overlapping)
- **Git Whitespace (`git diff --check`):** exit code `0`

---

## I. Freeze Rules

- Phase 4 research logic (`phase4_bootstrap.py`, `phase4_portfolio_research.py`, `phase4_regime.py`, `phase4_risk.py`, `phase4_cli.py`, and Phase 4 CLI integration in `marcus.py`) is **frozen**.
- Any modification requires explicit authorization, focused regression tests, and a full main + NSE suite run.
- Safety permissions in `agents/hermes/permissions.yaml` must remain unchanged; no Phase 4 feature may introduce execution pathways.
- All documented limitations and residual LOW findings must remain recorded until explicitly remediated and independently verified.
- Phase 2 and Phase 3 frozen baselines and all 18 root-level `trader-*` engines must remain untouched without separate authorization.

---

## J. Final Phase Status

**`PHASE 4 — ACCEPTED WITH DOCUMENTED LIMITATIONS — FROZEN`**

Acceptance basis: Independent Phase 4 Final Integration & Acceptance Audit (`PHASE 4 FINAL AUDIT COMPLETED — AWAITING FINAL ACCEPTANCE DECISION`), verifying all five tasks (4.1–4.5), cross-component integration, research-only safety boundaries, and 516 unique passing tests.
