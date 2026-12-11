#!/usr/bin/env python3
"""Portfolio Risk Research Engine for Marcus Phase 4 (Task 4.4).

Python 3.8+ standard-library only (no NumPy/pandas/SciPy).
Provides research-level portfolio drawdown, exposure, concentration, and
scenario/stress analytics, with optional integration to Task 4.1-4.3 modules.

Strictly a quantitative research module: never executes trades, authorizes
orders, modifies risk limits, or bypasses trader-risk/check.py.
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import phase4_bootstrap as p4_boot  # noqa: E402
import phase4_portfolio_research as p4_pr  # noqa: E402

SCHEMA_VERSION = "4.0.0"

VALID_WEIGHT_KINDS = ("target_weights", "actual_holdings")
VALID_MISSING_SHOCK_POLICIES = ("reject", "partial_coverage")


def _is_finite_num(val):
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return False
    return math.isfinite(float(val))


def _validate_weights_dict(weights):
    if not isinstance(weights, dict) or len(weights) == 0:
        raise ValueError("weights must be a non-empty dict mapping symbol -> weight")
    cleaned = {}
    for raw_k, val in weights.items():
        if not isinstance(raw_k, str) or not raw_k.strip():
            raise ValueError("Invalid symbol identifier in weights: {0!r}".format(raw_k))
        sym = raw_k.strip().upper()
        if sym in cleaned:
            raise ValueError("Duplicate normalized symbol in weights: {0}".format(sym))
        if not _is_finite_num(val):
            raise ValueError("Invalid or non-finite weight for {0}: {1!r}".format(sym, val))
        cleaned[sym] = float(val)
    return cleaned


def _parse_equity_input(equity_curve, dates=None):
    if not isinstance(equity_curve, (list, tuple)) or len(equity_curve) == 0:
        raise ValueError("equity_curve must be a non-empty list")

    equities = []
    parsed_dates = []
    is_dict_mode = isinstance(equity_curve[0], dict)

    if is_dict_mode:
        if dates is not None:
            raise ValueError("Do not pass separate dates when equity_curve contains dicts")
        seen = set()
        prev_d = None
        for idx, item in enumerate(equity_curve):
            if not isinstance(item, dict) or "equity" not in item:
                raise ValueError("equity_curve[{0}] must be a dict with 'equity'".format(idx))
            val = item["equity"]
            if not _is_finite_num(val) or float(val) <= 0.0:
                raise ValueError("Equity at index {0} must be positive and finite (got {1!r})".format(idx, val))
            d_val = item.get("date")
            if d_val is not None:
                d_str = str(d_val).strip()
                if not d_str:
                    raise ValueError("Empty date at equity_curve[{0}]".format(idx))
                if d_str in seen:
                    raise ValueError("Duplicate date '{0}' in equity_curve".format(d_str))
                if prev_d is not None and d_str < prev_d:
                    raise ValueError("Unsorted dates in equity_curve: '{0}' < '{1}'".format(d_str, prev_d))
                seen.add(d_str)
                prev_d = d_str
                parsed_dates.append(d_str)
            else:
                parsed_dates.append(None)
            equities.append(float(val))
    else:
        for idx, val in enumerate(equity_curve):
            if not _is_finite_num(val) or float(val) <= 0.0:
                raise ValueError("Equity at index {0} must be positive and finite (got {1!r})".format(idx, val))
            equities.append(float(val))
        if dates is not None:
            if not isinstance(dates, (list, tuple)) or len(dates) != len(equities):
                raise ValueError("dates length must match equity_curve length")
            seen = set()
            prev_d = None
            for idx, d_val in enumerate(dates):
                d_str = str(d_val).strip()
                if not d_str:
                    raise ValueError("Empty date at index {0}".format(idx))
                if d_str in seen:
                    raise ValueError("Duplicate date '{0}'".format(d_str))
                if prev_d is not None and d_str < prev_d:
                    raise ValueError("Unsorted dates: '{0}' < '{1}'".format(d_str, prev_d))
                seen.add(d_str)
                prev_d = d_str
                parsed_dates.append(d_str)
        else:
            parsed_dates = [None] * len(equities)

    return equities, parsed_dates


def analyze_portfolio_drawdown(equity_curve, dates=None, min_observations=2):
    """Analyze portfolio drawdown episodes, durations, and recovery status."""
    if isinstance(min_observations, bool) or not isinstance(min_observations, int) or min_observations < 2:
        raise ValueError("min_observations must be an integer >= 2")

    equities, parsed_dates = _parse_equity_input(equity_curve, dates=dates)
    n_obs = len(equities)
    assumptions = {
        "method": "expanding_running_peak",
        "formula": "drawdown[t] = (running_peak[t] - equity[t]) / running_peak[t]",
        "require_positive_equity": True,
    }
    limitations = [
        "Drawdown metrics depend on the supplied observation frequency and sample window.",
        "Research metric only; does not trigger automated stop-outs or risk-limit changes.",
    ]

    if n_obs < min_observations:
        return {
            "schema_version": SCHEMA_VERSION,
            "contract": "marcus_phase4_risk_drawdown",
            "mode": "RESEARCH_ONLY",
            "status": "INSUFFICIENT_EVIDENCE",
            "reason": "insufficient_equity_observations ({0} < {1})".format(n_obs, min_observations),
            "sample_size": n_obs,
            "required_observations": min_observations,
            "assumptions": assumptions,
            "limitations": limitations,
            "max_drawdown": None,
            "max_drawdown_pct": None,
            "current_drawdown": None,
            "is_underwater": None,
            "recovery_status": None,
            "episodes": [],
        }

    running_peaks = []
    drawdown_series = []
    peak = equities[0]
    peak_idx = 0
    max_dd = 0.0
    max_dd_peak_idx = 0
    max_dd_trough_idx = 0

    episodes = []
    active_ep = None
    longest_uw = 0

    for t, eq in enumerate(equities):
        if eq >= peak:
            if active_ep is not None:
                active_ep["recovery_index"] = t
                active_ep["recovery_date"] = parsed_dates[t]
                active_ep["recovery_duration_bars"] = t - active_ep["trough_index"]
                active_ep["underwater_duration_bars"] = t - active_ep["peak_index"]
                active_ep["recovered"] = True
                if active_ep["underwater_duration_bars"] > longest_uw:
                    longest_uw = active_ep["underwater_duration_bars"]
                episodes.append(active_ep)
                active_ep = None
            peak = eq
            peak_idx = t
        else:
            dd = (peak - eq) / peak
            if active_ep is None:
                active_ep = {
                    "peak_index": peak_idx,
                    "peak_date": parsed_dates[peak_idx],
                    "trough_index": t,
                    "trough_date": parsed_dates[t],
                    "recovery_index": None,
                    "recovery_date": None,
                    "max_drawdown": dd,
                    "drawdown_duration_bars": t - peak_idx,
                    "recovery_duration_bars": None,
                    "underwater_duration_bars": t - peak_idx,
                    "recovered": False,
                }
            else:
                active_ep["underwater_duration_bars"] = t - active_ep["peak_index"]
                if dd > active_ep["max_drawdown"]:
                    active_ep["max_drawdown"] = dd
                    active_ep["trough_index"] = t
                    active_ep["trough_date"] = parsed_dates[t]
                    active_ep["drawdown_duration_bars"] = t - active_ep["peak_index"]

        dd_t = (peak - eq) / peak if peak > 0.0 else 0.0
        running_peaks.append(round(peak, 6))
        drawdown_series.append(round(dd_t, 8))
        if dd_t > max_dd:
            max_dd = dd_t
            max_dd_peak_idx = peak_idx
            max_dd_trough_idx = t

    if active_ep is not None:
        if active_ep["underwater_duration_bars"] > longest_uw:
            longest_uw = active_ep["underwater_duration_bars"]
        episodes.append(active_ep)

    formatted_eps = []
    for ep in episodes:
        formatted_eps.append({
            **ep,
            "max_drawdown": round(ep["max_drawdown"], 8),
        })

    curr_dd = drawdown_series[-1]
    is_uw = curr_dd > 0.0
    if is_uw:
        rec_status = "ACTIVE_UNRECOVERED"
    elif max_dd > 0.0:
        rec_status = "RECOVERED"
    else:
        rec_status = "NEW_HIGH"

    dd_durations = [ep["drawdown_duration_bars"] for ep in formatted_eps]
    rec_durations = [ep["recovery_duration_bars"] for ep in formatted_eps if ep["recovery_duration_bars"] is not None]

    return {
        "schema_version": SCHEMA_VERSION,
        "contract": "marcus_phase4_risk_drawdown",
        "mode": "RESEARCH_ONLY",
        "status": "OK",
        "reason": None,
        "sample_size": n_obs,
        "start_date": parsed_dates[0],
        "end_date": parsed_dates[-1],
        "assumptions": assumptions,
        "limitations": limitations,
        "equity_series": [round(e, 6) for e in equities],
        "running_peak_series": running_peaks,
        "drawdown_series": drawdown_series,
        "max_drawdown": round(max_dd, 8),
        "max_drawdown_pct": round(max_dd * 100.0, 6),
        "max_drawdown_peak_index": max_dd_peak_idx,
        "max_drawdown_trough_index": max_dd_trough_idx,
        "max_drawdown_peak_date": parsed_dates[max_dd_peak_idx],
        "max_drawdown_trough_date": parsed_dates[max_dd_trough_idx],
        "current_drawdown": curr_dd,
        "current_drawdown_pct": round(curr_dd * 100.0, 6),
        "is_underwater": is_uw,
        "recovery_status": rec_status,
        "longest_underwater_bars": longest_uw,
        "max_drawdown_duration_bars": max(dd_durations) if dd_durations else 0,
        "max_recovery_duration_bars": max(rec_durations) if rec_durations else None,
        "episodes": formatted_eps,
    }


def analyze_portfolio_exposure(weights, weight_kind="target_weights", exposure_history=None):
    """Analyze gross, net, long, short, and largest individual portfolio exposures."""
    if weight_kind not in VALID_WEIGHT_KINDS:
        raise ValueError("weight_kind must be one of {0}".format(VALID_WEIGHT_KINDS))

    cleaned = _validate_weights_dict(weights)
    gross = sum(abs(w) for w in cleaned.values())
    net = sum(cleaned.values())
    long_exp = sum(max(w, 0.0) for w in cleaned.values())
    short_exp = sum(abs(min(w, 0.0)) for w in cleaned.values())

    largest_sym = max(cleaned.keys(), key=lambda s: abs(cleaned[s]))
    long_cnt = sum(1 for w in cleaned.values() if w > 0.0)
    short_cnt = sum(1 for w in cleaned.values() if w < 0.0)
    zero_cnt = sum(1 for w in cleaned.values() if w == 0.0)

    changes = None
    if exposure_history is not None:
        if not isinstance(exposure_history, (list, tuple)):
            raise ValueError("exposure_history must be a list of {'date', 'weights'} dicts")
        changes = []
        prev_w = None
        prev_gross = None
        prev_net = None
        prev_d = None
        seen_d = set()
        for idx, snap in enumerate(exposure_history):
            if not isinstance(snap, dict) or "date" not in snap or "weights" not in snap:
                raise ValueError("exposure_history[{0}] must have 'date' and 'weights'".format(idx))
            d_str = str(snap["date"]).strip()
            if not d_str or d_str in seen_d or (prev_d is not None and d_str < prev_d):
                raise ValueError("Invalid, duplicate, or unsorted date '{0}' in exposure_history".format(d_str))
            seen_d.add(d_str)
            prev_d = d_str
            w_t = _validate_weights_dict(snap["weights"])
            g_t = sum(abs(v) for v in w_t.values())
            n_t = sum(w_t.values())
            if prev_w is None:
                delta_g = None
                delta_n = None
                turnover = None
            else:
                all_syms = set(prev_w.keys()) | set(w_t.keys())
                turnover = round(sum(abs(w_t.get(s, 0.0) - prev_w.get(s, 0.0)) for s in all_syms), 6)
                delta_g = round(g_t - prev_gross, 6)
                delta_n = round(n_t - prev_net, 6)
            changes.append({
                "date": d_str,
                "gross_exposure": round(g_t, 6),
                "net_exposure": round(n_t, 6),
                "delta_gross": delta_g,
                "delta_net": delta_n,
                "turnover_l1": turnover,
            })
            prev_w = w_t
            prev_gross = g_t
            prev_net = n_t

    return {
        "schema_version": SCHEMA_VERSION,
        "contract": "marcus_phase4_risk_exposure",
        "mode": "RESEARCH_ONLY",
        "status": "OK",
        "weight_kind": weight_kind,
        "symbol_count": len(cleaned),
        "per_symbol_weights": dict(cleaned),
        "gross_exposure": round(gross, 6),
        "net_exposure": round(net, 6),
        "long_exposure": round(long_exp, 6),
        "short_exposure": round(short_exp, 6),
        "absolute_exposure": round(gross, 6),
        "long_short_balance": round(long_exp - short_exp, 6),
        "largest_individual_exposure": {
            "symbol": largest_sym,
            "weight": cleaned[largest_sym],
            "abs_weight": round(abs(cleaned[largest_sym]), 6),
        },
        "exposure_distribution": {
            "long_count": long_cnt,
            "short_count": short_cnt,
            "zero_count": zero_cnt,
            "long_pct_of_gross": round(long_exp / gross * 100.0, 4) if gross > 0.0 else None,
            "short_pct_of_gross": round(short_exp / gross * 100.0, 4) if gross > 0.0 else None,
        },
        "exposure_changes": changes,
        "limitations": [
            "Does not infer leverage, margin, or borrowed capital unless explicitly supplied.",
            "Research-level exposure summary only; not an enforceable risk limit.",
        ],
    }


def _side_concentration(side_weights):
    tot = sum(side_weights.values())
    if tot <= 0.0:
        return None
    shares = {s: w / tot for s, w in side_weights.items()}
    hhi = sum(sh * sh for sh in shares.values())
    return {
        "hhi": round(hhi, 6),
        "effective_holdings": round(1.0 / hhi, 4) if hhi > 0.0 else None,
        "shares": {s: round(sh, 6) for s, sh in shares.items()},
    }


def analyze_portfolio_concentration(weights, categories=None):
    """Analyze portfolio HHI, effective holdings, top-K, and optional category concentration."""
    cleaned = _validate_weights_dict(weights)
    gross = sum(abs(w) for w in cleaned.values())
    limitations = [
        "Normalized using absolute exposure shares (abs(weight_i) / gross_exposure).",
        "Category concentration is computed only when caller explicitly provides categories.",
    ]

    if gross <= 0.0:
        return {
            "schema_version": SCHEMA_VERSION,
            "contract": "marcus_phase4_risk_concentration",
            "mode": "RESEARCH_ONLY",
            "status": "ZERO_EXPOSURE",
            "reason": "zero_gross_exposure",
            "normalization_method": "absolute_exposure_shares",
            "hhi": None,
            "effective_holdings": None,
            "largest_holding_concentration": None,
            "top_3_concentration": None,
            "top_5_concentration": None,
            "top_10_concentration": None,
            "long_concentration": None,
            "short_concentration": None,
            "weight_distribution": [],
            "category_concentration": None,
            "limitations": limitations,
        }

    abs_shares = {s: abs(w) / gross for s, w in cleaned.items()}
    sorted_items = sorted(abs_shares.items(), key=lambda kv: (-kv[1], kv[0]))
    hhi = sum(sh * sh for _, sh in sorted_items)
    eff_holdings = 1.0 / hhi if hhi > 0.0 else None

    long_side = {s: w for s, w in cleaned.items() if w > 0.0}
    short_side = {s: abs(w) for s, w in cleaned.items() if w < 0.0}

    cat_conc = None
    if categories is not None:
        if not isinstance(categories, dict):
            raise ValueError("categories must be a dict mapping symbol -> category name")
        norm_cats = {str(k).strip().upper(): str(v).strip() for k, v in categories.items() if str(k).strip()}
        cat_totals = {}
        missing_cats = []
        for s, sh in abs_shares.items():
            if s in norm_cats and norm_cats[s]:
                cat = norm_cats[s]
                cat_totals[cat] = cat_totals.get(cat, 0.0) + sh
            else:
                missing_cats.append(s)
        cat_conc = {
            "by_category": {k: round(v, 6) for k, v in sorted(cat_totals.items())},
            "missing_categories": sorted(missing_cats),
        }

    return {
        "schema_version": SCHEMA_VERSION,
        "contract": "marcus_phase4_risk_concentration",
        "mode": "RESEARCH_ONLY",
        "status": "OK",
        "reason": None,
        "normalization_method": "absolute_exposure_shares",
        "hhi": round(hhi, 6),
        "effective_holdings": round(eff_holdings, 4) if eff_holdings is not None else None,
        "largest_holding_concentration": round(sorted_items[0][1], 6),
        "top_3_concentration": round(sum(v for _, v in sorted_items[:3]), 6) if len(sorted_items) >= 3 else None,
        "top_5_concentration": round(sum(v for _, v in sorted_items[:5]), 6) if len(sorted_items) >= 5 else None,
        "top_10_concentration": round(sum(v for _, v in sorted_items[:10]), 6) if len(sorted_items) >= 10 else None,
        "long_concentration": _side_concentration(long_side) if short_side else None,
        "short_concentration": _side_concentration(short_side) if short_side else None,
        "weight_distribution": [
            {"symbol": s, "weight": cleaned[s], "abs_share": round(sh, 6)}
            for s, sh in sorted_items
        ],
        "category_concentration": cat_conc,
        "limitations": limitations,
    }


def analyze_portfolio_scenarios(
    weights,
    scenarios,
    missing_shock_policy="reject",
    historical_returns=None,
):
    """Evaluate deterministic user-supplied and optional historical stress scenarios."""
    if missing_shock_policy not in VALID_MISSING_SHOCK_POLICIES:
        raise ValueError("missing_shock_policy must be one of {0}".format(VALID_MISSING_SHOCK_POLICIES))
    if not isinstance(scenarios, (list, tuple)) or len(scenarios) == 0:
        raise ValueError("scenarios must be a non-empty list of scenario dicts")

    cleaned_w = _validate_weights_dict(weights)
    port_syms = sorted(cleaned_w.keys())

    results = []
    for idx, sc in enumerate(scenarios):
        if not isinstance(sc, dict) or not isinstance(sc.get("name"), str) or not sc["name"].strip():
            raise ValueError("Scenario at index {0} must have a non-empty string 'name'".format(idx))
        raw_shocks = sc.get("shocks")
        if not isinstance(raw_shocks, dict):
            raise ValueError("Scenario '{0}' must have a 'shocks' dict".format(sc["name"]))

        shocks = {}
        for rk, rv in raw_shocks.items():
            if not isinstance(rk, str) or not rk.strip():
                raise ValueError("Invalid symbol in scenario '{0}'".format(sc["name"]))
            sym = rk.strip().upper()
            if not _is_finite_num(rv) or float(rv) <= -1.0:
                raise ValueError("Invalid shock for {0} in scenario '{1}': {2!r}".format(sym, sc["name"], rv))
            shocks[sym] = float(rv)

        missing = [s for s in port_syms if s not in shocks]
        extra = sorted(s for s in shocks.keys() if s not in cleaned_w)
        covered = [s for s in port_syms if s in shocks]
        coverage_ratio = len(covered) / float(len(port_syms))

        if missing and missing_shock_policy == "reject":
            results.append({
                "name": sc["name"].strip(),
                "description": sc.get("description"),
                "status": "INCOMPLETE_COVERAGE",
                "missing_shock_policy": missing_shock_policy,
                "coverage_ratio": round(coverage_ratio, 6),
                "missing_symbols": missing,
                "extra_symbols": extra,
                "portfolio_return": None,
                "per_symbol_contributions": {},
                "largest_positive_contributor": None,
                "largest_negative_contributor": None,
                "scenario_loss": None,
                "scenario_gain": None,
            })
            continue

        contribs = {s: cleaned_w[s] * shocks[s] for s in covered}
        port_ret = sum(contribs.values()) if covered else None
        pos_c = [(s, v) for s, v in contribs.items() if v > 0.0]
        neg_c = [(s, v) for s, v in contribs.items() if v < 0.0]
        best_pos = max(pos_c, key=lambda kv: (kv[1], kv[0])) if pos_c else None
        worst_neg = min(neg_c, key=lambda kv: (kv[1], kv[0])) if neg_c else None

        results.append({
            "name": sc["name"].strip(),
            "description": sc.get("description"),
            "status": "PARTIAL_COVERAGE" if missing else "OK",
            "missing_shock_policy": missing_shock_policy,
            "coverage_ratio": round(coverage_ratio, 6),
            "missing_symbols": missing,
            "extra_symbols": extra,
            "portfolio_return": round(port_ret, 8) if port_ret is not None else None,
            "per_symbol_contributions": {s: round(v, 8) for s, v in contribs.items()},
            "largest_positive_contributor": {"symbol": best_pos[0], "contribution": round(best_pos[1], 8)} if best_pos else None,
            "largest_negative_contributor": {"symbol": worst_neg[0], "contribution": round(worst_neg[1], 8)} if worst_neg else None,
            "scenario_loss": round(min(0.0, port_ret), 8) if port_ret is not None else None,
            "scenario_gain": round(max(0.0, port_ret), 8) if port_ret is not None else None,
        })

    hist_stress = None
    if historical_returns is not None:
        hist_res = p4_pr.run_portfolio_research(
            historical_returns,
            weights=cleaned_w,
            weighting_mode="explicit",
            allow_short=any(w < 0.0 for w in cleaned_w.values()),
            allow_leverage=sum(abs(w) for w in cleaned_w.values()) > 1.0 + 1e-6 or abs(sum(cleaned_w.values()) - 1.0) > 1e-6,
        )
        if hist_res["status"] == "OK" and hist_res["equity_curve"]:
            ec = hist_res["equity_curve"]
            worst_bar = min(ec, key=lambda row: (row["return"], row["date"]))
            best_bar = max(ec, key=lambda row: (row["return"], row["date"]))
            hist_stress = {
                "status": "OK",
                "sample_size": hist_res["sample_size"],
                "worst_period": {"date": worst_bar["date"], "return": worst_bar["return"]},
                "best_period": {"date": best_bar["date"], "return": best_bar["return"]},
                "max_drawdown": hist_res["max_drawdown"],
            }
        else:
            hist_stress = {"status": "INSUFFICIENT_EVIDENCE", "reason": hist_res.get("reason")}

    return {
        "schema_version": SCHEMA_VERSION,
        "contract": "marcus_phase4_risk_scenarios",
        "mode": "RESEARCH_ONLY",
        "status": "OK",
        "missing_shock_policy": missing_shock_policy,
        "scenario_count": len(results),
        "scenarios": results,
        "historical_stress": hist_stress,
        "limitations": [
            "Missing shocks are never silently replaced with 0.0.",
            "Deterministic scenarios do not represent all possible market risks or guarantee loss bounds.",
        ],
    }


def analyze_portfolio_risk(
    weights,
    equity_curve=None,
    asset_returns=None,
    scenarios=None,
    categories=None,
    weight_kind="target_weights",
    missing_shock_policy="reject",
    initial_capital=10000.0,
    periods_per_year=None,
    risk_free_rate=None,
    run_bootstrap=False,
    bootstrap_method="moving_block",
    bootstrap_block_length=5,
    bootstrap_n_boot=200,
    bootstrap_seed=42,
    regime_report=None,
):
    """Unified research-only portfolio risk report integrating drawdown, exposure, concentration, and scenarios."""
    cleaned_w = _validate_weights_dict(weights)
    exposure = analyze_portfolio_exposure(cleaned_w, weight_kind=weight_kind)
    concentration = analyze_portfolio_concentration(cleaned_w, categories=categories)

    port_research = None
    derived_equity = equity_curve
    if asset_returns is not None:
        has_short = any(w < 0.0 for w in cleaned_w.values())
        gross = sum(abs(w) for w in cleaned_w.values())
        net = sum(cleaned_w.values())
        has_lev = gross > 1.0 + 1e-6 or abs(net - 1.0) > 1e-6
        port_research = p4_pr.run_portfolio_research(
            asset_returns,
            weights=cleaned_w,
            weighting_mode="explicit",
            allow_short=has_short,
            allow_leverage=has_lev,
            initial_capital=initial_capital,
            periods_per_year=periods_per_year,
            risk_free_rate=risk_free_rate,
            bootstrap_method=bootstrap_method,
            bootstrap_block_length=bootstrap_block_length,
            bootstrap_n_boot=bootstrap_n_boot,
            bootstrap_seed=bootstrap_seed,
        )
        if derived_equity is None and port_research["status"] == "OK" and port_research["equity_curve"]:
            derived_equity = [
                {"date": row["date"], "equity": row["equity"]}
                for row in port_research["equity_curve"]
            ]

    drawdown = analyze_portfolio_drawdown(derived_equity) if derived_equity is not None else None
    scenario_res = (
        analyze_portfolio_scenarios(
            cleaned_w,
            scenarios,
            missing_shock_policy=missing_shock_policy,
            historical_returns=asset_returns,
        )
        if scenarios is not None
        else None
    )

    boot_res = None
    if run_bootstrap:
        if port_research is not None and port_research["status"] == "OK":
            boot_res = dict(port_research["temporal_robustness"])
            boot_res["source"] = "phase4_bootstrap_estimate"
        else:
            boot_res = {"status": "INSUFFICIENT_EVIDENCE", "source": "phase4_bootstrap_estimate", "reason": "no_return_series"}

    regime_summary = None
    if regime_report is not None:
        if not isinstance(regime_report, dict):
            raise ValueError("regime_report must be a dict when provided")
        attr = regime_report.get("portfolio_regime_analysis")
        if isinstance(attr, dict):
            regime_summary = {
                "status": attr.get("status"),
                "attribution_timing": attr.get("attribution_timing"),
                "by_regime": attr.get("by_regime"),
                "lagged_status": attr.get("lagged_status"),
                "lagged_attribution_timing": attr.get("lagged_attribution_timing"),
                "lagged_by_regime": attr.get("lagged_by_regime"),
            }

    return {
        "schema_version": SCHEMA_VERSION,
        "contract": "marcus_phase4_risk",
        "mode": "RESEARCH_ONLY",
        "status": "OK",
        "exposure": exposure,
        "concentration": concentration,
        "drawdown": drawdown,
        "scenarios": scenario_res,
        "portfolio_research_summary": (
            {
                "status": port_research["status"],
                "sample_size": port_research["sample_size"],
                "total_return": port_research["total_return"],
                "volatility": port_research["volatility"],
                "sharpe_ratio": port_research["sharpe_ratio"],
            }
            if port_research is not None
            else None
        ),
        "temporal_bootstrap_estimate": boot_res,
        "regime_attribution_summary": regime_summary,
        "limitations": [
            "Research-only portfolio risk analytics; never authorizes orders or replaces trader-risk/check.py.",
            "Bootstrap estimates (when enabled) are simulated resampling estimates, not empirical observations.",
        ],
    }
