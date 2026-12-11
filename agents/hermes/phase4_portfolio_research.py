#!/usr/bin/env python3
"""Multi-Asset Portfolio Research Engine for Marcus Phase 4 (Task 4.2).

Python 3.8+ standard-library only. Evaluates multi-symbol aligned return
series, portfolio equity curves, symbol-level return attribution, exposure &
concentration, pairwise correlation, and temporal block bootstrap robustness.
Strictly a retrospective research engine — never executes live or paper orders.
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import phase4_bootstrap as p4_boot  # noqa: E402

SCHEMA_VERSION = "4.0.0"

VALID_ALIGNMENT_POLICIES = ("inner_join", "strict_complete")
VALID_WEIGHTING_MODES = ("explicit", "equal_weight")


def _is_finite_num(val):
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return False
    return math.isfinite(float(val))


def _validate_asset_returns(asset_returns):
    if not isinstance(asset_returns, dict) or len(asset_returns) < 2:
        raise ValueError("asset_returns must be a dict with at least 2 symbols")

    cleaned = {}
    symbols = []
    for raw_sym, obs_list in asset_returns.items():
        if not isinstance(raw_sym, str) or not raw_sym.strip():
            raise ValueError("Invalid symbol identifier: {0!r}".format(raw_sym))
        sym = raw_sym.strip().upper()
        if sym in cleaned:
            raise ValueError("Duplicate normalized symbol: {0}".format(sym))
        if not isinstance(obs_list, (list, tuple)) or len(obs_list) == 0:
            raise ValueError("Observations for {0} must be a non-empty list".format(sym))

        seen_dates = set()
        prev_date = None
        sym_obs = []
        for idx, item in enumerate(obs_list):
            if not isinstance(item, dict) or "date" not in item or "return" not in item:
                raise ValueError("Observation {0} for {1} must have 'date' and 'return'".format(idx, sym))
            d_str = str(item["date"]).strip()
            if not d_str:
                raise ValueError("Empty date at index {0} for {1}".format(idx, sym))
            if d_str in seen_dates:
                raise ValueError("Duplicate date '{0}' for symbol {1}".format(d_str, sym))
            if prev_date is not None and d_str < prev_date:
                raise ValueError("Unsorted dates for {0}: '{1}' < '{2}'".format(sym, d_str, prev_date))
            ret_val = item["return"]
            if not _is_finite_num(ret_val):
                raise ValueError("Non-finite or invalid return at {0} [{1}]: {2!r}".format(sym, d_str, ret_val))
            f_ret = float(ret_val)
            if f_ret <= -1.0:
                raise ValueError("Compounded return <= -1.0 at {0} [{1}]: {2}".format(sym, d_str, f_ret))
            seen_dates.add(d_str)
            prev_date = d_str
            sym_obs.append((d_str, f_ret))
        cleaned[sym] = sym_obs
        symbols.append(sym)
    return symbols, cleaned


def _resolve_weights(
    symbols,
    weights,
    weighting_mode="explicit",
    normalize_weights=False,
    allow_short=False,
    allow_leverage=False,
):
    if weighting_mode not in VALID_WEIGHTING_MODES:
        raise ValueError("Unsupported weighting_mode '{0}'; expected {1}".format(weighting_mode, VALID_WEIGHTING_MODES))

    if weighting_mode == "equal_weight":
        if weights is not None:
            raise ValueError("Do not pass explicit weights when weighting_mode='equal_weight'")
        w_val = 1.0 / float(len(symbols))
        return {s: w_val for s in symbols}, False

    if not isinstance(weights, dict):
        raise ValueError("Explicit weights dict is required when weighting_mode='explicit'")

    norm_in = {}
    for k, v in weights.items():
        if not isinstance(k, str) or not k.strip():
            raise ValueError("Invalid weight symbol key: {0!r}".format(k))
        if not _is_finite_num(v):
            raise ValueError("Non-finite or invalid weight for {0}: {1!r}".format(k, v))
        norm_in[k.strip().upper()] = float(v)

    if set(norm_in.keys()) != set(symbols):
        raise ValueError("Weight symbols {0} do not match asset symbols {1}".format(sorted(norm_in.keys()), sorted(symbols)))

    resolved = {s: norm_in[s] for s in symbols}
    if not allow_short and any(w < 0.0 for w in resolved.values()):
        raise ValueError("Negative weights are disabled unless allow_short=True")

    gross = sum(abs(w) for w in resolved.values())
    net = sum(resolved.values())
    was_normalized = False

    if normalize_weights:
        if net <= 0.0:
            raise ValueError("Cannot normalize weights when net sum <= 0 ({0})".format(net))
        resolved = {s: w / net for s, w in resolved.items()}
        gross = sum(abs(w) for w in resolved.values())
        net = sum(resolved.values())
        was_normalized = True
    else:
        if not allow_leverage and abs(net - 1.0) > 1e-6:
            raise ValueError("Explicit weights must sum to 1.0 (got {0:.6f}) unless normalize_weights=True".format(net))

    if not allow_leverage and gross > 1.0 + 1e-6:
        raise ValueError("Gross exposure {0:.6f} exceeds 1.0 (leverage disabled)".format(gross))

    return resolved, was_normalized


def _align_observations(symbols, cleaned_obs, alignment_policy="inner_join"):
    if alignment_policy not in VALID_ALIGNMENT_POLICIES:
        raise ValueError("Unsupported alignment_policy '{0}'".format(alignment_policy))

    maps = {s: dict(cleaned_obs[s]) for s in symbols}
    union_dates = sorted(set().union(*(m.keys() for m in maps.values())))
    common_dates = sorted(set.intersection(*(set(m.keys()) for m in maps.values()))) if union_dates else []

    missing_by_symbol = {}
    for s in symbols:
        miss = [d for d in union_dates if d not in maps[s]]
        if miss:
            missing_by_symbol[s] = miss

    if alignment_policy == "strict_complete":
        aligned_dates = common_dates if not missing_by_symbol else []
    else:
        aligned_dates = common_dates

    aligned_returns = {s: [maps[s][d] for d in aligned_dates] for s in symbols}
    alignment_info = {
        "policy": alignment_policy,
        "forward_fill": False,
        "zero_fill": False,
        "total_union_dates": len(union_dates),
        "retained_count": len(aligned_dates),
        "discarded_count": len(union_dates) - len(aligned_dates),
        "missing_by_symbol": missing_by_symbol,
        "start_date": aligned_dates[0] if aligned_dates else None,
        "end_date": aligned_dates[-1] if aligned_dates else None,
    }
    return aligned_dates, aligned_returns, alignment_info


def _pearson_corr(xs, ys):
    n = min(len(xs), len(ys))
    if n < 2:
        return None
    mx = sum(xs) / float(n)
    my = sum(ys) / float(n)
    cov = sum((xs[i] - mx) * (ys[i] - my) for i in range(n))
    sx = math.sqrt(sum((v - mx) ** 2 for v in xs))
    sy = math.sqrt(sum((v - my) ** 2 for v in ys))
    if sx <= 0.0 or sy <= 0.0:
        return None
    return round(cov / (sx * sy), 6)


def _compute_correlation_matrix(symbols, aligned_returns):
    mat = {}
    for s1 in symbols:
        mat[s1] = {}
        r1 = aligned_returns[s1]
        for s2 in symbols:
            r2 = aligned_returns[s2]
            if s1 == s2:
                # Diagonal is 1.0 only if asset has non-zero variance and >= 2 obs
                mat[s1][s2] = 1.0 if _pearson_corr(r1, r1) is not None else None
            else:
                mat[s1][s2] = _pearson_corr(r1, r2)
    return mat


def run_portfolio_research(
    asset_returns,
    weights=None,
    weighting_mode="explicit",
    normalize_weights=False,
    allow_short=False,
    allow_leverage=False,
    alignment_policy="inner_join",
    initial_capital=10000.0,
    periods_per_year=None,
    risk_free_rate=None,
    min_observations=2,
    bootstrap_method="moving_block",
    bootstrap_block_length=5,
    bootstrap_n_boot=200,
    bootstrap_seed=42,
):
    """Run deterministic multi-asset portfolio research over aligned return series."""
    if not _is_finite_num(initial_capital) or float(initial_capital) <= 0.0:
        raise ValueError("initial_capital must be a positive finite number")
    if periods_per_year is not None and (not _is_finite_num(periods_per_year) or float(periods_per_year) <= 0.0):
        raise ValueError("periods_per_year must be a positive finite number when provided")
    if risk_free_rate is not None and not _is_finite_num(risk_free_rate):
        raise ValueError("risk_free_rate must be a finite number when provided")

    init_cap = float(initial_capital)
    symbols, cleaned_obs = _validate_asset_returns(asset_returns)
    resolved_w, was_normalized = _resolve_weights(
        symbols, weights, weighting_mode=weighting_mode,
        normalize_weights=normalize_weights, allow_short=allow_short, allow_leverage=allow_leverage,
    )
    aligned_dates, aligned_returns, alignment_info = _align_observations(
        symbols, cleaned_obs, alignment_policy=alignment_policy
    )

    limitations = [
        "Retrospective static-weight portfolio analysis; does not model live order routing or intraday liquidity.",
        "Static symbol universe may contain survivorship bias.",
    ]

    n_obs = len(aligned_dates)
    if n_obs < int(min_observations) or (alignment_policy == "strict_complete" and alignment_info["missing_by_symbol"]):
        reason = "strict_complete_missing_observations" if (
            alignment_policy == "strict_complete" and alignment_info["missing_by_symbol"]
        ) else "insufficient_aligned_observations ({0} < {1})".format(n_obs, min_observations)
        return {
            "schema_version": SCHEMA_VERSION,
            "contract": "marcus_phase4_portfolio_research",
            "mode": "SIMULATED_PORTFOLIO_RESEARCH",
            "status": "INSUFFICIENT_DATA",
            "reason": reason,
            "symbols": symbols,
            "sample_size": n_obs,
            "alignment": alignment_info,
            "weights": {"values": resolved_w, "mode": weighting_mode, "normalized": was_normalized},
            "portfolio_returns": [],
            "equity_curve": [],
            "total_return": None,
            "annualized_return": None,
            "volatility": None,
            "sharpe_ratio": None,
            "max_drawdown": None,
            "symbol_contributions": [],
            "exposures": None,
            "concentration": None,
            "correlation_matrix": _compute_correlation_matrix(symbols, aligned_returns),
            "temporal_robustness": {"status": "INSUFFICIENT_EVIDENCE", "reason": reason},
            "limitations": limitations,
        }

    # Chronological portfolio returns & equity curve
    port_returns = []
    equity_curve = []
    eq = init_cap
    peak_eq = init_cap
    peak_date = aligned_dates[0]
    max_dd_peak_date = aligned_dates[0]
    trough_date = aligned_dates[0]
    max_dd = 0.0
    curr_dd_dur = 0
    max_dd_dur = 0

    # Exact sequential compounded attribution accumulator per symbol
    comp_contrib_usd = {s: 0.0 for s in symbols}
    arith_contrib = {s: 0.0 for s in symbols}

    for t, d_str in enumerate(aligned_dates):
        r_p = sum(resolved_w[s] * aligned_returns[s][t] for s in symbols)
        prev_eq = eq
        for s in symbols:
            comp_contrib_usd[s] += prev_eq * resolved_w[s] * aligned_returns[s][t]
            arith_contrib[s] += resolved_w[s] * aligned_returns[s][t]

        eq = prev_eq * (1.0 + r_p)
        if eq >= peak_eq:
            peak_eq = eq
            peak_date = d_str
            curr_dd_dur = 0
        else:
            curr_dd_dur += 1
            if curr_dd_dur > max_dd_dur:
                max_dd_dur = curr_dd_dur

        dd = (peak_eq - eq) / peak_eq if peak_eq > 0.0 else 0.0
        if dd > max_dd:
            max_dd = dd
            max_dd_peak_date = peak_date
            trough_date = d_str

        port_returns.append(r_p)
        equity_curve.append({
            "date": d_str,
            "equity": round(eq, 4),
            "return": round(r_p, 8),
            "drawdown": round(dd, 8),
        })

    total_ret = (eq / init_cap) - 1.0
    mean_r = sum(port_returns) / float(n_obs)
    var_r = sum((r - mean_r) ** 2 for r in port_returns) / float(n_obs - 1) if n_obs >= 2 else 0.0
    period_vol = math.sqrt(var_r)

    ann_ret = None
    ann_vol = None
    sharpe = None
    if periods_per_year is not None and n_obs >= 2:
        ppy = float(periods_per_year)
        years = n_obs / ppy
        if years > 0.0 and (1.0 + total_ret) > 0.0:
            ann_ret = round((1.0 + total_ret) ** (1.0 / years) - 1.0, 6)
        ann_vol = round(period_vol * math.sqrt(ppy), 6)
        if risk_free_rate is not None and period_vol > 0.0:
            rf_per_period = float(risk_free_rate) / ppy
            sharpe = round(((mean_r - rf_per_period) / period_vol) * math.sqrt(ppy), 4)

    sorted_rets = sorted(port_returns)
    pos_pct = round(sum(1 for r in port_returns if r > 0.0) / float(n_obs) * 100.0, 2)

    # Symbol contribution analysis (exact reconciliation: sum(total_return_contribution) == total_return)
    contributions = []
    for s in symbols:
        asset_cum = 1.0
        for r_s in aligned_returns[s]:
            asset_cum *= (1.0 + r_s)
        asset_cum -= 1.0
        tot_ret_c = comp_contrib_usd[s] / init_cap
        c_pct = (tot_ret_c / total_ret * 100.0) if abs(total_ret) > 1e-12 else None
        direction = "positive" if tot_ret_c > 0.0 else ("negative" if tot_ret_c < 0.0 else "neutral")
        contributions.append({
            "symbol": s,
            "weight": resolved_w[s],
            "asset_cumulative_return": round(asset_cum, 8),
            "arithmetic_weighted_contribution": round(arith_contrib[s], 8),
            "weighted_return_contribution": round(tot_ret_c, 8),
            "contribution_pct": round(c_pct, 4) if c_pct is not None else None,
            "direction": direction,
        })

    # Exposure & concentration (research-level metrics, NOT enforceable risk limits)
    gross_exp = sum(abs(w) for w in resolved_w.values())
    net_exp = sum(resolved_w.values())
    largest_abs = max(abs(w) for w in resolved_w.values())
    norm_for_hhi = [abs(w) / gross_exp for w in resolved_w.values()] if gross_exp > 0.0 else []
    hhi = round(sum(w * w for w in norm_for_hhi), 6) if norm_for_hhi else 0.0
    eff_pos = round(1.0 / hhi, 4) if hhi > 0.0 else None

    # Task 4.1 temporal block bootstrap integration
    effective_block_len = bootstrap_block_length
    if (
        isinstance(bootstrap_block_length, int)
        and not isinstance(bootstrap_block_length, bool)
        and bootstrap_block_length >= 1
        and len(port_returns) < p4_boot.MIN_SAMPLES["portfolio_return"]
    ):
        effective_block_len = min(bootstrap_block_length, len(port_returns))
    temp_rob = p4_boot.analyze_temporal_bootstrap(
        port_returns,
        series_kind="portfolio_return",
        method=bootstrap_method,
        block_length=effective_block_len,
        n_boot=bootstrap_n_boot,
        seed=bootstrap_seed,
        convention="compounded",
    )
    temp_rob["note"] = "Research estimate only; not a guarantee of future performance."

    return {
        "schema_version": SCHEMA_VERSION,
        "contract": "marcus_phase4_portfolio_research",
        "mode": "SIMULATED_PORTFOLIO_RESEARCH",
        "status": "OK",
        "reason": None,
        "symbols": symbols,
        "sample_size": n_obs,
        "alignment": alignment_info,
        "weights": {"values": resolved_w, "mode": weighting_mode, "normalized": was_normalized},
        "initial_capital": init_cap,
        "final_equity": round(eq, 4),
        "portfolio_returns": [round(r, 8) for r in port_returns],
        "equity_curve": equity_curve,
        "total_return": round(total_ret, 8),
        "annualized_return": ann_ret,
        "period_volatility": round(period_vol, 8),
        "volatility": ann_vol,
        "sharpe_ratio": sharpe,
        "max_drawdown": round(max_dd, 8),
        "drawdown_detail": {
            "max_drawdown": round(max_dd, 8),
            "peak_date": max_dd_peak_date,
            "trough_date": trough_date,
            "max_duration_bars": max_dd_dur,
        },
        "positive_period_pct": pos_pct,
        "return_distribution": {
            "min": round(sorted_rets[0], 8),
            "p5": round(p4_boot.percentile(sorted_rets, 0.05), 8),
            "median": round(p4_boot.percentile(sorted_rets, 0.50), 8),
            "mean": round(mean_r, 8),
            "p95": round(p4_boot.percentile(sorted_rets, 0.95), 8),
            "max": round(sorted_rets[-1], 8),
        },
        "symbol_contributions": contributions,
        "exposures": {
            "gross_exposure": round(gross_exp, 6),
            "net_exposure": round(net_exp, 6),
            "largest_abs_weight": round(largest_abs, 6),
        },
        "concentration": {
            "hhi": hhi,
            "effective_positions": eff_pos,
            "weights": resolved_w,
        },
        "correlation_matrix": _compute_correlation_matrix(symbols, aligned_returns),
        "temporal_robustness": temp_rob,
        "limitations": limitations,
    }
