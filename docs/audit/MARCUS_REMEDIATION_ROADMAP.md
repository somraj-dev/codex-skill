# MARCUS — PRIORITIZED REMEDIATION ROADMAP

## Priority 1 (Required for Unconditional Phase 5 Paper-Trading Readiness)
1. **Paper Simulator Completeness (`SYS-DEF-01`, `SYS-DEF-02`):**
   - **Files:** `agents/hermes/paper_sim.py`, `tests/test_marcus_paper_sim.py`
   - **Action:** Add explicit `side == "sell"` short-entry rejection or short-lot accounting, evaluate `ledger["working_orders"]` against updated prices in `step_positions()`, and add optional partial-fill / liquidity-cap simulation.
   - **Acceptance Criteria:** Working limit orders transition cleanly to filled/cancelled, sell entries cannot silently skip position updates, and all paper-sim tests pass.

## Priority 2 (Phase 4 -> Runtime/Phase 3 Integration)
2. **Connect Phase 4 Intelligence into `runtime.py` / `phase3_loop.py` (`SYS-DEF-03`):**
   - **Files:** `agents/hermes/runtime.py`, `agents/hermes/phase3_loop.py`
   - **Action:** Optionally consume `phase4_bootstrap.py`, `phase4_regime.py`, and `phase4_risk.py` inside `run_validation_agent` / `run_risk_agent` / `phase3_loop.py` behind explicit feature flags while preserving frozen Phase 2/3 baselines.

## Priority 3 (CLI & Coverage Polish)
3. **Wire Monitoring & Consolidate Residual LOW Findings (`SYS-DEF-04`, `FINDING-43C-01`, `FINDING-44-03`, `FINDING-45-01`, `FINDING-45-02`):**
   - Expose `monitor_loop` status/cycle safely in `marcus.py`, document Windows `shlex.split` in `MARCUS_PHASE4_TASK45.md`, and add the 3 missing test assertions.
