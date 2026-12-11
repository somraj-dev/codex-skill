#!/usr/bin/env python3
"""Autonomous Strategy Discovery & Strategy Generation Engine (Marcus Phase 3).

Python 3.8+ standard-library only. Reuses trader-data, trader-regime,
trader-quant, and trader-backtest interfaces without duplicating them.
"""

import hashlib
import json
import math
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
):
    if sub not in sys.path:
        sys.path.insert(0, sub)

import phase3_memory as p3_mem  # noqa: E402
import data as data_mod  # noqa: E402
import quant as quant_mod  # noqa: E402
import regime as regime_mod  # noqa: E402

SUPPORTED_FAMILIES = {
    "trend_following": {
        "engine_strategy": "sma_cross",
        "default_params": {"fast_period": 10, "slow_period": 30, "stop_loss_pct": 2.0, "take_profit_pct": 4.0},
        "param_bounds": {"fast_period": [5, 8, 10, 12], "slow_period": [20, 25, 30, 40], "stop_loss_pct": [1.5, 2.0, 3.0]},
        "entry_logic": "Fast SMA(fast_period) crosses above Slow SMA(slow_period) on bar close -> enter at next bar open.",
        "exit_logic": "Fast SMA < Slow SMA, or intrabar stop_loss_pct / take_profit_pct.",
        "dependencies": ["trader-data", "trader-backtest", "trader-regime"],
    },
    "momentum_breakout": {
        "engine_strategy": "momentum_breakout",
        "default_params": {"lookback": 15, "exit_lookback": 7, "stop_loss_pct": 2.0, "take_profit_pct": 4.0},
        "param_bounds": {"lookback": [10, 15, 20], "exit_lookback": [5, 7, 10], "stop_loss_pct": [1.5, 2.0, 3.0]},
        "entry_logic": "Close breaks above prior lookback-bar high -> enter at next bar open.",
        "exit_logic": "Close breaks below prior exit_lookback-bar low, or intrabar stop_loss_pct / take_profit_pct.",
        "dependencies": ["trader-data", "trader-backtest", "trader-quant"],
    },
    "mean_reversion": {
        "engine_strategy": "mean_reversion_zscore",
        "default_params": {"lookback": 20, "entry_z": -1.5, "exit_z": 0.0, "stop_loss_pct": 2.0, "take_profit_pct": 4.0},
        "param_bounds": {"lookback": [15, 20, 25], "entry_z": [-2.0, -1.5, -1.2], "exit_z": [0.0, 0.25]},
        "entry_logic": "Rolling z-score(lookback) <= entry_z on bar close -> enter at next bar open.",
        "exit_logic": "Rolling z-score >= exit_z, or intrabar stop_loss_pct / take_profit_pct.",
        "dependencies": ["trader-data", "trader-backtest", "trader-quant"],
    },
}


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def list_strategy_families():
    return dict(SUPPORTED_FAMILIES)


def discover_hypotheses(
    symbols,
    market="us",
    interval="1d",
    range_str="1y",
    offline_path=None,
    min_bars=30,
    require_fresh=False,
    objective_id=None,
    base_dir="trader",
):
    """Inspect market data, regimes, and quant signals to generate testable hypotheses."""
    hypotheses = []
    deferred = []
    series_by_symbol = {}

    for raw_sym in symbols:
        try:
            series = data_mod.fetch_series(
                raw_sym,
                market=market,
                interval=interval,
                range_str=range_str,
                adjusted=True,
                offline_path=offline_path,
                use_cache=not bool(offline_path),
            )
            sym = series["symbol"]
            bars = series.get("bars") or []
            qual = series.get("quality") or {}

            if len(bars) < int(min_bars):
                hid = "HYP-" + hashlib.sha256("{0}|{1}|insufficient".format(sym, interval).encode("utf-8")).hexdigest()[:8].upper()
                hyp = {
                    "hypothesis_id": hid,
                    "market": series["market"],
                    "symbols": [sym],
                    "timeframe": interval,
                    "market_regime": "UNKNOWN",
                    "strategy_category": "NONE",
                    "entry_conditions": "N/A",
                    "exit_conditions": "N/A",
                    "expected_behavior": "Deferred due to insufficient historical bars.",
                    "supporting_evidence": [],
                    "data_requirements": {"min_bars": min_bars, "actual_bars": len(bars), "provider": series["provider"]},
                    "invalidation_conditions": ["bars < {0}".format(min_bars)],
                    "research_status": "REJECTED",
                    "rejection_reason": "insufficient_bars ({0} < {1})".format(len(bars), min_bars),
                    "objective_id": objective_id,
                }
                p3_mem.save_record("hypotheses", hyp, base_dir=base_dir, idempotency_key=hid, provenance={"source": series["provider"]})
                deferred.append(hyp)
                continue

            if require_fresh and not qual.get("is_fresh", False):
                hid = "HYP-" + hashlib.sha256("{0}|{1}|stale".format(sym, interval).encode("utf-8")).hexdigest()[:8].upper()
                hyp = {
                    "hypothesis_id": hid,
                    "market": series["market"],
                    "symbols": [sym],
                    "timeframe": interval,
                    "market_regime": "UNKNOWN",
                    "strategy_category": "NONE",
                    "entry_conditions": "N/A",
                    "exit_conditions": "N/A",
                    "expected_behavior": "Deferred due to stale market data.",
                    "supporting_evidence": list(qual.get("warnings") or []),
                    "data_requirements": {"min_bars": min_bars, "actual_bars": len(bars), "is_fresh": False},
                    "invalidation_conditions": ["stale_data"],
                    "research_status": "DEFERRED",
                    "rejection_reason": "stale_data",
                    "objective_id": objective_id,
                }
                p3_mem.save_record("hypotheses", hyp, base_dir=base_dir, idempotency_key=hid, provenance={"source": series["provider"]})
                deferred.append(hyp)
                continue

            reg = regime_mod.classify_regime(series)
            qsig = quant_mod.analyze_single(series, lookback=min(20, max(5, len(bars) // 3)))

            # Choose candidate strategy families grounded in observed regime & quant metrics
            candidates = []
            if reg["trend_regime"] == "TRENDING_UP" or qsig["direction"] == "MOMENTUM_LONG":
                candidates.append(("trend_following", "Uptrend / positive momentum favors trend-following SMA crossover."))
                candidates.append(("momentum_breakout", "Positive trend regime supports breakout continuation."))
            else:
                candidates.append(("mean_reversion", "Ranging or non-uptrend regime favors z-score mean reversion."))
                candidates.append(("momentum_breakout", "Secondary breakout test for regime transition capture."))

            series_by_symbol[sym] = series
            as_of = bars[-1]["timestamp_local"]

            for cat, expected in candidates:
                fam = SUPPORTED_FAMILIES[cat]
                seed = "{0}|{1}|{2}|{3}|{4}".format(sym, market, interval, cat, as_of[:10])
                hid = "HYP-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8].upper()
                hyp = {
                    "hypothesis_id": hid,
                    "market": series["market"],
                    "symbols": [sym],
                    "timeframe": interval,
                    "market_regime": "{0}/{1}".format(reg["trend_regime"], reg["vol_regime"]),
                    "strategy_category": cat,
                    "entry_conditions": fam["entry_logic"],
                    "exit_conditions": fam["exit_logic"],
                    "expected_behavior": expected,
                    "supporting_evidence": [
                        "Quant direction={0}, score={1}".format(qsig["direction"], qsig["score"]),
                        "Regime trend={0}, vol={1}, ER={2}".format(reg["trend_regime"], reg["vol_regime"], reg.get("efficiency_ratio")),
                        "Bars={0}, provider={1}, data_class={2}".format(len(bars), series["provider"], series["data_class"]),
                    ],
                    "data_requirements": {"min_bars": min_bars, "actual_bars": len(bars), "interval": interval, "warnings": list(qual.get("warnings") or [])},
                    "invalidation_conditions": [
                        "Out-of-sample Sharpe < 0.0",
                        "Max drawdown > 25.0%",
                        "Insufficient OOS trade count (< 2)",
                    ],
                    "research_status": "READY",
                    "objective_id": objective_id,
                    "as_of": as_of,
                }
                p3_mem.save_record(
                    "hypotheses", hyp, base_dir=base_dir, idempotency_key=hid,
                    provenance={"source": "phase3_discovery", "provider": series["provider"]},
                )
                if objective_id:
                    p3_mem.record_lineage_link("hypothesis", hid, parent_ids=[objective_id], metadata={"symbol": sym, "category": cat}, base_dir=base_dir)
                hypotheses.append(hyp)
        except Exception as exc:
            hid = "HYP-" + hashlib.sha256("{0}|error|{1}".format(raw_sym, str(exc)).encode("utf-8")).hexdigest()[:8].upper()
            hyp = {
                "hypothesis_id": hid,
                "market": market,
                "symbols": [raw_sym],
                "timeframe": interval,
                "market_regime": "UNKNOWN",
                "strategy_category": "NONE",
                "entry_conditions": "N/A",
                "exit_conditions": "N/A",
                "expected_behavior": "Rejected due to data retrieval error.",
                "supporting_evidence": [],
                "data_requirements": {"min_bars": min_bars, "actual_bars": 0},
                "invalidation_conditions": ["data_unavailable"],
                "research_status": "REJECTED",
                "rejection_reason": str(exc),
                "objective_id": objective_id,
            }
            p3_mem.save_record("hypotheses", hyp, base_dir=base_dir, idempotency_key=hid, provenance={"source": "phase3_discovery"})
            deferred.append(hyp)

    return {"hypotheses": hypotheses, "deferred": deferred, "series_by_symbol": series_by_symbol}


def _require_int(params, key, min_val, max_val):
    val = params.get(key)
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError("Parameter '{0}' must be an int (got {1!r})".format(key, val))
    if val < min_val or val > max_val:
        raise ValueError("Parameter '{0}'={1} out of range [{2}, {3}]".format(key, val, min_val, max_val))
    return val


def _require_finite_num(params, key, min_val, max_val):
    val = params.get(key)
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
        raise ValueError("Parameter '{0}' must be a finite number (got {1!r})".format(key, val))
    fval = float(val)
    if fval < min_val or fval > max_val:
        raise ValueError("Parameter '{0}'={1} out of range [{2}, {3}]".format(key, fval, min_val, max_val))
    return fval


def validate_strategy_params(strategy_family, params, params_override=None):
    """Strictly validate strategy parameters per family before any persistence."""
    if strategy_family not in SUPPORTED_FAMILIES:
        raise ValueError("Unsupported strategy family: {0}".format(strategy_family))
    if params_override is not None and not isinstance(params_override, dict):
        raise ValueError("params_override must be a dict (got {0})".format(type(params_override).__name__))

    allowed_by_family = {
        "trend_following": {"fast_period", "slow_period", "stop_loss_pct", "take_profit_pct"},
        "momentum_breakout": {"lookback", "exit_lookback", "stop_loss_pct", "take_profit_pct"},
        "mean_reversion": {"lookback", "entry_z", "exit_z", "stop_loss_pct", "take_profit_pct"},
    }
    allowed = allowed_by_family[strategy_family]
    unknown = sorted(set(params.keys()) - allowed)
    if unknown:
        raise ValueError("Unknown parameter(s) for {0}: {1}".format(strategy_family, ", ".join(unknown)))

    _require_finite_num(params, "stop_loss_pct", 0.1, 50.0)
    _require_finite_num(params, "take_profit_pct", 0.1, 200.0)

    if strategy_family == "trend_following":
        fast_p = _require_int(params, "fast_period", 2, 100)
        slow_p = _require_int(params, "slow_period", 3, 250)
        if fast_p >= slow_p:
            raise ValueError("trend_following requires fast_period < slow_period ({0} >= {1})".format(fast_p, slow_p))
    elif strategy_family == "momentum_breakout":
        _require_int(params, "lookback", 2, 200)
        _require_int(params, "exit_lookback", 2, 200)
    elif strategy_family == "mean_reversion":
        _require_int(params, "lookback", 2, 200)
        ez = _require_finite_num(params, "entry_z", -5.0, -0.01)
        xz = _require_finite_num(params, "exit_z", -2.0, 5.0)
        if ez >= xz:
            raise ValueError("mean_reversion requires entry_z < exit_z ({0} >= {1})".format(ez, xz))
    return True


def generate_strategy(
    hypothesis,
    params_override=None,
    base_dir="trader",
    provenance_source="phase3_strategy_generator",
):
    """Deterministically generate a versioned strategy spec from a READY hypothesis."""
    if hypothesis.get("research_status") != "READY":
        raise ValueError("Cannot generate strategy from non-READY hypothesis ({0})".format(hypothesis.get("research_status")))

    cat = hypothesis.get("strategy_category")
    if cat not in SUPPORTED_FAMILIES:
        raise ValueError("Unsupported strategy family: {0}".format(cat))

    if params_override is not None and not isinstance(params_override, dict):
        raise ValueError("params_override must be a dict (got {0})".format(type(params_override).__name__))

    fam = SUPPORTED_FAMILIES[cat]
    params = dict(fam["default_params"])
    if params_override:
        params.update(params_override)

    validate_strategy_params(cat, params, params_override=params_override)

    syms = list(hypothesis.get("symbols") or [])
    sym_key = ",".join(syms)
    existing = p3_mem.load_records("strategies", base_dir=base_dir)["records"]
    same_family = [
        s for s in existing
        if s.get("strategy_family") == cat and s.get("symbols") == syms and s.get("timeframe") == hypothesis.get("timeframe")
    ]
    # Idempotency check if exact same hypothesis + params already generated
    param_sig = hashlib.sha256(json.dumps(params, sort_keys=True).encode("utf-8")).hexdigest()[:8]
    idem_key = "STR:{0}:{1}:{2}:{3}".format(cat, sym_key, hypothesis.get("hypothesis_id"), param_sig)
    for s in same_family:
        if s.get("idempotency_key") == idem_key:
            return s, False

    ver_patch = len(same_family) + 1
    version = "1.0.{0}".format(ver_patch)
    sid_seed = "{0}|{1}|{2}|{3}".format(cat, sym_key, version, param_sig)
    strategy_id = "STR-" + hashlib.sha256(sid_seed.encode("utf-8")).hexdigest()[:8].upper()

    spec = {
        "strategy_id": strategy_id,
        "version": version,
        "hypothesis_id": hypothesis["hypothesis_id"],
        "market": hypothesis["market"],
        "symbols": syms,
        "timeframe": hypothesis["timeframe"],
        "strategy_family": cat,
        "engine_strategy": fam["engine_strategy"],
        "entry_logic": fam["entry_logic"],
        "exit_logic": fam["exit_logic"],
        "position_sizing_logic": "Fixed fractional 95% equity cap with 5% volume participation limit (backtest) and trader-budget max_loss_per_trade_usd (paper).",
        "stop_loss_risk_assumptions": {
            "stop_loss_pct": params.get("stop_loss_pct", 2.0),
            "take_profit_pct": params.get("take_profit_pct", 4.0),
            "require_stop": True,
        },
        "parameters": params,
        "param_bounds": fam["param_bounds"],
        "dependencies": list(fam["dependencies"]),
        "data_requirements": dict(hypothesis.get("data_requirements") or {}),
        "description": "{0} ({1}) on {2} [{3}] v{4}".format(cat, fam["engine_strategy"], sym_key, hypothesis["timeframe"], version),
        "source_spec": {
            "engine": "trader-backtest/backtest.py",
            "strategy_key": fam["engine_strategy"],
            "params": params,
        },
        "created_at": _utc_iso(),
    }

    saved = p3_mem.save_record(
        "strategies",
        spec,
        base_dir=base_dir,
        idempotency_key=idem_key,
        provenance={"source": provenance_source, "hypothesis_id": hypothesis["hypothesis_id"]},
    )
    p3_mem.record_lineage_link(
        "strategy",
        strategy_id,
        parent_ids=[hypothesis["hypothesis_id"]],
        metadata={"version": version, "family": cat, "symbols": syms},
        base_dir=base_dir,
    )
    return saved["record"], saved["created"]


def inspect_strategy(strategy_id, base_dir="trader"):
    matches = p3_mem.find_by_id("strategies", "strategy_id", strategy_id, base_dir=base_dir)
    return matches[-1] if matches else None


def compare_strategies(strategy_ids, base_dir="trader"):
    """Compare stored strategies alongside their latest experiments & robustness."""
    exps = p3_mem.load_records("experiments", base_dir=base_dir)["records"]
    robs = p3_mem.load_records("robustness", base_dir=base_dir)["records"]
    rows = []
    for sid in strategy_ids:
        st = inspect_strategy(sid, base_dir=base_dir)
        if not st:
            continue
        s_exps = [e for e in exps if e.get("strategy_id") == sid]
        s_robs = [r for r in robs if r.get("strategy_id") == sid]
        latest_exp = s_exps[-1] if s_exps else {}
        latest_rob = s_robs[-1] if s_robs else {}
        m = latest_exp.get("metrics") or {}
        rows.append({
            "strategy_id": sid,
            "version": st.get("version"),
            "family": st.get("strategy_family"),
            "symbols": st.get("symbols"),
            "sharpe_ratio": m.get("sharpe_ratio"),
            "total_return_pct": m.get("total_return_pct"),
            "max_drawdown_pct": m.get("max_drawdown_pct"),
            "trade_count": m.get("trade_count"),
            "robustness_verdict": latest_rob.get("verdict", "NOT_EVALUATED"),
        })
    return rows
