#!/usr/bin/env python3
"""Market regime detection engine (US & NSE India).

Python 3.8+ standard-library only. Classifies trending vs. ranging markets,
volatility regime (high/normal/low), risk-on vs. risk-off sentiment, and
market breadth. Strictly advisory: never modifies trader/config.json or
loosens risk limits.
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

from contracts import make_regime_state  # noqa: E402
import data as data_mod  # noqa: E402


def _mean(xs):
    return sum(xs) / float(len(xs)) if xs else 0.0


def _std(xs):
    if len(xs) < 2:
        return 0.0
    m = _mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / float(len(xs) - 1))


def classify_regime(series, breadth_series=None, er_threshold=0.30):
    """Classify trend, volatility, and risk sentiment from daily OHLCV bars."""
    bars = series["bars"]
    closes = [float(b["close"]) for b in bars]
    if len(closes) < 25:
        raise ValueError("Need at least 25 bars for regime detection (got {0})".format(len(closes)))

    # 1. Trend strength via Kaufman Efficiency Ratio over 20 bars
    win = closes[-21:]
    net_change = win[-1] - win[0]
    path_len = sum(abs(win[i] - win[i - 1]) for i in range(1, len(win)))
    er = (abs(net_change) / path_len) if path_len > 0 else 0.0

    sma20 = _mean(closes[-20:])
    sma50 = _mean(closes[-min(50, len(closes)):])
    if er >= er_threshold:
        if closes[-1] >= sma20 and net_change > 0:
            trend_regime = "TRENDING_UP"
        elif closes[-1] < sma20 and net_change < 0:
            trend_regime = "TRENDING_DOWN"
        else:
            trend_regime = "RANGING"
    else:
        trend_regime = "RANGING"

    # 2. Volatility regime via 20-bar realized vol percentile over rolling windows
    rets = [(closes[i] - closes[i - 1]) / closes[i - 1] for i in range(1, len(closes)) if closes[i - 1] > 0]
    rolling_vols = []
    for i in range(20, len(rets) + 1):
        rolling_vols.append(_std(rets[i - 20:i]) * math.sqrt(252.0) * 100.0)
    curr_vol = rolling_vols[-1] if rolling_vols else _std(rets) * math.sqrt(252.0) * 100.0
    if len(rolling_vols) >= 5:
        below = sum(1 for v in rolling_vols if v <= curr_vol)
        vol_pctile = (below / float(len(rolling_vols))) * 100.0
    else:
        vol_pctile = 50.0

    if vol_pctile >= 75.0:
        vol_regime = "HIGH_VOL"
    elif vol_pctile <= 25.0:
        vol_regime = "LOW_VOL"
    else:
        vol_regime = "NORMAL_VOL"

    # 3. Breadth (% of basket above 20-SMA) & Risk-On / Risk-Off
    breadth_pct = None
    if breadth_series:
        above = 0
        total = 0
        for s in breadth_series:
            bc = [float(b["close"]) for b in s.get("bars") or []]
            if len(bc) >= 20:
                total += 1
                if bc[-1] > _mean(bc[-20:]):
                    above += 1
        if total > 0:
            breadth_pct = round((above / float(total)) * 100.0, 2)

    if closes[-1] > sma20 and sma20 >= sma50 and vol_regime != "HIGH_VOL":
        if breadth_pct is None or breadth_pct >= 50.0:
            risk_sentiment = "RISK_ON"
        else:
            risk_sentiment = "NEUTRAL"
    elif closes[-1] < sma20 and (vol_regime == "HIGH_VOL" or (breadth_pct is not None and breadth_pct < 40.0)):
        risk_sentiment = "RISK_OFF"
    else:
        risk_sentiment = "NEUTRAL"

    return make_regime_state(
        as_of=bars[-1]["timestamp_local"],
        market=series["market"],
        benchmark=series["symbol"],
        trend_regime=trend_regime,
        vol_regime=vol_regime,
        risk_sentiment=risk_sentiment,
        metrics={
            "trend_strength_er": round(er, 4),
            "last_close": closes[-1],
            "sma20": round(sma20, 4),
            "sma50": round(sma50, 4),
            "realized_vol_20d_pct": round(curr_vol, 2),
            "vol_percentile": round(vol_pctile, 1),
            "breadth_above_sma20_pct": breadth_pct,
        },
    )


def _run_market(market, benchmark=None, breadth_syms=None, range_str="6mo", offline_path=None):
    bench = benchmark or ("^NSEI" if market == "nse" else "SPY")
    use_cache = not bool(offline_path)
    series = data_mod.fetch_series(
        bench, market=market, interval="1d", range_str=range_str,
        adjusted=True, offline_path=offline_path, use_cache=use_cache,
    )
    b_series = []
    if breadth_syms:
        for sym in breadth_syms:
            try:
                b_series.append(data_mod.fetch_series(
                    sym, market=market, interval="1d", range_str="3mo",
                    adjusted=True, offline_path=offline_path,
                ))
            except Exception:
                continue
    return classify_regime(series, breadth_series=b_series or None)


def cmd_detect(args):
    mkt = args.market or "us"
    breadth = [s.strip() for s in args.breadth.split(",") if s.strip()] if args.breadth else None
    state = _run_market(mkt, benchmark=args.benchmark, breadth_syms=breadth, range_str=args.range, offline_path=args.offline)
    if args.json:
        print(json.dumps(state, indent=2))
    else:
        m = state["metrics"]
        print("MARKET REGIME: {0} ({1})".format(state["benchmark"], state["market"].upper()))
        print("  Trend: {0} (ER={1}) | Vol: {2} ({3:.1f}%, pctile {4:.0f}) | Sentiment: {5}".format(
            state["trend_regime"], m["trend_strength_er"], state["vol_regime"],
            m["realized_vol_20d_pct"], m["vol_percentile"], state["risk_sentiment"]
        ))
        if m["breadth_above_sma20_pct"] is not None:
            print("  Breadth (>20 SMA): {0:.1f}%".format(m["breadth_above_sma20_pct"]))
    return 0


def cmd_overview(args):
    markets = ["us", "nse"] if args.market == "all" else [args.market]
    results = []
    errors = []
    for m in markets:
        try:
            results.append(_run_market(m, range_str=args.range, offline_path=args.offline))
        except Exception as exc:
            errors.append({"market": m, "error": str(exc)})
    payload = {"regimes": results, "errors": errors}
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        for st in results:
            m = st["metrics"]
            print("  {0:<4} ({1:<6}) | {2:<13} | {3:<10} ({4:.1f}%) | {5}".format(
                st["market"].upper(), st["benchmark"], st["trend_regime"],
                st["vol_regime"], m["realized_vol_20d_pct"], st["risk_sentiment"]
            ))
        for e in errors:
            print("  {0:<4} ERROR: {1}".format(e["market"].upper(), e["error"]))
    return 0 if results else 1


def build_parser():
    p = argparse.ArgumentParser(description="Market regime detector (US & NSE India)")
    sub = p.add_subparsers(dest="command", required=True)

    dt = sub.add_parser("detect")
    dt.add_argument("--market", choices=["us", "nse"], default="us")
    dt.add_argument("--benchmark", default=None)
    dt.add_argument("--breadth", default=None)
    dt.add_argument("--range", default="6mo")
    dt.add_argument("--offline", default=None)
    dt.add_argument("--json", action="store_true")
    dt.set_defaults(func=cmd_detect)

    ov = sub.add_parser("overview")
    ov.add_argument("--market", choices=["us", "nse", "all"], default="all")
    ov.add_argument("--range", default="6mo")
    ov.add_argument("--offline", default=None)
    ov.add_argument("--json", action="store_true")
    ov.set_defaults(func=cmd_overview)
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
