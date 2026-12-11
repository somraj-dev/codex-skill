"""Strictly read-only performance & strategy intelligence engine for Marcus Phase 3.

Python 3.8+ standard-library only. Reads existing Marcus state files as the
single source of truth without modifying positions, orders, configs, or ledgers.
Separates paper trading, live trading, backtest results, and stress simulations.
"""

import json
import math
import os
import random
from datetime import datetime, timedelta, timezone

UTC = timezone.utc


def default_paths(base_dir="trader"):
    return {
        "config": os.path.join(base_dir, "config.json"),
        "prices": os.path.join(base_dir, "prices.json"),
        "timemachine": os.path.join(base_dir, "timemachine.json"),
        "paper_portfolio": os.path.join(base_dir, "state", "paper_sim_portfolio.json"),
        "paper_ledger": os.path.join(base_dir, "state", "paper_sim_ledger.json"),
        "journal": os.path.join(base_dir, "state", "journal.json"),
        "risk": os.path.join(base_dir, "state", "risk.json"),
        "tasks": os.path.join(base_dir, "state", "tasks.json"),
        "telemetry": os.path.join(base_dir, "state", "marcus_telemetry.jsonl"),
        "backtests": os.path.join(base_dir, "state", "marcus_backtests.json"),
        "permissions": os.path.join("agents", "hermes", "permissions.yaml"),
    }


def _read_json(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _read_jsonl(path):
    if not path or not os.path.isfile(path):
        return []
    rows = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except Exception:
                    continue
    return rows


def _parse_iso(ts):
    if not ts or not isinstance(ts, str):
        return None
    s = ts.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except Exception:
        return None


def _utc_iso(now_utc=None):
    return (now_utc or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _prices_map(prices_path):
    doc = _read_json(prices_path, {}) or {}
    raw = doc.get("prices") if isinstance(doc.get("prices"), dict) else doc
    out = {}
    for k, v in raw.items():
        if isinstance(v, dict):
            px = v.get("price", v.get("last", v.get("close")))
            if px is not None:
                out[k.upper()] = float(px)
        elif isinstance(v, (int, float)):
            out[k.upper()] = float(v)
    return out


def _dedupe_fills(raw_fills):
    """Idempotent deduplication of ledger fills by execution_id or canonical key."""
    seen = set()
    unique = []
    duplicates = 0
    for f in raw_fills or []:
        if not isinstance(f, dict):
            continue
        eid = f.get("execution_id")
        if eid:
            key = ("id", str(eid))
        else:
            key = (
                "canon",
                str(f.get("fingerprint", "")),
                str(f.get("symbol", "")).upper(),
                str(f.get("side", "")).lower(),
                str(f.get("filled_at") or f.get("exited_at") or ""),
                float(f.get("qty", 0) or 0),
                float(f.get("fill_price", f.get("exit_price", 0)) or 0),
            )
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        unique.append(f)
    return unique, duplicates


def _period_cutoff(period=None, since=None, now_utc=None):
    now_dt = now_utc or datetime.now(UTC)
    if since:
        dt = _parse_iso(since if "T" in since else since + "T00:00:00Z")
        if dt is not None:
            return dt
    if not period:
        return None
    p = str(period).strip().lower()
    if p.endswith("d") and p[:-1].isdigit():
        return now_dt - timedelta(days=int(p[:-1]))
    if p.endswith("h") and p[:-1].isdigit():
        return now_dt - timedelta(hours=int(p[:-1]))
    return None


def _extract_ledger_data(paths, period=None, since=None, now_utc=None):
    cfg = _read_json(paths["config"], {}) or {}
    pf = _read_json(paths["paper_portfolio"], {"cash": float(cfg.get("budget", 5000.0)), "positions": []}) or {}
    ledger = _read_json(paths["paper_ledger"], {"mode": "PAPER_SIM_ONLY", "fills": [], "working_orders": []}) or {}
    prices = _prices_map(paths["prices"])
    journal = _read_json(paths["journal"], {"entries": []}) or {}

    raw_fills = ledger.get("fills") or []
    fills, dup_count = _dedupe_fills(raw_fills)
    cutoff = _period_cutoff(period=period, since=since, now_utc=now_utc)

    # Separate entry fills (buy) vs closed trade outcomes (sell with net_pnl/exit_price)
    entries = []
    closed = []
    for f in fills:
        ts_str = f.get("exited_at") or f.get("filled_at")
        ts_dt = _parse_iso(ts_str)
        if cutoff and ts_dt and ts_dt < cutoff:
            continue
        side = str(f.get("side", "buy")).lower()
        is_closed = (f.get("net_pnl") is not None) or (f.get("exit_price") is not None) or (side == "sell" and f.get("entry_price") is not None)
        if is_closed:
            closed.append(f)
        else:
            entries.append(f)

    # Sort closed trades chronologically for valid equity curve & drawdown
    closed.sort(key=lambda x: x.get("exited_at") or x.get("filled_at") or "")

    # Match entry timestamps for holding period if available
    last_entry_ts = {}
    for e in sorted(entries, key=lambda x: x.get("filled_at") or ""):
        last_entry_ts[str(e.get("symbol", "")).upper()] = _parse_iso(e.get("filled_at"))

    initial_cash = float(cfg.get("budget", 5000.0))
    equity = initial_cash
    peak = initial_cash
    max_dd_usd = 0.0
    max_dd_pct = 0.0
    wins = []
    losses = []
    breakevens = []
    total_fees = 0.0
    total_slippage_est = 0.0
    hold_hours = []

    for c in closed:
        net = float(c.get("net_pnl", 0.0) or 0.0)
        comm = float(c.get("commission", 0.0) or 0.0)
        qty = float(c.get("qty", 0.0) or 0.0)
        slip_bps = float(c.get("slippage_bps", 2.0) or 0.0)
        exit_px = float(c.get("exit_price", c.get("fill_price", 0.0)) or 0.0)
        total_fees += comm
        total_slippage_est += round((slip_bps / 10000.0) * exit_px * qty, 4)

        equity += net
        if equity > peak:
            peak = equity
        dd_usd = peak - equity
        dd_pct = (dd_usd / peak * 100.0) if peak > 0 else 0.0
        if dd_usd > max_dd_usd:
            max_dd_usd = dd_usd
        if dd_pct > max_dd_pct:
            max_dd_pct = dd_pct

        if net > 0:
            wins.append(net)
        elif net < 0:
            losses.append(abs(net))
        else:
            breakevens.append(net)

        sym = str(c.get("symbol", "")).upper()
        ex_dt = _parse_iso(c.get("exited_at") or c.get("filled_at"))
        en_dt = _parse_iso(c.get("entered_at")) or last_entry_ts.get(sym)
        if ex_dt and en_dt and ex_dt >= en_dt:
            hold_hours.append((ex_dt - en_dt).total_seconds() / 3600.0)

    # Open positions & unrealized P&L (strictly separate from closed realized P&L)
    open_positions = []
    unrealized_pnl = 0.0
    invested_value = 0.0
    raw_positions = pf.get("positions") or []
    pos_iter = raw_positions.values() if isinstance(raw_positions, dict) else raw_positions
    for p in pos_iter:
        if not isinstance(p, dict):
            continue
        sym = str(p.get("ticker") or p.get("symbol") or "").upper()
        shares = float(p.get("shares", p.get("qty", 0)) or 0)
        if not sym or shares <= 0:
            continue
        lots = p.get("lots") or []
        lot_cost = sum(float(l.get("cost", 0) or 0) for l in lots)
        lot_shares = sum(float(l.get("shares", 0) or 0) for l in lots)
        avg_entry = (lot_cost / lot_shares) if lot_shares > 0 else float(p.get("avg_cost", p.get("avg_entry", 0)) or 0)
        curr_px = prices.get(sym, avg_entry)
        mkt_val = shares * curr_px
        unrl = (curr_px - avg_entry) * shares if avg_entry > 0 else 0.0
        invested_value += mkt_val
        unrealized_pnl += unrl
        open_positions.append({
            "symbol": sym,
            "qty": shares,
            "avg_entry": round(avg_entry, 4),
            "current_price": round(curr_px, 4),
            "market_value": round(mkt_val, 2),
            "unrealized_pnl": round(unrl, 2),
            "stop_loss": p.get("stop_loss"),
            "take_profit": p.get("take_profit"),
            "strategy": p.get("strategy", "paper_sim"),
            "agent": p.get("agent", "marcus"),
        })

    cash = float(pf.get("cash", initial_cash))
    total_equity = round(cash + invested_value, 2)
    gross_profit = round(sum(wins), 2)
    gross_loss = round(sum(losses), 2)
    realized_net = round(sum(float(c.get("net_pnl", 0) or 0) for c in closed), 2)
    win_rate = round((len(wins) / float(len(closed))) * 100.0, 2) if closed else None
    profit_factor = round(gross_profit / gross_loss, 4) if gross_loss > 0 else None

    # Rejected opportunities from journal
    rejected_opps = [
        e for e in (journal.get("entries") or [])
        if e.get("stage") == "signal" and (e.get("payload") or {}).get("status") == "rejected"
    ]

    return {
        "mode": "PAPER",
        "initial_capital": round(initial_cash, 2),
        "cash": round(cash, 2),
        "invested_value": round(invested_value, 2),
        "total_equity": total_equity,
        "fills_total": len(fills),
        "duplicate_fills_ignored": dup_count,
        "entry_fills": entries,
        "closed_trades": closed,
        "open_positions": open_positions,
        "rejected_opportunities": rejected_opps,
        "wins_count": len(wins),
        "losses_count": len(losses),
        "breakeven_count": len(breakevens),
        "win_rate_pct": win_rate,
        "gross_profit": gross_profit,
        "gross_loss": gross_loss,
        "realized_pnl": realized_net,
        "unrealized_pnl": round(unrealized_pnl, 2),
        "net_pnl": round(realized_net + unrealized_pnl, 2),
        "avg_win": round(sum(wins) / len(wins), 2) if wins else None,
        "avg_loss": round(-sum(losses) / len(losses), 2) if losses else None,
        "profit_factor": profit_factor,
        "avg_holding_hours": round(sum(hold_hours) / len(hold_hours), 2) if hold_hours else None,
        "total_fees": round(total_fees, 2),
        "estimated_slippage_usd": round(total_slippage_est, 2),
        "max_drawdown_usd": round(max_dd_usd, 2),
        "max_drawdown_pct": round(max_dd_pct, 2),
        "working_orders": ledger.get("working_orders") or [],
    }


def _load_backtests(paths):
    bt_doc = _read_json(paths["backtests"], {}) or {}
    items = list(bt_doc.get("results") or []) if isinstance(bt_doc, dict) else []
    tm = _read_json(paths["timemachine"])
    if isinstance(tm, dict) and tm.get("symbol"):
        items.append({
            "strategy": "timemachine_orb",
            "version": "1.0.0",
            "symbol": tm.get("symbol"),
            "sample_size": (tm.get("history") or {}).get("sessions", 60),
            "in_sample_return_pct": None,
            "oos_return_pct": None,
            "walk_forward_status": "N/A",
            "status": "passed" if (tm.get("verdict") or "").lower() not in ("avoid", "poor") else "warning",
            "source": "timemachine.json",
        })
    return items


def build_report(paths, period=None):
    ld = _extract_ledger_data(paths, period=period)
    risk_doc = _read_json(paths["risk"], {}) or {}
    q_doc = _read_json(paths["tasks"], {"tasks": []}) or {}
    tasks = q_doc.get("tasks") or []
    backtests = _load_backtests(paths)

    risk_violations = int(risk_doc.get("block", 0))
    eval_tasks = [t for t in tasks if t.get("task_type") in ("backtest.run", "quant.signal", "quant.pairs")]
    bt_done = [t for t in tasks if t.get("task_type") == "backtest.run" and t.get("status") in ("succeeded", "completed")]
    stress_done = [t for t in tasks if t.get("task_type") == "portfolio.stress" and t.get("status") in ("succeeded", "completed")]

    return {
        "as_of": _utc_iso(),
        "account_mode": "PAPER",
        "period": period or "all",
        "executed_trades_total": len(ld["closed_trades"]) + len(ld["open_positions"]),
        "closed_trades": len(ld["closed_trades"]),
        "open_trades": len(ld["open_positions"]),
        "winning_trades": ld["wins_count"],
        "losing_trades": ld["losses_count"],
        "realized_pnl": ld["realized_pnl"],
        "unrealized_pnl": ld["unrealized_pnl"],
        "net_pnl": ld["net_pnl"],
        "win_rate_pct": ld["win_rate_pct"],
        "profit_factor": ld["profit_factor"],
        "max_drawdown_usd": ld["max_drawdown_usd"],
        "max_drawdown_pct": ld["max_drawdown_pct"],
        "risk_violations": risk_violations,
        "strategies_evaluated": len(eval_tasks) or len(backtests),
        "backtests_completed": len(bt_done) + len(backtests),
        "stress_tests_completed": len(stress_done),
        "agent_activity": {
            "hermes_tasks": sum(1 for t in tasks if t.get("requester") == "hermes" or t.get("assigned_to") == "hermes"),
            "codex_tasks": sum(1 for t in tasks if t.get("assigned_to") == "codex"),
            "marcus_tasks": sum(1 for t in tasks if t.get("assigned_to") == "marcus"),
            "failed_tasks": sum(1 for t in tasks if t.get("status") == "failed"),
        },
        "total_equity": ld["total_equity"],
        "cash": ld["cash"],
        "duplicate_fills_ignored": ld["duplicate_fills_ignored"],
    }


def build_performance(paths, period=None, since=None):
    ld = _extract_ledger_data(paths, period=period, since=since)
    daily_pnl = {}
    by_strategy = {}
    by_agent = {}
    long_pnl = 0.0
    short_pnl = 0.0
    long_n = 0
    short_n = 0

    for c in ld["closed_trades"]:
        net = float(c.get("net_pnl", 0) or 0)
        day = str(c.get("exited_at") or c.get("filled_at") or "unknown")[:10]
        daily_pnl[day] = round(daily_pnl.get(day, 0.0) + net, 2)

        strat = c.get("strategy", "paper_sim")
        st = by_strategy.setdefault(strat, {"trades": 0, "wins": 0, "losses": 0, "net_pnl": 0.0})
        st["trades"] += 1
        st["net_pnl"] = round(st["net_pnl"] + net, 2)
        if net > 0:
            st["wins"] += 1
        elif net < 0:
            st["losses"] += 1

        ag = c.get("agent", "marcus")
        ag_rec = by_agent.setdefault(ag, {"trades": 0, "wins": 0, "net_pnl": 0.0})
        ag_rec["trades"] += 1
        ag_rec["net_pnl"] = round(ag_rec["net_pnl"] + net, 2)
        if net > 0:
            ag_rec["wins"] += 1

        # In paper_sim, closed trades record exit side ("sell") for long positions unless position_side=="short"
        pos_side = str(c.get("position_side", "long")).lower()
        if pos_side == "short":
            short_pnl += net
            short_n += 1
        else:
            long_pnl += net
            long_n += 1

    return {
        "as_of": _utc_iso(),
        "account_mode": "PAPER",
        "period": period or "all",
        "period": period or ("since:" + since if since else "all"),
        "realized_pnl": ld["realized_pnl"],
        "unrealized_pnl": ld["unrealized_pnl"],
        "net_pnl": ld["net_pnl"],
        "gross_profit": ld["gross_profit"],
        "gross_loss": ld["gross_loss"],
        "win_rate_pct": ld["win_rate_pct"],
        "avg_win": ld["avg_win"],
        "avg_loss": ld["avg_loss"],
        "profit_factor": ld["profit_factor"],
        "avg_holding_hours": ld["avg_holding_hours"],
        "max_drawdown_usd": ld["max_drawdown_usd"],
        "max_drawdown_pct": ld["max_drawdown_pct"],
        "daily_pnl": [{"date": d, "net_pnl": v} for d, v in sorted(daily_pnl.items())],
        "long_vs_short": {
            "long": {"trades": long_n, "net_pnl": round(long_pnl, 2)},
            "short": {"trades": short_n, "net_pnl": round(short_pnl, 2)},
        },
        "by_strategy": by_strategy,
        "by_agent": by_agent,
    }


def build_trades_summary(paths, agent=None):
    ld = _extract_ledger_data(paths)
    agent_filter = agent.strip().lower() if agent else None
    closed_rows = []
    wins = 0
    losses = 0
    breakevens = 0
    for c in ld["closed_trades"]:
        row_agent = str(c.get("agent", "marcus"))
        if agent_filter and row_agent.lower() != agent_filter:
            continue
        qty = float(c.get("qty", 0) or 0)
        exit_px = float(c.get("exit_price", c.get("fill_price", 0)) or 0)
        slip_bps = float(c.get("slippage_bps", 2.0) or 0)
        net_val = float(c.get("net_pnl", 0) or 0)
        if net_val > 0:
            wins += 1
        elif net_val < 0:
            losses += 1
        else:
            breakevens += 1
        closed_rows.append({
            "symbol": c.get("symbol"),
            "qty": qty,
            "entry_price": c.get("entry_price"),
            "exit_price": exit_px,
            "realized_pnl": c.get("net_pnl"),
            "fees": c.get("commission", 0.0),
            "slippage_est": round((slip_bps / 10000.0) * exit_px * qty, 4),
            "strategy": c.get("strategy", "paper_sim"),
            "agent": row_agent,
            "timestamp": c.get("exited_at") or c.get("filled_at"),
            "exit_reason": c.get("exit_reason"),
        })
    open_rows = [
        p for p in ld["open_positions"]
        if not agent_filter or str(p.get("agent", "marcus")).lower() == agent_filter
    ]
    return {
        "as_of": _utc_iso(),
        "account_mode": "PAPER",
        "agent_filter": agent or "all",
        "executed_trades_total": len(closed_rows) + len(open_rows),
        "closed_count": len(closed_rows),
        "open_count": len(open_rows),
        "winning_count": wins,
        "losing_count": losses,
        "breakeven_count": breakevens,
        "rejected_opportunities_count": len(ld["rejected_opportunities"]),
        "closed_trades": closed_rows,
        "open_positions": open_rows,
        "rejected_opportunities": [
            {
                "symbol": r.get("symbol"),
                "strategy": r.get("strategy"),
                "reason": (r.get("payload") or {}).get("validation"),
                "timestamp": r.get("timestamp"),
            }
            for r in ld["rejected_opportunities"]
        ],
    }


def build_strategies_performance(paths):
    ld = _extract_ledger_data(paths)
    backtests = _load_backtests(paths)
    bt_by_strat = {}
    for b in backtests:
        bt_by_strat[b.get("strategy", "unknown")] = b

    strats = {}
    for c in ld["closed_trades"]:
        s = c.get("strategy", "paper_sim")
        rec = strats.setdefault(s, {"pnls": [], "rs": [], "wins": [], "losses": []})
        net = float(c.get("net_pnl", 0) or 0)
        rec["pnls"].append(net)
        if c.get("r_multiple") is not None:
            rec["rs"].append(float(c["r_multiple"]))
        if net > 0:
            rec["wins"].append(net)
        elif net < 0:
            rec["losses"].append(abs(net))

    for s_name in bt_by_strat:
        strats.setdefault(s_name, {"pnls": [], "rs": [], "wins": [], "losses": []})

    leaderboard = []
    for s_name, rec in sorted(strats.items()):
        n = len(rec["pnls"])
        gp = sum(rec["wins"])
        gl = sum(rec["losses"])
        eq = 0.0
        pk = 0.0
        mdd = 0.0
        for p in rec["pnls"]:
            eq += p
            pk = max(pk, eq)
            mdd = max(mdd, pk - eq)
        bt = bt_by_strat.get(s_name, {})
        warnings = []
        if n < 20:
            warnings.append("insufficient_sample (n={0} < 20)".format(n))
        if not bt:
            warnings.append("no_backtest_record")
        leaderboard.append({
            "strategy_id": s_name,
            "version": bt.get("version", "1.0.0"),
            "trades": n,
            "win_rate_pct": round((len(rec["wins"]) / float(n)) * 100.0, 2) if n else None,
            "net_pnl": round(sum(rec["pnls"]), 2),
            "profit_factor": round(gp / gl, 4) if gl > 0 else None,
            "avg_return_usd": round(sum(rec["pnls"]) / n, 2) if n else None,
            "max_drawdown_usd": round(mdd, 2),
            "avg_rr": round(sum(rec["rs"]) / len(rec["rs"]), 3) if rec["rs"] else None,
            "backtest_status": bt.get("status", "N/A"),
            "oos_status": bt.get("oos_status", "N/A"),
            "walk_forward_status": bt.get("walk_forward_status", "N/A"),
            "stress_test_status": "AVAILABLE" if n > 0 else "N/A",
            "warnings": warnings,
        })
    return {"as_of": _utc_iso(), "leaderboard": leaderboard}


def build_backtest_report(paths):
    items = _load_backtests(paths)
    passed = [b for b in items if b.get("status") in ("passed", "approved")]
    rejected = [b for b in items if b.get("status") in ("rejected", "failed")]
    return {
        "as_of": _utc_iso(),
        "note": "Backtest returns are historical simulations and are kept strictly separate from paper-trading P&L.",
        "total_backtests": len(items),
        "passed_count": len(passed),
        "rejected_count": len(rejected),
        "backtests": items,
    }


def build_risk_report(paths):
    ld = _extract_ledger_data(paths)
    cfg = _read_json(paths["config"], {}) or {}
    risk_doc = _read_json(paths["risk"], {}) or {}
    equity = ld["total_equity"]
    gross_exp = ld["invested_value"]
    net_exp = ld["invested_value"]  # long-only unless short positions added

    pos_conc = []
    for p in ld["open_positions"]:
        wt = (p["market_value"] / equity * 100.0) if equity > 0 else 0.0
        risk_amt = abs(p["avg_entry"] - float(p["stop_loss"])) * p["qty"] if p.get("stop_loss") else None
        pos_conc.append({
            "symbol": p["symbol"],
            "weight_pct": round(wt, 2),
            "risk_at_stop_usd": round(risk_amt, 2) if risk_amt is not None else "N/A",
        })

    # Loss streaks & largest losing trade
    cur_streak = 0
    max_streak = 0
    largest_loss = 0.0
    pnls = [float(c.get("net_pnl", 0) or 0) for c in ld["closed_trades"]]
    for p in pnls:
        if p < 0:
            cur_streak += 1
            max_streak = max(max_streak, cur_streak)
            largest_loss = min(largest_loss, p)
        else:
            cur_streak = 0

    var_95 = None
    es_95 = None
    if len(pnls) >= 5:
        s_pnls = sorted(pnls)
        idx = max(0, int(math.floor(0.05 * len(s_pnls))))
        var_95 = round(s_pnls[idx], 2)
        tail = s_pnls[:idx + 1]
        es_95 = round(sum(tail) / len(tail), 2)

    rejected_checks = [r for r in (risk_doc.get("results") or []) if r.get("verdict") == "BLOCK"]
    return {
        "as_of": _utc_iso(),
        "account_mode": "PAPER",
        "max_drawdown_usd": ld["max_drawdown_usd"],
        "max_drawdown_pct": ld["max_drawdown_pct"],
        "portfolio_equity": equity,
        "gross_exposure_usd": round(gross_exp, 2),
        "net_exposure_usd": round(net_exp, 2),
        "gross_exposure_pct": round((gross_exp / equity * 100.0) if equity > 0 else 0.0, 2),
        "long_exposure_usd": round(gross_exp, 2),
        "short_exposure_usd": 0.0,
        "position_concentration": pos_conc,
        "max_loss_streak": max_streak,
        "largest_losing_trade": round(largest_loss, 2) if largest_loss < 0 else 0.0,
        "var_95_trade_usd": var_95 if var_95 is not None else "N/A (need >= 5 closed trades)",
        "expected_shortfall_95_usd": es_95 if es_95 is not None else "N/A (need >= 5 closed trades)",
        "risk_limit_violations": int(risk_doc.get("block", 0)),
        "rejected_risk_checks": rejected_checks,
        "configured_limits": {
            "max_loss_per_trade_usd": cfg.get("max_loss_per_trade_usd", 50),
            "max_daily_loss_usd": cfg.get("max_daily_loss_usd", 150),
            "max_position_pct": cfg.get("max_position_pct", 75),
        },
    }


def build_stress_test_report(paths, seed=42, simulations=1000):
    ld = _extract_ledger_data(paths)
    cfg = _read_json(paths["config"], {}) or {}
    daily_limit = float(cfg.get("max_daily_loss_usd", 150.0))
    equity = ld["total_equity"]
    invested = ld["invested_value"]
    pnls = [float(c.get("net_pnl", 0) or 0) for c in ld["closed_trades"]]

    scenarios = [
        {"name": "market_gap_down_5pct", "type": "HYPOTHETICAL", "impact_usd": round(-0.05 * invested, 2)},
        {"name": "market_gap_down_10pct", "type": "HYPOTHETICAL", "impact_usd": round(-0.10 * invested, 2)},
        {"name": "slippage_expansion_3x", "type": "HYPOTHETICAL", "impact_usd": round(-2.0 * ld["estimated_slippage_usd"], 2)},
        {"name": "commission_increase_2x", "type": "HYPOTHETICAL", "impact_usd": round(-1.0 * ld["total_fees"], 2)},
        {"name": "volatility_shock_2x_open_risk", "type": "HYPOTHETICAL", "impact_usd": round(-0.10 * invested, 2)},
    ]

    mc = {
        "type": "SIMULATED",
        "seed": int(seed),
        "simulations": int(simulations),
        "status": "INSUFFICIENT_DATA (need >= 2 closed trades)" if len(pnls) < 2 else "OK",
        "worst_case_simulated_dd_usd": None,
        "breach_daily_limit_prob_pct": None,
        "survival_rate_pct": None,
    }
    if len(pnls) >= 2:
        rng = random.Random(int(seed))
        horizon = max(10, len(pnls))
        worst_dd = 0.0
        breaches = 0
        survived = 0
        for _ in range(int(simulations)):
            seq = [rng.choice(pnls) for _ in range(horizon)]
            eq = equity
            pk = equity
            sim_dd = 0.0
            breached = False
            for r in seq:
                eq += r
                pk = max(pk, eq)
                sim_dd = max(sim_dd, pk - eq)
                if r <= -daily_limit or (pk - eq) >= daily_limit * 2.0:
                    breached = True
            worst_dd = max(worst_dd, sim_dd)
            if breached:
                breaches += 1
            if eq > equity * 0.5:
                survived += 1
        mc["worst_case_simulated_dd_usd"] = round(worst_dd, 2)
        mc["breach_daily_limit_prob_pct"] = round((breaches / float(simulations)) * 100.0, 2)
        mc["survival_rate_pct"] = round((survived / float(simulations)) * 100.0, 2)

    return {
        "as_of": _utc_iso(),
        "disclaimer": "Simulated and hypothetical stress results are NOT guaranteed predictions.",
        "assumptions": {
            "seed": int(seed),
            "simulations": int(simulations),
            "max_daily_loss_usd": daily_limit,
        },
        "scenarios": scenarios,
        "monte_carlo": mc,
    }


def build_agents_activity(paths):
    q_doc = _read_json(paths["tasks"], {"tasks": []}) or {}
    tasks = q_doc.get("tasks") or []
    tel = _read_jsonl(paths["telemetry"])
    journal = _read_json(paths["journal"], {"entries": []}) or {}
    risk_doc = _read_json(paths["risk"], {}) or {}
    ld = _extract_ledger_data(paths)

    traces = []
    for t in tasks[-20:]:
        traces.append({
            "task_id": t.get("task_id"),
            "hypothesis_id": t.get("idempotency_key"),
            "task_type": t.get("task_type"),
            "owner": t.get("assigned_to"),
            "status": t.get("status"),
            "retries": t.get("retry_count", 0),
        })

    return {
        "as_of": _utc_iso(),
        "hermes_research_tasks": sum(1 for t in tasks if t.get("requester") == "hermes"),
        "hypotheses_discovered": sum(1 for t in tasks if str(t.get("idempotency_key") or "").startswith("hyp_")),
        "codex_tasks_assigned": sum(1 for t in tasks if t.get("assigned_to") == "codex"),
        "strategies_evaluated": sum(1 for t in tasks if t.get("task_type") in ("backtest.run", "quant.signal", "quant.pairs")),
        "backtests_completed": sum(1 for t in tasks if t.get("task_type") == "backtest.run" and t.get("status") in ("succeeded", "completed")),
        "strategies_rejected": len(ld["rejected_opportunities"]) + sum(1 for t in tasks if t.get("status") == "rejected"),
        "risk_approvals": int(risk_doc.get("pass", 0)),
        "risk_rejections": int(risk_doc.get("block", 0)),
        "paper_executions": ld["fills_total"],
        "failed_tasks": sum(1 for t in tasks if t.get("status") == "failed"),
        "retried_tasks": sum(1 for t in tasks if int(t.get("retry_count", 0) or 0) > 0),
        "uptime_cycles": len(tel),
        "journal_entries": len(journal.get("entries") or []),
        "recent_traces": traces,
    }


def build_portfolio_view(paths):
    ld = _extract_ledger_data(paths)
    equity = ld["total_equity"]
    cash = ld["cash"]
    invested = ld["invested_value"]
    return {
        "as_of": _utc_iso(),
        "account_mode": "PAPER",
        "total_equity": equity,
        "cash": cash,
        "cash_pct": round((cash / equity * 100.0) if equity > 0 else 0.0, 2),
        "invested_value": invested,
        "invested_pct": round((invested / equity * 100.0) if equity > 0 else 0.0, 2),
        "realized_pnl": ld["realized_pnl"],
        "unrealized_pnl": ld["unrealized_pnl"],
        "net_pnl": ld["net_pnl"],
        "open_positions_count": len(ld["open_positions"]),
        "positions": ld["open_positions"],
    }


def build_journal_view(paths, limit=20):
    journal = _read_json(paths["journal"], {"entries": []}) or {}
    entries = list(journal.get("entries") or [])
    by_stage = {}
    for e in entries:
        st = str(e.get("stage") or "unknown")
        by_stage[st] = by_stage.get(st, 0) + 1
    recent = []
    for e in entries[-int(limit):]:
        recent.append({
            "timestamp": e.get("timestamp") or "",
            "stage": e.get("stage") or "unknown",
            "symbol": e.get("symbol") or "-",
            "strategy": e.get("strategy") or "-",
            "status": (e.get("payload") or {}).get("status") or "-",
            "detail": (e.get("payload") or {}).get("validation") or (e.get("payload") or {}).get("note") or "-",
        })
    return {
        "as_of": _utc_iso(),
        "account_mode": "PAPER",
        "total_entries": len(entries),
        "by_stage": by_stage,
        "recent_entries": recent,
    }
