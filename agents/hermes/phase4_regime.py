#!/usr/bin/env python3
"""Causal Market Regime Intelligence Engine for Marcus Phase 4 (Task 4.3).

Python 3.8+ standard-library only (no NumPy/pandas/SciPy).
Provides strictly causal rolling trend, volatility, and market-structure
regime classification, regime transition intelligence, multi-asset regime
alignment, and descriptive portfolio regime attribution.

CRITICAL INVARIANT: Every classification and indicator at timestamp `t` uses
ONLY observations at indices `0..t`. No future-bar leakage or centered windows.
Strictly a quantitative research module — never places or authorizes orders.
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import phase4_portfolio_research as p4_pr  # noqa: E402

SCHEMA_VERSION = "4.0.0"

VALID_ALIGNMENT_POLICIES = ("inner_join", "strict_complete")


def _is_finite_num(val):
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return False
    return math.isfinite(float(val))


def _mean(xs):
    return sum(xs) / float(len(xs)) if xs else 0.0


def _sample_std(xs):
    if len(xs) < 2:
        return 0.0
    m = _mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / float(len(xs) - 1))


def _validate_int_window(val, name, min_val=2):
    if isinstance(val, bool) or not isinstance(val, int) or val < min_val:
        raise ValueError("{0} must be an integer >= {1} (got {2!r})".format(name, min_val, val))
    return val


def _extract_bar_date(bar, idx, sym):
    for key in ("date", "timestamp_local", "timestamp_utc", "timestamp"):
        if key in bar and bar[key] is not None:
            s = str(bar[key]).strip()
            if s:
                return s
    raise ValueError("Bar {0} for {1} is missing a valid date/timestamp".format(idx, sym))


def _validate_bars(bars, symbol="SYMBOL"):
    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("Invalid symbol identifier: {0!r}".format(symbol))
    sym = symbol.strip().upper()
    if not isinstance(bars, (list, tuple)) or len(bars) == 0:
        raise ValueError("bars for {0} must be a non-empty list".format(sym))

    seen_dates = set()
    prev_date = None
    cleaned = []
    for idx, bar in enumerate(bars):
        if not isinstance(bar, dict) or "close" not in bar:
            raise ValueError("Bar {0} for {1} must be a dict with 'close'".format(idx, sym))
        d_str = _extract_bar_date(bar, idx, sym)
        if d_str in seen_dates:
            raise ValueError("Duplicate timestamp '{0}' for {1}".format(d_str, sym))
        if prev_date is not None and d_str < prev_date:
            raise ValueError("Unsorted timestamps for {0}: '{1}' < '{2}'".format(sym, d_str, prev_date))

        c_val = bar["close"]
        if not _is_finite_num(c_val) or float(c_val) <= 0.0:
            raise ValueError("Invalid close price at {0} [{1}]: {2!r}".format(sym, d_str, c_val))
        c_f = float(c_val)

        h_f = None
        l_f = None
        if "high" in bar and bar["high"] is not None:
            if not _is_finite_num(bar["high"]) or float(bar["high"]) <= 0.0:
                raise ValueError("Invalid high price at {0} [{1}]: {2!r}".format(sym, d_str, bar["high"]))
            h_f = float(bar["high"])
        if "low" in bar and bar["low"] is not None:
            if not _is_finite_num(bar["low"]) or float(bar["low"]) <= 0.0:
                raise ValueError("Invalid low price at {0} [{1}]: {2!r}".format(sym, d_str, bar["low"]))
            l_f = float(bar["low"])
        if h_f is not None and l_f is not None and h_f < l_f:
            raise ValueError("High < Low at {0} [{1}]: {2} < {3}".format(sym, d_str, h_f, l_f))

        seen_dates.add(d_str)
        prev_date = d_str
        cleaned.append({"date": d_str, "close": c_f, "high": h_f, "low": l_f})
    return sym, cleaned


def _compute_causal_bar_indicators(
    cleaned_bars,
    t,
    rets_up_to_t,
    causal_vols_up_to_t,
    running_peak,
    trend_window,
    slow_window,
    vol_window,
    periods_per_year,
):
    """Compute strictly causal indicators at index t using only bars[0..t]."""
    c_t = cleaned_bars[t]["close"]
    c_prev = cleaned_bars[t - 1]["close"]
    bar_ret = (c_t - c_prev) / c_prev

    # Kaufman Efficiency Ratio over [t - trend_window .. t]
    win_closes = [cleaned_bars[i]["close"] for i in range(t - trend_window, t + 1)]
    net_change = win_closes[-1] - win_closes[0]
    path_len = sum(abs(win_closes[i] - win_closes[i - 1]) for i in range(1, len(win_closes)))
    er = (abs(net_change) / path_len) if path_len > 0.0 else 0.0

    sma_fast = _mean([cleaned_bars[i]["close"] for i in range(t - trend_window + 1, t + 1)])
    slow_start = max(0, t - slow_window + 1)
    sma_slow = _mean([cleaned_bars[i]["close"] for i in range(slow_start, t + 1)])
    dist_sma = (c_t - sma_fast) / sma_fast if sma_fast > 0.0 else 0.0
    momentum = (c_t - cleaned_bars[t - trend_window]["close"]) / cleaned_bars[t - trend_window]["close"]

    # Rolling returns & realized volatility over [t - vol_window + 1 .. t]
    vol_rets = rets_up_to_t[-vol_window:]
    mean_ret = _mean(vol_rets)
    ann_vol = _sample_std(vol_rets) * math.sqrt(float(periods_per_year))

    # Causal expanding percentile over rolling_vols[0..t]
    all_vols = causal_vols_up_to_t + [ann_vol]
    if len(all_vols) >= 5:
        below = sum(1 for v in all_vols if v <= ann_vol)
        vol_pctile = (below / float(len(all_vols))) * 100.0
    else:
        vol_pctile = None

    # Volatility expansion ratio: current ann_vol vs prior non-overlapping or lagged vol
    if len(causal_vols_up_to_t) >= vol_window:
        prior_vol = causal_vols_up_to_t[-vol_window]
        vol_exp_ratio = (ann_vol / prior_vol) if prior_vol > 0.0 else None
    else:
        vol_exp_ratio = None

    if vol_exp_ratio is None:
        vol_state = "UNKNOWN"
    elif vol_exp_ratio > 1.15:
        vol_state = "EXPANDING"
    elif vol_exp_ratio < 0.85:
        vol_state = "CONTRACTING"
    else:
        vol_state = "STABLE"

    # Expanding-peak drawdown using causal running_peak from bar 0 up to t
    # (retained as 'rolling_drawdown' for schema compatibility alongside 'expanding_drawdown').
    rolling_dd = (running_peak - c_t) / running_peak if running_peak > 0.0 else 0.0

    # Optional rolling high-low range if high & low exist for all bars in trend_window
    hl_vals = []
    hl_complete = True
    for i in range(t - trend_window + 1, t + 1):
        b = cleaned_bars[i]
        if b["high"] is None or b["low"] is None:
            hl_complete = False
            break
        hl_vals.append((b["high"] - b["low"]) / b["close"])
    rolling_hl = _mean(hl_vals) if hl_complete and hl_vals else None

    return {
        "bar_return": round(bar_ret, 8),
        "rolling_mean_return": round(mean_ret, 8),
        "rolling_volatility": round(ann_vol, 6),
        "volatility_percentile": round(vol_pctile, 2) if vol_pctile is not None else None,
        "volatility_expansion_ratio": round(vol_exp_ratio, 4) if vol_exp_ratio is not None else None,
        "volatility_state": vol_state,
        "kaufman_er": round(er, 6),
        "sma_fast": round(sma_fast, 6),
        "sma_slow": round(sma_slow, 6),
        "price_distance_from_sma": round(dist_sma, 6),
        "momentum": round(momentum, 6),
        "rolling_drawdown": round(rolling_dd, 8),
        "expanding_drawdown": round(rolling_dd, 8),
        "rolling_hl_range": round(rolling_hl, 6) if rolling_hl is not None else None,
    }


def _classify_bar_regime(ind, c_t, er_threshold, vol_high_pctile=75.0, vol_low_pctile=25.0):
    """Classify independent Trend, Volatility, and Market Structure dimensions."""
    er = ind["kaufman_er"]
    sma_fast = ind["sma_fast"]
    mom = ind["momentum"]
    ann_vol = ind["rolling_volatility"]
    vol_pctile = ind["volatility_percentile"]

    # 1. Trend regime
    if er >= er_threshold:
        if c_t > sma_fast and mom > 0.0:
            trend = "BULLISH"
        elif c_t < sma_fast and mom < 0.0:
            trend = "BEARISH"
        else:
            trend = "SIDEWAYS"
    else:
        trend = "SIDEWAYS"

    # 2. Volatility regime (zero-variance -> LOW_VOLATILITY)
    if ann_vol == 0.0:
        vol_reg = "LOW_VOLATILITY"
    elif vol_pctile is None:
        vol_reg = "NORMAL_VOLATILITY"
    elif vol_pctile >= vol_high_pctile:
        vol_reg = "HIGH_VOLATILITY"
    elif vol_pctile <= vol_low_pctile:
        vol_reg = "LOW_VOLATILITY"
    else:
        vol_reg = "NORMAL_VOLATILITY"

    # 3. Market structure
    if trend in ("BULLISH", "BEARISH"):
        structure = "TRENDING"
    elif er < er_threshold * 0.75:
        structure = "MEAN_REVERTING"
    else:
        structure = "TRANSITIONING"

    # Deterministic indicator-margin confidence score in [0.0, 1.0] (NOT a probability)
    if trend in ("BULLISH", "BEARISH"):
        er_margin = min(1.0, (er - er_threshold) / max(1e-9, 1.0 - er_threshold))
    else:
        er_margin = min(1.0, (er_threshold - er) / max(1e-9, er_threshold))
    vol_margin = abs(vol_pctile - 50.0) / 50.0 if vol_pctile is not None else 0.0
    conf = round(max(0.0, min(1.0, 0.5 * er_margin + 0.5 * vol_margin)), 4)

    return {
        "trend_regime": trend,
        "volatility_regime": vol_reg,
        "market_structure": structure,
        "combined_regime": "{0}|{1}".format(trend, vol_reg),
        "confidence": conf,
    }


def _compute_transitions(history):
    """Compute regime transitions, durations, persistence, and distributions."""
    if not history:
        return {
            "current_regime": None,
            "previous_regime": None,
            "last_transition_timestamp": None,
            "transition_count": 0,
            "transitions": [],
            "current_duration_bars": 0,
            "average_duration_by_regime": {},
            "transition_frequency": None,
            "regime_persistence": None,
            "regime_distribution": {},
        }

    transitions = []
    durations_by_reg = {}
    counts = {}

    curr_reg = history[0]["combined_regime"]
    curr_dur = 1
    counts[curr_reg] = 1

    for entry in history[1:]:
        reg = entry["combined_regime"]
        counts[reg] = counts.get(reg, 0) + 1
        if reg != curr_reg:
            transitions.append({
                "timestamp": entry["timestamp"],
                "from_regime": curr_reg,
                "to_regime": reg,
            })
            durations_by_reg.setdefault(curr_reg, []).append(curr_dur)
            curr_reg = reg
            curr_dur = 1
        else:
            curr_dur += 1

    durations_by_reg.setdefault(curr_reg, []).append(curr_dur)
    avg_dur = {k: round(_mean(v), 4) for k, v in sorted(durations_by_reg.items())}
    n_cls = len(history)
    t_count = len(transitions)
    t_freq = round(t_count / float(n_cls - 1), 6) if n_cls >= 2 else 0.0
    persistence = round(1.0 - t_freq, 6) if n_cls >= 2 else 1.0
    dist = {
        k: {"count": v, "pct": round(v / float(n_cls) * 100.0, 2)}
        for k, v in sorted(counts.items())
    }

    return {
        "current_regime": curr_reg,
        "previous_regime": transitions[-1]["from_regime"] if transitions else None,
        "last_transition_timestamp": transitions[-1]["timestamp"] if transitions else None,
        "transition_count": t_count,
        "transitions": transitions,
        "current_duration_bars": curr_dur,
        "average_duration_by_regime": avg_dur,
        "transition_frequency": t_freq,
        "regime_persistence": persistence,
        "regime_distribution": dist,
    }


def analyze_regime(
    bars,
    symbol="SYMBOL",
    trend_window=20,
    slow_window=50,
    vol_window=20,
    er_threshold=0.30,
    periods_per_year=252,
    min_history=None,
):
    """Run strictly causal rolling regime classification on a single asset's bars."""
    _validate_int_window(trend_window, "trend_window", min_val=2)
    _validate_int_window(slow_window, "slow_window", min_val=2)
    _validate_int_window(vol_window, "vol_window", min_val=2)
    if not _is_finite_num(er_threshold) or not (0.0 < float(er_threshold) < 1.0):
        raise ValueError("er_threshold must be in (0, 1)")
    if not _is_finite_num(periods_per_year) or float(periods_per_year) <= 0.0:
        raise ValueError("periods_per_year must be positive")

    req_hist = max(trend_window + 1, vol_window + 1)
    if min_history is not None:
        _validate_int_window(min_history, "min_history", min_val=2)
        req_hist = max(req_hist, min_history)

    sym, cleaned = _validate_bars(bars, symbol=symbol)
    n_bars = len(cleaned)
    limitations = [
        "Causal historical regime classification; indicator-margin confidence is deterministic, not a statistical probability.",
        "Descriptive historical regime metrics do not predict future regime transitions or returns.",
    ]

    if n_bars < req_hist:
        return {
            "schema_version": SCHEMA_VERSION,
            "contract": "marcus_phase4_regime",
            "mode": "CAUSAL_REGIME_RESEARCH",
            "status": "INSUFFICIENT_EVIDENCE",
            "reason": "insufficient_historical_observations ({0} < {1})".format(n_bars, req_hist),
            "symbol": sym,
            "timestamp": cleaned[-1]["date"],
            "sample_size": n_bars,
            "required_history": req_hist,
            "current_regime": None,
            "trend_regime": None,
            "volatility_regime": None,
            "market_structure": None,
            "confidence": None,
            "indicators": None,
            "rolling_metrics": [],
            "regime_history": [],
            "regime_transitions": [],
            "regime_duration": None,
            "regime_distribution": {},
            "portfolio_regime_analysis": None,
            "limitations": limitations,
        }

    # Strictly causal loop: bar t uses ONLY bars[0..t]
    rets_up_to_t = []
    causal_vols = []
    running_peak = cleaned[0]["close"]
    rolling_metrics = []
    regime_history = []

    for t in range(1, n_bars):
        c_t = cleaned[t]["close"]
        c_prev = cleaned[t - 1]["close"]
        rets_up_to_t.append((c_t - c_prev) / c_prev)
        if c_t > running_peak:
            running_peak = c_t

        if t + 1 >= req_hist:
            ind = _compute_causal_bar_indicators(
                cleaned, t, rets_up_to_t, causal_vols, running_peak,
                trend_window, slow_window, vol_window, periods_per_year,
            )
            causal_vols.append(ind["rolling_volatility"])
            cls = _classify_bar_regime(ind, c_t, float(er_threshold))
            d_str = cleaned[t]["date"]
            rolling_metrics.append({"timestamp": d_str, "close": c_t, **ind})
            regime_history.append({"timestamp": d_str, "close": c_t, **cls, "indicators": ind})
        elif len(rets_up_to_t) >= vol_window:
            # Causal vol history accumulated prior to req_hist if min_history > vol_window + 1
            causal_vols.append(_sample_std(rets_up_to_t[-vol_window:]) * math.sqrt(float(periods_per_year)))

    trans = _compute_transitions(regime_history)
    latest = regime_history[-1]

    return {
        "schema_version": SCHEMA_VERSION,
        "contract": "marcus_phase4_regime",
        "mode": "CAUSAL_REGIME_RESEARCH",
        "status": "OK",
        "reason": None,
        "symbol": sym,
        "timestamp": latest["timestamp"],
        "sample_size": n_bars,
        "required_history": req_hist,
        "current_regime": latest["combined_regime"],
        "trend_regime": latest["trend_regime"],
        "volatility_regime": latest["volatility_regime"],
        "market_structure": latest["market_structure"],
        "confidence": latest["confidence"],
        "indicators": latest["indicators"],
        "rolling_metrics": rolling_metrics,
        "regime_history": regime_history,
        "regime_transitions": trans["transitions"],
        "regime_duration": {
            "current_duration_bars": trans["current_duration_bars"],
            "average_duration_by_regime": trans["average_duration_by_regime"],
            "transition_count": trans["transition_count"],
            "transition_frequency": trans["transition_frequency"],
            "regime_persistence": trans["regime_persistence"],
            "previous_regime": trans["previous_regime"],
            "last_transition_timestamp": trans["last_transition_timestamp"],
        },
        "regime_distribution": trans["regime_distribution"],
        "portfolio_regime_analysis": None,
        "limitations": limitations,
    }


def _summarize_regime_buckets(buckets):
    by_regime = {}
    for reg, rets in sorted(buckets.items()):
        n_obs = len(rets)
        cum = 1.0
        eq = 1.0
        peak = 1.0
        max_dd = 0.0
        for r in rets:
            cum *= (1.0 + r)
            eq *= (1.0 + r)
            if eq > peak:
                peak = eq
            dd = (peak - eq) / peak if peak > 0.0 else 0.0
            if dd > max_dd:
                max_dd = dd
        by_regime[reg] = {
            "observation_count": n_obs,
            "mean_return": round(_mean(rets), 8),
            "cumulative_return": round(cum - 1.0, 8),
            "volatility": round(_sample_std(rets), 8) if n_obs >= 2 else None,
            "max_drawdown": round(max_dd, 8),
            "positive_period_pct": round(sum(1 for r in rets if r > 0.0) / float(n_obs) * 100.0, 2),
        }
    return by_regime


def _compute_portfolio_regime_attribution(aligned_dates, port_returns, regime_history):
    """Compute contemporaneous (regime[t]->return[t]) and lagged (regime[t-1]->return[t]) attribution."""
    reg_by_date = {r["timestamp"]: r["combined_regime"] for r in regime_history}
    contemp_buckets = {}
    lagged_buckets = {}

    for idx, (d_str, r_p) in enumerate(zip(aligned_dates, port_returns)):
        if d_str in reg_by_date:
            contemp_buckets.setdefault(reg_by_date[d_str], []).append(r_p)
        if idx > 0:
            prev_date = aligned_dates[idx - 1]
            if prev_date in reg_by_date:
                lagged_buckets.setdefault(reg_by_date[prev_date], []).append(r_p)

    if not contemp_buckets:
        return {
            "status": "INSUFFICIENT_EVIDENCE",
            "attribution_timing": "contemporaneous",
            "by_regime": {},
            "note": "No overlapping regime and return dates.",
            "lagged_status": "INSUFFICIENT_EVIDENCE",
            "lagged_attribution_timing": "lagged_1_bar",
            "lagged_by_regime": {},
            "lagged_note": "Insufficient benchmark regime history for 1-bar lagged attribution.",
        }

    return {
        "status": "OK",
        "attribution_timing": "contemporaneous",
        "by_regime": _summarize_regime_buckets(contemp_buckets),
        "note": "Contemporaneous retrospective descriptive attribution (regime[t] -> return[t]) only; not a causal trading strategy backtest.",
        "lagged_status": "OK" if lagged_buckets else "INSUFFICIENT_EVIDENCE",
        "lagged_attribution_timing": "lagged_1_bar",
        "lagged_by_regime": _summarize_regime_buckets(lagged_buckets) if lagged_buckets else {},
        "lagged_note": (
            "Causal 1-bar lagged attribution (regime[t-1] -> return[t]); descriptive historical research only, not a trading signal."
            if lagged_buckets
            else "Insufficient benchmark regime history for 1-bar lagged attribution."
        ),
    }


def analyze_multi_asset_regime(
    asset_bars,
    weights=None,
    weighting_mode=None,
    alignment_policy="inner_join",
    benchmark_symbol=None,
    trend_window=20,
    slow_window=50,
    vol_window=20,
    er_threshold=0.30,
    periods_per_year=252,
    min_history=None,
):
    """Align multi-asset bars without forward/zero-fill and compute per-symbol & portfolio regimes.

    When benchmark_symbol is None, selects the first symbol in asset_bars
    ('benchmark_selection_policy': 'first_input_symbol').
    """
    if alignment_policy not in VALID_ALIGNMENT_POLICIES:
        raise ValueError("Unsupported alignment_policy '{0}'".format(alignment_policy))
    if not isinstance(asset_bars, dict) or len(asset_bars) < 2:
        raise ValueError("asset_bars must be a dict with at least 2 symbols")

    cleaned_by_sym = {}
    symbols = []
    for raw_sym, bars in asset_bars.items():
        sym, cleaned = _validate_bars(bars, symbol=raw_sym)
        if sym in cleaned_by_sym:
            raise ValueError("Duplicate normalized symbol: {0}".format(sym))
        cleaned_by_sym[sym] = cleaned
        symbols.append(sym)

    explicit_bench = isinstance(benchmark_symbol, str) and bool(benchmark_symbol.strip())
    bench = benchmark_symbol.strip().upper() if explicit_bench else symbols[0]
    bench_policy = "explicit" if explicit_bench else "first_input_symbol"
    if bench not in cleaned_by_sym:
        raise ValueError("benchmark_symbol '{0}' not found in asset_bars".format(bench))

    # Align dates strictly without forward-fill or zero-fill
    maps = {s: {b["date"]: b for b in cleaned_by_sym[s]} for s in symbols}
    union_dates = sorted(set().union(*(m.keys() for m in maps.values())))
    common_dates = sorted(set.intersection(*(set(m.keys()) for m in maps.values()))) if union_dates else []
    missing_by_symbol = {}
    for s in symbols:
        miss = [d for d in union_dates if d not in maps[s]]
        if miss:
            missing_by_symbol[s] = miss

    aligned_dates = [] if (alignment_policy == "strict_complete" and missing_by_symbol) else common_dates
    alignment_info = {
        "policy": alignment_policy,
        "forward_fill": False,
        "zero_fill": False,
        "total_union_dates": len(union_dates),
        "retained_count": len(aligned_dates),
        "discarded_count": len(union_dates) - len(aligned_dates),
        "missing_by_symbol": missing_by_symbol,
    }

    if alignment_policy == "strict_complete" and missing_by_symbol:
        return {
            "schema_version": SCHEMA_VERSION,
            "contract": "marcus_phase4_multi_asset_regime",
            "status": "INSUFFICIENT_EVIDENCE",
            "reason": "strict_complete_missing_observations",
            "symbols": symbols,
            "benchmark_symbol": bench,
            "benchmark_selection_policy": bench_policy,
            "alignment": alignment_info,
            "symbol_regimes": {},
            "portfolio_regime_analysis": None,
        }

    # Per-symbol independent causal regimes over aligned bars
    aligned_bars = {s: [maps[s][d] for d in aligned_dates] for s in symbols}
    symbol_regimes = {}
    for s in symbols:
        symbol_regimes[s] = analyze_regime(
            aligned_bars[s],
            symbol=s,
            trend_window=trend_window,
            slow_window=slow_window,
            vol_window=vol_window,
            er_threshold=er_threshold,
            periods_per_year=periods_per_year,
            min_history=min_history,
        )

    # Convert aligned bars into returns for Task 4.2 portfolio research + attribution
    bench_rep = symbol_regimes[bench]
    if len(aligned_dates) < 3 or bench_rep["status"] != "OK":
        return {
            "schema_version": SCHEMA_VERSION,
            "contract": "marcus_phase4_multi_asset_regime",
            "status": "INSUFFICIENT_EVIDENCE",
            "reason": bench_rep["reason"] or "insufficient_aligned_observations",
            "symbols": symbols,
            "benchmark_symbol": bench,
            "benchmark_selection_policy": bench_policy,
            "alignment": alignment_info,
            "symbol_regimes": symbol_regimes,
            "portfolio_regime_analysis": None,
        }

    asset_returns = {}
    ret_dates = aligned_dates[1:]
    for s in symbols:
        sb = aligned_bars[s]
        asset_returns[s] = [
            {"date": sb[i]["date"], "return": (sb[i]["close"] - sb[i - 1]["close"]) / sb[i - 1]["close"]}
            for i in range(1, len(sb))
        ]

    eff_mode = weighting_mode if weighting_mode is not None else ("explicit" if weights is not None else "equal_weight")
    port_res = p4_pr.run_portfolio_research(
        asset_returns,
        weights=weights,
        weighting_mode=eff_mode,
        alignment_policy="inner_join",
        periods_per_year=periods_per_year,
    )
    if port_res["status"] != "OK":
        port_attr = {"status": "INSUFFICIENT_EVIDENCE", "by_regime": {}, "reason": port_res["reason"]}
    else:
        port_attr = _compute_portfolio_regime_attribution(
            ret_dates, port_res["portfolio_returns"], bench_rep["regime_history"]
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "contract": "marcus_phase4_multi_asset_regime",
        "status": "OK",
        "reason": None,
        "symbols": symbols,
        "benchmark_symbol": bench,
        "benchmark_selection_policy": bench_policy,
        "alignment": alignment_info,
        "symbol_regimes": symbol_regimes,
        "portfolio_regime_analysis": port_attr,
    }
