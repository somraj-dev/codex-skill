#!/usr/bin/env python3
"""Marcus Autonomous Multi-Agent Paper-Trading Orchestrator.

Coordinates Hermes (research/discovery), Codex (strategy validation/backtest),
trader-risk (SHA-256 gate), and paper_sim (isolated paper execution).
Never executes live broker orders or modifies protected configurations.
"""

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

UTC = timezone.utc
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))

for sub in (
    HERE,
    os.path.join(ROOT, "trader-data"),
    os.path.join(ROOT, "trader-quant"),
    os.path.join(ROOT, "trader-regime"),
    os.path.join(ROOT, "trader-backtest"),
    os.path.join(ROOT, "trader-budget"),
    os.path.join(ROOT, "trader-risk"),
    os.path.join(ROOT, "trader-journal"),
    os.path.join(ROOT, "trader-portfolio"),
):
    if sub not in sys.path:
        sys.path.insert(0, sub)

import bus  # noqa: E402
import paper_sim  # noqa: E402
import data as data_mod  # noqa: E402
import quant as quant_mod  # noqa: E402
import regime as regime_mod  # noqa: E402
import backtest as backtest_mod  # noqa: E402
import size as size_mod  # noqa: E402
import check as risk_mod  # noqa: E402
import journal as journal_mod  # noqa: E402
import portfolio as portfolio_mod  # noqa: E402


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_json(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def discover_opportunities(
    symbols,
    market="us",
    offline_path=None,
    queue_path="trader/state/tasks.json",
    permissions_path="agents/hermes/permissions.yaml",
):
    """Hermes Phase 3: Screen tickers, observe regime & quant signals, enqueue tasks."""
    perms = bus.load_permissions(permissions_path)
    bus.validate_task_policy("data.overview", perms)

    hypotheses = []
    duplicates_prevented = 0
    errors = []

    for raw_sym in symbols:
        try:
            series = data_mod.fetch_series(
                raw_sym, market=market, interval="1d", range_str="6mo",
                adjusted=True, offline_path=offline_path, use_cache=not bool(offline_path),
            )
            bars = series.get("bars") or []
            if len(bars) < 25:
                errors.append({"symbol": series["symbol"], "error": "insufficient_bars ({0})".format(len(bars))})
                continue

            reg = regime_mod.classify_regime(series)
            qsig = quant_mod.analyze_single(series, lookback=20)
            strat = "momentum_breakout" if reg["trend_regime"] == "TRENDING_UP" else "mean_reversion_zscore"
            if qsig["direction"] == "MOMENTUM_LONG":
                strat = "sma_cross"

            as_of = bars[-1]["timestamp_local"]
            hid = "hyp_" + hashlib.sha256(
                "{0}|{1}|{2}".format(series["symbol"], strat, as_of[:10]).encode("utf-8")
            ).hexdigest()[:12]

            hyp = {
                "hypothesis_id": hid,
                "symbol": series["symbol"],
                "market": series["market"],
                "as_of": as_of,
                "discovered_at": _utc_iso(),
                "source": series["provider"],
                "data_class": series["data_class"],
                "regime": reg["trend_regime"],
                "vol_regime": reg["vol_regime"],
                "quant_direction": qsig["direction"],
                "quant_score": qsig["score"],
                "proposed_strategy": strat,
                "last_close": bars[-1]["close"],
            }
            _, created = bus.enqueue_task(
                queue_path=queue_path,
                task_type="backtest.run",
                args=["--symbol", series["symbol"], "--market", series["market"], "--strategy", strat],
                requester="hermes",
                idempotency_key=hid,
                permissions_path=permissions_path,
                priority=2 if qsig["direction"] != "NEUTRAL" else 5,
                assigned_to="codex",
            )
            if not created:
                duplicates_prevented += 1
            hypotheses.append((hyp, series))
        except Exception as exc:
            errors.append({"symbol": raw_sym, "error": str(exc)})

    return {"hypotheses": hypotheses, "duplicates_prevented": duplicates_prevented, "errors": errors}


def validate_strategy_hypothesis(
    hypothesis,
    series,
    min_bars=25,
    min_sharpe=0.0,
    max_drawdown_pct=25.0,
):
    """Codex Phase 4: Backtest with costs & reject incomplete/failing strategies."""
    bars = (series or {}).get("bars") or []
    if len(bars) < min_bars:
        return False, "insufficient_historical_bars ({0} < {1})".format(len(bars), min_bars), None

    strat = hypothesis.get("proposed_strategy")
    if strat not in ("sma_cross", "momentum_breakout", "mean_reversion_zscore"):
        return False, "unsupported_strategy: {0}".format(strat), None

    params = {"stop_loss_pct": 2.0, "take_profit_pct": 4.0}
    if strat == "sma_cross":
        params.update({"fast_period": 5, "slow_period": 15})
    elif strat == "momentum_breakout":
        params.update({"lookback": 10, "exit_lookback": 5})
    elif strat == "mean_reversion_zscore":
        params.update({"lookback": 15, "entry_z": -1.2, "exit_z": 0.2})

    assump = {
        "initial_capital": 10000.0,
        "slippage_bps": 2.0,
        "spread_bps": 1.0,
        "commission_per_share": 0.005,
        "min_commission": 1.0,
    }
    bt = backtest_mod.run_backtest_on_bars(
        bars, hypothesis["symbol"], hypothesis["market"], series.get("interval", "1d"),
        strategy=strat, params=params, assumptions=assump,
    )
    m = bt["metrics"]
    if m["trade_count"] < 1:
        return False, "zero_trades_in_backtest", bt
    if m["sharpe_ratio"] < min_sharpe:
        return False, "sharpe_below_threshold ({0} < {1})".format(m["sharpe_ratio"], min_sharpe), bt
    if m["max_drawdown_pct"] > max_drawdown_pct:
        return False, "drawdown_exceeded ({0}% > {1}%)".format(m["max_drawdown_pct"], max_drawdown_pct), bt
    return True, "approved", bt


def execute_approved_paper_trade(
    hypothesis,
    config_path="trader/config.json",
    orders_path="trader/orders.json",
    risk_path="trader/state/risk.json",
    prices_path="trader/prices.json",
    portfolio_path="trader/state/paper_sim_portfolio.json",
    ledger_path="trader/state/paper_sim_ledger.json",
    journal_path="trader/state/journal.json",
    now_et_str=None,
):
    """Phases 5 & 6: Size -> SHA-256 Risk Gate -> Isolated Paper Sim (never live)."""
    cfg = _read_json(config_path, {}) or {}
    if cfg.get("paper") is False:
        return {"status": "blocked", "reason": "config_paper_false"}

    entry_px = float(hypothesis["last_close"])
    stop_px = round(entry_px * 0.98, 2)
    target_px = round(entry_px * 1.04, 2)
    plan = {
        "symbol": hypothesis["symbol"],
        "side": "buy",
        "setup": hypothesis["proposed_strategy"],
        "entry": entry_px,
        "stop": stop_px,
        "target": target_px,
        "risk_per_share": round(entry_px - stop_px, 4),
        "reward_risk": 2.0,
        "flat_by": cfg.get("flat_by", "15:55"),
    }
    sized = size_mod.size_trade(plan, cfg, price=entry_px)
    order = size_mod.bracket_order(sized)
    size_mod.write_orders(orders_path, [order], cfg, source="marcus_orchestrator")

    risk_args = ["--orders", orders_path, "--config", config_path, "--prices", prices_path, "--out", risk_path]
    if now_et_str:
        risk_args.extend(["--now", now_et_str])
    rc_risk = risk_mod.main(risk_args)
    if rc_risk != 0:
        return {"status": "risk_blocked", "symbol": hypothesis["symbol"], "order": order}

    sim_res = paper_sim.submit_orders(
        orders_path=orders_path,
        risk_path=risk_path,
        prices_path=prices_path,
        portfolio_path=portfolio_path,
        ledger_path=ledger_path,
        journal_path=journal_path,
        config_path=config_path,
    )
    return {"status": "paper_filled", "symbol": hypothesis["symbol"], "sim": sim_res}


def run_autonomous_cycle(
    symbols,
    market="us",
    offline_path=None,
    queue_path="trader/state/tasks.json",
    permissions_path="agents/hermes/permissions.yaml",
    config_path="trader/config.json",
    orders_path="trader/orders.json",
    risk_path="trader/state/risk.json",
    prices_path="trader/prices.json",
    portfolio_path="trader/state/paper_sim_portfolio.json",
    ledger_path="trader/state/paper_sim_ledger.json",
    journal_path="trader/state/journal.json",
    now_et_str=None,
    min_sharpe=0.0,
):
    """Run full Hermes -> Marcus -> Codex -> Risk -> Paper Sim cycle."""
    disc = discover_opportunities(
        symbols, market=market, offline_path=offline_path,
        queue_path=queue_path, permissions_path=permissions_path,
    )
    evaluated = []
    approved_trades = []
    rejected = []

    for hyp, series in disc["hypotheses"]:
        ok, reason, bt = validate_strategy_hypothesis(hyp, series, min_sharpe=min_sharpe)
        evaluated.append({"hypothesis_id": hyp["hypothesis_id"], "symbol": hyp["symbol"], "approved": ok, "reason": reason})
        if not ok:
            rejected.append({"symbol": hyp["symbol"], "reason": reason})
            journal_mod.append_entry(
                journal_path=journal_path,
                symbol=hyp["symbol"],
                market=hyp["market"],
                stage="signal",
                payload={"hypothesis": hyp, "validation": reason, "status": "rejected"},
                strategy=hyp["proposed_strategy"],
            )
            continue

        exec_res = execute_approved_paper_trade(
            hyp, config_path=config_path, orders_path=orders_path, risk_path=risk_path,
            prices_path=prices_path, portfolio_path=portfolio_path, ledger_path=ledger_path,
            journal_path=journal_path, now_et_str=now_et_str,
        )
        approved_trades.append(exec_res)

    step_res = paper_sim.step_positions(
        prices_path=prices_path, portfolio_path=portfolio_path,
        ledger_path=ledger_path, journal_path=journal_path,
    )
    return {
        "timestamp": _utc_iso(),
        "discovered": len(disc["hypotheses"]),
        "duplicates_prevented": disc["duplicates_prevented"],
        "discovery_errors": disc["errors"],
        "evaluated": evaluated,
        "rejected": rejected,
        "trades": approved_trades,
        "step": step_res,
        "queue_summary": bus.reconcile_queue(queue_path),
    }


def shadow_trial_report(
    queue_path="trader/state/tasks.json",
    telemetry_path="trader/state/marcus_telemetry.jsonl",
    portfolio_path="trader/state/paper_sim_portfolio.json",
    ledger_path="trader/state/paper_sim_ledger.json",
    journal_path="trader/state/journal.json",
    risk_path="trader/state/risk.json",
    prices_path="trader/prices.json",
    config_path="trader/config.json",
):
    """Phase 8: Compile 7-day shadow trial scorecard from persistent artifacts."""
    qdoc = bus._read_queue(queue_path)
    tasks = qdoc.get("tasks") or []
    ledger = paper_sim._init_ledger(ledger_path)
    jperf = journal_mod.compute_performance(journal_path)
    snap = portfolio_mod.analyze_portfolio(
        portfolio_path=portfolio_path, prices_path=prices_path,
        trader_config_path=config_path, data_dir=os.path.join(ROOT, "trader", "data"),
    )
    risk_doc = _read_json(risk_path, {}) or {}
    tel_cycles = 0
    if os.path.isfile(telemetry_path):
        with open(telemetry_path, "r", encoding="utf-8") as fh:
            tel_cycles = sum(1 for ln in fh if ln.strip())

    return {
        "generated_at": _utc_iso(),
        "research_tasks_generated": sum(1 for t in tasks if t.get("requester") == "hermes"),
        "strategies_evaluated": sum(1 for t in tasks if t.get("task_type") == "backtest.run"),
        "backtests_completed": sum(1 for t in tasks if t.get("task_type") == "backtest.run" and t.get("status") in ("succeeded", "completed")),
        "paper_orders_simulated": len(ledger.get("fills") or []),
        "rejected_opportunities": jperf.get("stage_counts", {}).get("signal", 0) + sum(1 for t in tasks if t.get("status") == "rejected"),
        "risk_violations": int(risk_doc.get("block", 0)),
        "agent_failures": sum(1 for t in tasks if t.get("status") == "failed"),
        "duplicate_tasks_prevented": 0,
        "portfolio_performance": {
            "equity": snap["equity"],
            "cash": snap["cash"],
            "unrealized_pnl": snap["metrics"]["unrealized_pnl"],
            "journal_net_pnl": jperf["overall"]["net_pnl"],
            "win_rate_pct": jperf["overall"]["win_rate_pct"],
        },
        "system_uptime_cycles": tel_cycles,
    }


def build_parser():
    p = argparse.ArgumentParser(description="Marcus Autonomous Multi-Agent Paper Orchestrator")
    sub = p.add_subparsers(dest="command", required=True)

    rc = sub.add_parser("run-cycle")
    rc.add_argument("--symbols", default="SPY,AAPL,MSFT")
    rc.add_argument("--market", choices=["us", "nse"], default="us")
    rc.add_argument("--offline", default=None)
    rc.add_argument("--now", default=None)
    rc.add_argument("--json", action="store_true")

    sr = sub.add_parser("shadow-report")
    sr.add_argument("--json", action="store_true")
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "run-cycle":
            syms = [s.strip() for s in args.symbols.split(",") if s.strip()]
            res = run_autonomous_cycle(syms, market=args.market, offline_path=args.offline, now_et_str=args.now)
            print(json.dumps(res, indent=2) if args.json else "Cycle: discovered={0} trades={1} rejected={2}".format(
                res["discovered"], len(res["trades"]), len(res["rejected"])
            ))
            return 0
        if args.command == "shadow-report":
            rep = shadow_trial_report()
            print(json.dumps(rep, indent=2) if args.json else "Shadow Trial: tasks={0} fills={1} equity={2}".format(
                rep["research_tasks_generated"], rep["paper_orders_simulated"], rep["portfolio_performance"]["equity"]
            ))
            return 0
    except Exception as exc:
        print("Error: {0}".format(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
