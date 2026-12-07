#!/usr/bin/env python3
"""Portfolio analytics, exposure, and stress-testing engine (US & NSE India).

Python 3.8+ standard-library only. Read-only analytics over trader/portfolio.json,
trader/prices.json, trader/state/broker.json, and optional OHLCV series.
"""

import argparse
import json
import math
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "trader-data")
if DATA_DIR not in sys.path:
    sys.path.insert(0, DATA_DIR)

from contracts import UTC, infer_market, make_portfolio_snapshot, normalize_symbol, utc_iso  # noqa: E402


def _read_json(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _load_settings(config_path, trader_config_path):
    example_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.example.json")
    base = _read_json(example_path, {}) or {}
    if config_path and os.path.isfile(config_path):
        custom = _read_json(config_path, {}) or {}
        base.update(custom)
    tcfg = _read_json(trader_config_path, {}) or {}
    if "max_position_pct" in tcfg:
        base["max_single_position_pct"] = float(tcfg["max_position_pct"])
    if "cash_buffer_pct" in tcfg:
        base["min_cash_buffer_pct"] = float(tcfg["cash_buffer_pct"])
    return base, tcfg


def _extract_positions(portfolio_doc, prices_doc):
    raw_pos = []
    if isinstance(portfolio_doc, dict):
        if isinstance(portfolio_doc.get("positions"), list):
            raw_pos = portfolio_doc["positions"]
        elif isinstance(portfolio_doc.get("holdings"), dict):
            for sym, val in portfolio_doc["holdings"].items():
                if isinstance(val, dict):
                    item = dict(val)
                    item.setdefault("symbol", sym)
                    raw_pos.append(item)
                else:
                    raw_pos.append({"symbol": sym, "qty": val})

    price_map = {}
    if isinstance(prices_doc, dict):
        raw_prices = prices_doc.get("prices") if isinstance(prices_doc.get("prices"), dict) else prices_doc
        for k, v in raw_prices.items():
            if isinstance(v, dict) and "price" in v:
                price_map[k.upper()] = float(v["price"])
            elif isinstance(v, (int, float)):
                price_map[k.upper()] = float(v)

    positions = []
    for p in raw_pos:
        sym = str(p.get("symbol") or p.get("ticker") or "").strip().upper()
        if not sym:
            continue
        qty = float(p.get("qty") if p.get("qty") is not None else (p.get("shares") or 0))
        if qty == 0:
            continue
        avg_cost = float(p.get("avg_cost", p.get("entry", p.get("cost_basis", 0))) or 0)
        if avg_cost == 0 and isinstance(p.get("lots"), list) and p["lots"]:
            tot_sh = sum(float(l.get("shares", 0) or 0) for l in p["lots"])
            tot_cost = sum(float(l.get("cost", 0) or 0) for l in p["lots"])
            if tot_sh > 0:
                avg_cost = tot_cost / tot_sh
        mkt_price = p.get("current_price", p.get("price"))
        if mkt_price is None:
            mkt_price = price_map.get(sym, avg_cost)
        mkt_price = float(mkt_price or 0)
        mkt_val = qty * mkt_price
        cost_val = qty * avg_cost
        unrealized = (mkt_val - cost_val) if avg_cost > 0 else 0.0
        positions.append({
            "symbol": sym,
            "market": infer_market(sym),
            "qty": qty,
            "avg_cost": round(avg_cost, 4),
            "price": round(mkt_price, 4),
            "market_value": round(mkt_val, 2),
            "unrealized_pnl": round(unrealized, 2),
            "sector": p.get("sector"),
        })
    return positions


def _realized_pnl_from_broker(broker_doc):
    if not isinstance(broker_doc, dict):
        return 0.0
    total = 0.0
    for rec in broker_doc.get("orders") or broker_doc.get("fills") or []:
        if isinstance(rec, dict) and rec.get("realized_pnl") is not None:
            total += float(rec["realized_pnl"])
    return round(total, 2)


def _daily_returns_from_series(series_doc):
    bars = (series_doc or {}).get("bars") or []
    rets = []
    for i in range(1, len(bars)):
        prev_c = float(bars[i - 1]["close"])
        curr_c = float(bars[i]["close"])
        if prev_c > 0:
            rets.append((curr_c - prev_c) / prev_c)
    return rets


def _mean(xs):
    return sum(xs) / len(xs) if xs else 0.0


def _std(xs):
    if len(xs) < 2:
        return 0.0
    m = _mean(xs)
    var = sum((x - m) ** 2 for x in xs) / (len(xs) - 1)
    return math.sqrt(var)


def _corr(xs, ys):
    n = min(len(xs), len(ys))
    if n < 2:
        return None
    x = xs[-n:]
    y = ys[-n:]
    mx = _mean(x)
    my = _mean(y)
    cov = sum((x[i] - mx) * (y[i] - my) for i in range(n))
    sx = math.sqrt(sum((v - mx) ** 2 for v in x))
    sy = math.sqrt(sum((v - my) ** 2 for v in y))
    if sx <= 0 or sy <= 0:
        return None
    return round(cov / (sx * sy), 4)


def _beta(port_rets, bench_rets):
    n = min(len(port_rets), len(bench_rets))
    if n < 2:
        return None
    p = port_rets[-n:]
    b = bench_rets[-n:]
    mp = _mean(p)
    mb = _mean(b)
    var_b = sum((v - mb) ** 2 for v in b)
    if var_b <= 0:
        return None
    cov = sum((p[i] - mp) * (b[i] - mb) for i in range(n))
    return round(cov / var_b, 4)


def _max_drawdown_from_returns(rets):
    if not rets:
        return 0.0
    eq = 1.0
    peak = 1.0
    max_dd = 0.0
    for r in rets:
        eq *= (1.0 + r)
        if eq > peak:
            peak = eq
        dd = (peak - eq) / peak if peak > 0 else 0.0
        if dd > max_dd:
            max_dd = dd
    return round(max_dd * 100.0, 2)


def _load_series_map(data_dir, symbols):
    out = {}
    if not data_dir or not os.path.isdir(data_dir):
        return out
    for sym in symbols:
        safe = sym.replace("^", "_")
        for fname in os.listdir(data_dir):
            if not fname.endswith(".json"):
                continue
            if safe in fname or sym in fname:
                doc = _read_json(os.path.join(data_dir, fname))
                if isinstance(doc, dict) and doc.get("contract") == "ohlcv_series":
                    out[sym] = doc
                    break
    return out


def analyze_portfolio(
    portfolio_path="trader/portfolio.json",
    prices_path="trader/prices.json",
    broker_path="trader/state/broker.json",
    trader_config_path="trader/config.json",
    config_path=None,
    data_dir="trader/data",
    market="all",
    now_utc=None,
):
    settings, tcfg = _load_settings(config_path, trader_config_path)
    pdoc = _read_json(portfolio_path, {}) or {}
    prdoc = _read_json(prices_path, {}) or {}
    bdoc = _read_json(broker_path, {}) or {}

    cash = pdoc.get("cash")
    if cash is None:
        cash = float(tcfg.get("budget", 5000.0))
    else:
        cash = float(cash)

    positions = _extract_positions(pdoc, prdoc)
    if market in ("us", "nse"):
        positions = [p for p in positions if p["market"] == market]

    sectors_cfg = settings.get("sectors") or {}
    invested = sum(p["market_value"] for p in positions)
    equity = cash + invested
    unrealized_total = round(sum(p["unrealized_pnl"] for p in positions), 2)
    realized_total = _realized_pnl_from_broker(bdoc)

    sector_exposure = {}
    market_exposure = {"us": 0.0, "nse": 0.0}
    warnings = []
    max_single_pct = float(settings.get("max_single_position_pct", 75.0))
    max_sector_pct = float(settings.get("max_sector_pct", 40.0))
    min_cash_pct = float(settings.get("min_cash_buffer_pct", 10.0))

    for p in positions:
        wt = (p["market_value"] / equity * 100.0) if equity > 0 else 0.0
        p["weight_pct"] = round(wt, 2)
        sec = p.get("sector") or sectors_cfg.get(p["symbol"], "Unclassified")
        p["sector"] = sec
        sector_exposure[sec] = round(sector_exposure.get(sec, 0.0) + wt, 2)
        market_exposure[p["market"]] = round(market_exposure.get(p["market"], 0.0) + wt, 2)
        if wt > max_single_pct:
            warnings.append("Concentration breach: {0} weight {1:.1f}% > {2:.1f}%".format(
                p["symbol"], wt, max_single_pct
            ))

    for sec, wt in sector_exposure.items():
        if wt > max_sector_pct and sec != "Index ETF":
            warnings.append("Sector exposure breach: {0} {1:.1f}% > {2:.1f}%".format(sec, wt, max_sector_pct))

    cash_pct = (cash / equity * 100.0) if equity > 0 else 0.0
    if cash_pct < min_cash_pct:
        warnings.append("Cash buffer low: {0:.1f}% < {1:.1f}%".format(cash_pct, min_cash_pct))

    weights = [p["weight_pct"] / 100.0 for p in positions]
    hhi = round(sum(w * w for w in weights), 4) if weights else 0.0

    # Optional historical risk metrics (volatility, beta, correlation, max drawdown)
    bench_sym = settings.get("benchmark_nse", "^NSEI") if market == "nse" else settings.get("benchmark_us", "SPY")
    all_syms = [p["symbol"] for p in positions] + [bench_sym]
    series_map = _load_series_map(data_dir, all_syms)

    rets_by_sym = {s: _daily_returns_from_series(doc) for s, doc in series_map.items()}
    port_rets = []
    active_pos = [p for p in positions if rets_by_sym.get(p["symbol"])]
    if active_pos:
        min_len = min(len(rets_by_sym[p["symbol"]]) for p in active_pos)
        for i in range(-min_len, 0):
            r_p = sum((p["weight_pct"] / 100.0) * rets_by_sym[p["symbol"]][i] for p in active_pos)
            port_rets.append(r_p)

    ann_vol = round(_std(port_rets) * math.sqrt(252.0) * 100.0, 2) if len(port_rets) >= 2 else None
    max_dd = _max_drawdown_from_returns(port_rets) if port_rets else None
    bench_rets = rets_by_sym.get(bench_sym, [])
    beta = _beta(port_rets, bench_rets) if port_rets and bench_rets else None

    corr_matrix = {}
    pos_syms = [p["symbol"] for p in active_pos]
    for i, s1 in enumerate(pos_syms):
        corr_matrix[s1] = {}
        for j, s2 in enumerate(pos_syms):
            if i == j:
                corr_matrix[s1][s2] = 1.0
            else:
                corr_matrix[s1][s2] = _corr(rets_by_sym[s1], rets_by_sym[s2])

    # Stress scenarios
    largest_val = max((p["market_value"] for p in positions), default=0.0)
    largest_sym = max(positions, key=lambda x: x["market_value"])["symbol"] if positions else None
    stress_scenarios = [
        {"scenario": "market_drop_5pct", "impact_usd": round(-0.05 * invested, 2),
         "impact_pct": round((-0.05 * invested / equity * 100.0) if equity > 0 else 0.0, 2)},
        {"scenario": "market_drop_10pct", "impact_usd": round(-0.10 * invested, 2),
         "impact_pct": round((-0.10 * invested / equity * 100.0) if equity > 0 else 0.0, 2)},
        {"scenario": "largest_position_drop_15pct", "symbol": largest_sym,
         "impact_usd": round(-0.15 * largest_val, 2),
         "impact_pct": round((-0.15 * largest_val / equity * 100.0) if equity > 0 else 0.0, 2)},
        {"scenario": "vol_spike_2x",
         "projected_annual_vol_pct": round(ann_vol * 2.0, 2) if ann_vol is not None else None},
    ]

    metrics = {
        "invested_value": round(invested, 2),
        "cash_pct": round(cash_pct, 2),
        "unrealized_pnl": unrealized_total,
        "realized_pnl": realized_total,
        "position_count": len(positions),
        "hhi_concentration": hhi,
        "sector_exposure_pct": sector_exposure,
        "market_exposure_pct": market_exposure,
        "annualized_vol_pct": ann_vol,
        "max_drawdown_pct": max_dd,
        "benchmark": bench_sym,
        "beta": beta,
        "correlation_matrix": corr_matrix,
        "stress_scenarios": stress_scenarios,
    }

    return make_portfolio_snapshot(
        as_of=utc_iso(now_utc or datetime.now(UTC)),
        market=market,
        cash=cash,
        equity=equity,
        positions=positions,
        metrics=metrics,
        warnings=warnings,
    )


def _common_args(sp):
    sp.add_argument("--portfolio", default="trader/portfolio.json")
    sp.add_argument("--prices", default="trader/prices.json")
    sp.add_argument("--broker", default="trader/state/broker.json")
    sp.add_argument("--trader-config", default="trader/config.json")
    sp.add_argument("--config", default=None)
    sp.add_argument("--data-dir", default="trader/data")
    sp.add_argument("--market", choices=["all", "us", "nse"], default="all")
    sp.add_argument("--json", action="store_true")


def cmd_overview(args):
    snap = analyze_portfolio(
        portfolio_path=args.portfolio, prices_path=args.prices, broker_path=args.broker,
        trader_config_path=args.trader_config, config_path=args.config,
        data_dir=args.data_dir, market=args.market,
    )
    if args.json:
        print(json.dumps(snap, indent=2))
    else:
        m = snap["metrics"]
        print("PORTFOLIO OVERVIEW ({0})".format(snap["market"].upper()))
        print("  Equity: ${0:,.2f} | Cash: ${1:,.2f} ({2:.1f}%) | Invested: ${3:,.2f}".format(
            snap["equity"], snap["cash"], m["cash_pct"], m["invested_value"]
        ))
        print("  Unrealized P&L: {0:+.2f} | Realized P&L: {1:+.2f} | Positions: {2}".format(
            m["unrealized_pnl"], m["realized_pnl"], m["position_count"]
        ))
        if m["annualized_vol_pct"] is not None:
            print("  Ann Vol: {0:.2f}% | Max DD: {1:.2f}% | Beta ({2}): {3}".format(
                m["annualized_vol_pct"], m["max_drawdown_pct"], m["benchmark"], m["beta"]
            ))
        for p in snap["positions"]:
            print("    {0:<12} qty={1:<6} price={2:<9} val={3:<10} wt={4:.1f}% ({5})".format(
                p["symbol"], p["qty"], p["price"], p["market_value"], p["weight_pct"], p["sector"]
            ))
        for w in snap["warnings"]:
            print("  Warning: {0}".format(w))
    return 0


def cmd_exposure(args):
    snap = analyze_portfolio(
        portfolio_path=args.portfolio, prices_path=args.prices, broker_path=args.broker,
        trader_config_path=args.trader_config, config_path=args.config,
        data_dir=args.data_dir, market=args.market,
    )
    m = snap["metrics"]
    out = {
        "schema_version": snap["schema_version"],
        "market": snap["market"],
        "hhi_concentration": m["hhi_concentration"],
        "cash_pct": m["cash_pct"],
        "sector_exposure_pct": m["sector_exposure_pct"],
        "market_exposure_pct": m["market_exposure_pct"],
        "correlation_matrix": m["correlation_matrix"],
        "warnings": snap["warnings"],
    }
    if args.json:
        print(json.dumps(out, indent=2))
    else:
        print("PORTFOLIO EXPOSURE & CONCENTRATION")
        print("  HHI Concentration: {0} | Cash: {1:.1f}%".format(m["hhi_concentration"], m["cash_pct"]))
        print("  By Market: US={0:.1f}% | NSE={1:.1f}%".format(
            m["market_exposure_pct"].get("us", 0), m["market_exposure_pct"].get("nse", 0)
        ))
        print("  By Sector:")
        for sec, wt in sorted(m["sector_exposure_pct"].items(), key=lambda x: -x[1]):
            print("    {0:<24} {1:.1f}%".format(sec, wt))
        for w in snap["warnings"]:
            print("  Warning: {0}".format(w))
    return 0


def cmd_stress(args):
    snap = analyze_portfolio(
        portfolio_path=args.portfolio, prices_path=args.prices, broker_path=args.broker,
        trader_config_path=args.trader_config, config_path=args.config,
        data_dir=args.data_dir, market=args.market,
    )
    out = {
        "schema_version": snap["schema_version"],
        "equity": snap["equity"],
        "invested_value": snap["metrics"]["invested_value"],
        "stress_scenarios": snap["metrics"]["stress_scenarios"],
    }
    if args.json:
        print(json.dumps(out, indent=2))
    else:
        print("PORTFOLIO STRESS TEST (Equity: {0:,.2f})".format(snap["equity"]))
        for sc in out["stress_scenarios"]:
            if "impact_usd" in sc:
                print("  {0:<30} impact={1:+.2f} ({2:+.2f}%)".format(
                    sc["scenario"], sc["impact_usd"], sc["impact_pct"]
                ))
            else:
                print("  {0:<30} projected_vol={1}%".format(
                    sc["scenario"], sc.get("projected_annual_vol_pct")
                ))
    return 0


def build_parser():
    p = argparse.ArgumentParser(description="Portfolio analytics & risk intelligence (US & NSE)")
    sub = p.add_subparsers(dest="command", required=True)
    for name, fn in (("overview", cmd_overview), ("exposure", cmd_exposure), ("stress-test", cmd_stress)):
        sp = sub.add_parser(name)
        _common_args(sp)
        sp.set_defaults(func=fn)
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
