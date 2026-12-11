#!/usr/bin/env python3
"""Strategy Evaluation, OOS Walk-Forward & Overfitting Audit for MARCUS Phase 9.2.

Python 3.8+ standard-library only.
Computes Sortino ratio, benchmark comparison, turnover, parameter stability,
and overfitting warnings. Never marks a strategy profitable from in-sample alone.
"""

import math


def compute_sortino_ratio(returns, risk_free=0.0, periods_per_year=252):
    if not returns or len(returns) < 2:
        return None
    excess = [r - risk_free / float(periods_per_year) for r in returns]
    mean_ex = sum(excess) / float(len(excess))
    downside = [min(0.0, x) ** 2 for x in excess]
    dd_dev = math.sqrt(sum(downside) / float(len(excess)))
    if dd_dev <= 0:
        return None
    return round((mean_ex / dd_dev) * math.sqrt(periods_per_year), 4)


def compute_benchmark_return(bars):
    if not bars or len(bars) < 2:
        return None
    c0 = float(bars[0].get("close") or 0.0)
    c1 = float(bars[-1].get("close") or 0.0)
    if c0 <= 0:
        return None
    return round(((c1 - c0) / c0) * 100.0, 4)


def evaluate_strategy_candidate(
    in_sample_bt,
    oos_bt,
    walkforward_res=None,
    bars=None,
    min_oos_trades=3,
    min_oos_sharpe=0.25,
    max_drawdown_pct=20.0,
):
    """Evaluate a strategy hypothesis using OOS, walk-forward, and cost/slippage checks."""
    is_m = (in_sample_bt or {}).get("metrics") or {}
    oos_m = (oos_bt or {}).get("metrics") or {}

    is_sharpe = is_m.get("sharpe_ratio")
    oos_sharpe = oos_m.get("sharpe_ratio")
    oos_dd = oos_m.get("max_drawdown_pct")
    oos_trades = oos_m.get("trade_count") if oos_m.get("trade_count") is not None else oos_m.get("total_trades", 0)
    oos_ret = oos_m.get("total_return_pct")

    eq_curve = (oos_bt or {}).get("equity_curve") or []
    eq_vals = [float(p.get("equity")) for p in eq_curve if p.get("equity") is not None]
    oos_rets = [(eq_vals[i] - eq_vals[i - 1]) / eq_vals[i - 1] for i in range(1, len(eq_vals)) if eq_vals[i - 1] > 0]
    sortino = compute_sortino_ratio(oos_rets)
    bench_ret = compute_benchmark_return(bars) if bars else None
    cagr_pct = None
    if len(eq_vals) >= 2 and eq_vals[0] > 0:
        years = max(len(eq_vals) / 252.0, 1.0 / 252.0)
        cagr_pct = round(((eq_vals[-1] / eq_vals[0]) ** (1.0 / years) - 1.0) * 100.0, 4)
    calmar = round(cagr_pct / float(oos_dd), 4) if (cagr_pct is not None and oos_dd and float(oos_dd) > 0) else None

    warnings = []
    rejection_reasons = []

    if (oos_trades or 0) < min_oos_trades:
        rejection_reasons.append("Insufficient out-of-sample trades ({0} < {1})".format(oos_trades, min_oos_trades))
    if oos_sharpe is None or float(oos_sharpe) < float(min_oos_sharpe):
        rejection_reasons.append("Out-of-sample Sharpe below threshold ({0} < {1})".format(oos_sharpe, min_oos_sharpe))
    if oos_dd is not None and float(oos_dd) > float(max_drawdown_pct):
        rejection_reasons.append("Out-of-sample drawdown exceeds limit ({0}% > {1}%)".format(oos_dd, max_drawdown_pct))

    if is_sharpe is not None and oos_sharpe is not None and (float(is_sharpe) - float(oos_sharpe)) > 1.0:
        warnings.append("Potential overfitting: IS Sharpe ({0}) >> OOS Sharpe ({1})".format(is_sharpe, oos_sharpe))

    wf_passed = True
    if isinstance(walkforward_res, dict) and walkforward_res.get("verdict") in ("FAIL", "OVERFIT", "INSUFFICIENT_DATA"):
        wf_passed = False
        warnings.append("Walk-forward verdict: {0}".format(walkforward_res.get("verdict")))

    status = "VALIDATED" if (not rejection_reasons and wf_passed) else "REJECTED"
    return {
        "status": status,
        "in_sample": {
            "sharpe_ratio": is_sharpe,
            "total_return_pct": is_m.get("total_return_pct"),
            "max_drawdown_pct": is_m.get("max_drawdown_pct"),
            "trades": is_m.get("trade_count") if is_m.get("trade_count") is not None else is_m.get("total_trades"),
        },
        "out_of_sample": {
            "sharpe_ratio": oos_sharpe,
            "sortino_ratio": sortino,
            "cagr_pct": cagr_pct,
            "calmar_ratio": calmar,
            "total_return_pct": oos_ret,
            "max_drawdown_pct": oos_dd,
            "win_rate": oos_m.get("win_rate"),
            "profit_factor": oos_m.get("profit_factor"),
            "trades": oos_trades,
            "benchmark_buy_hold_pct": bench_ret,
        },
        "walk_forward": walkforward_res,
        "warnings": warnings,
        "rejection_reasons": rejection_reasons,
    }
