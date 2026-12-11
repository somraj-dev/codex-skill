#!/usr/bin/env python3
"""Autonomous Backtesting, Parameter Optimization & Walk-Forward Validation (Phase 3).

Python 3.8+ standard-library only. Integrates directly with trader-backtest/backtest.py
with strict chronological splits (no look-ahead or test-set leakage), bounded
search budgets, and reproducible experiment records.
"""

import hashlib
import itertools
import json
import os
import random
import sys
from datetime import datetime, timezone

UTC = timezone.utc
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))

for sub in (HERE, os.path.join(ROOT, "trader-backtest")):
    if sub not in sys.path:
        sys.path.insert(0, sub)

import backtest as bt_mod  # noqa: E402
import phase3_memory as p3_mem  # noqa: E402

DEFAULT_ASSUMPTIONS = {
    "initial_capital": 10000.0,
    "slippage_bps": 2.0,
    "spread_bps": 1.0,
    "commission_per_share": 0.005,
    "min_commission": 1.0,
}


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _dataset_hash(bars):
    if not bars:
        return "empty"
    sig = "{0}|{1}|{2}".format(len(bars), bars[0].get("timestamp_local"), bars[-1].get("timestamp_local"))
    return hashlib.sha256(sig.encode("utf-8")).hexdigest()[:10]


def _enrich_metrics(bt_res, bars, assump):
    m = dict(bt_res.get("metrics") or {})
    trades = bt_res.get("trades") or []
    init_cap = float(assump.get("initial_capital", 10000.0))
    n_bars = max(1, len(bars))
    ann_f = bt_mod._annualization_factor(bt_res.get("interval", "1d"))
    tot_ret = float(m.get("total_return_pct", 0.0)) / 100.0
    years = n_bars / ann_f
    if years > 0 and (1.0 + tot_ret) > 0:
        ann_ret = ((1.0 + tot_ret) ** (1.0 / years) - 1.0) * 100.0
    else:
        ann_ret = 0.0

    pnls = [float(t.get("net_pnl", 0.0)) for t in trades]
    expectancy = round(sum(pnls) / len(pnls), 2) if pnls else 0.0

    bar_idx = {b.get("timestamp_local"): idx for idx, b in enumerate(bars)}
    hold_bars = []
    traded_notional = 0.0
    for t in trades:
        i0 = bar_idx.get(t.get("entry_time"))
        i1 = bar_idx.get(t.get("exit_time"))
        if i0 is not None and i1 is not None and i1 >= i0:
            hold_bars.append(max(1, i1 - i0))
        traded_notional += float(t.get("qty", 0)) * (float(t.get("entry_price", 0)) + float(t.get("exit_price", 0)))

    avg_hold = round(sum(hold_bars) / len(hold_bars), 2) if hold_bars else 0.0
    exposure_pct = round(min(100.0, (sum(hold_bars) / float(n_bars)) * 100.0), 2) if hold_bars else 0.0
    turnover = round(traded_notional / init_cap, 3) if init_cap > 0 else 0.0

    m["annualized_return_pct"] = round(ann_ret, 2)
    m["expectancy"] = expectancy
    m["avg_holding_bars"] = avg_hold
    m["exposure_pct"] = exposure_pct
    m["turnover"] = turnover
    m["slippage_bps"] = float(assump.get("slippage_bps", 2.0))
    m["spread_bps"] = float(assump.get("spread_bps", 1.0))
    return m


def ascii_sparkline(values, width=32):
    """Render a compact ASCII sparkline for terminal equity/drawdown display."""
    if not values:
        return "N/A"
    blocks = " .:-=+*#%@"
    step = max(1, len(values) // width)
    sampled = [float(values[i]) for i in range(0, len(values), step)][:width]
    lo, hi = min(sampled), max(sampled)
    if hi <= lo:
        return blocks[4] * len(sampled)
    out = []
    for v in sampled:
        idx = int(((v - lo) / (hi - lo)) * (len(blocks) - 1))
        out.append(blocks[max(0, min(len(blocks) - 1, idx))])
    return "".join(out)


def run_experiment(
    strategy_spec,
    bars,
    params_override=None,
    assumptions_override=None,
    split_label="full",
    base_dir="trader",
    parent_id=None,
):
    """Execute a causal backtest experiment via trader-backtest and persist idempotently."""
    params = dict(strategy_spec.get("parameters") or {})
    if params_override:
        params.update(params_override)
    assump = dict(DEFAULT_ASSUMPTIONS)
    if assumptions_override:
        assump.update(assumptions_override)

    d_hash = _dataset_hash(bars)
    p_hash = hashlib.sha256(json.dumps(params, sort_keys=True).encode("utf-8")).hexdigest()[:8]
    a_hash = hashlib.sha256(json.dumps(assump, sort_keys=True).encode("utf-8")).hexdigest()[:6]
    idem = "EXP:{0}:{1}:{2}:{3}:{4}".format(
        strategy_spec["strategy_id"], split_label, d_hash, p_hash, a_hash
    )

    existing = p3_mem.load_records("experiments", base_dir=base_dir)["records"]
    for rec in existing:
        if rec.get("idempotency_key") == idem:
            return rec, False

    exp_id = "EXP-" + hashlib.sha256(idem.encode("utf-8")).hexdigest()[:8].upper()
    sym = (strategy_spec.get("symbols") or ["UNKNOWN"])[0]

    if len(bars) < 5:
        rec = {
            "experiment_id": exp_id,
            "strategy_id": strategy_spec["strategy_id"],
            "strategy_version": strategy_spec.get("version"),
            "symbol": sym,
            "market": strategy_spec.get("market", "us"),
            "interval": strategy_spec.get("timeframe", "1d"),
            "split_label": split_label,
            "execution_mode": "SIMULATED_BACKTEST",
            "status": "INSUFFICIENT_DATA",
            "parameters": params,
            "assumptions": assump,
            "metrics": {},
            "trades": [],
            "error": "Need at least 5 bars (got {0})".format(len(bars)),
        }
        p3_mem.save_record("experiments", rec, base_dir=base_dir, idempotency_key=idem, provenance={"source": "trader-backtest"})
        return rec, True

    bt = bt_mod.run_backtest_on_bars(
        bars,
        sym,
        strategy_spec.get("market", "us"),
        strategy_spec.get("timeframe", "1d"),
        strategy=strategy_spec["engine_strategy"],
        params=params,
        assumptions=assump,
    )
    metrics = _enrich_metrics(bt, bars, assump)
    status = "COMPLETED" if metrics.get("trade_count", 0) > 0 else "ZERO_TRADES"

    rec = {
        "experiment_id": exp_id,
        "strategy_id": strategy_spec["strategy_id"],
        "strategy_version": strategy_spec.get("version"),
        "symbol": sym,
        "market": strategy_spec.get("market", "us"),
        "interval": strategy_spec.get("timeframe", "1d"),
        "split_label": split_label,
        "dataset_hash": d_hash,
        "start_date": bars[0]["timestamp_local"][:10],
        "end_date": bars[-1]["timestamp_local"][:10],
        "execution_mode": "SIMULATED_BACKTEST",
        "status": status,
        "parameters": params,
        "assumptions": assump,
        "metrics": metrics,
        "trades": bt.get("trades") or [],
        "equity_sparkline": ascii_sparkline([assump["initial_capital"]] + [
            assump["initial_capital"] + sum(t["net_pnl"] for t in (bt.get("trades") or [])[:i + 1])
            for i in range(len(bt.get("trades") or []))
        ]),
    }
    p3_mem.save_record(
        "experiments", rec, base_dir=base_dir, idempotency_key=idem,
        provenance={"source": "trader-backtest/backtest.py", "dataset_hash": d_hash},
    )
    p3_mem.record_lineage_link(
        "experiment", exp_id, parent_ids=[parent_id or strategy_spec["strategy_id"]],
        metadata={"status": status, "sharpe": metrics.get("sharpe_ratio"), "split": split_label},
        base_dir=base_dir,
    )
    return rec, True


def _objective_score(metrics, n_params=2):
    """Risk-adjusted score that penalizes drawdown, low trade counts, and complexity."""
    trades = int(metrics.get("trade_count", 0))
    if trades < 1:
        return -999.0
    sharpe = float(metrics.get("sharpe_ratio", 0.0))
    dd = float(metrics.get("max_drawdown_pct", 0.0))
    trade_bonus = min(1.0, trades / 5.0)
    complexity_penalty = 0.05 * max(0, n_params - 2)
    return round((sharpe * trade_bonus) - (0.04 * dd) - complexity_penalty, 4)


def optimize_strategy(
    strategy_spec,
    bars,
    method="grid",
    max_evals=12,
    seed=42,
    train_ratio=0.7,
    base_dir="trader",
):
    """Bounded parameter optimization strictly on chronological train/val slice (no OOS leakage)."""
    if len(bars) < 25:
        return {
            "optimization_id": None,
            "strategy_id": strategy_spec["strategy_id"],
            "status": "INSUFFICIENT_EVIDENCE",
            "reason": "Need at least 25 bars for optimization (got {0})".format(len(bars)),
            "best_params": dict(strategy_spec.get("parameters") or {}),
            "candidates": [],
        }

    split_idx = max(20, int(len(bars) * float(train_ratio)))
    train_bars = bars[:split_idx]
    bounds = dict(strategy_spec.get("param_bounds") or {})
    keys = sorted(bounds.keys())
    if not keys:
        return {
            "optimization_id": None,
            "strategy_id": strategy_spec["strategy_id"],
            "status": "NO_PARAM_BOUNDS",
            "best_params": dict(strategy_spec.get("parameters") or {}),
            "candidates": [],
        }

    combos = [dict(zip(keys, vals)) for vals in itertools.product(*(bounds[k] for k in keys))]
    # Filter invalid SMA combinations (fast >= slow)
    combos = [
        c for c in combos
        if not ("fast_period" in c and "slow_period" in c and c["fast_period"] >= c["slow_period"])
    ]

    if method == "random" and len(combos) > int(max_evals):
        rng = random.Random(int(seed))
        combos = rng.sample(combos, int(max_evals))
    else:
        combos = combos[:int(max_evals)]

    base_params = dict(strategy_spec.get("parameters") or {})
    evaluated = []
    for c in combos:
        cand_params = dict(base_params)
        cand_params.update(c)
        exp, _ = run_experiment(
            strategy_spec, train_bars, params_override=cand_params,
            split_label="opt_train", base_dir=base_dir,
        )
        m = exp.get("metrics") or {}
        score = _objective_score(m, n_params=len(cand_params))
        evaluated.append({
            "experiment_id": exp["experiment_id"],
            "params": cand_params,
            "score": score,
            "sharpe_ratio": m.get("sharpe_ratio", 0.0),
            "total_return_pct": m.get("total_return_pct", 0.0),
            "max_drawdown_pct": m.get("max_drawdown_pct", 0.0),
            "trade_count": m.get("trade_count", 0),
            "status": exp["status"],
        })

    evaluated.sort(key=lambda r: (r["score"], r["sharpe_ratio"]), reverse=True)
    best = evaluated[0] if evaluated else {"params": base_params, "score": -999.0}

    opt_seed = "{0}|{1}|{2}|{3}".format(strategy_spec["strategy_id"], method, len(evaluated), _dataset_hash(train_bars))
    opt_id = "OPT-" + hashlib.sha256(opt_seed.encode("utf-8")).hexdigest()[:8].upper()

    opt_doc = {
        "optimization_id": opt_id,
        "strategy_id": strategy_spec["strategy_id"],
        "method": method,
        "max_evals": int(max_evals),
        "evaluated_count": len(evaluated),
        "train_bars": len(train_bars),
        "held_out_bars": len(bars) - len(train_bars),
        "status": "COMPLETED" if evaluated and best["score"] > -900 else "NO_VIABLE_CANDIDATE",
        "best_params": best["params"],
        "best_score": best["score"],
        "candidates": evaluated,
    }
    p3_mem.save_record(
        "optimizations", opt_doc, base_dir=base_dir, idempotency_key=opt_id,
        provenance={"source": "phase3_optimizer", "method": method},
    )
    p3_mem.record_lineage_link(
        "optimization", opt_id, parent_ids=[strategy_spec["strategy_id"]],
        metadata={"best_score": best["score"], "evaluated": len(evaluated)},
        base_dir=base_dir,
    )
    return opt_doc


def walk_forward_validate(
    strategy_spec,
    bars,
    n_windows=2,
    min_bars=45,
    params_override=None,
    base_dir="trader",
    parent_id=None,
):
    """Chronological Train -> Validation -> Out-of-Sample walk-forward validation."""
    if len(bars) < int(min_bars):
        wf_id = "WF-" + hashlib.sha256("{0}|insuff|{1}".format(strategy_spec["strategy_id"], len(bars)).encode("utf-8")).hexdigest()[:8].upper()
        doc = {
            "walkforward_id": wf_id,
            "strategy_id": strategy_spec["strategy_id"],
            "status": "INSUFFICIENT_EVIDENCE",
            "reason": "Dataset too small for walk-forward validation ({0} < {1} bars)".format(len(bars), min_bars),
            "windows": [],
            "oos_summary": {},
        }
        p3_mem.save_record("walkforward", doc, base_dir=base_dir, idempotency_key=wf_id, provenance={"source": "phase3_walkforward"})
        return doc

    n = len(bars)
    # Chronological 50% train, 25% validation, 25% out-of-sample test (with rolling/expanding windows)
    windows = []
    win_count = max(1, int(n_windows))
    oos_total = max(12, int(n * 0.25))
    step = max(6, oos_total // win_count)

    for w in range(win_count):
        oos_end = n - (win_count - 1 - w) * step
        oos_start = max(25, oos_end - step)
        val_start = max(18, oos_start - max(8, step))
        train_bars = bars[:val_start]
        val_bars = bars[val_start:oos_start]
        oos_bars = bars[oos_start:oos_end]
        if len(train_bars) < 15 or len(val_bars) < 5 or len(oos_bars) < 5:
            continue

        tr_exp, _ = run_experiment(strategy_spec, train_bars, params_override=params_override, split_label="wf_train_{0}".format(w + 1), base_dir=base_dir)
        va_exp, _ = run_experiment(strategy_spec, val_bars, params_override=params_override, split_label="wf_val_{0}".format(w + 1), base_dir=base_dir)
        oo_exp, _ = run_experiment(strategy_spec, oos_bars, params_override=params_override, split_label="wf_oos_{0}".format(w + 1), base_dir=base_dir)

        tr_sh = float((tr_exp.get("metrics") or {}).get("sharpe_ratio", 0.0))
        oo_sh = float((oo_exp.get("metrics") or {}).get("sharpe_ratio", 0.0))
        degradation = round(tr_sh - oo_sh, 3)

        windows.append({
            "window": w + 1,
            "train_range": "{0}..{1}".format(train_bars[0]["timestamp_local"][:10], train_bars[-1]["timestamp_local"][:10]),
            "val_range": "{0}..{1}".format(val_bars[0]["timestamp_local"][:10], val_bars[-1]["timestamp_local"][:10]),
            "oos_range": "{0}..{1}".format(oos_bars[0]["timestamp_local"][:10], oos_bars[-1]["timestamp_local"][:10]),
            "train_metrics": tr_exp.get("metrics") or {},
            "val_metrics": va_exp.get("metrics") or {},
            "oos_metrics": oo_exp.get("metrics") or {},
            "sharpe_degradation": degradation,
        })

    if not windows:
        status = "INSUFFICIENT_EVIDENCE"
        oos_summary = {}
    else:
        avg_oos_sharpe = round(sum(float(w["oos_metrics"].get("sharpe_ratio", 0.0)) for w in windows) / len(windows), 3)
        avg_oos_ret = round(sum(float(w["oos_metrics"].get("total_return_pct", 0.0)) for w in windows) / len(windows), 2)
        max_oos_dd = round(max(float(w["oos_metrics"].get("max_drawdown_pct", 0.0)) for w in windows), 2)
        total_oos_trades = sum(int(w["oos_metrics"].get("trade_count", 0)) for w in windows)
        avg_deg = round(sum(float(w["sharpe_degradation"]) for w in windows) / len(windows), 3)
        oos_summary = {
            "windows_evaluated": len(windows),
            "avg_oos_sharpe": avg_oos_sharpe,
            "avg_oos_return_pct": avg_oos_ret,
            "max_oos_drawdown_pct": max_oos_dd,
            "total_oos_trades": total_oos_trades,
            "avg_sharpe_degradation": avg_deg,
        }
        status = "PASSED" if (total_oos_trades >= 1 and avg_oos_sharpe >= -0.5 and max_oos_dd <= 25.0) else "FAILED"

    wf_seed = "{0}|{1}|{2}".format(strategy_spec["strategy_id"], _dataset_hash(bars), len(windows))
    wf_id = "WF-" + hashlib.sha256(wf_seed.encode("utf-8")).hexdigest()[:8].upper()
    doc = {
        "walkforward_id": wf_id,
        "strategy_id": strategy_spec["strategy_id"],
        "selected_params": params_override or dict(strategy_spec.get("parameters") or {}),
        "status": status,
        "windows": windows,
        "oos_summary": oos_summary,
    }
    p3_mem.save_record("walkforward", doc, base_dir=base_dir, idempotency_key=wf_id, provenance={"source": "phase3_walkforward"})
    p3_mem.record_lineage_link(
        "validation", wf_id, parent_ids=[parent_id or strategy_spec["strategy_id"]],
        metadata={"status": status, "oos_summary": oos_summary},
        base_dir=base_dir,
    )
    return doc
