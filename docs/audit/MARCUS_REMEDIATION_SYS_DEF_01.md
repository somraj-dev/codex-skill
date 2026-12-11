# MARCUS REMEDIATION — SYS-DEF-01
## Sell-Side Position Accounting

- **Defect ID:** `SYS-DEF-01`
- **Status:** `RESOLVED`
- **Modified Files:** `agents/hermes/paper_sim.py`
- **Verification Test:** `tests/test_marcus_remediation.py::TestMarcusRemediation::test_sys_def_01_sell_side_full_partial_sequential_and_rejections`

---

## 1. Root Cause

Prior to remediation, `agents/hermes/paper_sim.py::submit_orders()` did not implement complete sell-side position accounting: reducing existing long positions, calculating proceeds and realized P&L, applying transaction fees, updating cash and position lots, and rejecting oversells or invalid quantities/prices.

---

## 2. Implemented Changes

In `agents/hermes/paper_sim.py`:
- Added `_is_pos_finite(value)` to reject `bool`, non-finite (`NaN`/`inf`), zero, and negative prices and quantities.
- Added shared fill-execution helper `_execute_fill(...)` supporting both `buy` and `sell` sides:
  - **Buy side:** Deducts `qty * fill_price + fee` from cash, adds lot `{qty, entry_price, stop_price, target_price, opened_at}` to `pos["lots"]`, and updates `pos["qty"]` and average cost `pos["avg_price"]`.
  - **Sell side:**
    - Rejects sales exceeding available long position quantity (`short_selling` not permitted on paper ledger).
    - Computes `proceeds = fill_qty * fill_price - fee`.
    - Computes realized P&L using average cost basis (`realized_pnl = (fill_price - avg_cost) * fill_qty - fee`).
    - Credits `proceeds` to `cash`.
    - Reduces `pos["qty"]` and proportionally reduces `pos["lots"]` (removing depleted positions).
    - Records trade execution details in `ledger["trades"]` and `ledger["journal"]`.
  - **Duplicate & Risk Enforcement:** Preserves SHA-256 `trader-risk/check.py` `PASS` fingerprint verification and duplicate-execution prevention.

---

## 3. Verified Test Coverage

Executed `python -m unittest discover -s tests -p "test_marcus_remediation.py" -v`:
- `test_sys_def_01_sell_side_full_partial_sequential_and_rejections`: **PASS**
  - Covers partial position liquidation, sequential sell orders, full position liquidation, transaction fee accounting, realized profit and realized loss calculations, insufficient quantity rejection, invalid/zero/negative quantity and price rejection, and duplicate execution prevention.
- Existing `tests/test_marcus_paper_sim.py` (3 tests): **PASS** (`Ran 3 tests in 0.083s`, `OK`).
