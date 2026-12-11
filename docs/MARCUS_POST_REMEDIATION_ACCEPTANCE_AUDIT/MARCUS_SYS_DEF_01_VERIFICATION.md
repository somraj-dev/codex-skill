# SYS-DEF-01 VERIFICATION — SELL-SIDE ACCOUNTING

- **Target:** `agents/hermes/paper_sim.py` (`_is_pos_finite`, `_execute_fill`, `submit_orders`)
- **Verdict:** **PASS**

---

## 1. Source Inspection Findings

- `_is_pos_finite` (lines 47–51): Rejects `bool`, non-numeric types, `NaN`/`inf`, `<= 0`.
- `_execute_fill` (lines 149–273):
  - Enforces `side in ("buy", "sell")`.
  - On `sell`: verifies `pos is not None` and `f_qty <= avail + 1e-9` (rejects oversell/shorting).
  - Computes average entry cost (`total_cost / avail`), proportional entry commission (`total_entry_comm * min(1.0, f_qty / avail)`), `proceeds = round(gross_notional - comm, 2)`, `realized_pnl = round(gross_pnl - entry_comm_alloc - comm, 2)`.
  - Updates `pf["cash"] = round(pf["cash"] + proceeds, 2)`.
  - Removes depleted position or scales `lots` proportionally via `keep_ratio = rem_shares / avail`.
  - Records `fill_rec` in `ledger["fills"]` and appends `"outcome"` entry to `journal.json`.

## 2. Independent Hand-Calculated Reference Verification

Executed isolated Python verification (`0` slippage, `0` spread, initial cash `$10,000.00`):
1. Buy 4 AAPL @ `$95.00` (comm `$1.00`) -> outlay `$381.00`, cash `$9,619.00`.
2. Buy 6 AAPL @ `$90.00` (comm `$1.00`) -> outlay `$541.00`, cash `$9,078.00`. Total cost `$920.00`, total entry comm `$2.00`, avg entry `$92.00`.
3. Sell 4 AAPL @ `$110.00` (comm `$1.00`):
   - Expected proceeds: `4 * 110.00 - 1.00 = $439.00`.
   - Expected cash: `9078.00 + 439.00 = $9,517.00`. **Observed:** `9517.0`.
   - Expected realized P&L: `(110.00 - 92.00) * 4 - (2.00 * 0.4) - 1.00 = 72.00 - 0.80 - 1.00 = $70.20`. **Observed:** `70.2`.
4. `test_sys_def_01_sell_side_full_partial_sequential_and_rejections` also verified sequential sales, full liquidation, realized loss, oversell rejection, invalid/zero/negative qty/price rejection, and duplicate execution prevention.
