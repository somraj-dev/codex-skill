#!/usr/bin/env python3
"""Quantitative research engine (US & NSE India).

Python 3.8+ standard-library only. Implements momentum, mean reversion,
pairs trading, Pearson/Spearman correlation, OLS hedge ratio, Engle-Granger
residual ADF cointegration testing, rolling z-scores, realized & EWMA
volatility, beta estimation, factor exposure, and versioned quant_signal output.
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

from contracts import make_quant_signal  # noqa: E402
import data as data_mod  # noqa: E402


def _mean(xs):
    return sum(xs) / float(len(xs)) if xs else 0.0


def _std(xs):
    if len(xs) < 2:
        return 0.0
    m = _mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / float(len(xs) - 1))


def pearson_corr(xs, ys):
    n = min(len(xs), len(ys))
    if n < 2:
        return 0.0
    x, y = xs[-n:], ys[-n:]
    mx, my = _mean(x), _mean(y)
    sx = math.sqrt(sum((v - mx) ** 2 for v in x))
    sy = math.sqrt(sum((v - my) ** 2 for v in y))
    if sx <= 0 or sy <= 0:
        return 0.0
    return sum((x[i] - mx) * (y[i] - my) for i in range(n)) / (sx * sy)


def _ranks(xs):
    indexed = sorted(enumerate(xs), key=lambda p: p[1])
    out = [0.0] * len(xs)
    i = 0
    while i < len(indexed):
        j = i
        while j + 1 < len(indexed) and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        avg_rank = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            out[indexed[k][0]] = avg_rank
        i = j + 1
    return out


def spearman_corr(xs, ys):
    n = min(len(xs), len(ys))
    if n < 2:
        return 0.0
    return pearson_corr(_ranks(xs[-n:]), _ranks(ys[-n:]))


def ols_regression(xs, ys):
    """Fit y = alpha + beta * x via OLS. Returns (alpha, beta, residuals, r2)."""
    n = min(len(xs), len(ys))
    if n < 3:
        raise ValueError("Need at least 3 observations for OLS")
    x, y = xs[-n:], ys[-n:]
    mx, my = _mean(x), _mean(y)
    sxx = sum((v - mx) ** 2 for v in x)
    if sxx <= 0:
        raise ValueError("Zero variance in independent variable")
    beta = sum((x[i] - mx) * (y[i] - my) for i in range(n)) / sxx
    alpha = my - beta * mx
    residuals = [y[i] - (alpha + beta * x[i]) for i in range(n)]
    sst = sum((v - my) ** 2 for v in y)
    sse = sum(r ** 2 for r in residuals)
    r2 = (1.0 - sse / sst) if sst > 0 else 0.0
    return alpha, beta, residuals, r2


def adf_residual_test(residuals):
    """Engle-Granger residual DF test: d_e[t] = c + gamma * e[t-1] + u[t]."""
    if len(residuals) < 10:
        return {"t_stat": 0.0, "gamma": 0.0, "cointegrated_5pct": False, "half_life": None}
    y = [residuals[i] - residuals[i - 1] for i in range(1, len(residuals))]
    x = residuals[:-1]
    n = len(x)
    try:
        c, gamma, u, _ = ols_regression(x, y)
    except ValueError:
        return {"t_stat": 0.0, "gamma": 0.0, "critical_5pct": -2.86, "cointegrated_5pct": False, "half_life_bars": None}
    dof = n - 2
    sigma2 = sum(e ** 2 for e in u) / float(dof) if dof > 0 else 0.0
    mx = _mean(x)
    sxx = sum((v - mx) ** 2 for v in x)
    se_gamma = math.sqrt(sigma2 / sxx) if (sxx > 0 and sigma2 >= 0) else 0.0
    t_stat = (gamma / se_gamma) if se_gamma > 0 else 0.0
    half_life = (-math.log(2.0) / math.log(1.0 + gamma)) if (-1.0 < gamma < 0.0) else None
    return {
        "t_stat": round(t_stat, 4),
        "gamma": round(gamma, 6),
        "critical_5pct": -2.86,
        "cointegrated_5pct": bool(t_stat < -2.86),
        "half_life_bars": round(half_life, 2) if half_life is not None else None,
    }


def ewma_volatility(returns, lam=0.94):
    if len(returns) < 2:
        return 0.0
    var = returns[0] ** 2
    for r in returns[1:]:
        var = lam * var + (1.0 - lam) * (r ** 2)
    return math.sqrt(var) * math.sqrt(252.0) * 100.0


def _returns(closes):
    return [(closes[i] - closes[i - 1]) / closes[i - 1] for i in range(1, len(closes)) if closes[i - 1] > 0]


def _align_series(series_a, series_b):
    map_a = {b["timestamp_local"][:10]: float(b["close"]) for b in series_a["bars"]}
    map_b = {b["timestamp_local"][:10]: float(b["close"]) for b in series_b["bars"]}
    common = sorted(set(map_a.keys()) & set(map_b.keys()))
    if len(common) < 10:
        # Fallback to positional alignment if timestamps differ in offline fixtures
        n = min(len(series_a["bars"]), len(series_b["bars"]))
        return (
            [float(b["close"]) for b in series_a["bars"][-n:]],
            [float(b["close"]) for b in series_b["bars"][-n:]],
            series_a["bars"][-1]["timestamp_local"],
        )
    return [map_a[d] for d in common], [map_b[d] for d in common], common[-1]


def analyze_pairs(series_a, series_b, lookback=20, entry_z=2.0):
    px_a, px_b, as_of = _align_series(series_a, series_b)
    if len(px_a) < max(lookback, 10):
        raise ValueError("Insufficient aligned bars for pairs analysis ({0})".format(len(px_a)))
    ret_a = _returns(px_a)
    ret_b = _returns(px_b)
    p_corr = pearson_corr(ret_a, ret_b)
    s_corr = spearman_corr(ret_a, ret_b)
    alpha, beta, spread, r2 = ols_regression(px_b, px_a)
    adf = adf_residual_test(spread)

    win = spread[-lookback:]
    sd = _std(win)
    zscore = ((win[-1] - _mean(win)) / sd) if sd > 0 else 0.0

    if zscore >= entry_z:
        direction = "SHORT_SPREAD"
    elif zscore <= -entry_z:
        direction = "LONG_SPREAD"
    else:
        direction = "NEUTRAL"

    conf = min(1.0, abs(zscore) / (entry_z * 1.5)) if adf["cointegrated_5pct"] else min(0.5, abs(zscore) / (entry_z * 2.0))
    return make_quant_signal(
        strategy="pairs_stat_arb",
        symbols=[series_a["symbol"], series_b["symbol"]],
        market=series_a["market"],
        direction=direction,
        score=zscore,
        confidence=conf,
        metrics={
            "pearson_return_corr": round(p_corr, 4),
            "spearman_return_corr": round(s_corr, 4),
            "hedge_ratio_beta": round(beta, 4),
            "intercept_alpha": round(alpha, 4),
            "ols_r2": round(r2, 4),
            "spread_zscore": round(zscore, 4),
            "cointegration": adf,
            "aligned_bars": len(px_a),
        },
        as_of=as_of,
    )


def analyze_single(series, lookback=20):
    bars = series["bars"]
    closes = [float(b["close"]) for b in bars]
    if len(closes) < max(lookback, 15):
        raise ValueError("Insufficient bars for quant analysis ({0})".format(len(closes)))
    rets = _returns(closes)
    realized_vol = _std(rets[-lookback:]) * math.sqrt(252.0) * 100.0
    ewma_vol = ewma_volatility(rets)
    mom_20 = ((closes[-1] - closes[-min(20, len(closes))]) / closes[-min(20, len(closes))]) * 100.0
    win = closes[-lookback:]
    sd = _std(win)
    zscore = ((win[-1] - _mean(win)) / sd) if sd > 0 else 0.0

    if mom_20 > 3.0 and zscore > 0.5:
        direction = "MOMENTUM_LONG"
    elif zscore <= -1.5:
        direction = "MEAN_REVERSION_LONG"
    elif zscore >= 2.0:
        direction = "OVEREXTENDED_SHORT_WATCH"
    else:
        direction = "NEUTRAL"

    return make_quant_signal(
        strategy="momentum_and_mean_reversion",
        symbols=[series["symbol"]],
        market=series["market"],
        direction=direction,
        score=zscore,
        confidence=min(1.0, abs(zscore) / 2.5),
        metrics={
            "momentum_20bar_pct": round(mom_20, 2),
            "rolling_zscore": round(zscore, 4),
            "realized_vol_pct": round(realized_vol, 2),
            "ewma_vol_pct": round(ewma_vol, 2),
            "last_close": closes[-1],
        },
        as_of=bars[-1]["timestamp_local"],
    )


def analyze_factors(series_asset, series_bench):
    px_a, px_b, as_of = _align_series(series_asset, series_bench)
    ret_a = _returns(px_a)
    ret_b = _returns(px_b)
    if len(ret_a) < 5:
        raise ValueError("Insufficient aligned returns for factor analysis")
    alpha_bar, beta, resid, r2 = ols_regression(ret_b, ret_a)
    ann_alpha = alpha_bar * 252.0 * 100.0
    idio_vol = _std(resid) * math.sqrt(252.0) * 100.0
    mom = ((px_a[-1] - px_a[-min(20, len(px_a))]) / px_a[-min(20, len(px_a))]) * 100.0
    return {
        "symbol": series_asset["symbol"],
        "benchmark": series_bench["symbol"],
        "market": series_asset["market"],
        "as_of": as_of,
        "beta": round(beta, 4),
        "annualized_alpha_pct": round(ann_alpha, 2),
        "r_squared": round(r2, 4),
        "idiosyncratic_vol_pct": round(idio_vol, 2),
        "momentum_20bar_pct": round(mom, 2),
        "aligned_returns": len(ret_a),
    }


def cmd_pairs(args):
    use_cache = not bool(args.offline)
    sa = data_mod.fetch_series(args.symbol_a, market=args.market, interval=args.interval, range_str=args.range, adjusted=True, offline_path=args.offline, use_cache=use_cache)
    sb = data_mod.fetch_series(args.symbol_b, market=args.market, interval=args.interval, range_str=args.range, adjusted=True, offline_path=args.offline, use_cache=use_cache)
    res = analyze_pairs(sa, sb, lookback=args.lookback, entry_z=args.entry_z)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        m = res["metrics"]
        c = m["cointegration"]
        print("QUANT PAIRS: {0} vs {1} ({2})".format(sa["symbol"], sb["symbol"], res["market"].upper()))
        print("  Direction: {0} | Z-Score: {1:+.2f} | Beta: {2}".format(res["direction"], m["spread_zscore"], m["hedge_ratio_beta"]))
        print("  Pearson Corr: {0} | Spearman Corr: {1} | OLS R2: {2}".format(m["pearson_return_corr"], m["spearman_return_corr"], m["ols_r2"]))
        print("  Cointegration ADF t-stat: {0} (5% crit {1}) -> Cointegrated={2} | Half-life={3} bars".format(
            c["t_stat"], c["critical_5pct"], c["cointegrated_5pct"], c["half_life_bars"]
        ))
    return 0


def cmd_signal(args):
    s = data_mod.fetch_series(args.symbol, market=args.market, interval=args.interval, range_str=args.range, adjusted=True, offline_path=args.offline)
    res = analyze_single(s, lookback=args.lookback)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        m = res["metrics"]
        print("QUANT SIGNAL: {0} ({1}) -> {2}".format(s["symbol"], res["market"].upper(), res["direction"]))
        print("  Z-Score: {0:+.2f} | 20-bar Mom: {1:+.2f}% | Realized Vol: {2:.2f}% | EWMA Vol: {3:.2f}%".format(
            m["rolling_zscore"], m["momentum_20bar_pct"], m["realized_vol_pct"], m["ewma_vol_pct"]
        ))
    return 0


def cmd_factors(args):
    sa = data_mod.fetch_series(args.symbol, market=args.market, interval=args.interval, range_str=args.range, adjusted=True, offline_path=args.offline)
    bench = args.benchmark or ("^NSEI" if sa["market"] == "nse" else "SPY")
    sb = data_mod.fetch_series(bench, market=sa["market"], interval=args.interval, range_str=args.range, adjusted=True, offline_path=args.offline)
    res = analyze_factors(sa, sb)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print("FACTOR EXPOSURE: {0} vs {1} ({2})".format(res["symbol"], res["benchmark"], res["market"].upper()))
        print("  Beta: {0} | Ann Alpha: {1:+.2f}% | R2: {2} | Idio Vol: {3:.2f}% | 20-bar Mom: {4:+.2f}%".format(
            res["beta"], res["annualized_alpha_pct"], res["r_squared"], res["idiosyncratic_vol_pct"], res["momentum_20bar_pct"]
        ))
    return 0


def build_parser():
    p = argparse.ArgumentParser(description="Quantitative research engine (US & NSE India)")
    sub = p.add_subparsers(dest="command", required=True)

    pa = sub.add_parser("pairs")
    pa.add_argument("symbol_a")
    pa.add_argument("symbol_b")
    pa.add_argument("--market", choices=["us", "nse"], default=None)
    pa.add_argument("--interval", default="1d")
    pa.add_argument("--range", default="1y")
    pa.add_argument("--lookback", type=int, default=20)
    pa.add_argument("--entry-z", type=float, default=2.0)
    pa.add_argument("--offline", default=None)
    pa.add_argument("--json", action="store_true")
    pa.set_defaults(func=cmd_pairs)

    sg = sub.add_parser("signal")
    sg.add_argument("symbol")
    sg.add_argument("--market", choices=["us", "nse"], default=None)
    sg.add_argument("--interval", default="1d")
    sg.add_argument("--range", default="6mo")
    sg.add_argument("--lookback", type=int, default=20)
    sg.add_argument("--offline", default=None)
    sg.add_argument("--json", action="store_true")
    sg.set_defaults(func=cmd_signal)

    fc = sub.add_parser("factors")
    fc.add_argument("symbol")
    fc.add_argument("--benchmark", default=None)
    fc.add_argument("--market", choices=["us", "nse"], default=None)
    fc.add_argument("--interval", default="1d")
    fc.add_argument("--range", default="1y")
    fc.add_argument("--offline", default=None)
    fc.add_argument("--json", action="store_true")
    fc.set_defaults(func=cmd_factors)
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
