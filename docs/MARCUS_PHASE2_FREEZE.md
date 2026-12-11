# Marcus Phase 2 — Frozen Baseline

**Status:** FROZEN (Accepted)  
**Baseline Date:** 2026-12-10  
**Safety Policy:** `agents/hermes/permissions.yaml` (`live_trading: false`, `autonomous_order_execution: false`, `modify_risk_limits: false`, `require_explicit_user_yes: true`, `require_sha256_risk_pass: true`)

## Frozen Components
- **18 Root-Level Trading Engines:** `trader-data`, `trader-scanner`, `trader-nse-scanner`, `trader-news`, `trader-quant`, `trader-regime`, `trader-entry`, `trader-exit`, `trader-timemachine`, `trader-backtest`, `trader-budget`, `trader-risk`, `trader-broker`, `trader-alerts`, `trader-analyst`, `trader-pelosi`, `trader-portfolio`, `trader-journal`.
- **Phase 1 & Phase 2 Marcus Runtime (`agents/hermes/`):**
  - `bus.py`, `runner.py`, `paper_sim.py`, `orchestrator.py`, `monitor_loop.py`
  - `intelligence.py`, `session.py`, `hermes_bridge.py`, `integrations.py`
  - `memory.py`, `registry.py`, `runtime.py`, `nl_router.py`, `marcus.py`

## Verified Test Baseline
- `python -m unittest discover -s tests -v` → **408 passed, 0 failed**
- `python -m unittest discover -s trader-nse-scanner/tests -t trader-nse-scanner -v` → **32 passed, 0 failed**
- **Total unique tests:** **440 passed, 0 failed**

## Phase 3 Additive Rule
Phase 3 subsystems (Strategy Discovery, Strategy Generation, Parameter Optimization, Walk-Forward Validation, Robustness Analysis, Strategy Tournament, Autonomous Research Loop) are implemented as additive, independently testable modules under `agents/hermes/` and wired into `marcus.py` / `nl_router.py` without altering Phase 2 contracts, risk gates, or safety policies.
