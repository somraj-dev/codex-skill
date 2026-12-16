# MARCUS Phase 10 — Stage 7 Paper Execution, Accounting, Risk & Attribution

**Module:** `agents/hermes/paper_execution.py` (`PaperExecutionEngine`, `SCHEMA_VERSION = "7.0"`)  
**Mode:** `PAPER_SIM_ONLY`

---

## 1. Architecture & Execution Lifecycle

- Extends MARCUS's existing `paper_sim.py` (`order_fingerprint`), `bus.FileLock`, `verification_readiness.audit_safety_invariants()`, and `research_pipeline.ResearchToBacktestPipeline` without duplicating portfolio or risk registries.
- **10-State Order Lifecycle (`ORDER_STATUSES` & `VALID_TRANSITIONS`):**
  - `CREATED` -> `PENDING_APPROVAL` | `CANCELLED` | `REJECTED`
  - `PENDING_APPROVAL` -> `APPROVED` | `REJECTED` | `CANCELLED` | `EXPIRED`
  - `APPROVED` -> `SUBMITTED` | `CANCELLED` | `EXPIRED` | `REJECTED`
  - `SUBMITTED` -> `PARTIALLY_FILLED` | `FILLED` | `REJECTED` | `CANCELLED` | `EXPIRED` | `FAILED`
  - `PARTIALLY_FILLED` -> `PARTIALLY_FILLED` | `FILLED` | `CANCELLED` | `EXPIRED` | `FAILED`
  - Terminal states: `FILLED`, `REJECTED`, `CANCELLED`, `EXPIRED`, `FAILED`.
- Every order has an `idempotency_key`, `order_fingerprint`, SHA-256 `integrity_hash`, and immutable `order_events` audit entries.

## 2. Accounting & Transaction-Cost Assumptions

- **Weighted-Average Cost Basis:** On `BUY` fills, `new_avg = ((old_qty * old_avg) + (qty * exec_price) + total_cost) / new_qty`. On `SELL` fills, `gross_pnl = (exec_price - avg_cost) * qty`, `realized_pnl = gross_pnl - total_cost`, avoiding double-counting of costs.
- **Reserved Capital:** Approving a `BUY` order reserves `qty * limit_price + est_cost` from `available_cash` into `reserved_capital`. Cancelling, expiring, rejecting, or completing the order releases any unused reservation back to `available_cash`.
- **Execution Profiles (`EXECUTION_PROFILES`):** `optimistic`, `normal`, `conservative`, `stress` (`is_simulation_assumption = True`).
- **Transaction-Cost Profiles (`COST_PROFILES`):** `INDIA_EQUITY_DELIVERY`, `INDIA_EQUITY_INTRADAY`, `US_EQUITY_PAPER` with `effective_date`, `market_segment`, `source`, `version`, and `is_estimated = True`.

## 3. Capital Allocation, Risk Controls & Reconciliation

- **Capital Allocation (`allocate_capital`):** Supports `fixed`, `equal_weight`, and `risk_based` sizing constrained by `max_position_pct`, `max_portfolio_utilization`, `cash_reserve_pct`, and `max_simultaneous_positions`.
- **Portfolio Risk (`portfolio_risk`):** Computes `gross_exposure`, `net_exposure`, `cash_exposure`, `capital_utilization`, `instrument_concentration`, `strategy_concentration`, `current_drawdown`, `daily_loss_pct`, and breach flags, while explicitly reporting `missing_data` (never fabricating correlations or sector classifications).
- **Reconciliation (`reconcile_portfolio` & `repair_portfolio`):** Read-only by default; detects duplicate fills, orphan fills, position mismatches, and reserved-capital drift. `repair_portfolio(confirm=True)` records `before` and `after` snapshots in `repairs`.
- **Stress Testing (`run_execution_stress_test`):** Deterministic comparison across all 4 execution profiles, explicitly labeled `is_assumption_not_prediction = True`.

## 4. Stage 5 Research Integration & CLI Reference

- `propose_from_research(pipeline_id, ...)` accepts only `COMPLETED` + `RESEARCH_APPROVED` pipelines and creates a `PENDING_APPROVAL` proposal preserving `pipeline_id`, `dataset_identity`, and `config_hash` — never auto-approving or auto-executing.
- **CLI Commands:** `marcus paper portfolio|orders|order|fills|positions|execution|costs|--audit`, `marcus portfolio --performance|--exposure|--allocation|--attribution|--reconcile`, `marcus execution --profiles|--profile|--stress-test`, `marcus strategies --paper-performance`, `marcus trades --attribution`, `marcus risk --portfolio`, plus `/execution` and `/paper` slash routing.

## 5. Known Limitations

- Sector classifications and cross-asset covariance matrices are reported under `missing_data` when not configured.
- Simulated fills use OHLCV/bar-level slippage and participation assumptions rather than live L2 order-book matching.
- Transaction-cost schedules are versioned estimates (`is_estimated = True`), not live regulatory feeds.
