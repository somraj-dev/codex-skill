# MARCUS REMEDIATION — SYS-DEF-03
## Phase 4 Intelligence Integration into `runtime.py` & `phase3_loop.py`

- **Defect ID:** `SYS-DEF-03`
- **Status:** `RESOLVED`
- **Modified Files:** `agents/hermes/runtime.py`, `agents/hermes/phase3_loop.py`
- **Verification Test:** `tests/test_marcus_remediation.py::TestMarcusRemediation::test_sys_def_03_and_e2e_phase4_runtime_and_paper_lifecycle`

---

## 1. Root Cause

Prior to remediation, the accepted Phase 4 research modules (`phase4_bootstrap.py`, `phase4_portfolio_research.py`, `phase4_regime.py`, `phase4_risk.py`) were exposed through `phase4_cli.py` and `marcus.py`, but were not consumed by `agents/hermes/runtime.py` or `agents/hermes/phase3_loop.py`.

---

## 2. Implemented Changes

### A. `agents/hermes/runtime.py`
- `run_research_agent(...)`: Computes causal market regime analysis via `phase4_regime.analyze_regime(...)` and attaches `phase4_regime` metadata to generated hypotheses.
- `run_strategy_agent(...)`: Propagates `phase4_regime` onto the experiment payload (`exp_payload`).
- `run_risk_agent(...)`: Computes portfolio-level exposure and concentration diagnostics via `phase4_risk.analyze_portfolio_risk(...)` (`gross_exposure`, `hhi`, `effective_holdings`) using the sized quantity (`sized.get("qty", sized.get("shares", 0))`) alongside the authoritative `trader-risk/check.py` SHA-256 gate.
- `execute_objective_workflow(...)`: Computes multi-asset portfolio research via `phase4_portfolio_research.run_portfolio_research(...)` (explicit `equal_weight` policy) when `len(series_map) >= 2`.

### B. `agents/hermes/phase3_loop.py`
- `run_autonomous_research(...)`: When a tournament `winner` exists, attaches `phase4_intelligence` containing:
  - `phase4_regime` (`phase4_regime.analyze_regime`)
  - `phase4_temporal_bootstrap` (`phase4_bootstrap.analyze_temporal_bootstrap`)
  - `phase4_drawdown_risk` (`phase4_risk.analyze_portfolio_drawdown`)

### C. Safety Preservation
- Phase 4 outputs in `runtime.py` and `phase3_loop.py` are strictly advisory/analytical.
- `trader-risk/check.py` remains the final order-level risk authority.
- `agents/hermes/permissions.yaml` remains unchanged (`live_trading: false`, `autonomous_order_execution: false`, `modify_risk_limits: false`, `require_explicit_user_yes: true`, `require_sha256_risk_pass: true`).

---

## 3. Verified Test Coverage

Executed `python -m unittest discover -s tests -p "test_marcus_remediation.py" -v`:
- `test_sys_def_03_and_e2e_phase4_runtime_and_paper_lifecycle`: **PASS**
  - Verifies end-to-end consumption of `phase4_regime`, `phase4_risk`, `phase4_portfolio_research`, and `phase4_bootstrap` across `runtime.py` and `phase3_loop.py`, followed by `paper_sim` execution.
