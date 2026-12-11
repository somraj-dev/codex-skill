#!/usr/bin/env python3
"""Strategy Robustness Analyzer & Multi-Candidate Tournament (Marcus Phase 3).

Python 3.8+ standard-library only. Evaluates trade sufficiency, OOS
degradation, 2x slippage/cost stress, parameter sensitivity, trade-profit
concentration, and seeded bootstrap stability. Never ranks on raw return alone.
"""

import hashlib
import math
import os
import random
import sys
from datetime import datetime, timezone

UTC = timezone.utc
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import phase3_discovery as p3_disc  # noqa: E402
import phase3_memory as p3_mem  # noqa: E402
import phase3_validation as p3_val  # noqa: E402

ROBUSTNESS_VERDICTS = (
    "ROBUST",
    "CONDITIONALLY_ROBUST",
    "OVERFIT",
    "UNSTABLE",
    "INSUFFICIENT_EVIDENCE",
    "REJECTED",
)

DEFAULT_THRESHOLDS = {
    "min_trades": 2,
    "max_drawdown_pct": 25.0,
    "min_oos_sharpe": -0.25,
    "max_sharpe_degradation": 1.5,
    "max_top_trade_share": 0.85,
    "min_bootstrap_positive_pct": 40.0,
    # Conservative 2x slippage/spread stress floor and parameter-perturbation stability bounds
    "min_cost_2x_return_pct": -5.0,
    "min_perturb_sharpe": -0.5,
    "max_perturb_sharpe_drop": 2.0,
}


def _is_finite_num(val):
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return False
    return math.isfinite(float(val))


def _bootstrap_trades(trades, seed=42, n_boot=200):
    """Seeded bootstrap resampling of realized trade PnLs (estimated, not measured)."""
    pnls = [float(t.get("net_pnl", 0.0)) for t in (trades or [])]
    if len(pnls) < 2:
        return {"positive_pct": None, "p5_pnl": None, "median_pnl": None, "sample_trades": len(pnls)}
    rng = random.Random(int(seed))
    totals = []
    for _ in range(int(n_boot)):
        draw = [rng.choice(pnls) for _ in range(len(pnls))]
        totals.append(sum(draw))
    totals.sort()
    pos_pct = round(sum(1 for x in totals if x > 0) / float(len(totals)) * 100.0, 1)
    p5 = round(totals[max(0, int(0.05 * len(totals)))], 2)
    med = round(totals[len(totals) // 2], 2)
    return {"positive_pct": pos_pct, "p5_pnl": p5, "median_pnl": med, "sample_trades": len(pnls)}


def analyze_robustness(
    strategy_spec,
    bars,
    walkforward_doc=None,
    thresholds=None,
    seed=42,
    base_dir="trader",
    parent_id=None,
    params_override=None,
):
    """Perform multi-factor robustness analysis and assign structured verdict."""
    th = dict(DEFAULT_THRESHOLDS)
    if thresholds:
        th.update(thresholds)

    sid = strategy_spec["strategy_id"]
    eval_params = dict(strategy_spec.get("parameters") or {})
    if params_override is not None:
        if not isinstance(params_override, dict):
            raise ValueError("params_override must be a dict")
        eval_params.update(params_override)
    if strategy_spec.get("strategy_family") in p3_disc.SUPPORTED_FAMILIES:
        p3_disc.validate_strategy_params(strategy_spec["strategy_family"], eval_params)

    base_exp, _ = p3_val.run_experiment(
        strategy_spec, bars, params_override=eval_params, split_label="rob_base", base_dir=base_dir
    )
    m = base_exp.get("metrics") or {}
    trades = base_exp.get("trades") or []
    trade_count = int(m.get("trade_count", 0))

    # 2x slippage/spread stress test
    stress_assump = {"slippage_bps": 4.0, "spread_bps": 2.0}
    stress_exp, _ = p3_val.run_experiment(
        strategy_spec, bars, params_override=eval_params, assumptions_override=stress_assump,
        split_label="rob_cost2x", base_dir=base_dir,
    )
    stress_m = stress_exp.get("metrics") or {}

    # Parameter perturbation check
    pert_params = dict(eval_params)
    if "fast_period" in pert_params:
        pert_params["fast_period"] = max(2, int(pert_params["fast_period"]) + 1)
    elif "lookback" in pert_params:
        pert_params["lookback"] = max(3, int(pert_params["lookback"]) + 2)
    pert_exp, _ = p3_val.run_experiment(
        strategy_spec, bars, params_override=pert_params, split_label="rob_perturb", base_dir=base_dir
    )
    pert_m = pert_exp.get("metrics") or {}

    boot = _bootstrap_trades(trades, seed=seed)

    # Profit concentration check
    wins = [float(t.get("net_pnl", 0.0)) for t in trades if float(t.get("net_pnl", 0.0)) > 0]
    tot_win = sum(wins)
    top_share = round(max(wins) / tot_win, 3) if tot_win > 0 else 0.0

    oos_sum = (walkforward_doc or {}).get("oos_summary") or {}
    wf_status = (walkforward_doc or {}).get("status")
    oos_sharpe = oos_sum.get("avg_oos_sharpe")
    deg = oos_sum.get("avg_sharpe_degradation")

    base_sh = m.get("sharpe_ratio")
    base_ret = m.get("total_return_pct")
    base_dd = m.get("max_drawdown_pct")
    cost_2x_ret = stress_m.get("total_return_pct")
    pert_sh = pert_m.get("sharpe_ratio")

    reasons = []
    required_finite = {
        "base_sharpe": base_sh,
        "base_return_pct": base_ret,
        "base_drawdown_pct": base_dd,
        "cost_2x_return_pct": cost_2x_ret,
        "perturb_sharpe": pert_sh,
    }
    bad_metrics = [k for k, v in required_finite.items() if not _is_finite_num(v)]

    if len(bars) < 25 or trade_count < int(th["min_trades"]) or bad_metrics:
        verdict = "INSUFFICIENT_EVIDENCE"
        if bad_metrics:
            reasons.append("Missing or non-finite required metric(s): {0}".format(", ".join(bad_metrics)))
        else:
            reasons.append("Insufficient trades ({0} < {1}) or bars ({2})".format(trade_count, th["min_trades"], len(bars)))
    elif wf_status not in (None, "PASSED", "FAILED", "INSUFFICIENT_EVIDENCE"):
        verdict = "REJECTED"
        reasons.append("Unknown or invalid walk-forward status: {0}".format(wf_status))
    elif wf_status == "FAILED":
        if _is_finite_num(deg) and float(deg) > float(th["max_sharpe_degradation"]):
            verdict = "OVERFIT"
            reasons.append("Walk-forward FAILED with high Sharpe degradation ({0} > {1})".format(deg, th["max_sharpe_degradation"]))
        else:
            verdict = "REJECTED"
            reasons.append("Walk-forward validation FAILED")
    elif wf_status == "PASSED" and (not _is_finite_num(oos_sharpe)):
        verdict = "INSUFFICIENT_EVIDENCE"
        reasons.append("Walk-forward PASSED but OOS Sharpe is missing or non-finite")
    elif wf_status == "PASSED" and _is_finite_num(deg) and float(deg) > float(th["max_sharpe_degradation"]):
        verdict = "OVERFIT"
        reasons.append("High train-to-OOS Sharpe degradation ({0} > {1})".format(deg, th["max_sharpe_degradation"]))
    elif wf_status == "PASSED" and float(oos_sharpe) < float(th["min_oos_sharpe"]):
        verdict = "REJECTED"
        reasons.append("OOS Sharpe {0} < {1}".format(oos_sharpe, th["min_oos_sharpe"]))
    elif float(base_dd) > float(th["max_drawdown_pct"]):
        verdict = "REJECTED"
        reasons.append("Max drawdown {0}% > {1}%".format(base_dd, th["max_drawdown_pct"]))
    elif float(cost_2x_ret) < float(th["min_cost_2x_return_pct"]):
        verdict = "REJECTED"
        reasons.append("Failed 2x cost-stress gate ({0}% < {1}%)".format(cost_2x_ret, th["min_cost_2x_return_pct"]))
    elif float(pert_sh) < float(th["min_perturb_sharpe"]) or (float(base_sh) - float(pert_sh)) > float(th["max_perturb_sharpe_drop"]):
        verdict = "UNSTABLE"
        reasons.append("Parameter perturbation collapse (base_sharpe={0}, perturb_sharpe={1})".format(base_sh, pert_sh))
    elif not _is_finite_num(boot.get("positive_pct")):
        verdict = "INSUFFICIENT_EVIDENCE"
        reasons.append("Bootstrap positive rate unavailable")
    elif float(boot["positive_pct"]) < float(th["min_bootstrap_positive_pct"]):
        verdict = "UNSTABLE"
        reasons.append("Bootstrap positive rate {0}% < {1}%".format(boot["positive_pct"], th["min_bootstrap_positive_pct"]))
    elif wf_status in ("INSUFFICIENT_EVIDENCE", None):
        verdict = "CONDITIONALLY_ROBUST"
        reasons.append("Walk-forward OOS not available or insufficient bars")
    elif len(wins) >= 2 and top_share > float(th["max_top_trade_share"]):
        verdict = "CONDITIONALLY_ROBUST"
        reasons.append("Profit concentrated in single trade (top share {0})".format(top_share))
    else:
        verdict = "ROBUST"
        reasons.append("Passed drawdown, OOS, 2x cost-stress, perturbation, and bootstrap checks")

    rob_id = "ROB-" + hashlib.sha256("{0}|{1}|{2}".format(sid, base_exp["experiment_id"], verdict).encode("utf-8")).hexdigest()[:8].upper()
    doc = {
        "robustness_id": rob_id,
        "strategy_id": sid,
        "evaluated_parameters": eval_params,
        "verdict": verdict,
        "reasons": reasons,
        "thresholds": th,
        "measured_metrics": {
            "base_sharpe": m.get("sharpe_ratio"),
            "base_return_pct": m.get("total_return_pct"),
            "base_drawdown_pct": m.get("max_drawdown_pct"),
            "trade_count": trade_count,
            "cost_2x_return_pct": stress_m.get("total_return_pct"),
            "cost_2x_sharpe": stress_m.get("sharpe_ratio"),
            "perturb_sharpe": pert_m.get("sharpe_ratio"),
            "top_trade_profit_share": top_share,
            "oos_sharpe": oos_sharpe,
            "sharpe_degradation": deg,
        },
        "estimated_bootstrap": boot,
    }
    p3_mem.save_record("robustness", doc, base_dir=base_dir, idempotency_key=rob_id, provenance={"source": "phase3_robustness"})
    p3_mem.record_lineage_link(
        "robustness", rob_id, parent_ids=[parent_id or base_exp["experiment_id"]],
        metadata={"verdict": verdict, "strategy_id": sid},
        base_dir=base_dir,
    )
    if verdict in ("REJECTED", "OVERFIT", "UNSTABLE", "INSUFFICIENT_EVIDENCE"):
        p3_mem.save_record(
            "rejected",
            {"strategy_id": sid, "stage": "robustness", "verdict": verdict, "reasons": reasons},
            base_dir=base_dir,
            idempotency_key="REJ:{0}:{1}".format(sid, rob_id),
        )
    return doc


def run_tournament(candidates, base_dir="trader", parent_id=None):
    """Rank candidate strategies using OOS/risk-adjusted/robustness score (never raw return alone).

    `candidates` is a list of dicts: {strategy_spec, experiment, walkforward, robustness}.
    """
    ranked = []
    rejected = []

    for c in candidates:
        spec = c["strategy_spec"]
        exp = c.get("experiment") or {}
        wf = c.get("walkforward") or {}
        rob = c.get("robustness") or {}
        verdict = rob.get("verdict", "INSUFFICIENT_EVIDENCE") if isinstance(rob, dict) else "INSUFFICIENT_EVIDENCE"
        wf_status = wf.get("status") if isinstance(wf, dict) else None
        m = exp.get("metrics") or {}
        oos = wf.get("oos_summary") or {}
        rm = rob.get("measured_metrics") or {} if isinstance(rob, dict) else {}

        oos_sh = float(oos.get("avg_oos_sharpe", m.get("sharpe_ratio", 0.0)) or 0.0)
        oos_ret = float(oos.get("avg_oos_return_pct", m.get("total_return_pct", 0.0)) or 0.0)
        dd = float(oos.get("max_oos_drawdown_pct", m.get("max_drawdown_pct", 0.0)) or 0.0)
        cost_ret = float(rm.get("cost_2x_return_pct", 0.0) or 0.0)

        has_finite_rob = all(
            _is_finite_num(rm.get(k))
            for k in ("base_sharpe", "base_return_pct", "base_drawdown_pct", "cost_2x_return_pct", "perturb_sharpe")
        )
        has_wf_evidence = bool(wf.get("windows")) and int(oos.get("total_oos_trades", 0) or 0) >= 1 if isinstance(wf, dict) else False
        # Strict DEF-004 gate: ONLY ROBUST + PASSED walk-forward with OOS trades + complete finite robustness metrics are eligible.
        eligible = bool(verdict == "ROBUST" and wf_status == "PASSED" and has_wf_evidence and has_finite_rob)
        verdict_bonus = 1.0 if eligible else -10.0
        composite = round(
            (0.45 * oos_sh) + (0.02 * oos_ret) - (0.04 * dd) + (0.01 * cost_ret) + verdict_bonus,
            4,
        )

        if eligible:
            expl = "Eligible (ROBUST, walk-forward PASSED)"
        elif verdict == "CONDITIONALLY_ROBUST":
            expl = "Ineligible (CONDITIONALLY_ROBUST: walk-forward {0})".format(wf_status or "MISSING")
        else:
            expl = "Disqualified ({0}, wf={1}): {2}".format(verdict, wf_status or "MISSING", "; ".join(rob.get("reasons") or []) if isinstance(rob, dict) else "malformed robustness")

        entry = {
            "strategy_id": spec["strategy_id"],
            "version": spec.get("version"),
            "family": spec.get("strategy_family"),
            "symbols": spec.get("symbols"),
            "verdict": verdict,
            "walkforward_status": wf_status,
            "eligible": eligible,
            "composite_score": composite,
            "oos_sharpe": oos_sh,
            "total_return_pct": m.get("total_return_pct"),
            "max_drawdown_pct": dd,
            "trade_count": m.get("trade_count", 0),
            "explanation": expl,
        }
        if eligible:
            ranked.append(entry)
        else:
            rejected.append(entry)

    ranked.sort(key=lambda r: (r["composite_score"], r["oos_sharpe"]), reverse=True)
    rejected.sort(key=lambda r: r["composite_score"], reverse=True)

    winner = ranked[0] if ranked else None
    trn_seed = "|".join([c["strategy_spec"]["strategy_id"] for c in candidates]) or "empty"
    trn_id = "TRN-" + hashlib.sha256(trn_seed.encode("utf-8")).hexdigest()[:8].upper()
    doc = {
        "tournament_id": trn_id,
        "candidates_count": len(candidates),
        "qualified_count": len(ranked),
        "rejected_count": len(rejected),
        "winner": winner,
        "rankings": ranked,
        "rejected": rejected,
    }
    p3_mem.save_record("tournaments", doc, base_dir=base_dir, idempotency_key=trn_id, provenance={"source": "phase3_tournament"})
    p3_mem.record_lineage_link(
        "tournament", trn_id, parent_ids=[parent_id] if parent_id else [c["strategy_spec"]["strategy_id"] for c in candidates],
        metadata={"winner": winner["strategy_id"] if winner else None, "qualified": len(ranked)},
        base_dir=base_dir,
    )
    return doc
