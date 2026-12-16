#!/usr/bin/env python3
"""MARCUS Phase 10 Stage 4 — Reproducible Strategy Experiment Runner.

Python 3.8+ standard-library only.
Executes actual `trader-backtest/backtest.py`, `phase3_validation.py`, and
`phase4_regime.py` engines with Stage 1 cancellation, Stage 2 validation &
dataset identity, Stage 3 event context, and robustness sensitivity checks.
"""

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
from market_data_validation import compute_dataset_identity, validate_ohlcv_dataset  # noqa: E402
from strategy_evaluation import (  # noqa: E402
    evaluate_strategy_candidate,
    run_execution_sensitivity,
    run_parameter_sensitivity,
)
from strategy_registry import compute_config_identity  # noqa: E402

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
    strategy_id=None,
    strategy_version="1.0.0",
    provider="experiment_input",
    freshness="HISTORICAL",
    related_event_ids=None,
    idempotency_key=None,
    task_id=None,
    base_dir="trader",
    run_sensitivity=True,
):
    """Run IS + OOS backtest + walk-forward + regime + robustness on validated bars."""
    exp_id = "EXP-{0}".format(uuid.uuid4().hex[:8].upper())
    created_at = _utc_iso()

    if task_id:
        from task_lifecycle import PersistentTaskRegistry
        if PersistentTaskRegistry(base_dir=base_dir).is_cancel_requested(task_id):
            return {
                "ok": False,
                "experiment_id": exp_id,
                "strategy_id": strategy_id,
                "symbol": symbol,
                "strategy": strategy_name,
                "status": "CANCELLED",
                "lifecycle_state": "CANCELLED",
                "error": "Experiment cancelled by Stage 1 task lifecycle",
                "created_at": created_at,
            }

    val_res = validate_ohlcv_dataset(bars, symbol, interval="1d")
    if val_res.get("validation_status") in ("INVALID", "INSUFFICIENT_DATA"):
        return {
            "ok": False,
            "experiment_id": exp_id,
            "strategy_id": strategy_id,
            "symbol": symbol,
            "strategy": strategy_name,
            "status": "REJECTED",
            "lifecycle_state": "FAILED",
            "error": "Dataset rejected by validation ({0}): {1}".format(val_res.get("validation_status"), val_res.get("errors")),
            "validation_status": val_res.get("validation_status"),
            "created_at": created_at,
        }

    bars = _normalize_bars_for_backtest(val_res["clean_bars"])
    if not bars or len(bars) < 40:
        return {
            "ok": False,
            "experiment_id": exp_id,
            "strategy_id": strategy_id,
            "symbol": symbol,
            "strategy": strategy_name,
            "status": "REJECTED",
            "lifecycle_state": "FAILED",
            "error": "Insufficient bars ({0} < 40 required for IS/OOS split)".format(len(bars or [])),
            "created_at": created_at,
        }

    split_idx = max(20, int(len(bars) * float(train_ratio)))
    if len(bars) - split_idx < 15:
        split_idx = len(bars) - 15
    is_bars = bars[:split_idx]
    oos_bars = bars[split_idx:]

    cost_model = dict(assumptions or {"commission_per_trade": 1.0, "slippage_bps": 5.0})
    p = dict(params or {})
    started_at = _utc_iso()

    regime_res = p4_reg.analyze_regime(
        bars, symbol=symbol,
        trend_window=min(20, len(bars) // 3),
        slow_window=min(20, len(bars) // 3),
        vol_window=min(20, len(bars) // 3),
    )
    is_bt = bt_mod.run_backtest_on_bars(is_bars, symbol, market, "1d", strategy=strategy_name, params=p, assumptions=cost_model)
    oos_bt = bt_mod.run_backtest_on_bars(oos_bars, symbol, market, "1d", strategy=strategy_name, params=p, assumptions=cost_model)

    wf_res = None
    if len(bars) >= 60:
        try:
            wf_res = p3_val.run_walkforward({"strategy": strategy_name, "params": p}, bars, params=p, train_bars=30, test_bars=15)
        except Exception as exc:
            wf_res = {"verdict": "INSUFFICIENT_DATA", "error": str(exc)}

    eval_res = evaluate_strategy_candidate(is_bt, oos_bt, walkforward_res=wf_res, bars=oos_bars)
    param_sens = run_parameter_sensitivity(bt_mod.run_backtest_on_bars, oos_bars, symbol, market, strategy_name, p, cost_model) if run_sensitivity else None
    exec_sens = run_execution_sensitivity(bt_mod.run_backtest_on_bars, oos_bars, symbol, market, strategy_name, p, cost_model) if run_sensitivity else None

    ds_id = compute_dataset_identity(bars, provider=provider, symbol=symbol, exchange=market.upper(), timeframe="1d")
    cfg_id = compute_config_identity(strategy_name, p, symbol, "1d")

    return {
        "ok": True,
        "experiment_id": exp_id,
        "idempotency_key": idempotency_key,
        "strategy_id": strategy_id,
        "strategy_version": str(strategy_version),
        "config_identity": cfg_id,
        "symbol": symbol,
        "market": market,
        "strategy": strategy_name,
        "engine_version": "trader-backtest",
        "provider": provider,
        "freshness": freshness,
        "validation_status": val_res.get("validation_status"),
        "related_event_ids": list(related_event_ids or []),
        "dataset_identity": {
            "dataset_id": ds_id["dataset_id"],
            "hash": ds_id["sha256"][:16],
            "sha256": ds_id["sha256"],
            "schema_version": ds_id["schema_version"],
            "validation_version": ds_id["validation_version"],
            "normalization_version": ds_id["normalization_version"],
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
        "lifecycle_state": "COMPLETED",
        "status": eval_res["status"],
        "evaluation": eval_res,
        "robustness": {
            "parameter_sensitivity": param_sens,
            "execution_sensitivity": exec_sens,
        },
        "created_at": created_at,
        "started_at": started_at,
        "completed_at": _utc_iso(),
    }
