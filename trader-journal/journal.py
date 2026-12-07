#!/usr/bin/env python3
"""Persistent trading journal & strategy performance engine (US & NSE India).

Python 3.8+ standard-library only. Records signals, plans, risk verdicts,
orders, broker responses, fills, exits, transaction costs, and trade outcomes
into trader/state/journal.json, and computes expectancy, R, win rate,
profit factor, drawdown, and strategy-level analytics.
"""

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "trader-data")
if DATA_DIR not in sys.path:
    sys.path.insert(0, DATA_DIR)

from contracts import SCHEMA_VERSION, UTC, infer_market, make_journal_entry, normalize_symbol, utc_iso  # noqa: E402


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


def _load_journal(path):
    doc = _read_json(path)
    if isinstance(doc, dict) and isinstance(doc.get("entries"), list):
        return doc
    return {"schema_version": SCHEMA_VERSION, "contract": "journal_store", "entries": []}


def _make_id(timestamp, symbol, stage, payload):
    raw = json.dumps({"ts": timestamp, "sym": symbol, "stage": stage, "p": payload}, sort_keys=True)
    return "jrn_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def append_entry(journal_path, symbol, market, stage, payload, strategy="manual", timestamp=None, entry_id=None):
    store = _load_journal(journal_path)
    norm_sym, norm_mkt = normalize_symbol(symbol, market)
    ts = timestamp or utc_iso(datetime.now(UTC))
    eid = entry_id or _make_id(ts, norm_sym, stage, payload)
    for existing in store["entries"]:
        if existing.get("entry_id") == eid:
            return existing, False
    rec = make_journal_entry(
        entry_id=eid,
        timestamp=ts,
        symbol=norm_sym,
        market=norm_mkt,
        stage=stage,
        payload=payload,
        strategy=strategy,
    )
    store["entries"].append(rec)
    _write_json(journal_path, store)
    return rec, True


def sync_from_workspace(
    journal_path="trader/state/journal.json",
    plan_path="trader/plan.json",
    orders_path="trader/orders.json",
    risk_path="trader/state/risk.json",
    broker_path="trader/state/broker.json",
):
    added = 0
    plan = _read_json(plan_path)
    if isinstance(plan, dict) and plan.get("symbol"):
        ts = plan.get("created_at") or utc_iso(datetime.now(UTC))
        _, is_new = append_entry(
            journal_path, plan["symbol"], infer_market(plan["symbol"]),
            "plan", plan, strategy=plan.get("setup", "manual"), timestamp=ts
        )
        added += int(is_new)

    orders = _read_json(orders_path)
    if isinstance(orders, dict):
        for o in orders.get("orders") or []:
            if isinstance(o, dict) and o.get("symbol"):
                ts = orders.get("created_at") or utc_iso(datetime.now(UTC))
                _, is_new = append_entry(
                    journal_path, o["symbol"], infer_market(o["symbol"]),
                    "order", o, strategy=o.get("strategy", "manual"), timestamp=ts
                )
                added += int(is_new)

    risk = _read_json(risk_path)
    if isinstance(risk, dict):
        for v in risk.get("results") or risk.get("verdicts") or risk.get("orders") or []:
            if isinstance(v, dict) and v.get("symbol"):
                ts = risk.get("checked_at") or utc_iso(datetime.now(UTC))
                _, is_new = append_entry(
                    journal_path, v["symbol"], infer_market(v["symbol"]),
                    "risk", v, timestamp=ts
                )
                added += int(is_new)

    broker = _read_json(broker_path)
    if isinstance(broker, dict):
        for b in broker.get("orders") or broker.get("fills") or []:
            if isinstance(b, dict) and b.get("symbol"):
                ts = b.get("at") or b.get("timestamp") or b.get("filled_at") or utc_iso(datetime.now(UTC))
                if b.get("realized_pnl") is not None:
                    stage = "outcome"
                elif b.get("status") == "filled":
                    stage = "fill"
                else:
                    stage = "broker"
                _, is_new = append_entry(
                    journal_path, b["symbol"], infer_market(b["symbol"]),
                    stage, b, strategy=b.get("strategy", "manual"), timestamp=ts
                )
                added += int(is_new)

    return added


def _compute_stats(outcomes):
    if not outcomes:
        return {
            "trades": 0,
            "wins": 0,
            "losses": 0,
            "breakevens": 0,
            "win_rate_pct": 0.0,
            "gross_pnl": 0.0,
            "transaction_costs": 0.0,
            "net_pnl": 0.0,
            "expectancy_usd": 0.0,
            "average_r": None,
            "profit_factor": None,
            "max_drawdown_usd": 0.0,
        }

    net_pnls = []
    costs = []
    r_vals = []
    wins = []
    losses = []
    breakevens = 0

    for item in outcomes:
        p = item.get("payload") or {}
        if p.get("net_pnl") is not None:
            net = float(p["net_pnl"])
            cost = float(p.get("commission", 0) or 0) + float(p.get("slippage", 0) or 0)
        elif p.get("realized_pnl") is not None:
            cost = float(p.get("commission", 0) or 0) + float(p.get("slippage", 0) or 0)
            net = float(p["realized_pnl"]) - cost
        else:
            entry_px = float(p.get("entry_price", 0) or 0)
            exit_px = float(p.get("exit_price", 0) or 0)
            qty = float(p.get("qty", 0) or 0)
            side = str(p.get("side", "buy")).lower()
            cost = float(p.get("commission", 0) or 0) + float(p.get("slippage", 0) or 0)
            gross = ((exit_px - entry_px) * qty) if side == "buy" else ((entry_px - exit_px) * qty)
            net = gross - cost

        net_pnls.append(net)
        costs.append(cost)
        if net > 0:
            wins.append(net)
        elif net < 0:
            losses.append(abs(net))
        else:
            breakevens += 1

        if p.get("r_multiple") is not None:
            r_vals.append(float(p["r_multiple"]))
        elif p.get("risk_usd") and float(p["risk_usd"]) > 0:
            r_vals.append(net / float(p["risk_usd"]))

    n = len(net_pnls)
    win_rate = len(wins) / float(n)
    loss_rate = len(losses) / float(n)
    avg_win = (sum(wins) / len(wins)) if wins else 0.0
    avg_loss = (sum(losses) / len(losses)) if losses else 0.0
    expectancy = (win_rate * avg_win) - (loss_rate * avg_loss)
    gross_profit = sum(wins)
    gross_loss = sum(losses)
    profit_factor = round(gross_profit / gross_loss, 4) if gross_loss > 0 else None

    eq = 0.0
    peak = 0.0
    max_dd = 0.0
    for pnl in net_pnls:
        eq += pnl
        if eq > peak:
            peak = eq
        dd = peak - eq
        if dd > max_dd:
            max_dd = dd

    total_net = sum(net_pnls)
    total_cost = sum(costs)
    return {
        "trades": n,
        "wins": len(wins),
        "losses": len(losses),
        "breakevens": breakevens,
        "win_rate_pct": round(win_rate * 100.0, 2),
        "gross_pnl": round(total_net + total_cost, 2),
        "transaction_costs": round(total_cost, 2),
        "net_pnl": round(total_net, 2),
        "expectancy_usd": round(expectancy, 2),
        "average_r": round(sum(r_vals) / len(r_vals), 3) if r_vals else None,
        "profit_factor": profit_factor,
        "max_drawdown_usd": round(max_dd, 2),
    }


def compute_performance(journal_path="trader/state/journal.json", market="all", strategy=None):
    store = _load_journal(journal_path)
    entries = store["entries"]
    if market in ("us", "nse"):
        entries = [e for e in entries if e.get("market") == market]
    if strategy:
        entries = [e for e in entries if e.get("strategy") == strategy]

    outcomes = [e for e in entries if e.get("stage") in ("outcome", "exit")]
    overall = _compute_stats(outcomes)

    by_strategy = {}
    for e in outcomes:
        s = e.get("strategy", "manual")
        by_strategy.setdefault(s, []).append(e)
    strategy_stats = {s: _compute_stats(items) for s, items in sorted(by_strategy.items())}

    by_market = {}
    for e in outcomes:
        m = e.get("market", "us")
        by_market.setdefault(m, []).append(e)
    market_stats = {m: _compute_stats(items) for m, items in sorted(by_market.items())}

    stage_counts = {}
    for e in entries:
        st = e.get("stage", "unknown")
        stage_counts[st] = stage_counts.get(st, 0) + 1

    return {
        "schema_version": SCHEMA_VERSION,
        "contract": "journal_performance",
        "overall": overall,
        "by_strategy": strategy_stats,
        "by_market": market_stats,
        "stage_counts": stage_counts,
    }


def cmd_record(args):
    payload = {
        "side": args.side,
        "qty": args.qty,
        "entry_price": args.entry_price,
        "exit_price": args.exit_price,
        "risk_usd": args.risk_usd,
        "commission": args.commission,
        "slippage": args.slippage,
        "note": args.note,
    }
    payload = {k: v for k, v in payload.items() if v is not None}
    rec, is_new = append_entry(
        journal_path=args.journal,
        symbol=args.symbol,
        market=args.market,
        stage=args.stage,
        payload=payload,
        strategy=args.strategy,
        timestamp=args.timestamp,
    )
    if args.json:
        print(json.dumps({"recorded": is_new, "entry": rec}, indent=2))
    else:
        print("{0}: {1} {2} ({3}) [{4}]".format(
            "Recorded" if is_new else "Duplicate skipped",
            rec["symbol"], rec["stage"], rec["strategy"], rec["entry_id"]
        ))
    return 0


def cmd_sync(args):
    added = sync_from_workspace(
        journal_path=args.journal,
        plan_path=args.plan,
        orders_path=args.orders,
        risk_path=args.risk,
        broker_path=args.broker,
    )
    if args.json:
        print(json.dumps({"added": added, "journal": args.journal}, indent=2))
    else:
        print("Synced {0} new journal entries into {1}".format(added, args.journal))
    return 0


def cmd_list(args):
    store = _load_journal(args.journal)
    items = store["entries"]
    if args.symbol:
        sym = args.symbol.strip().upper()
        items = [e for e in items if e.get("symbol") == sym]
    if args.market in ("us", "nse"):
        items = [e for e in items if e.get("market") == args.market]
    if args.stage:
        items = [e for e in items if e.get("stage") == args.stage]
    items = items[-args.limit:]
    if args.json:
        print(json.dumps({"count": len(items), "entries": items}, indent=2))
    else:
        print("JOURNAL ENTRIES ({0})".format(len(items)))
        for e in items:
            print("  {0} | {1:<11} | {2:<3} | {3:<8} | {4}".format(
                e["timestamp"], e["symbol"], e["market"].upper(), e["stage"], e["strategy"]
            ))
    return 0


def cmd_performance(args):
    perf = compute_performance(journal_path=args.journal, market=args.market, strategy=args.strategy)
    if args.json:
        print(json.dumps(perf, indent=2))
    else:
        ov = perf["overall"]
        print("JOURNAL PERFORMANCE ({0})".format(args.market.upper()))
        print("  Trades: {0} (W:{1} L:{2} BE:{3}) | Win Rate: {4:.1f}%".format(
            ov["trades"], ov["wins"], ov["losses"], ov["breakevens"], ov["win_rate_pct"]
        ))
        print("  Net P&L: {0:+.2f} | Costs: {1:.2f} | Expectancy: {2:+.2f} | Avg R: {3} | PF: {4} | Max DD: {5:.2f}".format(
            ov["net_pnl"], ov["transaction_costs"], ov["expectancy_usd"],
            ov["average_r"], ov["profit_factor"], ov["max_drawdown_usd"]
        ))
    return 0


def build_parser():
    p = argparse.ArgumentParser(description="Persistent trading journal (US & NSE India)")
    sub = p.add_subparsers(dest="command", required=True)

    rec = sub.add_parser("record")
    rec.add_argument("symbol")
    rec.add_argument("--market", choices=["us", "nse"], default=None)
    rec.add_argument("--stage", choices=["signal", "plan", "risk", "order", "broker", "fill", "exit", "outcome"], required=True)
    rec.add_argument("--strategy", default="manual")
    rec.add_argument("--side", default="buy")
    rec.add_argument("--qty", type=float, default=None)
    rec.add_argument("--entry-price", type=float, default=None)
    rec.add_argument("--exit-price", type=float, default=None)
    rec.add_argument("--risk-usd", type=float, default=None)
    rec.add_argument("--commission", type=float, default=0.0)
    rec.add_argument("--slippage", type=float, default=0.0)
    rec.add_argument("--note", default=None)
    rec.add_argument("--timestamp", default=None)
    rec.add_argument("--journal", default="trader/state/journal.json")
    rec.add_argument("--json", action="store_true")
    rec.set_defaults(func=cmd_record)

    sy = sub.add_parser("sync")
    sy.add_argument("--journal", default="trader/state/journal.json")
    sy.add_argument("--plan", default="trader/plan.json")
    sy.add_argument("--orders", default="trader/orders.json")
    sy.add_argument("--risk", default="trader/state/risk.json")
    sy.add_argument("--broker", default="trader/state/broker.json")
    sy.add_argument("--json", action="store_true")
    sy.set_defaults(func=cmd_sync)

    ls = sub.add_parser("list")
    ls.add_argument("--journal", default="trader/state/journal.json")
    ls.add_argument("--symbol", default=None)
    ls.add_argument("--market", choices=["all", "us", "nse"], default="all")
    ls.add_argument("--stage", default=None)
    ls.add_argument("--limit", type=int, default=50)
    ls.add_argument("--json", action="store_true")
    ls.set_defaults(func=cmd_list)

    pf = sub.add_parser("performance")
    pf.add_argument("--journal", default="trader/state/journal.json")
    pf.add_argument("--market", choices=["all", "us", "nse"], default="all")
    pf.add_argument("--strategy", default=None)
    pf.add_argument("--json", action="store_true")
    pf.set_defaults(func=cmd_performance)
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
