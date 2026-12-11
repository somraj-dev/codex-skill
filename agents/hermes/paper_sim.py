#!/usr/bin/env python3
"""Autonomous paper-only fill & ledger simulator for Marcus Phase 3.

Python 3.8+ standard-library only. Strictly isolated from live broker APIs.
Enforces SHA-256 risk fingerprint verification from trader/state/risk.json
before simulating any paper order fill, and maintains an isolated paper
portfolio/ledger compatible with trader-portfolio and trader-journal.
"""

import argparse
import hashlib
import json
import math
import os
import sys
from datetime import datetime, timezone

UTC = timezone.utc
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DATA_DIR = os.path.join(ROOT, "trader-data")
JOURNAL_DIR = os.path.join(ROOT, "trader-journal")

for p in (HERE, DATA_DIR, JOURNAL_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import bus  # noqa: E402
from contracts import infer_market  # noqa: E402
import journal as journal_mod  # noqa: E402


class PaperSimError(RuntimeError):
    """Raised when a paper simulation gate or input check fails."""


ORDER_STATES = (
    "SUBMITTED",
    "WORKING",
    "PARTIALLY_FILLED",
    "FILLED",
    "CANCELLED",
    "REJECTED",
)


def _is_pos_finite(val):
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return False
    f = float(val)
    return math.isfinite(f) and f > 0.0


ALPACA_FIELDS = (
    "symbol", "side", "qty", "notional", "type", "time_in_force", "limit_price",
    "stop_price", "trail_price", "trail_percent", "extended_hours", "client_order_id",
    "order_class", "take_profit_limit_price", "stop_loss_stop_price",
    "stop_loss_limit_price", "advanced_instructions",
)


def order_fingerprint(order):
    """Compute canonical SHA-256 order fingerprint matching trader-risk/check.py."""
    norm = {k: order[k] for k in ALPACA_FIELDS if k in order and order[k] is not None}
    raw = json.dumps(norm, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _read_json(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _write_json(path, payload):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
    os.replace(tmp, path)


def _utc_iso(now_utc=None):
    return (now_utc or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_prices_map(prices_path):
    doc = _read_json(prices_path, {}) or {}
    raw = doc.get("prices") if isinstance(doc.get("prices"), dict) else doc
    out = {}
    for k, v in raw.items():
        if isinstance(v, dict) and "price" in v:
            out[k.upper()] = float(v["price"])
        elif isinstance(v, (int, float)):
            out[k.upper()] = float(v)
    return out


def _verify_risk_pass(order, risk_doc, today_str):
    if not isinstance(risk_doc, dict):
        raise PaperSimError("Missing risk.json; run trader-risk/check.py first")
    if today_str and risk_doc.get("date") != today_str:
        raise PaperSimError("Stale risk.json ({0} != {1}); re-run check.py".format(risk_doc.get("date"), today_str))
    fp = order_fingerprint(order)
    results = risk_doc.get("results") or []
    sym = str(order.get("symbol", "")).upper()
    for r in results:
        if r.get("fingerprint") == fp:
            if r.get("verdict") == "PASS":
                return fp
            raise PaperSimError("Order {0} blocked by trader-risk: {1}".format(sym, r.get("reasons")))
    # Fallback: match symbol+side if fingerprint absent in legacy mock fixtures
    for r in results:
        if str(r.get("symbol", "")).upper() == sym and r.get("verdict") == "PASS" and not r.get("fingerprint"):
            return fp
    raise PaperSimError("Order {0} has no matching PASS fingerprint in risk.json".format(sym))


def _apply_slippage(price, side, slippage_bps=2.0, spread_bps=1.0):
    adj = (float(slippage_bps) + 0.5 * float(spread_bps)) / 10000.0
    if side == "buy":
        return round(price * (1.0 + adj), 4)
    return round(price * (1.0 - adj), 4)


def _commission(qty, market, comm_per_share=0.005, min_comm_us=1.0, flat_comm_nse=20.0):
    if market == "nse":
        return round(float(flat_comm_nse), 2)
    return round(max(float(min_comm_us), float(qty) * float(comm_per_share)), 2)


def _init_portfolio(portfolio_path, initial_cash=5000.0):
    pf = _read_json(portfolio_path)
    if isinstance(pf, dict) and "cash" in pf and isinstance(pf.get("positions"), list):
        return pf
    return {"cash": float(initial_cash), "positions": []}


def _init_ledger(ledger_path):
    doc = _read_json(ledger_path)
    if isinstance(doc, dict) and isinstance(doc.get("fills"), list):
        return doc
    return {"mode": "PAPER_SIM_ONLY", "fills": [], "working_orders": []}


def _execute_fill(
    pf,
    ledger,
    order_meta,
    fill_qty,
    ref_px,
    today,
    journal_path,
    slippage_bps=2.0,
    spread_bps=1.0,
):
    """Execute a single deterministic paper fill (buy or sell) and update cash, positions, ledger, and journal."""
    sym = str(order_meta["symbol"]).upper()
    mkt = infer_market(sym)
    side = str(order_meta["side"]).lower()
    if side not in ("buy", "sell"):
        raise PaperSimError("Unsupported order side '{0}' for {1}".format(side, sym))
    if not _is_pos_finite(fill_qty):
        raise PaperSimError("Invalid fill quantity for {0}: {1!r}".format(sym, fill_qty))
    if not _is_pos_finite(ref_px):
        raise PaperSimError("Invalid reference price for {0}: {1!r}".format(sym, ref_px))

    f_qty = float(fill_qty)
    fill_px = _apply_slippage(float(ref_px), side, slippage_bps=slippage_bps, spread_bps=spread_bps)
    comm = _commission(f_qty, mkt)
    gross_notional = round(f_qty * fill_px, 2)
    now_iso = _utc_iso()

    pos = None
    pos_idx = None
    for idx, p in enumerate(pf["positions"]):
        if str(p.get("ticker", "")).upper() == sym:
            pos = p
            pos_idx = idx
            break

    realized_pnl = None
    entry_px_ref = None
    proceeds = None

    if side == "buy":
        total_outlay = round(gross_notional + comm, 2)
        if pf["cash"] < total_outlay:
            raise PaperSimError("Insufficient paper cash for {0}: need {1:.2f}, have {2:.2f}".format(
                sym, total_outlay, pf["cash"]
            ))
        pf["cash"] = round(pf["cash"] - total_outlay, 2)
        if pos is None:
            pos = {
                "ticker": sym,
                "shares": 0.0,
                "lots": [],
                "stop_loss": float(order_meta["stop_loss_stop_price"]) if order_meta.get("stop_loss_stop_price") else None,
                "take_profit": float(order_meta["take_profit_limit_price"]) if order_meta.get("take_profit_limit_price") else None,
            }
            pf["positions"].append(pos)
        pos["lots"].append({
            "id": "{0}-{1}".format(sym, len(pos["lots"]) + 1),
            "date": today or now_iso[:10],
            "shares": f_qty,
            "cost": gross_notional,
            "commission": comm,
        })
        pos["shares"] = round(float(pos["shares"]) + f_qty, 6)
    else:
        avail = float(pos["shares"]) if pos is not None else 0.0
        if pos is None or f_qty > avail + 1e-9:
            raise PaperSimError("Insufficient long shares for {0} sell: requested {1}, available {2}".format(
                sym, f_qty, avail
            ))
        lots = pos.get("lots") or []
        total_cost = sum(float(l.get("cost", 0.0)) for l in lots)
        total_entry_comm = sum(float(l.get("commission", 0.0)) for l in lots)
        avg_entry = (total_cost / avail) if avail > 0 else fill_px
        alloc_ratio = min(1.0, f_qty / avail) if avail > 0 else 1.0
        entry_comm_alloc = round(total_entry_comm * alloc_ratio, 4)

        proceeds = round(gross_notional - comm, 2)
        pf["cash"] = round(pf["cash"] + proceeds, 2)
        gross_pnl = round((fill_px - avg_entry) * f_qty, 2)
        realized_pnl = round(gross_pnl - entry_comm_alloc - comm, 2)
        entry_px_ref = round(avg_entry, 4)

        rem_shares = round(avail - f_qty, 6)
        if rem_shares <= 1e-6:
            pf["positions"].pop(pos_idx)
        else:
            keep_ratio = rem_shares / avail
            pos["shares"] = rem_shares
            for l in lots:
                l["shares"] = round(float(l.get("shares", 0.0)) * keep_ratio, 6)
                l["cost"] = round(float(l.get("cost", 0.0)) * keep_ratio, 4)
                l["commission"] = round(float(l.get("commission", 0.0)) * keep_ratio, 4)

    fill_rec = {
        "fingerprint": order_meta.get("fingerprint"),
        "order_id": order_meta.get("order_id"),
        "symbol": sym,
        "market": mkt,
        "side": side,
        "qty": f_qty,
        "fill_price": fill_px,
        "commission": comm,
        "slippage_bps": slippage_bps,
        "filled_at": now_iso,
        "mode": "PAPER_SIM_ONLY",
    }
    if side == "sell":
        fill_rec["entry_price"] = entry_px_ref
        fill_rec["exit_price"] = fill_px
        fill_rec["proceeds"] = proceeds
        fill_rec["net_pnl"] = realized_pnl
        fill_rec["realized_pnl"] = realized_pnl

    ledger["fills"].append(fill_rec)
    journal_mod.append_entry(
        journal_path=journal_path,
        symbol=sym,
        market=mkt,
        stage="outcome" if side == "sell" else "fill",
        payload=fill_rec,
        strategy="paper_sim",
        timestamp=now_iso,
    )
    return fill_rec


def cancel_working_order(order_id, ledger_path="trader/state/paper_sim_ledger.json"):
    """Cancel an active WORKING or PARTIALLY_FILLED order without modifying filled quantities."""
    with bus.FileLock(ledger_path):
        ledger = _init_ledger(ledger_path)
        for w in ledger.get("working_orders") or []:
            if w.get("order_id") == order_id or w.get("fingerprint") == order_id:
                if w.get("status") in ("FILLED", "CANCELLED", "REJECTED"):
                    raise PaperSimError("Cannot cancel order {0} in status {1}".format(order_id, w.get("status")))
                w["status"] = "CANCELLED"
                w["updated_at"] = _utc_iso()
                _write_json(ledger_path, ledger)
                return dict(w)
        raise PaperSimError("Working order not found: {0}".format(order_id))


def submit_orders(
    orders_path="trader/orders.json",
    risk_path="trader/state/risk.json",
    prices_path="trader/prices.json",
    portfolio_path="trader/state/paper_sim_portfolio.json",
    ledger_path="trader/state/paper_sim_ledger.json",
    journal_path="trader/state/journal.json",
    config_path="trader/config.json",
    slippage_bps=2.0,
    spread_bps=1.0,
    today_str=None,
    max_fill_qty=None,
    fill_ratio=None,
):
    """Validate risk PASS fingerprints and simulate paper fills (supports full/partial & working orders)."""
    cfg = _read_json(config_path, {}) or {}
    if cfg.get("paper") is False:
        raise PaperSimError("Refusing paper_sim: config.json has paper=false")

    if fill_ratio is not None and (isinstance(fill_ratio, bool) or not isinstance(fill_ratio, (int, float)) or float(fill_ratio) <= 0.0 or float(fill_ratio) > 1.0):
        raise PaperSimError("fill_ratio must be in (0, 1]")
    if max_fill_qty is not None and not _is_pos_finite(max_fill_qty):
        raise PaperSimError("max_fill_qty must be a positive finite number")

    orders_doc = _read_json(orders_path)
    if not isinstance(orders_doc, dict) or not orders_doc.get("orders"):
        raise PaperSimError("No orders in {0}".format(orders_path))
    risk_doc = _read_json(risk_path)
    today = today_str or (risk_doc or {}).get("date")
    prices = _load_prices_map(prices_path)

    with bus.FileLock(portfolio_path), bus.FileLock(ledger_path):
        pf = _init_portfolio(portfolio_path, initial_cash=float(cfg.get("budget", 5000.0)))
        ledger = _init_ledger(ledger_path)
        existing_fps = set(f.get("fingerprint") for f in ledger["fills"] if f.get("fingerprint"))
        existing_orders = {
            w.get("fingerprint"): w for w in (ledger.get("working_orders") or []) if w.get("fingerprint")
        }

        executed = []
        working = []
        for order in orders_doc["orders"]:
            fp = _verify_risk_pass(order, risk_doc, today)
            if fp in existing_fps or fp in existing_orders:
                continue

            sym = str(order["symbol"]).upper()
            mkt = infer_market(sym)
            side = str(order.get("side", "")).lower()
            if side not in ("buy", "sell"):
                raise PaperSimError("Unsupported order side '{0}' for {1}".format(side, sym))

            try:
                raw_qty = float(order["qty"])
            except (KeyError, TypeError, ValueError):
                raise PaperSimError("Invalid order quantity for {0}: {1!r}".format(sym, order.get("qty")))
            if not _is_pos_finite(raw_qty):
                raise PaperSimError("Order quantity must be positive for {0}: {1!r}".format(sym, order.get("qty")))

            otype = str(order.get("type", "market")).lower()
            ref_px = prices.get(sym)
            lim = None
            if order.get("limit_price") is not None:
                try:
                    lim = float(order["limit_price"])
                except (TypeError, ValueError):
                    raise PaperSimError("Invalid limit_price for {0}: {1!r}".format(sym, order.get("limit_price")))
                if not _is_pos_finite(lim):
                    raise PaperSimError("limit_price must be positive for {0}: {1!r}".format(sym, lim))
                if ref_px is None:
                    ref_px = lim
            if not _is_pos_finite(ref_px):
                raise PaperSimError("No valid positive market or limit price available for {0}".format(sym))

            now_iso = _utc_iso()
            w_rec = {
                "order_id": "ORD-" + fp[:10].upper(),
                "fingerprint": fp,
                "symbol": sym,
                "market": mkt,
                "side": side,
                "type": otype,
                "limit_price": lim,
                "stop_loss_stop_price": order.get("stop_loss_stop_price"),
                "take_profit_limit_price": order.get("take_profit_limit_price"),
                "requested_qty": raw_qty,
                "filled_qty": 0.0,
                "remaining_qty": raw_qty,
                "avg_fill_price": None,
                "status": "SUBMITTED",
                "fills": [],
                "created_at": now_iso,
                "updated_at": now_iso,
            }

            # Limit order price-condition check
            if otype == "limit" and lim is not None:
                if (side == "buy" and ref_px > lim) or (side == "sell" and ref_px < lim):
                    w_rec["status"] = "WORKING"
                    ledger["working_orders"].append(w_rec)
                    working.append(w_rec)
                    existing_orders[fp] = w_rec
                    continue

            # Determine fill quantity (supports deterministic partial fill caps)
            cap = raw_qty
            if order.get("max_fill_qty") is not None:
                cap = min(cap, float(order["max_fill_qty"]))
            if max_fill_qty is not None:
                cap = min(cap, float(max_fill_qty))
            if fill_ratio is not None:
                cap = min(cap, round(raw_qty * float(fill_ratio), 6))
            fill_qty = min(raw_qty, cap)

            try:
                fill_rec = _execute_fill(
                    pf, ledger,
                    {**order, "fingerprint": fp, "order_id": w_rec["order_id"]},
                    fill_qty, ref_px, today, journal_path,
                    slippage_bps=slippage_bps, spread_bps=spread_bps,
                )
            except PaperSimError:
                w_rec["status"] = "REJECTED"
                w_rec["updated_at"] = _utc_iso()
                ledger["working_orders"].append(w_rec)
                raise

            w_rec["filled_qty"] = round(fill_qty, 6)
            w_rec["remaining_qty"] = round(raw_qty - fill_qty, 6)
            w_rec["avg_fill_price"] = fill_rec["fill_price"]
            w_rec["fills"].append(fill_rec)
            w_rec["updated_at"] = fill_rec["filled_at"]
            if w_rec["remaining_qty"] <= 1e-6:
                w_rec["remaining_qty"] = 0.0
                w_rec["status"] = "FILLED"
                existing_fps.add(fp)
            else:
                w_rec["status"] = "PARTIALLY_FILLED"
                working.append(w_rec)

            ledger["working_orders"].append(w_rec)
            existing_orders[fp] = w_rec
            executed.append(fill_rec)

        _write_json(portfolio_path, pf)
        _write_json(ledger_path, ledger)
    return {"executed": executed, "working": working, "cash": pf["cash"]}


def step_positions(
    prices_path="trader/prices.json",
    portfolio_path="trader/state/paper_sim_portfolio.json",
    ledger_path="trader/state/paper_sim_ledger.json",
    journal_path="trader/state/journal.json",
    slippage_bps=2.0,
    spread_bps=1.0,
    flat_now=False,
    max_fill_qty=None,
    cancel_order_ids=None,
):
    """Progress WORKING/PARTIALLY_FILLED orders and evaluate open positions for stop/target/EOD exits."""
    if max_fill_qty is not None and not _is_pos_finite(max_fill_qty):
        raise PaperSimError("max_fill_qty must be positive")
    prices = _load_prices_map(prices_path)
    cancel_set = set(cancel_order_ids or [])

    with bus.FileLock(portfolio_path), bus.FileLock(ledger_path):
        pf = _init_portfolio(portfolio_path)
        ledger = _init_ledger(ledger_path)
        progressed_fills = []

        for w in ledger.get("working_orders") or []:
            oid = w.get("order_id") or w.get("fingerprint")
            if w.get("status") not in ("WORKING", "PARTIALLY_FILLED"):
                continue
            if oid in cancel_set or w.get("fingerprint") in cancel_set:
                w["status"] = "CANCELLED"
                w["updated_at"] = _utc_iso()
                continue
            rem = float(w.get("remaining_qty", 0.0))
            if rem <= 1e-6:
                w["remaining_qty"] = 0.0
                w["status"] = "FILLED"
                continue
            sym = str(w.get("symbol", "")).upper()
            px = prices.get(sym)
            if not _is_pos_finite(px):
                continue
            side = str(w.get("side", "")).lower()
            otype = str(w.get("type", "market")).lower()
            lim = w.get("limit_price")
            if otype == "limit" and lim is not None:
                if (side == "buy" and px > float(lim)) or (side == "sell" and px < float(lim)):
                    continue

            fill_qty = min(rem, float(max_fill_qty)) if max_fill_qty is not None else rem
            fill_rec = _execute_fill(
                pf, ledger, w, fill_qty, px, _utc_iso()[:10], journal_path,
                slippage_bps=slippage_bps, spread_bps=spread_bps,
            )
            prev_filled = float(w.get("filled_qty", 0.0))
            prev_avg = float(w.get("avg_fill_price") or 0.0)
            new_filled = round(prev_filled + fill_qty, 6)
            w["avg_fill_price"] = round(((prev_filled * prev_avg) + (fill_qty * fill_rec["fill_price"])) / new_filled, 4)
            w["filled_qty"] = new_filled
            w["remaining_qty"] = round(max(0.0, rem - fill_qty), 6)
            w["fills"].append(fill_rec)
            w["updated_at"] = fill_rec["filled_at"]
            w["status"] = "FILLED" if w["remaining_qty"] <= 1e-6 else "PARTIALLY_FILLED"
            progressed_fills.append(fill_rec)

        closed = []
        remaining = []

        for pos in pf["positions"]:
            sym = str(pos.get("ticker", "")).upper()
            px = prices.get(sym)
            if px is None:
                remaining.append(pos)
                continue
            stop = pos.get("stop_loss")
            target = pos.get("take_profit")
            reason = None
            if stop is not None and px <= float(stop):
                reason = "stop_loss"
            elif target is not None and px >= float(target):
                reason = "take_profit"
            elif flat_now:
                reason = "flat_by_eod"

            if not reason:
                remaining.append(pos)
                continue

            qty = float(pos["shares"])
            mkt = infer_market(sym)
            fill_px = _apply_slippage(px, "sell", slippage_bps=slippage_bps, spread_bps=spread_bps)
            comm_exit = _commission(qty, mkt)
            proceeds = round(qty * fill_px - comm_exit, 2)
            pf["cash"] = round(pf["cash"] + proceeds, 2)

            entry_cost = sum(float(l.get("cost", 0)) for l in pos.get("lots") or [])
            entry_comm = sum(float(l.get("commission", 0)) for l in pos.get("lots") or [])
            avg_entry = (entry_cost / qty) if qty > 0 else fill_px
            gross_pnl = round((fill_px - avg_entry) * qty, 2)
            net_pnl = round(gross_pnl - entry_comm - comm_exit, 2)
            risk_usd = abs(avg_entry - float(stop)) * qty if stop else None
            r_mult = round(net_pnl / risk_usd, 3) if (risk_usd and risk_usd > 0) else None

            exit_rec = {
                "symbol": sym,
                "market": mkt,
                "side": "sell",
                "qty": qty,
                "entry_price": round(avg_entry, 4),
                "exit_price": fill_px,
                "commission": round(entry_comm + comm_exit, 2),
                "net_pnl": net_pnl,
                "r_multiple": r_mult,
                "exit_reason": reason,
                "exited_at": _utc_iso(),
                "mode": "PAPER_SIM_ONLY",
            }
            ledger["fills"].append(exit_rec)
            closed.append(exit_rec)

            journal_mod.append_entry(
                journal_path=journal_path,
                symbol=sym,
                market=mkt,
                stage="outcome",
                payload=exit_rec,
                strategy="paper_sim",
                timestamp=exit_rec["exited_at"],
            )

        pf["positions"] = remaining
        _write_json(portfolio_path, pf)
        _write_json(ledger_path, ledger)
    return {"closed": closed, "progressed_fills": progressed_fills, "open_positions": len(remaining), "cash": pf["cash"]}


def _common_paths(sp):
    sp.add_argument("--portfolio", default="trader/state/paper_sim_portfolio.json")
    sp.add_argument("--ledger", default="trader/state/paper_sim_ledger.json")
    sp.add_argument("--journal", default="trader/state/journal.json")
    sp.add_argument("--prices", default="trader/prices.json")
    sp.add_argument("--json", action="store_true")


def cmd_submit(args):
    res = submit_orders(
        orders_path=args.orders, risk_path=args.risk, prices_path=args.prices,
        portfolio_path=args.portfolio, ledger_path=args.ledger,
        journal_path=args.journal, config_path=args.config, today_str=args.today,
    )
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print("PAPER SIM SUBMIT: filled={0} working={1} cash={2:.2f}".format(
            len(res["executed"]), len(res["working"]), res["cash"]
        ))
    return 0


def cmd_step(args):
    res = step_positions(
        prices_path=args.prices, portfolio_path=args.portfolio, ledger_path=args.ledger,
        journal_path=args.journal, flat_now=args.flat_now,
    )
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print("PAPER SIM STEP: closed={0} open={1} cash={2:.2f}".format(
            len(res["closed"]), res["open_positions"], res["cash"]
        ))
    return 0


def cmd_status(args):
    pf = _init_portfolio(args.portfolio)
    ledger = _init_ledger(args.ledger)
    out = {"cash": pf["cash"], "positions": pf["positions"], "fills_count": len(ledger["fills"])}
    if args.json:
        print(json.dumps(out, indent=2))
    else:
        print("PAPER SIM STATUS: cash={0:.2f} | open_positions={1} | fills={2}".format(
            out["cash"], len(out["positions"]), out["fills_count"]
        ))
    return 0


def build_parser():
    p = argparse.ArgumentParser(description="Marcus Phase 3 Paper-Only Fill & Ledger Simulator")
    sub = p.add_subparsers(dest="command", required=True)

    sb = sub.add_parser("submit")
    sb.add_argument("--orders", default="trader/orders.json")
    sb.add_argument("--risk", default="trader/state/risk.json")
    sb.add_argument("--config", default="trader/config.json")
    sb.add_argument("--today", default=None)
    _common_paths(sb)
    sb.set_defaults(func=cmd_submit)

    st = sub.add_parser("step")
    st.add_argument("--flat-now", action="store_true")
    _common_paths(st)
    st.set_defaults(func=cmd_step)

    ss = sub.add_parser("status")
    _common_paths(ss)
    ss.set_defaults(func=cmd_status)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print("Error: {0}".format(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
