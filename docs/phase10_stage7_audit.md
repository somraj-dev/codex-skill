# MARCUS Phase 10 — Stage 7 Pre-Implementation Audit & Plan

**Date:** 2026-12-16  
**Mode:** `PAPER_SIM_ONLY`  
**Baseline:** Stages 0–6 accepted (`124/124` tests passing across Stage 6, Phase 6A, Phase 9/9.1/9.2, Stage 1–5, E2E, `test_repo.py`, and `trader-nse-scanner/tests`).

---

## 1. Existing Infrastructure Inspected

1. **Paper Simulator (`agents/hermes/paper_sim.py`)**:
   - Implements `submit_orders()`, `step_positions()`, `order_fingerprint()`, `FileLock`, `PaperSimError`, `paper_sim_portfolio.json`, `paper_sim_ledger.json`, and `trader-journal/journal.json` logging.
   - **Gaps for Stage 7:** Lacks full 10-state order lifecycle (`CREATED`, `PENDING_APPROVAL`, `APPROVED`, `SUBMITTED`, `PARTIALLY_FILLED`, `FILLED`, `REJECTED`, `CANCELLED`, `EXPIRED`, `FAILED`), reserved capital tracking, configurable execution/transaction-cost profiles (Conservative/Normal/Optimistic/Stress + Indian-market charges with effective dates/sources), strategy-level attribution, reconciliation engine, and Stage 5 `RESEARCH_APPROVED -> PAPER_ORDER_PROPOSAL` integration.
2. **Safety & Risk (`agents/hermes/permissions.yaml`, `trader-risk/check.py`, `agents/hermes/verification_readiness.py`)**:
   - Immutable safety flags: `live_trading: false`, `autonomous_order_execution: false`, `modify_risk_limits: false`, `require_explicit_user_yes: true`, `require_sha256_risk_pass: true`.
   - `trader-risk/check.py` remains authoritative; Stage 6 `audit_safety_invariants()` passes.
3. **CLI & Handlers (`agents/hermes/marcus.py`, `cli/phase9_2_handlers.py`, `cli/command_registry.py`)**:
   - `portfolio`, `strategies`, `trades`, `risk`, and `stress-test` subparsers exist; `paper` and `execution` subparsers do not exist yet.

---

## 2. Stage 7 Implementation Plan & Dependency Map

1. **New Module: `agents/hermes/paper_execution.py`** (reuses `paper_sim.py` fingerprint/locking patterns, `bus.FileLock`, `trader-risk/check.py` / `permissions.yaml`, and `research_pipeline.py` outputs; no duplicate portfolio engine):
   - **Order Lifecycle & Persistent Execution Ledger (`paper_execution_ledger.json`):** 10-state FSM with strict transition validation, idempotency keys, SHA-256 integrity hashes, atomic writes, crash recovery, and audit trail (`order_events`, `fills`, `positions`, `cash_movements`, `costs`, `snapshots`, `approvals`, `risk_decisions`).
   - **Execution & Transaction-Cost Profiles:** `conservative`, `normal`, `optimistic`, `stress` + versioned Indian equity cost profile (brokerage, exchange txn, STT, GST, stamp duty with `effective_date`, `source`, `is_estimated=True`).
   - **Portfolio Accounting, Allocation & Risk:** Multi-strategy/multi-instrument positions, reserved capital, realized/unrealized P&L (FIFO/weighted-avg without double-counting), fixed/equal-weight/risk-based allocation, gross/net/cash exposure, concentration, drawdown/daily-loss gates.
   - **Reconciliation & Repair:** Read-only `reconcile_portfolio()` detecting missing/duplicate fills, position/cash/reserved-capital/realized-PnL mismatches, invalid transitions, corrupt state; explicit `repair_portfolio(confirm=True)` with before/after audit record.
   - **Stress Testing & Attribution:** Trade-, portfolio-, and strategy-level attribution; deterministic execution stress-test comparisons.
   - **Stage 5 Integration:** `propose_from_research(pipeline_id)` creating `PAPER_ORDER_PROPOSAL` (`PENDING_APPROVAL`) only from `RESEARCH_APPROVED` pipelines, requiring explicit user approval + risk pass before `execute_order()`.
2. **CLI Integration (`marcus.py`, `cli/phase9_2_handlers.py`, `cli/phase7_handlers.py`, `cli/command_registry.py`):**
   - Add `marcus paper ...`, `marcus execution ...`, and extend `portfolio`, `strategies`, `trades`, `risk` flags + `/paper` and `/execution` slash commands.
3. **Verification & Docs:** `tests/test_marcus_phase10_stage7_paper_execution.py` + Stage 7 documentation + full regression run.
