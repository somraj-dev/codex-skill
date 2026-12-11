# SYS-DEF-02 VERIFICATION — WORKING-ORDER LIFECYCLE & PARTIAL FILLS

- **Target:** `agents/hermes/paper_sim.py` (`ORDER_STATES`, `submit_orders`, `step_positions`, `cancel_working_order`)
- **Verdict:** **PASS**

---

## 1. Source Inspection Findings

- `ORDER_STATES` (lines 37–44): `("SUBMITTED", "WORKING", "PARTIALLY_FILLED", "FILLED", "CANCELLED", "REJECTED")`.
- `submit_orders` (lines 291–437):
  - Validates `fill_ratio in (0, 1]` and positive finite `max_fill_qty`.
  - Limit order price-condition gating (lines 387–393): buy limit with `ref_px > lim` or sell limit with `ref_px < lim` enters `WORKING` with `0` fills.
  - Partial fills (`max_fill_qty` / `fill_ratio`) transition order to `PARTIALLY_FILLED` and store in `ledger["working_orders"]`.
  - Duplicate fingerprint guard (`fp in existing_fps or fp in existing_orders`).
- `step_positions` (lines 440–570):
  - Evaluates only `WORKING` and `PARTIALLY_FILLED` orders; skips `FILLED`, `CANCELLED`, `REJECTED`.
  - Re-evaluates limit price conditions before filling.
  - Updates `avg_fill_price`, `filled_qty`, `remaining_qty`, `status` (`FILLED` when `remaining_qty <= 1e-6`).
- `cancel_working_order` (lines 276–288): Transitions active order to `CANCELLED` without altering prior fills; rejects cancellation of `FILLED`/`CANCELLED`/`REJECTED`.

## 2. Independent Lifecycle Verification

- Verified `WORKING` buy limit @ `$95.00` when market is `$100.00`: `step_positions()` produced `0` fills.
- Verified partial fill `4` shares @ `$95.00` (`PARTIALLY_FILLED`, cash `$9,619.00`).
- Verified completion `6` shares @ `$90.00` (`FILLED`, `avg_fill_price = 92.0`, `remaining_qty = 0.0`, cash `$9,078.00`).
- Verified repeated `step_positions()` on `FILLED` order produced `0` duplicate fills.
- Verified `WORKING -> CANCELLED` via `cancel_working_order()`: subsequent price drop below limit produced `0` fills.
- Note: On `PaperSimError` inside `_execute_fill`, `submit_orders` raises before `_write_json`, leaving `pf` and `ledger` unchanged on disk.
