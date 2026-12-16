#!/usr/bin/env python3
"""MARCUS Phase 10 Stage 4 — Strategy Evaluation, Robustness & Ranking.

Python 3.8+ standard-library only.
Computes return, risk, trade, and capital metrics safely (zero-trade &
zero-volatility safe), evaluates parameter & execution sensitivity, and
ranks candidates transparently without treating IS performance as proof.
"""

import math

EVALUATION_VERSION = "10.4.0"


def compute_sortino_ratio(returns, risk_free=0.0, periods_per_year=252):
    if not returns or len(returns) < 2:
        return None
    excess = [r - risk_free / float(periods_per_year) for r in returns]
    mean_ex = sum(excess) / float(len(excess))
    downside = [min(0.0, x) ** 2 for x in excess]
    dd_dev = math.sqrt(sum(downside) / float(len(excess)))
    if dd_dev <= 1e-12:
        return None
    return round((mean_ex / dd_dev) * math.sqrt(periods_per_year), 4)


def compute_downside_deviation(returns, risk_free=0.0, periods_per_year=252):
    if not returns or len(returns) < 2:
        return None
    excess = [r - risk_free / float(periods_per_year) for r in returns]
    downside = [min(0.0, x) ** 2 for x in excess]
    return round(math.sqrt(sum(downside) / float(len(excess))) * math.sqrt(periods_per_year) * 100.0, 4)


def compute_annualized_volatility(returns, periods_per_year=252):
    if not returns or len(returns) < 2:
        return None
    mean_r = sum(returns) / float(len(returns))
    var = sum((r - mean_r) ** 2 for r in returns) / float(len(returns) - 1)
    if var <= 0:
        return 0.0
    return round(math.sqrt(var * periods_per_year) * 100.0, 4)


def compute_benchmark_return(bars):
    if not bars or len(bars) < 2:
        return None
    c0 = float(bars[0].get("close") or 0.0)
    c1 = float(bars[-1].get("close") or 0.0)
    if c0 <= 0:
        return None
    return round(((c1 - c0) / c0) * 100.0, 4)


def _extract_trade_stats(bt_doc):
    trades = (bt_doc or {}).get("trades") or []
    pnls = []
    for t in trades:
        p = t.get("pnl", t.get("net_pnl"))
        if p is not None:
            pnls.append(float(p))
    if not pnls:
        return {
            "total_trades": len(trades),
            "winning_trades": 0,
            "losing_trades": 0,
            "avg_win": None,
            "avg_loss": None,
            "largest_win": None,
            "largest_loss": None,
            "max_consecutive_losses": 0,
        }
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    max_consec = 0
    cur_consec = 0
    for p in pnls:
        if p < 0:
            cur_consec += 1
            if cur_consec > max_consec:
                max_consec = cur_consec
        else:
            cur_consec = 0
    return {
        "total_trades": len(pnls),
        "winning_trades": len(wins),
        "losing_trades": len(losses),
        "avg_win": round(sum(wins) / float(len(wins)), 2) if wins else None,
        "avg_loss": round(sum(losses) / float(len(losses)), 2) if losses else None,
        "largest_win": round(max(wins), 2) if wins else None,
        "largest_loss": round(min(losses), 2) if losses else None,
        "max_consecutive_losses": max_consec,
    }


def evaluate_strategy_candidate(
    in_sample_bt,
    oos_bt,
    walkforward_res=None,
    bars=None,
    min_oos_trades=3,
    min_oos_sharpe=0.25,
    max_drawdown_pct=20.0,
    periods_per_year=252,
    risk_free_rate=0.0,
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

    sortino = compute_sortino_ratio(oos_rets, risk_free=risk_free_rate, periods_per_year=periods_per_year)
    downside_dev = compute_downside_deviation(oos_rets, risk_free=risk_free_rate, periods_per_year=periods_per_year)
    ann_vol = compute_annualized_volatility(oos_rets, periods_per_year=periods_per_year)
    bench_ret = compute_benchmark_return(bars) if bars else None

    cagr_pct = None
    if len(eq_vals) >= 10 and eq_vals[0] > 0:
        years = max(len(eq_vals) / float(periods_per_year), 1.0 / float(periods_per_year))
        cagr_pct = round(((eq_vals[-1] / eq_vals[0]) ** (1.0 / years) - 1.0) * 100.0, 4)
    calmar = round(cagr_pct / float(oos_dd), 4) if (cagr_pct is not None and oos_dd and float(oos_dd) > 0) else None

    trade_stats = _extract_trade_stats(oos_bt)
    init_cap = eq_vals[0] if eq_vals else None
    final_cap = eq_vals[-1] if eq_vals else None
    peak_cap = max(eq_vals) if eq_vals else None

    warnings = []
    rejection_reasons = []

    if (oos_trades or 0) == 0:
        warnings.append("Zero trades executed out-of-sample.")
    if (oos_trades or 0) < min_oos_trades:
        rejection_reasons.append("Insufficient out-of-sample trades ({0} < {1})".format(oos_trades, min_oos_trades))
    if oos_sharpe is None or float(oos_sharpe) < float(min_oos_sharpe):
        rejection_reasons.append("Out-of-sample Sharpe below threshold ({0} < {1})".format(oos_sharpe, min_oos_sharpe))
    if oos_dd is not None and float(oos_dd) > float(max_drawdown_pct):
        rejection_reasons.append("Out-of-sample drawdown exceeds limit ({0}% > {1}%)".format(oos_dd, max_drawdown_pct))

    if is_sharpe is not None and oos_sharpe is not None and (float(is_sharpe) - float(oos_sharpe)) > 1.0:
        warnings.append("Potential overfitting: IS Sharpe ({0}) >> OOS Sharpe ({1})".format(is_sharpe, oos_sharpe))
    if ann_vol == 0.0:
        warnings.append("Zero return volatility observed; Sharpe/Sortino unavailable.")

    wf_passed = True
    if isinstance(walkforward_res, dict) and walkforward_res.get("verdict") in ("FAIL", "OVERFIT", "INSUFFICIENT_DATA"):
        wf_passed = False
        warnings.append("Walk-forward verdict: {0}".format(walkforward_res.get("verdict")))

    status = "VALIDATED" if (not rejection_reasons and wf_passed) else "REJECTED"
    return {
        "evaluation_version": EVALUATION_VERSION,
        "status": status,
        "assumptions": {"annualization_periods": periods_per_year, "risk_free_rate": risk_free_rate},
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
            "annualized_volatility_pct": ann_vol,
            "downside_deviation_pct": downside_dev,
            "total_return_pct": oos_ret,
            "max_drawdown_pct": oos_dd,
            "win_rate": oos_m.get("win_rate") if oos_m.get("win_rate") is not None else oos_m.get("win_rate_pct"),
            "profit_factor": oos_m.get("profit_factor"),
            "trades": oos_trades,
            "trade_stats": trade_stats,
            "capital": {"initial": init_cap, "final": final_cap, "peak": peak_cap},
            "benchmark_buy_hold_pct": bench_ret,
        },
        "walk_forward": walkforward_res,
        "warnings": warnings,
        "rejection_reasons": rejection_reasons,
    }


def run_parameter_sensitivity(bt_fn, bars, symbol, market, strategy_name, base_params, assumptions):
    """Evaluate nearby parameter variations to detect fragile/isolated optima."""
    variants = [dict(base_params or {})]
    p = dict(base_params or {})
    if "lookback" in p:
        lb = int(p["lookback"])
        variants.append(dict(p, lookback=max(3, lb - 3)))
        variants.append(dict(p, lookback=lb + 3))
    elif "fast" in p and "slow" in p:
        variants.append(dict(p, fast=max(2, int(p["fast"]) - 2)))
        variants.append(dict(p, slow=int(p["slow"]) + 5))

    sharpes = []
    rows = []
    for vp in variants:
        bt = bt_fn(bars, symbol, market, "1d", strategy=strategy_name, params=vp, assumptions=assumptions)
        m = (bt or {}).get("metrics") or {}
        sh = m.get("sharpe_ratio")
        if sh is not None:
            sharpes.append(float(sh))
        rows.append({"params": vp, "sharpe_ratio": sh, "total_return_pct": m.get("total_return_pct")})

    spread = round(max(sharpes) - min(sharpes), 4) if len(sharpes) >= 2 else None
    unstable = bool(spread is not None and spread > 1.5)
    return {"variants": rows, "sharpe_spread": spread, "unstable": unstable}


def run_execution_sensitivity(bt_fn, bars, symbol, market, strategy_name, params, base_assumptions):
    """Test 1x, 2x, 3x commission and slippage sensitivity."""
    base_c = float((base_assumptions or {}).get("commission_per_trade", 1.0))
    base_s = float((base_assumptions or {}).get("slippage_bps", 5.0))
    results = []
    for mult in (1.0, 2.0, 3.0):
        assump = {"commission_per_trade": round(base_c * mult, 2), "slippage_bps": round(base_s * mult, 2)}
        bt = bt_fn(bars, symbol, market, "1d", strategy=strategy_name, params=params or {}, assumptions=assump)
        m = (bt or {}).get("metrics") or {}
        results.append({"multiplier": mult, "assumptions": assump, "total_return_pct": m.get("total_return_pct"), "sharpe_ratio": m.get("sharpe_ratio")})
    fragile = False
    if results[0]["total_return_pct"] is not None and results[-1]["total_return_pct"] is not None:
        if results[0]["total_return_pct"] > 0 and results[-1]["total_return_pct"] < 0:
            fragile = True
    return {"scenarios": results, "cost_fragile": fragile}


def rank_strategy_candidates(candidates):
    """Rank candidates transparently using risk-adjusted OOS metrics (never return alone)."""
    scored = []
    for c in (candidates or []):
        ev = c.get("evaluation") or {}
        oos = ev.get("out_of_sample") or {}
        sh = float(oos.get("sharpe_ratio") or -5.0)
        cal = float(oos.get("calmar_ratio") or 0.0)
        dd = float(oos.get("max_drawdown_pct") or 50.0)
        tr = int(oos.get("trades") or 0)
        sample_bonus = min(1.0, tr / 10.0)
        rob_penalty = 1.0 if ev.get("status") != "VALIDATED" else 0.0
        score = round(0.45 * sh + 0.25 * cal + 0.20 * sample_bonus - 0.02 * dd - rob_penalty, 4)
        scored.append({
            "strategy_id": c.get("strategy_id"),
            "strategy_name": c.get("strategy_name"),
            "symbol": c.get("symbol"),
            "status": c.get("status"),
            "score": score,
            "oos_sharpe": oos.get("sharpe_ratio"),
            "oos_calmar": oos.get("calmar_ratio"),
            "max_dd_pct": oos.get("max_drawdown_pct"),
            "trades": tr,
        })
    scored.sort(key=lambda x: x["score"], reverse=True)
    return {
        "methodology": "Composite score: 0.45*OOS_Sharpe + 0.25*Calmar + 0.20*min(1, trades/10) - 0.02*MaxDD - 1.0*(not VALIDATED). Not a trade recommendation.",
        "ranked": scored,
    }
