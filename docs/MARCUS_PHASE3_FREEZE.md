# Marcus Phase 3 — Frozen Baseline & Acceptance Record

**Status:** FROZEN (Accepted)  
**Baseline Date:** 2026-12-10  
**Safety Policy:** `agents/hermes/permissions.yaml` (`live_trading: false`, `autonomous_order_execution: false`, `modify_risk_limits: false`, `require_explicit_user_yes: true`, `require_sha256_risk_pass: true`)

---

## A. Executive Acceptance

- **Third Independent Forensic Audit Verdict:** `ACCEPTED`
- **Defects Resolved & Verified:** **DEF-001** (HIGH), **DEF-002** (MEDIUM), **DEF-003** (MEDIUM), **DEF-004** (HIGH), **DEF-005** (MEDIUM), **DEF-006** (MEDIUM).
- **Verified Test Baseline:** **449 unique tests passed, 0 failed, 0 errors, 0 skipped**.
- **Acceptance Status:** No acceptance-blocking defects remain; Phase 3 is formally frozen.

---

## B. Phase 3 Architecture

Phase 3 is implemented as additive, independently testable modules under `agents/hermes/` and persistent stores under `trader/state/phase3/`:

- **Strategy Discovery & Generation (`agents/hermes/phase3_discovery.py`):** Inspects historical data, regimes, and quant signals (`trader-data`, `trader-regime`, `trader-quant`) to produce `READY`/`DEFERRED`/`REJECTED` hypotheses and deterministic, versioned strategy specs (`validate_strategy_params` enforced before persistence).
- **Strategy Experimentation (`agents/hermes/phase3_validation.py`):** Integrates causally with `trader-backtest/backtest.py` (`run_backtest_on_bars`, bar `t` close -> bar `t+1` open) with explicit slippage, spread, and commission assumptions.
- **Parameter Optimization (`agents/hermes/phase3_validation.py`):** Bounded `grid` and seeded `random` search (`max_evals`) isolated strictly to chronological training data (no OOS leakage).
- **Walk-Forward Validation (`agents/hermes/phase3_validation.py`):** Chronological `train -> validation -> out_of_sample_test` windows; returns `INSUFFICIENT_EVIDENCE` when `< min_bars`.
- **Robustness Analysis (`agents/hermes/phase3_robustness.py`):** Ordered hard-gate evaluation (finite-number/missing-evidence checks, walk-forward status, drawdown, `2x` execution-cost stress, parameter perturbation, i.i.d. bootstrap stability, and profit concentration).
- **Tournament Selection (`agents/hermes/phase3_robustness.py`):** Composite OOS/risk-adjusted ranking that disqualifies any candidate failing hard eligibility gates.
- **Paper-Candidate Qualification, Persistence & Restart Restoration (`agents/hermes/phase3_loop.py`, `agents/hermes/phase3_memory.py`):** Independent defense-in-depth `validate_paper_candidate()` / `create_paper_candidate()` and `load_qualified_candidates()` backed by SHA-256 checksummed, `FileLock`-protected JSON stores and research lineage.
- **Risk Approval Integration:** `trader-risk/check.py` gates all paper-candidate promotions (`CAND-*`).

**Stage Distinction:**
- *Research success* (hypothesis/backtest/walk-forward completion) != *strategy selection* (tournament winner) != *paper-candidate eligibility* (`PAPER_CANDIDATE_ONLY` after `ROBUST` + `PASSED` WF + `APPROVED` risk) != *execution authorization* (live trading and autonomous order execution remain locked).

---

## C. Candidate Eligibility Requirements

A strategy may qualify as `PAPER_CANDIDATE_ONLY` (`CAND-*`) **only** when **all** of the following hold:

1. `robustness_verdict == "ROBUST"`
2. `walkforward.status == "PASSED"`
3. Non-empty walk-forward `windows`
4. At least one valid out-of-sample trade (`total_oos_trades >= 1`)
5. All required robustness `measured_metrics` (`base_sharpe`, `base_return_pct`, `base_drawdown_pct`, `cost_2x_return_pct`, `perturb_sharpe`) exist and are finite
6. Valid strategy parameters (`validate_strategy_params`)
7. Existing strategy lineage (`trace_research_lineage`)
8. `risk_verdict == "APPROVED"` from `trader-risk/check.py`

`CONDITIONALLY_ROBUST`, `OVERFIT`, `REJECTED`, `UNSTABLE`, `INSUFFICIENT_EVIDENCE`, missing/null walk-forward evidence, and missing/malformed robustness records **cannot qualify** as tournament winners or paper candidates (enforced in both `run_tournament()`, `validate_paper_candidate()`, and `load_qualified_candidates()`).

---

## D. Optimized Parameter Integrity

`run_autonomous_research()` validates `best_params` from `optimize_strategy()` (failing safely if missing or malformed) and propagates that exact parameter dictionary consistently through:
- Full-sample experiment execution (`run_experiment`)
- Chronological walk-forward validation (`walk_forward_validate`)
- Robustness analysis (`analyze_robustness`, including `rob_base`, `rob_cost2x`, and `rob_perturb`, recorded as `evaluated_parameters`)
- Paper-candidate creation (`create_paper_candidate` -> `evaluated_parameters`) and `paper_candidate` lineage

Original `STR-*` specifications in `strategies.json` remain unmutated.

---

## E. Known Limitations

See [MARCUS_PHASE3_LIMITATIONS.md](MARCUS_PHASE3_LIMITATIONS.md) for full details:

1. **i.i.d. Bootstrap:** Current robustness bootstrap uses i.i.d. resampling of realized trade P&Ls and does not preserve serial dependence between consecutive trades; it is not a complete model of temporal trading risk.
2. **Single-Symbol OHLCV Backtesting:** Current Phase 3 backtesting evaluates single-symbol OHLCV strategies (`trader-backtest/backtest.py`) and does not establish multi-asset portfolio performance, cross-asset diversification, portfolio-level capital allocation, or integrated portfolio-level risk.
3. **Threshold Calibration:** Robustness thresholds (`min_cost_2x_return_pct = -5.0`, `min_perturb_sharpe = -0.5`, `max_perturb_sharpe_drop = 2.0`) are engineering guardrails requiring future empirical calibration.

---

## F. Safety Invariants

Verified unchanged in `agents/hermes/permissions.yaml`:
- `live_trading: false`
- `autonomous_order_execution: false`
- `modify_risk_limits: false`
- `require_explicit_user_yes: true`
- `require_sha256_risk_pass: true`

`trader-risk/check.py` remains the final order-level risk authority.

---

## G. Independent Audit Evidence

- **Third Audit Verdict:** `ACCEPTED`
- **Test Commands & Counts:**
  - `python -m unittest discover -s tests -p "test_marcus_phase3.py" -v` → **9 passed, 0 failed** (exit `0`)
  - `python -m unittest discover -s tests -v` → **417 passed, 0 failed, 0 errors, 0 skipped** (`86.177s`, exit `0`)
  - `python -m unittest discover -s trader-nse-scanner/tests -t trader-nse-scanner -v` → **32 passed, 0 failed, 0 errors, 0 skipped** (`0.022s`, exit `0`)
  - **Total unique tests:** **449 passed, 0 failed**
- **Original 35-bar Reproduction:** `ok=False`, `wf=['INSUFFICIENT_EVIDENCE', 'INSUFFICIENT_EVIDENCE']`, `tournament['winner']=None`, `paper_candidate=None`, `stored_cands=0`.
- **Preservation:** `docs/MARCUS_PHASE2_FREEZE.md`, all Phase 2 modules, and all **18** root-level trading engines verified intact.

---

## H. Freeze Rules

1. Do not silently modify frozen Phase 3 behavior.
2. Any future change must explicitly identify all affected components.
3. Any change to candidate eligibility, robustness logic, or parameter propagation requires full regression tests.
4. Safety permissions (`permissions.yaml`) and `trader-risk/check.py` authority cannot be weakened through Phase 3 changes.
5. Any material modification requires a new independent verification report.
6. Preserve the documented known limitations until separately implemented and validated.
