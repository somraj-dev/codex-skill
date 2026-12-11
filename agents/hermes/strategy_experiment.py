#!/usr/bin/env python3
"""Reproducible Strategy Experiment Runner for MARCUS Phase 9.2.

Python 3.8+ standard-library only.
Executes actual `trader-backtest/backtest.py`, `phase3_validation.py`, and
`phase4_regime.py` engines with explicit IS/OOS split and cost/slippage models.
"""

import hashlib
import json
import os
import sys
import uuid
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, os.path.join(ROOT, "trader-backtest")):
    if p not in sys.path:
        sys.path.insert(0, p)

import backtest as bt_mod  # noqa: E402
import phase3_validation as p3_val  # noqa: E402
import phase4_regime as p4_reg  # noqa: E402
from strategy_evaluation import evaluate_strategy_candidate  # noqa: E402

UTC = timezone.utc


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _normalize_bars_for_backtest(bars):
    out = []
    for b in (bars or []):
        nb = dict(b)
        ts = nb.get("timestamp_local") or nb.get("timestamp") or nb.get("timestamp_utc") or _utc_iso()
        nb.setdefault("timestamp_local", ts)
        nb.setdefault("timestamp_utc", nb.get("timestamp_utc") or ts)
        out.append(nb)
    return out


def run_strategy_experiment(
    symbol,
    market,
    bars,
    strategy_name,
    params=None,
    assumptions=None,
    train_ratio=0.7,
):
    """Run IS + OOS backtest + walk-forward + regime classification on real bars."""
    exp_id = "EXP-{0}".format(uuid.uuid4().hex[:8].upper())
    bars = _normalize_bars_for_backtest(bars)
    if not bars or len(bars) < 40:
        return {
            "ok": False,
            "experiment_id": exp_id,
            "symbol": symbol,
            "strategy": strategy_name,
            "status": "REJECTED",
            "error": "Insufficient bars ({0} < 40 required for IS/OOS split)".format(len(bars or [])),
            "created_at": _utc_iso(),
        }

    split_idx = max(20, int(len(bars) * float(train_ratio)))
    if len(bars) - split_idx < 15:
        split_idx = len(bars) - 15
    is_bars = bars[:split_idx]
    oos_bars = bars[split_idx:]

    cost_model = dict(assumptions or {"commission_per_trade": 1.0, "slippage_bps": 5.0})
    p = dict(params or {})

    regime_res = p4_reg.analyze_regime(bars, symbol=symbol, trend_window=min(20, len(bars) // 3), slow_window=min(20, len(bars) // 3), vol_window=min(20, len(bars) // 3))
    is_bt = bt_mod.run_backtest_on_bars(is_bars, symbol, market, "1d", strategy=strategy_name, params=p, assumptions=cost_model)
    oos_bt = bt_mod.run_backtest_on_bars(oos_bars, symbol, market, "1d", strategy=strategy_name, params=p, assumptions=cost_model)

    wf_res = None
    if len(bars) >= 60:
        try:
            wf_res = p3_val.run_walkforward({"strategy": strategy_name, "params": p}, bars, params=p, train_bars=30, test_bars=15)
        except Exception as exc:
            wf_res = {"verdict": "INSUFFICIENT_DATA", "error": str(exc)}

    eval_res = evaluate_strategy_candidate(is_bt, oos_bt, walkforward_res=wf_res, bars=oos_bars)
    ds_hash = hashlib.sha256(json.dumps(bars, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]

    return {
        "ok": True,
        "experiment_id": exp_id,
        "symbol": symbol,
        "market": market,
        "strategy": strategy_name,
        "strategy_version": "1.0.0",
        "engine_version": "trader-backtest",
        "dataset_identity": {
            "hash": ds_hash,
            "start": bars[0].get("timestamp_local"),
            "end": bars[-1].get("timestamp_local"),
            "bars_total": len(bars),
        },
        "params": p,
        "assumptions": cost_model,
        "bars_total": len(bars),
        "is_bars": len(is_bars),
        "oos_bars": len(oos_bars),
        "regime": regime_res.get("current_regime"),
        "status": eval_res["status"],
        "evaluation": eval_res,
        "created_at": _utc_iso(),
    }
