#!/usr/bin/env python3
"""Event-driven strategy backtesting engine (US & NSE India).

Python 3.8+ standard-library only. Enforces strict causal bar-by-bar execution
(signal on bar t close -> fill on bar t+1 open) to prevent look-ahead bias.
Supports multi-year bars, commissions, slippage, spread, liquidity caps,
walk-forward / out-of-sample splits, parameter sensitivity, and benchmarks.
"""

import argparse
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "trader-data")
if DATA_DIR not in sys.path:
    sys.path.insert(0, DATA_DIR)

from contracts import make_backtest_result, normalize_symbol  # noqa: E402
import data as data_mod  # noqa: E402


def parse_strategy_file(path):
    """Parse JSON or simple key-value/list YAML strategy config without PyYAML."""
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    stripped = text.strip()
    if stripped.startswith("{"):
        return json.loads(stripped)

    root = {}
    stack = [(-1, root)]
    lines = text.splitlines()
    idx = 0
    while idx < len(lines):
        raw = lines[idx]
        idx += 1
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        line = raw.strip()
        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]

        if line.startswith("- "):
            val = _coerce_scalar(line[2:].strip())
            if isinstance(parent, list):
                parent.append(val)
            continue

        if ":" in line:
            key, rest = line.split(":", 1)
            key = key.strip()
            rest = rest.strip()
            if rest == "":
                # Peek next non-empty line to decide dict vs list
                next_is_list = False
                for j in range(idx, len(lines)):
                    nxt = lines[j].strip()
                    if not nxt or nxt.startswith("#"):
                        continue
                    next_is_list = nxt.startswith("- ")
                    break
                container = [] if next_is_list else {}
                parent[key] = container
                stack.append((indent, container))
            else:
                parent[key] = _coerce_scalar(rest)
    return root


def _coerce_scalar(val):
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        return val[1:-1]
    low = val.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in ("null", "none"):
        return None
    try:
        if "." in val:
            return float(val)
        return int(val)
    except ValueError:
        return val


def _sma(values, period):
    if len(values) < period or period <= 0:
        return None
    return sum(values[-period:]) / float(period)


def _zscore(values, lookback):
    if len(values) < lookback or lookback < 2:
        return None
    win = values[-lookback:]
    mean = sum(win) / float(lookback)
    var = sum((x - mean) ** 2 for x in win) / float(lookback - 1)
    sd = math.sqrt(var)
    if sd <= 0:
        return 0.0
    return (win[-1] - mean) / sd


def _signal_at_bar(strategy, history_closes, history_highs, history_lows, in_position, params):
    """Causal signal evaluator: receives ONLY bars[0..t] (never bars[t+1..])."""
    if strategy == "sma_cross":
        fast_p = int(params.get("fast_period", 10))
        slow_p = int(params.get("slow_period", 30))
        if len(history_closes) < slow_p + 1:
            return "HOLD"
        fast_now = _sma(history_closes, fast_p)
        slow_now = _sma(history_closes, slow_p)
        if not in_position and fast_now > slow_now:
            return "BUY"
        if in_position and fast_now < slow_now:
            return "SELL"
        return "HOLD"

    if strategy == "momentum_breakout":
        lb = int(params.get("lookback", 20))
        ex_lb = int(params.get("exit_lookback", 10))
        if len(history_closes) < max(lb, ex_lb) + 1:
            return "HOLD"
        prior_high = max(history_highs[-(lb + 1):-1])
        prior_low = min(history_lows[-(ex_lb + 1):-1])
        close = history_closes[-1]
        if not in_position and close > prior_high:
            return "BUY"
        if in_position and close < prior_low:
            return "SELL"
        return "HOLD"

    if strategy == "mean_reversion_zscore":
        lb = int(params.get("lookback", 20))
        entry_z = float(params.get("entry_z", -1.5))
        exit_z = float(params.get("exit_z", 0.0))
        z = _zscore(history_closes, lb)
        if z is None:
            return "HOLD"
        if not in_position and z <= entry_z:
            return "BUY"
        if in_position and z >= exit_z:
            return "SELL"
        return "HOLD"

    raise ValueError("Unknown strategy: {0}".format(strategy))


def _apply_slippage_and_spread(price, side, slippage_bps, spread_bps):
    total_bps = (float(slippage_bps) + 0.5 * float(spread_bps)) / 10000.0
    if side == "BUY":
        return price * (1.0 + total_bps)
    return price * (1.0 - total_bps)


def _commission(qty, commission_per_share, min_commission):
    if qty <= 0:
        return 0.0
    return max(float(min_commission), float(qty) * float(commission_per_share))


def _annualization_factor(interval):
    if interval == "1d":
        return 252.0
    if interval in ("60m", "1h"):
        return 252.0 * 6.5
    if interval == "15m":
        return 252.0 * 26.0
    if interval == "5m":
        return 252.0 * 78.0
    return 252.0


def run_backtest_on_bars(
    bars,
    symbol,
    market,
    interval,
    strategy="sma_cross",
    params=None,
    assumptions=None,
    seed=42,
):
    """Run causal event-driven simulation on a single symbol's OHLCV bars."""
    if len(bars) < 5:
        raise ValueError("Need at least 5 bars to run backtest (got {0})".format(len(bars)))

    params = dict(params or {})
    assump = {
        "initial_capital": 10000.0,
        "slippage_bps": 2.0,
        "spread_bps": 1.0,
        "commission_per_share": 0.005,
        "min_commission": 1.0,
        "max_volume_participation_pct": 5.0,
        "position_pct": 95.0,
        "survivorship_warning": "Static symbol list may contain survivorship bias.",
    }
    assump.update(assumptions or {})

    cash = float(assump["initial_capital"])
    qty = 0
    entry_price = 0.0
    entry_cost = 0.0
    entry_time = None
    pending_action = None

    hist_c = []
    hist_h = []
    hist_l = []
    equity_curve = []
    trades = []
    total_commissions = 0.0

    for i, bar in enumerate(bars):
        # 1. Execute any pending order generated at bar i-1 close at bar i OPEN (no look-ahead!)
        if pending_action == "BUY" and qty == 0:
            fill_px = _apply_slippage_and_spread(
                float(bar["open"]), "BUY", assump["slippage_bps"], assump["spread_bps"]
            )
            alloc_cash = cash * (float(assump["position_pct"]) / 100.0)
            max_shares_cash = int(alloc_cash // fill_px) if fill_px > 0 else 0
            bar_vol = float(bar.get("volume", 0) or 0)
            if bar_vol > 0:
                liq_cap = int((bar_vol * float(assump["max_volume_participation_pct"]) / 100.0))
                target_qty = min(max_shares_cash, max(liq_cap, 1)) if max_shares_cash > 0 else 0
            else:
                target_qty = max_shares_cash
            comm = _commission(target_qty, assump["commission_per_share"], assump["min_commission"])
            while target_qty > 0 and (target_qty * fill_px + comm) > cash:
                target_qty -= 1
                comm = _commission(target_qty, assump["commission_per_share"], assump["min_commission"])
            if target_qty > 0:
                cash -= (target_qty * fill_px + comm)
                qty = target_qty
                entry_price = fill_px
                entry_cost = comm
                entry_time = bar["timestamp_local"]
                total_commissions += comm
            pending_action = None

        elif pending_action == "SELL" and qty > 0:
            fill_px = _apply_slippage_and_spread(
                float(bar["open"]), "SELL", assump["slippage_bps"], assump["spread_bps"]
            )
            comm = _commission(qty, assump["commission_per_share"], assump["min_commission"])
            proceeds = qty * fill_px - comm
            cash += proceeds
            total_commissions += comm
            net_pnl = (fill_px - entry_price) * qty - entry_cost - comm
            trades.append({
                "symbol": symbol,
                "entry_time": entry_time,
                "exit_time": bar["timestamp_local"],
                "qty": qty,
                "entry_price": round(entry_price, 4),
                "exit_price": round(fill_px, 4),
                "commission": round(entry_cost + comm, 2),
                "net_pnl": round(net_pnl, 2),
                "return_pct": round(((fill_px - entry_price) / entry_price) * 100.0, 2) if entry_price else 0.0,
            })
            qty = 0
            entry_price = 0.0
            entry_cost = 0.0
            entry_time = None
            pending_action = None

        # 2. Intrabar stop-loss / take-profit check (conservative: stop checked first)
        if qty > 0:
            stop_pct = params.get("stop_loss_pct")
            tp_pct = params.get("take_profit_pct")
            exit_px = None
            exit_reason = None
            if stop_pct is not None and float(stop_pct) > 0:
                stop_px = entry_price * (1.0 - float(stop_pct) / 100.0)
                if float(bar["low"]) <= stop_px:
                    exit_px = min(float(bar["open"]), stop_px)
                    exit_reason = "stop_loss"
            if exit_px is None and tp_pct is not None and float(tp_pct) > 0:
                tp_px = entry_price * (1.0 + float(tp_pct) / 100.0)
                if float(bar["high"]) >= tp_px:
                    exit_px = max(float(bar["open"]), tp_px)
                    exit_reason = "take_profit"
            if exit_px is not None:
                fill_px = _apply_slippage_and_spread(
                    exit_px, "SELL", assump["slippage_bps"], assump["spread_bps"]
                )
                comm = _commission(qty, assump["commission_per_share"], assump["min_commission"])
                cash += (qty * fill_px - comm)
                total_commissions += comm
                net_pnl = (fill_px - entry_price) * qty - entry_cost - comm
                trades.append({
                    "symbol": symbol,
                    "entry_time": entry_time,
                    "exit_time": bar["timestamp_local"],
                    "qty": qty,
                    "entry_price": round(entry_price, 4),
                    "exit_price": round(fill_px, 4),
                    "commission": round(entry_cost + comm, 2),
                    "net_pnl": round(net_pnl, 2),
                    "return_pct": round(((fill_px - entry_price) / entry_price) * 100.0, 2) if entry_price else 0.0,
                    "exit_reason": exit_reason,
                })
                qty = 0
                entry_price = 0.0
                entry_cost = 0.0
                entry_time = None
                pending_action = None

        # 3. Mark-to-market equity at bar i close
        eq = cash + qty * float(bar["close"])
        equity_curve.append(eq)

        # 4. Append ONLY bar i to causal history and evaluate signal for bar i+1
        hist_c.append(float(bar["close"]))
        hist_h.append(float(bar["high"]))
        hist_l.append(float(bar["low"]))

        if i < len(bars) - 1:
            sig = _signal_at_bar(strategy, hist_c, hist_h, hist_l, qty > 0, params)
            if sig in ("BUY", "SELL"):
                pending_action = sig

    # Force close open position on final bar close for accounting
    if qty > 0:
        last_bar = bars[-1]
        fill_px = _apply_slippage_and_spread(
            float(last_bar["close"]), "SELL", assump["slippage_bps"], assump["spread_bps"]
        )
        comm = _commission(qty, assump["commission_per_share"], assump["min_commission"])
        cash += (qty * fill_px - comm)
        total_commissions += comm
        net_pnl = (fill_px - entry_price) * qty - entry_cost - comm
        trades.append({
            "symbol": symbol,
            "entry_time": entry_time,
            "exit_time": last_bar["timestamp_local"],
            "qty": qty,
            "entry_price": round(entry_price, 4),
            "exit_price": round(fill_px, 4),
            "commission": round(entry_cost + comm, 2),
            "net_pnl": round(net_pnl, 2),
            "return_pct": round(((fill_px - entry_price) / entry_price) * 100.0, 2) if entry_price else 0.0,
            "forced_close": True,
        })
        qty = 0
        equity_curve[-1] = cash

    final_eq = equity_curve[-1]
    init_cap = float(assump["initial_capital"])
    total_ret_pct = ((final_eq - init_cap) / init_cap) * 100.0 if init_cap > 0 else 0.0

    # Max drawdown & Sharpe
    peak = init_cap
    max_dd = 0.0
    bar_rets = []
    for idx, eq in enumerate(equity_curve):
        if eq > peak:
            peak = eq
        dd = ((peak - eq) / peak) * 100.0 if peak > 0 else 0.0
        if dd > max_dd:
            max_dd = dd
        if idx > 0 and equity_curve[idx - 1] > 0:
            bar_rets.append((eq - equity_curve[idx - 1]) / equity_curve[idx - 1])

    ann_f = _annualization_factor(interval)
    if len(bar_rets) >= 2:
        mean_r = sum(bar_rets) / len(bar_rets)
        sd_r = math.sqrt(sum((r - mean_r) ** 2 for r in bar_rets) / (len(bar_rets) - 1))
        sharpe = (mean_r / sd_r) * math.sqrt(ann_f) if sd_r > 0 else 0.0
        downside_sq = [min(r, 0.0) ** 2 for r in bar_rets]
        down_dev = math.sqrt(sum(downside_sq) / len(bar_rets))
        sortino = (mean_r / down_dev) * math.sqrt(ann_f) if down_dev > 0 else 0.0
    else:
        sharpe = 0.0
        sortino = 0.0

    wins = [t for t in trades if t["net_pnl"] > 0]
    losses = [t for t in trades if t["net_pnl"] < 0]
    win_rate = (len(wins) / float(len(trades)) * 100.0) if trades else 0.0
    gross_win = sum(t["net_pnl"] for t in wins)
    gross_loss = abs(sum(t["net_pnl"] for t in losses))
    pf = round(gross_win / gross_loss, 4) if gross_loss > 0 else None

    # Benchmark buy-and-hold over identical bar range
    b_start = float(bars[0]["open"])
    b_end = float(bars[-1]["close"])
    bench_ret_pct = ((b_end - b_start) / b_start) * 100.0 if b_start > 0 else 0.0

    metrics = {
        "initial_capital": round(init_cap, 2),
        "final_equity": round(final_eq, 2),
        "total_return_pct": round(total_ret_pct, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "sharpe_ratio": round(sharpe, 3),
        "sortino_ratio": round(sortino, 3),
        "trade_count": len(trades),
        "win_rate_pct": round(win_rate, 2),
        "profit_factor": pf,
        "total_commissions": round(total_commissions, 2),
        "bars_simulated": len(bars),
    }
    benchmark = {
        "symbol": symbol,
        "buy_and_hold_return_pct": round(bench_ret_pct, 2),
        "excess_return_pct": round(total_ret_pct - bench_ret_pct, 2),
    }
    return make_backtest_result(
        strategy=strategy,
        market=market,
        symbols=[symbol],
        interval=interval,
        start_date=bars[0]["timestamp_local"][:10],
        end_date=bars[-1]["timestamp_local"][:10],
        metrics=metrics,
        benchmark=benchmark,
        trades=trades,
        assumptions=assump,
        seed=seed,
    )


def walk_forward_backtest(bars, symbol, market, interval, strategy, params, assumptions, train_bars=60, test_bars=30):
    """Out-of-sample / walk-forward rolling evaluation."""
    if len(bars) < train_bars + test_bars:
        raise ValueError("Need at least {0} bars for walk-forward (got {1})".format(train_bars + test_bars, len(bars)))
    folds = []
    start = 0
    while start + train_bars + test_bars <= len(bars):
        train_slice = bars[start:start + train_bars]
        test_slice = bars[start + train_bars:start + train_bars + test_bars]
        in_res = run_backtest_on_bars(train_slice, symbol, market, interval, strategy, params, assumptions)
        oos_res = run_backtest_on_bars(test_slice, symbol, market, interval, strategy, params, assumptions)
        folds.append({
            "fold": len(folds) + 1,
            "in_sample_range": "{0}..{1}".format(in_res["start_date"], in_res["end_date"]),
            "oos_range": "{0}..{1}".format(oos_res["start_date"], oos_res["end_date"]),
            "in_sample_return_pct": in_res["metrics"]["total_return_pct"],
            "oos_return_pct": oos_res["metrics"]["total_return_pct"],
            "oos_max_drawdown_pct": oos_res["metrics"]["max_drawdown_pct"],
            "oos_trades": oos_res["metrics"]["trade_count"],
        })
        start += test_bars
    avg_oos = sum(f["oos_return_pct"] for f in folds) / float(len(folds)) if folds else 0.0
    return {
        "strategy": strategy,
        "symbol": symbol,
        "market": market,
        "folds": folds,
        "avg_oos_return_pct": round(avg_oos, 2),
    }


def _load_bars_for_cmd(symbol, market, interval, range_str, offline_path, adjusted=True):
    series = data_mod.fetch_series(
        symbol=symbol, market=market, interval=interval, range_str=range_str,
        adjusted=adjusted, offline_path=offline_path, use_cache=not bool(offline_path),
    )
    return series["bars"], series["symbol"], series["market"]


def cmd_run(args):
    cfg = parse_strategy_file(args.config) if args.config else {}
    sym_raw = args.symbol or (cfg.get("symbols") or [None])[0]
    if not sym_raw:
        raise ValueError("Provide a symbol or strategy config with symbols")
    mkt = args.market or cfg.get("market")
    interval = args.interval or cfg.get("interval", "1d")
    strategy = args.strategy or cfg.get("strategy", "sma_cross")
    params = cfg.get("params") or {}
    assump = cfg.get("assumptions") or {}

    bars, sym, norm_mkt = _load_bars_for_cmd(sym_raw, mkt, interval, args.range, args.offline)
    res = run_backtest_on_bars(bars, sym, norm_mkt, interval, strategy=strategy, params=params, assumptions=assump)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        m = res["metrics"]
        b = res["benchmark"]
        print("BACKTEST: {0} | {1} ({2}, {3}) [{4}..{5}]".format(
            res["strategy"], sym, norm_mkt.upper(), interval, res["start_date"], res["end_date"]
        ))
        print("  Return: {0:+.2f}% | Benchmark B&H: {1:+.2f}% | Excess: {2:+.2f}%".format(
            m["total_return_pct"], b["buy_and_hold_return_pct"], b["excess_return_pct"]
        ))
        print("  Max DD: {0:.2f}% | Sharpe: {1} | Trades: {2} | Win Rate: {3:.1f}% | PF: {4}".format(
            m["max_drawdown_pct"], m["sharpe_ratio"], m["trade_count"], m["win_rate_pct"], m["profit_factor"]
        ))
    return 0


def cmd_walk_forward(args):
    bars, sym, norm_mkt = _load_bars_for_cmd(args.symbol, args.market, args.interval, args.range, args.offline)
    wf = walk_forward_backtest(
        bars, sym, norm_mkt, args.interval, args.strategy, {}, {},
        train_bars=args.train_bars, test_bars=args.test_bars
    )
    if args.json:
        print(json.dumps(wf, indent=2))
    else:
        print("WALK-FORWARD: {0} on {1} ({2} folds) | Avg OOS Return: {3:+.2f}%".format(
            args.strategy, sym, len(wf["folds"]), wf["avg_oos_return_pct"]
        ))
        for f in wf["folds"]:
            print("  Fold {0}: IS {1:+.2f}% | OOS {2:+.2f}% (DD {3:.2f}%)".format(
                f["fold"], f["in_sample_return_pct"], f["oos_return_pct"], f["oos_max_drawdown_pct"]
            ))
    return 0


def cmd_sensitivity(args):
    bars, sym, norm_mkt = _load_bars_for_cmd(args.symbol, args.market, args.interval, args.range, args.offline)
    vals = [_coerce_scalar(v.strip()) for v in args.values.split(",") if v.strip()]
    results = []
    for v in vals:
        res = run_backtest_on_bars(bars, sym, norm_mkt, args.interval, strategy=args.strategy, params={args.param: v})
        results.append({
            "param": args.param,
            "value": v,
            "return_pct": res["metrics"]["total_return_pct"],
            "sharpe": res["metrics"]["sharpe_ratio"],
            "max_dd_pct": res["metrics"]["max_drawdown_pct"],
            "trades": res["metrics"]["trade_count"],
        })
    if args.json:
        print(json.dumps({"symbol": sym, "strategy": args.strategy, "grid": results}, indent=2))
    else:
        print("SENSITIVITY: {0} ({1}) on {2}".format(args.strategy, args.param, sym))
        for r in results:
            print("  {0}={1:<6} ret={2:+.2f}% sharpe={3:<6} maxDD={4:.2f}% trades={5}".format(
                r["param"], r["value"], r["return_pct"], r["sharpe"], r["max_dd_pct"], r["trades"]
            ))
    return 0


def build_parser():
    p = argparse.ArgumentParser(description="Event-driven strategy backtester (US & NSE)")
    sub = p.add_subparsers(dest="command", required=True)

    r = sub.add_parser("run")
    r.add_argument("config", nargs="?", default=None, help="Strategy YAML/JSON file")
    r.add_argument("--symbol", default=None)
    r.add_argument("--market", choices=["us", "nse"], default=None)
    r.add_argument("--interval", default=None)
    r.add_argument("--range", default="2y")
    r.add_argument("--strategy", choices=["sma_cross", "momentum_breakout", "mean_reversion_zscore"], default=None)
    r.add_argument("--offline", default=None)
    r.add_argument("--json", action="store_true")
    r.set_defaults(func=cmd_run)

    wf = sub.add_parser("walk-forward")
    wf.add_argument("symbol")
    wf.add_argument("--market", choices=["us", "nse"], default=None)
    wf.add_argument("--interval", default="1d")
    wf.add_argument("--range", default="5y")
    wf.add_argument("--strategy", default="sma_cross")
    wf.add_argument("--train-bars", type=int, default=60)
    wf.add_argument("--test-bars", type=int, default=30)
    wf.add_argument("--offline", default=None)
    wf.add_argument("--json", action="store_true")
    wf.set_defaults(func=cmd_walk_forward)

    sn = sub.add_parser("sensitivity")
    sn.add_argument("symbol")
    sn.add_argument("--market", choices=["us", "nse"], default=None)
    sn.add_argument("--interval", default="1d")
    sn.add_argument("--range", default="2y")
    sn.add_argument("--strategy", default="sma_cross")
    sn.add_argument("--param", required=True)
    sn.add_argument("--values", required=True)
    sn.add_argument("--offline", default=None)
    sn.add_argument("--json", action="store_true")
    sn.set_defaults(func=cmd_sensitivity)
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
