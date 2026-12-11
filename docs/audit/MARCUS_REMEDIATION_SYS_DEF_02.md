# MARCUS REMEDIATION — SYS-DEF-02
## Deterministic Working-Order Lifecycle & Partial Fills

- **Defect ID:** `SYS-DEF-02`
- **Status:** `RESOLVED`
- **Modified Files:** `agents/hermes/paper_sim.py`
- **Verification Test:** `tests/test_marcus_remediation.py::TestMarcusRemediation::test_sys_def_02_working_orders_partial_fills_and_cancellation`

---

## 1. Root Cause

Prior to remediation, `agents/hermes/paper_sim.py` did not model deterministic working-order lifecycle states or partial-fill progression across `submit_orders()` and `step_positions()`.

---

## 2. Implemented Changes

In `agents/hermes/paper_sim.py`:
- Defined `ORDER_STATES`:
  - `SUBMITTED`
  - `WORKING`
  - `PARTIALLY_FILLED`
  - `FILLED`
  - `CANCELLED`
  - `REJECTED`
- Updated `submit_orders(...)`:
  - Validates order fields, prices, quantities, and SHA-256 risk gate before storing order records in `ledger["orders"]`.
  - Tracks `requested_qty`, `filled_qty`, `remaining_qty`, and `status`.
  - Supports deterministic partial-fill simulation via `max_fill_qty` / `fill_ratio`, transitioning orders to `WORKING`, `PARTIALLY_FILLED`, or `FILLED`, and applying fills through `_execute_fill(...)`.
- Updated `step_positions(...)`:
  - Evaluates active `WORKING` and `PARTIALLY_FILLED` orders against market bar prices, progressing fills deterministically up to `FILLED` when triggered.
- Added `cancel_working_order(...)`:
  - Cancels active `SUBMITTED`, `WORKING`, or `PARTIALLY_FILLED` orders cleanly, transitioning their state to `CANCELLED` without altering already-settled fills.

---

## 3. Verified Test Coverage

Executed `python -m unittest discover -s tests -p "test_marcus_remediation.py" -v`:
- `test_sys_def_02_working_orders_partial_fills_and_cancellation`: **PASS**
  - Covers `SUBMITTED` -> `WORKING` -> `PARTIALLY_FILLED` -> `FILLED` progression, `requested_qty` / `filled_qty` / `remaining_qty` tracking, `step_positions()` bar evaluation, and `cancel_working_order()` cancellation semantics.
