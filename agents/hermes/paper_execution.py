#!/usr/bin/env python3
"""MARCUS Phase 10 Stage 7 — Portfolio Paper Execution, Accounting, Risk & Attribution.

Python 3.8+ standard-library only. PAPER_SIM_ONLY.
Never submits live broker orders, never enables autonomous execution,
and always fails closed if safety invariants are violated.
"""

import hashlib
import json
import math
import os
import sys
import uuid
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bus  # noqa: E402
from paper_sim import order_fingerprint  # noqa: E402
from verification_readiness import audit_safety_invariants  # noqa: E402

UTC = timezone.utc
SCHEMA_VERSION = "7.0"

ORDER_STATUSES = (
    "CREATED",
    "PENDING_APPROVAL",
    "APPROVED",
    "SUBMITTED",
    "PARTIALLY_FILLED",
    "FILLED",
    "REJECTED",
    "CANCELLED",
    "EXPIRED",
    "FAILED",
)

TERMINAL_ORDER_STATUSES = ("FILLED", "REJECTED", "CANCELLED", "EXPIRED", "FAILED")

VALID_TRANSITIONS = {
    "CREATED": ("PENDING_APPROVAL", "CANCELLED", "REJECTED"),
    "PENDING_APPROVAL": ("APPROVED", "REJECTED", "CANCELLED", "EXPIRED"),
    "APPROVED": ("SUBMITTED", "CANCELLED", "EXPIRED", "REJECTED"),
    "SUBMITTED": ("PARTIALLY_FILLED", "FILLED", "REJECTED", "CANCELLED", "EXPIRED", "FAILED"),
    "PARTIALLY_FILLED": ("PARTIALLY_FILLED", "FILLED", "CANCELLED", "EXPIRED", "FAILED"),
    "FILLED": (),
    "REJECTED": (),
    "CANCELLED": (),
    "EXPIRED": (),
    "FAILED": (),
}

EXECUTION_PROFILES = {
    "optimistic": {
        "name": "optimistic",
        "slippage_bps": 1.0,
        "spread_bps": 1.0,
        "max_participation_pct": 1.0,
        "partial_fill_ratio": 1.0,
        "latency_ms": 50,
        "reject_on_illiquid": False,
        "is_simulation_assumption": True,
        "description": "Low-friction best-case paper simulation assumption.",
    },
    "normal": {
        "name": "normal",
        "slippage_bps": 5.0,
        "spread_bps": 3.0,
        "max_participation_pct": 0.10,
        "partial_fill_ratio": 1.0,
        "latency_ms": 150,
        "reject_on_illiquid": False,
        "is_simulation_assumption": True,
        "description": "Baseline paper simulation assumption.",
    },
    "conservative": {
        "name": "conservative",
        "slippage_bps": 12.0,
        "spread_bps": 6.0,
        "max_participation_pct": 0.05,
        "partial_fill_ratio": 0.75,
        "latency_ms": 350,
        "reject_on_illiquid": True,
        "is_simulation_assumption": True,
        "description": "Conservative slippage and partial-fill assumption.",
    },
    "stress": {
        "name": "stress",
        "slippage_bps": 35.0,
        "spread_bps": 15.0,
        "max_participation_pct": 0.02,
        "partial_fill_ratio": 0.50,
        "latency_ms": 1200,
        "reject_on_illiquid": True,
        "is_simulation_assumption": True,
        "description": "Adverse stress-test execution assumption.",
    },
}

COST_PROFILES = {
    "INDIA_EQUITY_DELIVERY": {
        "profile_id": "INDIA_EQUITY_DELIVERY",
        "market_segment": "NSE_EQ_DELIVERY",
        "currency": "INR",
        "effective_date": "2024-10-01",
        "version": "1.0",
        "source": "Configured MARCUS paper-sim estimate (not a live regulatory schedule)",
        "is_estimated": True,
        "brokerage_bps": 0.0,
        "brokerage_flat_max": 20.0,
        "exchange_txn_bps": 0.322,
        "stt_buy_bps": 10.0,
        "stt_sell_bps": 10.0,
        "gst_pct_on_fees": 18.0,
        "stamp_duty_buy_bps": 1.5,
    },
    "INDIA_EQUITY_INTRADAY": {
        "profile_id": "INDIA_EQUITY_INTRADAY",
        "market_segment": "NSE_EQ_INTRADAY",
        "currency": "INR",
        "effective_date": "2024-10-01",
        "version": "1.0",
        "source": "Configured MARCUS paper-sim estimate (not a live regulatory schedule)",
        "is_estimated": True,
        "brokerage_bps": 3.0,
        "brokerage_flat_max": 20.0,
        "exchange_txn_bps": 0.322,
        "stt_buy_bps": 0.0,
        "stt_sell_bps": 2.5,
        "gst_pct_on_fees": 18.0,
        "stamp_duty_buy_bps": 0.3,
    },
    "US_EQUITY_PAPER": {
        "profile_id": "US_EQUITY_PAPER",
        "market_segment": "US_EQ",
        "currency": "USD",
        "effective_date": "2025-01-01",
        "version": "1.0",
        "source": "Configured MARCUS paper-sim estimate",
        "is_estimated": True,
        "brokerage_bps": 0.5,
        "brokerage_flat_max": 0.0,
        "exchange_txn_bps": 0.2,
        "stt_buy_bps": 0.0,
        "stt_sell_bps": 0.0,
        "gst_pct_on_fees": 0.0,
        "stamp_duty_buy_bps": 0.0,
    },
}


class PaperExecutionError(RuntimeError):
    """Raised on invalid paper order lifecycle, safety gate, or accounting errors."""


def _utc_iso(now_utc=None):
    return (now_utc or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256_obj(obj):
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _atomic_write_json(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "{0}.{1}.tmp".format(path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, default=str)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def compute_transaction_costs(notional, side, cost_profile_name="INDIA_EQUITY_DELIVERY", cost_multiplier=1.0):
    """Compute transparent estimated transaction costs for a simulated fill."""
    prof = COST_PROFILES.get(cost_profile_name) or COST_PROFILES["INDIA_EQUITY_DELIVERY"]
    n = max(0.0, float(notional))
    s = str(side).upper()
    mult = max(0.0, float(cost_multiplier))

    raw_brok = n * (prof["brokerage_bps"] / 10000.0)
    if prof["brokerage_flat_max"] > 0 and raw_brok > 0:
        brokerage = min(raw_brok, prof["brokerage_flat_max"])
    else:
        brokerage = raw_brok
    exchange_txn = n * (prof["exchange_txn_bps"] / 10000.0)
    stt_bps = prof["stt_buy_bps"] if s == "BUY" else prof["stt_sell_bps"]
    stt = n * (stt_bps / 10000.0)
    gst = (brokerage + exchange_txn) * (prof["gst_pct_on_fees"] / 100.0)
    stamp_duty = n * (prof["stamp_duty_buy_bps"] / 10000.0) if s == "BUY" else 0.0

    brokerage = round(brokerage * mult, 4)
    exchange_txn = round(exchange_txn * mult, 4)
    stt = round(stt * mult, 4)
    gst = round(gst * mult, 4)
    stamp_duty = round(stamp_duty * mult, 4)
    total = round(brokerage + exchange_txn + stt + gst + stamp_duty, 4)
    return {
        "cost_profile": prof["profile_id"],
        "effective_date": prof["effective_date"],
        "version": prof["version"],
        "is_estimated": True,
        "brokerage": brokerage,
        "exchange_txn": exchange_txn,
        "stt": stt,
        "gst": gst,
        "stamp_duty": stamp_duty,
        "total_cost": total,
    }


class PaperExecutionEngine(object):
    """Portfolio-level paper execution, accounting, risk, reconciliation, and attribution."""

    def __init__(
        self,
        base_dir="trader",
        permissions_path="agents/hermes/permissions.yaml",
        starting_capital=100000.0,
    ):
        self.base_dir = base_dir
        self.permissions_path = permissions_path
        self.starting_capital = float(starting_capital)
        self.ledger_path = os.path.join(base_dir, "state", "paper_execution_ledger.json")

    def _empty_ledger(self):
        return {
            "schema_version": SCHEMA_VERSION,
            "mode": "PAPER_SIM_ONLY",
            "created_at": _utc_iso(),
            "updated_at": _utc_iso(),
            "starting_capital": self.starting_capital,
            "available_cash": self.starting_capital,
            "reserved_capital": 0.0,
            "realized_pnl": 0.0,
            "total_costs": 0.0,
            "orders": {},
            "order_events": [],
            "fills": [],
            "positions": {},
            "cash_movements": [],
            "costs": [],
            "snapshots": [],
            "approvals": [],
            "risk_decisions": [],
            "reconciliations": [],
            "repairs": [],
            "idempotency_index": {},
        }

    def _load_ledger(self):
        if not os.path.isfile(self.ledger_path):
            return self._empty_ledger()
        try:
            with open(self.ledger_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if not isinstance(data, dict) or "orders" not in data:
                raise PaperExecutionError("Corrupted paper_execution_ledger.json structure")
            return data
        except PaperExecutionError:
            raise
        except Exception as exc:
            raise PaperExecutionError("Corrupted paper_execution_ledger.json: {0}".format(exc))

    def _save_ledger(self, ledger):
        ledger["updated_at"] = _utc_iso()
        _atomic_write_json(self.ledger_path, ledger)

    def _enforce_safety_gate(self):
        audit = audit_safety_invariants(
            permissions_path=self.permissions_path,
            base_dir=self.base_dir,
            repo_root=ROOT,
        )
        if audit["status"] != "PASS":
            raise PaperExecutionError("Safety invariant check failed: execution blocked (fail-closed).")
        return audit

    def _record_order_event(self, ledger, order_id, from_status, to_status, reason=""):
        evt = {
            "event_id": "OEV-{0}".format(uuid.uuid4().hex[:10].upper()),
            "order_id": order_id,
            "from_status": from_status,
            "to_status": to_status,
            "reason": str(reason),
            "timestamp": _utc_iso(),
        }
        ledger["order_events"].append(evt)
        return evt

    def _transition_order(self, ledger, order, to_status, reason=""):
        cur = order["status"]
        nxt = str(to_status).upper()
        if nxt not in VALID_TRANSITIONS.get(cur, ()):
            raise PaperExecutionError("Invalid order transition {0} -> {1} for {2}".format(cur, nxt, order["order_id"]))
        order["status"] = nxt
        order["updated_at"] = _utc_iso()
        self._record_order_event(ledger, order["order_id"], cur, nxt, reason=reason)

    def _release_reservation(self, ledger, order):
        res = float(order.get("reserved_amount", 0.0))
        if res > 0.0:
            ledger["reserved_capital"] = round(max(0.0, float(ledger["reserved_capital"]) - res), 4)
            ledger["available_cash"] = round(float(ledger["available_cash"]) + res, 4)
            ledger["cash_movements"].append({
                "movement_id": "CM-{0}".format(uuid.uuid4().hex[:8].upper()),
                "order_id": order["order_id"],
                "type": "RELEASE_RESERVE",
                "amount": res,
                "timestamp": _utc_iso(),
            })
            order["reserved_amount"] = 0.0

    def create_order(
        self,
        symbol,
        side,
        qty,
        limit_price,
        strategy_id="manual_paper",
        market_segment="NSE_EQ_DELIVERY",
        execution_profile="normal",
        cost_profile="INDIA_EQUITY_DELIVERY",
        pipeline_id=None,
        signal_id=None,
        dataset_identity=None,
        config_hash=None,
        stop_loss=None,
        idempotency_key=None,
        submit_for_approval=True,
    ):
        """Create a paper order in CREATED (or PENDING_APPROVAL) with idempotency."""
        self._enforce_safety_gate()
        sym = str(symbol or "").strip().upper()
        sd = str(side or "").strip().upper()
        q = float(qty)
        px = float(limit_price)
        if not sym or sd not in ("BUY", "SELL") or q <= 0 or px <= 0:
            raise PaperExecutionError("Invalid order parameters: symbol/side/qty/limit_price")
        if execution_profile not in EXECUTION_PROFILES:
            raise PaperExecutionError("Unknown execution_profile: {0}".format(execution_profile))

        with bus.FileLock(self.ledger_path):
            ledger = self._load_ledger()
            if idempotency_key and idempotency_key in ledger["idempotency_index"]:
                existing_id = ledger["idempotency_index"][idempotency_key]
                return dict(ledger["orders"][existing_id]), False

            oid = "ORD-{0}".format(uuid.uuid4().hex[:10].upper())
            now = _utc_iso()
            fp = order_fingerprint({
                "symbol": sym,
                "side": sd.lower(),
                "qty": q,
                "type": "limit",
                "limit_price": px,
            })
            order = {
                "order_id": oid,
                "idempotency_key": idempotency_key,
                "fingerprint": fp,
                "symbol": sym,
                "side": sd,
                "qty": q,
                "filled_qty": 0.0,
                "remaining_qty": q,
                "limit_price": px,
                "stop_loss": float(stop_loss) if stop_loss is not None else None,
                "strategy_id": str(strategy_id),
                "market_segment": str(market_segment),
                "execution_profile": execution_profile,
                "cost_profile": cost_profile,
                "pipeline_id": pipeline_id,
                "signal_id": signal_id,
                "dataset_identity": dataset_identity,
                "config_hash": config_hash,
                "status": "CREATED",
                "reserved_amount": 0.0,
                "created_at": now,
                "updated_at": now,
                "integrity_hash": "",
            }
            order["integrity_hash"] = _sha256_obj({k: v for k, v in order.items() if k != "integrity_hash"})
            ledger["orders"][oid] = order
            if idempotency_key:
                ledger["idempotency_index"][idempotency_key] = oid
            self._record_order_event(ledger, oid, None, "CREATED", reason="Order created")
            if submit_for_approval:
                self._transition_order(ledger, order, "PENDING_APPROVAL", reason="Awaiting explicit user approval")
            self._save_ledger(ledger)
            return dict(order), True

    def approve_order(self, order_id, explicit_user_yes=False, risk_pass=False, approver="user"):
        """Explicitly approve a PENDING_APPROVAL order and reserve BUY capital."""
        self._enforce_safety_gate()
        if not explicit_user_yes:
            raise PaperExecutionError("Explicit user confirmation (explicit_user_yes=True) is required.")
        if not risk_pass:
            raise PaperExecutionError("Authoritative risk_pass=True is required before approval.")

        with bus.FileLock(self.ledger_path):
            ledger = self._load_ledger()
            order = ledger["orders"].get(order_id)
            if not order:
                raise PaperExecutionError("Order not found: {0}".format(order_id))

            # Check portfolio risk limits for BUY orders
            if order["side"] == "BUY":
                rk = self._compute_risk_metrics(ledger, {})
                if rk.get("daily_loss_limit_breached") or rk.get("drawdown_limit_breached"):
                    self._transition_order(ledger, order, "REJECTED", reason="Portfolio risk/drawdown limit breached")
                    self._save_ledger(ledger)
                    raise PaperExecutionError("Order rejected: portfolio risk or drawdown threshold breached.")

                est_cost = compute_transaction_costs(order["qty"] * order["limit_price"], "BUY", order["cost_profile"])["total_cost"]
                reserve = round(order["qty"] * order["limit_price"] + est_cost, 4)
                if float(ledger["available_cash"]) < reserve:
                    self._transition_order(ledger, order, "REJECTED", reason="Insufficient available cash for reservation")
                    self._save_ledger(ledger)
                    raise PaperExecutionError("Insufficient available cash: need {0:.2f}, have {1:.2f}".format(
                        reserve, float(ledger["available_cash"])
                    ))
                ledger["available_cash"] = round(float(ledger["available_cash"]) - reserve, 4)
                ledger["reserved_capital"] = round(float(ledger["reserved_capital"]) + reserve, 4)
                order["reserved_amount"] = reserve
                ledger["cash_movements"].append({
                    "movement_id": "CM-{0}".format(uuid.uuid4().hex[:8].upper()),
                    "order_id": order_id,
                    "type": "RESERVE",
                    "amount": -reserve,
                    "timestamp": _utc_iso(),
                })

            self._transition_order(ledger, order, "APPROVED", reason="Approved by {0}".format(approver))
            ledger["approvals"].append({
                "approval_id": "APR-{0}".format(uuid.uuid4().hex[:8].upper()),
                "order_id": order_id,
                "explicit_user_yes": True,
                "risk_pass": True,
                "approver": approver,
                "timestamp": _utc_iso(),
            })
            ledger["risk_decisions"].append({
                "decision_id": "RSK-{0}".format(uuid.uuid4().hex[:8].upper()),
                "order_id": order_id,
                "fingerprint": order["fingerprint"],
                "verdict": "PASS",
                "timestamp": _utc_iso(),
            })
            self._save_ledger(ledger)
            return dict(order)

    def cancel_order(self, order_id, reason="User cancelled"):
        with bus.FileLock(self.ledger_path):
            ledger = self._load_ledger()
            order = ledger["orders"].get(order_id)
            if not order:
                raise PaperExecutionError("Order not found: {0}".format(order_id))
            self._transition_order(ledger, order, "CANCELLED", reason=reason)
            self._release_reservation(ledger, order)
            self._save_ledger(ledger)
            return dict(order)

    def expire_order(self, order_id, reason="Order expired"):
        with bus.FileLock(self.ledger_path):
            ledger = self._load_ledger()
            order = ledger["orders"].get(order_id)
            if not order:
                raise PaperExecutionError("Order not found: {0}".format(order_id))
            self._transition_order(ledger, order, "EXPIRED", reason=reason)
            self._release_reservation(ledger, order)
            self._save_ledger(ledger)
            return dict(order)

    def reject_order(self, order_id, reason="Order rejected"):
        with bus.FileLock(self.ledger_path):
            ledger = self._load_ledger()
            order = ledger["orders"].get(order_id)
            if not order:
                raise PaperExecutionError("Order not found: {0}".format(order_id))
            self._transition_order(ledger, order, "REJECTED", reason=reason)
            self._release_reservation(ledger, order)
            self._save_ledger(ledger)
            return dict(order)

    def execute_order(
        self,
        order_id,
        market_price=None,
        available_bar_volume=None,
        fill_qty_override=None,
        cost_multiplier=1.0,
    ):
        """Simulate execution (full or partial fill) for an APPROVED or PARTIALLY_FILLED order."""
        self._enforce_safety_gate()
        with bus.FileLock(self.ledger_path):
            ledger = self._load_ledger()
            order = ledger["orders"].get(order_id)
            if not order:
                raise PaperExecutionError("Order not found: {0}".format(order_id))

            if order["status"] == "APPROVED":
                self._transition_order(ledger, order, "SUBMITTED", reason="Submitted to paper execution simulator")

            if order["status"] not in ("SUBMITTED", "PARTIALLY_FILLED"):
                raise PaperExecutionError("Order {0} is in {1} state and cannot be executed".format(order_id, order["status"]))

            prof = EXECUTION_PROFILES.get(order["execution_profile"], EXECUTION_PROFILES["normal"])
            base_px = float(market_price if market_price is not None else order["limit_price"])
            slip_mult = (prof["slippage_bps"] + prof["spread_bps"] * 0.5) / 10000.0
            exec_px = round(base_px * (1.0 + slip_mult) if order["side"] == "BUY" else base_px * (1.0 - slip_mult), 4)

            rem = float(order["remaining_qty"])
            if fill_qty_override is not None:
                target_qty = min(rem, max(0.0, float(fill_qty_override)))
            else:
                target_qty = round(rem * float(prof["partial_fill_ratio"]), 4)
                if available_bar_volume is not None:
                    cap_qty = float(available_bar_volume) * float(prof["max_participation_pct"])
                    if cap_qty <= 0 and prof["reject_on_illiquid"]:
                        self._transition_order(ledger, order, "REJECTED", reason="Illiquid bar volume under profile constraints")
                        self._release_reservation(ledger, order)
                        self._save_ledger(ledger)
                        return {"order": dict(order), "fill": None, "rejected": True}
                    target_qty = min(target_qty, max(0.0, cap_qty))
                if target_qty <= 0:
                    target_qty = rem

            notional = round(target_qty * exec_px, 4)
            cost_info = compute_transaction_costs(notional, order["side"], order["cost_profile"], cost_multiplier=cost_multiplier)
            total_cost = float(cost_info["total_cost"])
            slippage_impact = round(abs(exec_px - base_px) * target_qty, 4)

            if order["side"] == "BUY":
                cash_needed = round(notional + total_cost, 4)
                res_avail = float(order.get("reserved_amount", 0.0))
                use_from_reserve = min(res_avail, cash_needed)
                extra_cash = round(cash_needed - use_from_reserve, 4)
                if extra_cash > float(ledger["available_cash"]):
                    self._transition_order(ledger, order, "FAILED", reason="Insufficient cash for slippage/cost overrun")
                    self._release_reservation(ledger, order)
                    self._save_ledger(ledger)
                    raise PaperExecutionError("Insufficient cash to cover fill + costs")
                ledger["reserved_capital"] = round(float(ledger["reserved_capital"]) - use_from_reserve, 4)
                ledger["available_cash"] = round(float(ledger["available_cash"]) - extra_cash, 4)
                order["reserved_amount"] = round(res_avail - use_from_reserve, 4)
                ledger["cash_movements"].append({
                    "movement_id": "CM-{0}".format(uuid.uuid4().hex[:8].upper()),
                    "order_id": order_id,
                    "type": "BUY_FILL",
                    "amount": -extra_cash if use_from_reserve == 0 else -cash_needed,
                    "from_reserve": use_from_reserve,
                    "from_available": extra_cash,
                    "timestamp": _utc_iso(),
                })
                realized_pnl_delta = 0.0
            else:
                pos = ledger["positions"].get(order["symbol"])
                if not pos or float(pos["qty"]) < target_qty:
                    self._transition_order(ledger, order, "REJECTED", reason="Insufficient open position for SELL")
                    self._save_ledger(ledger)
                    raise PaperExecutionError("Insufficient position to sell {0} {1}".format(target_qty, order["symbol"]))
                gross_pnl = round((exec_px - float(pos["avg_cost"])) * target_qty, 4)
                realized_pnl_delta = round(gross_pnl - total_cost, 4)
                proceeds = round(notional - total_cost, 4)
                ledger["available_cash"] = round(float(ledger["available_cash"]) + proceeds, 4)
                ledger["realized_pnl"] = round(float(ledger["realized_pnl"]) + realized_pnl_delta, 4)
                ledger["cash_movements"].append({
                    "movement_id": "CM-{0}".format(uuid.uuid4().hex[:8].upper()),
                    "order_id": order_id,
                    "type": "SELL_FILL",
                    "amount": proceeds,
                    "timestamp": _utc_iso(),
                })

            # Update position
            self._apply_fill_to_position(ledger, order, target_qty, exec_px, total_cost, realized_pnl_delta)

            fill_rec = {
                "fill_id": "FIL-{0}".format(uuid.uuid4().hex[:10].upper()),
                "order_id": order_id,
                "symbol": order["symbol"],
                "side": order["side"],
                "qty": target_qty,
                "exec_price": exec_px,
                "reference_price": base_px,
                "notional": notional,
                "cost_breakdown": cost_info,
                "total_cost": total_cost,
                "slippage_impact": slippage_impact,
                "realized_pnl": realized_pnl_delta,
                "strategy_id": order["strategy_id"],
                "execution_profile": order["execution_profile"],
                "pipeline_id": order.get("pipeline_id"),
                "dataset_identity": order.get("dataset_identity"),
                "timestamp": _utc_iso(),
            }
            ledger["fills"].append(fill_rec)
            ledger["costs"].append({"fill_id": fill_rec["fill_id"], "order_id": order_id, **cost_info})
            ledger["total_costs"] = round(float(ledger["total_costs"]) + total_cost, 4)

            order["filled_qty"] = round(float(order["filled_qty"]) + target_qty, 4)
            order["remaining_qty"] = round(max(0.0, float(order["qty"]) - order["filled_qty"]), 4)
            if order["remaining_qty"] <= 1e-6:
                order["remaining_qty"] = 0.0
                self._transition_order(ledger, order, "FILLED", reason="Order completely filled")
                self._release_reservation(ledger, order)
            else:
                self._transition_order(ledger, order, "PARTIALLY_FILLED", reason="Partial fill qty={0}".format(target_qty))

            self._record_snapshot(ledger)
            self._save_ledger(ledger)
            return {"order": dict(order), "fill": fill_rec, "rejected": False}

    def _apply_fill_to_position(self, ledger, order, qty, exec_px, total_cost, realized_pnl_delta):
        sym = order["symbol"]
        pos = ledger["positions"].get(sym)
        if order["side"] == "BUY":
            if not pos:
                pos = {
                    "symbol": sym,
                    "qty": 0.0,
                    "avg_cost": 0.0,
                    "total_cost_paid": 0.0,
                    "realized_pnl": 0.0,
                    "market_segment": order["market_segment"],
                    "strategy_qty": {},
                }
            old_qty = float(pos["qty"])
            new_qty = round(old_qty + qty, 4)
            new_avg = round(((old_qty * float(pos["avg_cost"])) + (qty * exec_px) + total_cost) / new_qty, 4)
            pos["qty"] = new_qty
            pos["avg_cost"] = new_avg
            pos["total_cost_paid"] = round(float(pos["total_cost_paid"]) + total_cost, 4)
            sq = pos["strategy_qty"]
            sq[order["strategy_id"]] = round(float(sq.get(order["strategy_id"], 0.0)) + qty, 4)
            ledger["positions"][sym] = pos
        else:
            pos["qty"] = round(max(0.0, float(pos["qty"]) - qty), 4)
            pos["total_cost_paid"] = round(float(pos["total_cost_paid"]) + total_cost, 4)
            pos["realized_pnl"] = round(float(pos["realized_pnl"]) + realized_pnl_delta, 4)
            if pos["qty"] <= 1e-6:
                del ledger["positions"][sym]

    def _record_snapshot(self, ledger, prices=None):
        val = self._compute_valuation(ledger, prices or {})
        ledger["snapshots"].append({
            "timestamp": _utc_iso(),
            "equity": val["equity"],
            "available_cash": val["available_cash"],
            "reserved_capital": val["reserved_capital"],
            "invested_capital": val["invested_capital"],
            "realized_pnl": val["realized_pnl"],
            "unrealized_pnl": val["unrealized_pnl"],
        })
        ledger["snapshots"] = ledger["snapshots"][-500:]

    def _compute_valuation(self, ledger, prices):
        invested = 0.0
        market_val = 0.0
        unrealized = 0.0
        for sym, pos in ledger["positions"].items():
            q = float(pos["qty"])
            avg = float(pos["avg_cost"])
            px = float(prices.get(sym, avg))
            invested += q * avg
            market_val += q * px
            unrealized += (px - avg) * q
        avail = float(ledger["available_cash"])
        res = float(ledger["reserved_capital"])
        equity = round(avail + res + market_val, 4)
        return {
            "starting_capital": float(ledger["starting_capital"]),
            "equity": equity,
            "available_cash": round(avail, 4),
            "reserved_capital": round(res, 4),
            "invested_capital": round(invested, 4),
            "market_value": round(market_val, 4),
            "realized_pnl": round(float(ledger["realized_pnl"]), 4),
            "unrealized_pnl": round(unrealized, 4),
            "total_costs": round(float(ledger["total_costs"]), 4),
        }

    def _compute_risk_metrics(self, ledger, prices, max_daily_loss_pct=0.05, max_drawdown_pct=0.15):
        val = self._compute_valuation(ledger, prices)
        eq = max(1e-9, val["equity"])
        start = max(1e-9, val["starting_capital"])
        gross_exp = val["market_value"]
        net_exp = val["market_value"]
        cash_exp = val["available_cash"] + val["reserved_capital"]
        inst_conc = {
            sym: round((float(p["qty"]) * float(prices.get(sym, p["avg_cost"]))) / eq, 4)
            for sym, p in ledger["positions"].items()
        }
        strat_conc = {}
        for sym, p in ledger["positions"].items():
            px = float(prices.get(sym, p["avg_cost"]))
            for sid, sq in (p.get("strategy_qty") or {}).items():
                strat_conc[sid] = round(strat_conc.get(sid, 0.0) + (float(sq) * px) / eq, 4)

        peak = max([start] + [float(s.get("equity", start)) for s in ledger.get("snapshots", [])] + [eq])
        dd = round(max(0.0, (peak - eq) / peak), 4)
        daily_loss = round(max(0.0, (start - eq) / start), 4)
        return {
            "gross_exposure": round(gross_exp, 4),
            "net_exposure": round(net_exp, 4),
            "cash_exposure": round(cash_exp, 4),
            "capital_utilization": round(gross_exp / eq, 4),
            "instrument_concentration": inst_conc,
            "strategy_concentration": strat_conc,
            "current_drawdown": dd,
            "daily_loss_pct": daily_loss,
            "daily_loss_limit_breached": daily_loss >= max_daily_loss_pct,
            "drawdown_limit_breached": dd >= max_drawdown_pct,
            "missing_data": ["sector_classification_not_configured", "cross_asset_correlation_requires_history"],
        }

    def portfolio_summary(self, prices=None):
        ledger = self._load_ledger()
        val = self._compute_valuation(ledger, prices or {})
        return {
            **val,
            "open_positions_count": len(ledger["positions"]),
            "positions": ledger["positions"],
            "orders_count": len(ledger["orders"]),
            "fills_count": len(ledger["fills"]),
            "mode": "PAPER_SIM_ONLY",
        }

    def portfolio_risk(self, prices=None):
        ledger = self._load_ledger()
        return self._compute_risk_metrics(ledger, prices or {})

    def allocate_capital(
        self,
        candidates,
        method="equal_weight",
        max_position_pct=0.25,
        max_portfolio_utilization=0.85,
        cash_reserve_pct=0.15,
        max_simultaneous_positions=10,
    ):
        """Portfolio-aware capital allocation respecting reserve, cap, and position limits."""
        ledger = self._load_ledger()
        val = self._compute_valuation(ledger, {})
        eq = val["equity"]
        avail = val["available_cash"]
        min_reserve = eq * float(cash_reserve_pct)
        deployable = max(0.0, min(avail - min_reserve, eq * float(max_portfolio_utilization) - val["invested_capital"]))
        slots_left = max(0, int(max_simultaneous_positions) - len(ledger["positions"]))
        selected = list(candidates or [])[:slots_left]
        if not selected or deployable <= 0:
            return {"allocated": [], "deployable_capital": round(deployable, 4), "slots_left": slots_left}

        if method == "risk_based":
            weights = [max(0.01, 1.0 / max(0.005, float(c.get("risk_pct", 0.02)))) for c in selected]
            w_sum = sum(weights)
            raw_shares = [deployable * (w / w_sum) for w in weights]
        elif method == "fixed":
            raw_shares = [float(c.get("fixed_capital", deployable / len(selected))) for c in selected]
        else:
            raw_shares = [deployable / len(selected) for _ in selected]

        cap_per_pos = eq * float(max_position_pct)
        out = []
        for c, amt in zip(selected, raw_shares):
            capped = round(min(amt, cap_per_pos), 2)
            px = float(c.get("price", 0.0))
            qty = int(capped // px) if px > 0 else 0
            out.append({
                "symbol": c["symbol"],
                "strategy_id": c.get("strategy_id", "default"),
                "allocated_capital": capped,
                "shares": qty,
                "method": method,
            })
        return {"allocated": out, "deployable_capital": round(deployable, 4), "slots_left": slots_left}

    def attribution_report(self, prices=None):
        """Compute trade-, portfolio-, and strategy-level P&L attribution."""
        ledger = self._load_ledger()
        val = self._compute_valuation(ledger, prices or {})
        fills = ledger["fills"]
        sell_fills = [f for f in fills if f["side"] == "SELL"]
        wins = [f for f in sell_fills if float(f.get("realized_pnl", 0.0)) > 0]
        losses = [f for f in sell_fills if float(f.get("realized_pnl", 0.0)) < 0]
        gross_profit = sum(float(f["realized_pnl"]) for f in wins)
        gross_loss = abs(sum(float(f["realized_pnl"]) for f in losses))
        profit_factor = round(gross_profit / gross_loss, 4) if gross_loss > 0 else None

        by_strategy = {}
        for f in fills:
            sid = f.get("strategy_id", "default")
            rec = by_strategy.setdefault(sid, {
                "strategy_id": sid,
                "fills_count": 0,
                "realized_pnl": 0.0,
                "total_costs": 0.0,
                "slippage_impact": 0.0,
            })
            rec["fills_count"] += 1
            rec["realized_pnl"] = round(rec["realized_pnl"] + float(f.get("realized_pnl", 0.0)), 4)
            rec["total_costs"] = round(rec["total_costs"] + float(f.get("total_cost", 0.0)), 4)
            rec["slippage_impact"] = round(rec["slippage_impact"] + float(f.get("slippage_impact", 0.0)), 4)

        net_return_pct = round(((val["equity"] - val["starting_capital"]) / max(1e-9, val["starting_capital"])) * 100.0, 4)
        return {
            "portfolio": {
                **val,
                "net_return_pct": net_return_pct,
                "closed_trades": len(sell_fills),
                "win_rate": round(len(wins) / len(sell_fills), 4) if sell_fills else None,
                "profit_factor": profit_factor,
                "avg_win": round(gross_profit / len(wins), 4) if wins else None,
                "avg_loss": round(-gross_loss / len(losses), 4) if losses else None,
            },
            "strategies": by_strategy,
            "trades": sell_fills,
        }

    def reconcile_portfolio(self):
        """Read-only reconciliation comparing orders, fills, positions, and cash."""
        ledger = self._load_ledger()
        issues = []

        # 1. Duplicate fills
        seen_fills = set()
        for f in ledger["fills"]:
            fid = f.get("fill_id")
            if fid in seen_fills:
                issues.append({"type": "DUPLICATE_FILL", "fill_id": fid})
            seen_fills.add(fid)
            if f.get("order_id") not in ledger["orders"]:
                issues.append({"type": "ORPHAN_FILL", "fill_id": fid, "order_id": f.get("order_id")})

        # 2. Recompute expected positions from fills
        expected_qty = {}
        for f in ledger["fills"]:
            sym = f["symbol"]
            q = float(f["qty"])
            expected_qty[sym] = expected_qty.get(sym, 0.0) + (q if f["side"] == "BUY" else -q)
        for sym, q in expected_qty.items():
            actual_q = float((ledger["positions"].get(sym) or {}).get("qty", 0.0))
            if abs(q - actual_q) > 1e-4:
                issues.append({"type": "POSITION_MISMATCH", "symbol": sym, "expected": round(q, 4), "actual": actual_q})
        for sym, p in ledger["positions"].items():
            if sym not in expected_qty and float(p.get("qty", 0.0)) > 0:
                issues.append({"type": "POSITION_MISMATCH", "symbol": sym, "expected": 0.0, "actual": p.get("qty")})

        # 3. Reserved capital consistency
        expected_res = round(sum(
            float(o.get("reserved_amount", 0.0))
            for o in ledger["orders"].values()
            if o.get("status") in ("APPROVED", "SUBMITTED", "PARTIALLY_FILLED")
        ), 4)
        actual_res = round(float(ledger["reserved_capital"]), 4)
        if abs(expected_res - actual_res) > 1e-2:
            issues.append({"type": "RESERVED_CAPITAL_MISMATCH", "expected": expected_res, "actual": actual_res})

        report = {
            "reconciled_at": _utc_iso(),
            "status": "CONSISTENT" if not issues else "INCONSISTENT",
            "issues_count": len(issues),
            "issues": issues,
            "read_only": True,
        }
        return report

    def repair_portfolio(self, confirm=False):
        """Explicitly repair reconcilable reserved-capital/position drift with before/after audit."""
        if not confirm:
            raise PaperExecutionError("Portfolio repair requires explicit confirm=True.")
        with bus.FileLock(self.ledger_path):
            ledger = self._load_ledger()
            before = self.reconcile_portfolio()
            expected_res = round(sum(
                float(o.get("reserved_amount", 0.0))
                for o in ledger["orders"].values()
                if o.get("status") in ("APPROVED", "SUBMITTED", "PARTIALLY_FILLED")
            ), 4)
            ledger["reserved_capital"] = expected_res
            self._save_ledger(ledger)
            after = self.reconcile_portfolio()
            audit_rec = {
                "repair_id": "REP-{0}".format(uuid.uuid4().hex[:8].upper()),
                "timestamp": _utc_iso(),
                "before": before,
                "after": after,
            }
            ledger["repairs"].append(audit_rec)
            self._save_ledger(ledger)
            return audit_rec

    def run_execution_stress_test(self, notional=100000.0, side="BUY", cost_profile="INDIA_EQUITY_DELIVERY"):
        """Deterministic scenario comparison across execution profiles and adverse shocks."""
        scenarios = []
        for pname, prof in EXECUTION_PROFILES.items():
            slip_cost = round(float(notional) * ((prof["slippage_bps"] + prof["spread_bps"] * 0.5) / 10000.0), 4)
            txn = compute_transaction_costs(notional, side, cost_profile)["total_cost"]
            scenarios.append({
                "scenario": pname,
                "slippage_bps": prof["slippage_bps"],
                "partial_fill_ratio": prof["partial_fill_ratio"],
                "estimated_slippage_cost": slip_cost,
                "estimated_txn_cost": txn,
                "total_friction": round(slip_cost + txn, 4),
                "is_assumption_not_prediction": True,
            })
        return {
            "generated_at": _utc_iso(),
            "notional": float(notional),
            "side": side,
            "cost_profile": cost_profile,
            "is_assumption_not_prediction": True,
            "scenarios": scenarios,
        }

    def propose_from_research(
        self,
        pipeline_id,
        symbol,
        side,
        qty,
        limit_price,
        execution_profile="normal",
        cost_profile="INDIA_EQUITY_DELIVERY",
    ):
        """Create a PENDING_APPROVAL paper order proposal from a RESEARCH_APPROVED Stage 5 pipeline."""
        from research_pipeline import ResearchToBacktestPipeline

        rp = ResearchToBacktestPipeline(base_dir=self.base_dir, permissions_path=self.permissions_path)
        pipe = rp.get_pipeline(pipeline_id)
        if not pipe:
            raise PaperExecutionError("Research pipeline not found: {0}".format(pipeline_id))
        if pipe.get("status") != "COMPLETED" or pipe.get("decision") != "RESEARCH_APPROVED":
            raise PaperExecutionError(
                "Only COMPLETED + RESEARCH_APPROVED pipelines may propose paper orders (got status={0}, decision={1}).".format(
                    pipe.get("status"), pipe.get("decision")
                )
            )
        order, created = self.create_order(
            symbol=symbol,
            side=side,
            qty=qty,
            limit_price=limit_price,
            strategy_id=pipe.get("selected_strategy_id") or "stage5_research",
            execution_profile=execution_profile,
            cost_profile=cost_profile,
            pipeline_id=pipeline_id,
            dataset_identity=pipe.get("dataset_identity"),
            config_hash=pipe.get("config_hash"),
            idempotency_key="PIPE-{0}-{1}-{2}".format(pipeline_id, str(symbol).upper(), str(side).upper()),
            submit_for_approval=True,
        )
        return {"proposal": order, "created": created, "requires_explicit_user_yes": True}
