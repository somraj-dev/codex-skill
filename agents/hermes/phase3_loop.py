#!/usr/bin/env python3
"""Autonomous Strategy Research, Optimization & Selection Loop (Marcus Phase 3).

Python 3.8+ standard-library only. Coordinates discovery, strategy generation,
bounded optimization, chronological walk-forward validation, robustness
analysis, tournament selection, and authoritative trader-risk gating.
Never enables live trading or bypasses risk checks.
"""

import hashlib
import json
import os
import sys
from datetime import datetime, timezone

UTC = timezone.utc
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))

for sub in (HERE, os.path.join(ROOT, "trader-budget"), os.path.join(ROOT, "trader-risk")):
    if sub not in sys.path:
        sys.path.insert(0, sub)

import bus  # noqa: E402
import phase3_discovery as p3_disc  # noqa: E402
import phase3_memory as p3_mem  # noqa: E402
import phase3_robustness as p3_rob  # noqa: E402
import phase3_validation as p3_val  # noqa: E402
import phase4_bootstrap as p4_boot  # noqa: E402
import phase4_regime as p4_reg  # noqa: E402
import phase4_risk as p4_risk  # noqa: E402
import runtime  # noqa: E402
import size as size_mod  # noqa: E402
import check as risk_mod  # noqa: E402


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_json(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def validate_paper_candidate(strategy_spec, walkforward_doc, robustness_doc, eval_params=None, base_dir="trader"):
    """Independent defense-in-depth gate before any paper candidate can be created."""
    if not isinstance(strategy_spec, dict) or not strategy_spec.get("strategy_id"):
        raise ValueError("Invalid or missing strategy_spec")
    sid = strategy_spec["strategy_id"]
    fam = strategy_spec.get("strategy_family")
    params_to_check = eval_params if eval_params is not None else strategy_spec.get("parameters")
    if not isinstance(params_to_check, dict):
        raise ValueError("Invalid evaluated parameters for {0}".format(sid))
    p3_disc.validate_strategy_params(fam, params_to_check)

    if not isinstance(walkforward_doc, dict) or walkforward_doc.get("status") != "PASSED":
        wf_st = walkforward_doc.get("status") if isinstance(walkforward_doc, dict) else "MISSING"
        raise ValueError("Walk-forward validation not PASSED for {0} (status={1})".format(sid, wf_st))
    oos_sum = walkforward_doc.get("oos_summary") or {}
    if not walkforward_doc.get("windows") or int(oos_sum.get("total_oos_trades", 0) or 0) < 1:
        raise ValueError("Incomplete walk-forward OOS evidence for {0}".format(sid))

    if not isinstance(robustness_doc, dict) or robustness_doc.get("verdict") != "ROBUST":
        rv = robustness_doc.get("verdict") if isinstance(robustness_doc, dict) else "MISSING"
        raise ValueError("Robustness verdict not ROBUST for {0} (verdict={1})".format(sid, rv))
    rm = robustness_doc.get("measured_metrics") or {}
    for k in ("base_sharpe", "base_return_pct", "base_drawdown_pct", "cost_2x_return_pct", "perturb_sharpe"):
        if not p3_rob._is_finite_num(rm.get(k)):
            raise ValueError("Missing or non-finite robustness metric '{0}' for {1}".format(k, sid))

    lin = p3_mem.trace_research_lineage(sid, base_dir=base_dir)
    if not lin.get("found"):
        raise ValueError("Missing research lineage for strategy {0}".format(sid))
    return True


def create_paper_candidate(
    strategy_spec,
    walkforward_doc,
    robustness_doc,
    tournament_doc,
    order_preview,
    risk_verdict,
    eval_params=None,
    base_dir="trader",
):
    """Validate all prerequisites independently, then persist a PAPER_CANDIDATE_ONLY record."""
    validate_paper_candidate(
        strategy_spec, walkforward_doc, robustness_doc, eval_params=eval_params, base_dir=base_dir
    )
    if risk_verdict != "APPROVED":
        raise ValueError("Risk verdict must be APPROVED (got {0})".format(risk_verdict))
    sid = strategy_spec["strategy_id"]
    cand_id = "CAND-" + sid.replace("STR-", "")
    params_used = dict(eval_params if eval_params is not None else strategy_spec.get("parameters") or {})
    paper_cand = {
        "candidate_id": cand_id,
        "strategy_id": sid,
        "version": strategy_spec["version"],
        "symbol": strategy_spec["symbols"][0],
        "tournament_id": tournament_doc["tournament_id"],
        "walkforward_id": walkforward_doc["walkforward_id"],
        "robustness_id": robustness_doc["robustness_id"],
        "robustness_verdict": robustness_doc["verdict"],
        "walkforward_status": walkforward_doc["status"],
        "evaluated_parameters": params_used,
        "risk_verdict": risk_verdict,
        "mode": "PAPER_CANDIDATE_ONLY",
        "scope": "single_symbol_ohlcv",
        "order_preview": order_preview,
    }
    saved = p3_mem.save_record(
        "candidates", paper_cand, base_dir=base_dir, idempotency_key=cand_id,
        provenance={"source": "phase3_loop", "risk_engine": "trader-risk/check.py"},
    )
    p3_mem.record_lineage_link(
        "paper_candidate", cand_id, parent_ids=[tournament_doc["tournament_id"]],
        metadata={"risk_verdict": risk_verdict, "strategy_id": sid, "evaluated_parameters": params_used},
        base_dir=base_dir,
    )
    return saved["record"]


def load_qualified_candidates(base_dir="trader"):
    """Load persisted candidates and re-verify ROBUST + PASSED WF + APPROVED risk on restore."""
    cands = p3_mem.load_records("candidates", base_dir=base_dir)["records"]
    robs = {r.get("robustness_id"): r for r in p3_mem.load_records("robustness", base_dir=base_dir)["records"]}
    wfs = {r.get("walkforward_id"): r for r in p3_mem.load_records("walkforward", base_dir=base_dir)["records"]}
    qualified = []
    for c in cands:
        if c.get("risk_verdict") != "APPROVED":
            continue
        rob = robs.get(c.get("robustness_id"))
        wf = wfs.get(c.get("walkforward_id"))
        if not rob or rob.get("verdict") != "ROBUST":
            continue
        if not wf or wf.get("status") != "PASSED":
            continue
        qualified.append(c)
    return qualified


def run_autonomous_research(
    objective_text,
    symbols,
    market="us",
    interval="1d",
    range_str="1y",
    offline_path=None,
    max_evals=8,
    min_bars=30,
    now_et_str=None,
    base_dir="trader",
    permissions_path="agents/hermes/permissions.yaml",
    session_id="MS-PHASE3",
):
    """Execute bounded end-to-end Phase 3 research loop with fail-closed risk gate."""
    runtime._assert_safe_policy(permissions_path)
    q_path = os.path.join(base_dir, "state", "tasks.json")
    obj_id = "OBJ3-" + hashlib.sha256("{0}|{1}|{2}".format(objective_text, ",".join(symbols), market).encode("utf-8")).hexdigest()[:8].upper()
    p3_mem.record_lineage_link("objective", obj_id, parent_ids=[], metadata={"objective": objective_text, "market": market}, base_dir=base_dir)

    t_disc, _ = bus.enqueue_task(
        q_path, "agent.research", args=[",".join(symbols), market],
        requester="supervisor_agent", assigned_to="research_agent",
        session_id=session_id, objective_id=obj_id,
        description="Phase 3 hypothesis discovery", permissions_path=permissions_path,
    )
    bus.claim_next_task(q_path, worker_id="research_agent", match_assignee=True)
    disc = p3_disc.discover_hypotheses(
        symbols, market=market, interval=interval, range_str=range_str,
        offline_path=offline_path, min_bars=min_bars, objective_id=obj_id, base_dir=base_dir,
    )
    hyps = disc["hypotheses"]
    series_map = disc["series_by_symbol"]

    if not hyps:
        bus.complete_task(q_path, t_disc["task_id"], "failed", 1, stderr_tail="No READY hypotheses generated")
        return {
            "ok": False,
            "objective_id": obj_id,
            "status": "NO_VIABLE_HYPOTHESIS",
            "hypotheses": [],
            "deferred": disc["deferred"],
            "tournament": None,
            "paper_candidate": None,
        }
    bus.complete_task(q_path, t_disc["task_id"], "succeeded", 0, stdout_tail="Generated {0} hypotheses".format(len(hyps)))

    candidates_eval = []
    for hyp in hyps:
        sym = hyp["symbols"][0]
        bars = (series_map.get(sym) or {}).get("bars") or []
        spec, _ = p3_disc.generate_strategy(hyp, base_dir=base_dir)
        opt = p3_val.optimize_strategy(spec, bars, method="grid", max_evals=max_evals, base_dir=base_dir)
        best_params = opt.get("best_params")
        if not isinstance(best_params, dict) or not best_params:
            p3_mem.save_record(
                "rejected",
                {"strategy_id": spec["strategy_id"], "stage": "optimization", "verdict": "REJECTED", "reason": "Missing or malformed best_params"},
                base_dir=base_dir,
            )
            continue
        p3_disc.validate_strategy_params(spec["strategy_family"], best_params)
        exp, _ = p3_val.run_experiment(spec, bars, params_override=best_params, split_label="full_best", base_dir=base_dir, parent_id=opt.get("optimization_id"))
        wf = p3_val.walk_forward_validate(spec, bars, params_override=best_params, base_dir=base_dir, parent_id=exp["experiment_id"])
        rob = p3_rob.analyze_robustness(spec, bars, walkforward_doc=wf, params_override=best_params, base_dir=base_dir, parent_id=wf["walkforward_id"])
        candidates_eval.append({
            "hypothesis": hyp,
            "strategy_spec": spec,
            "evaluated_parameters": dict(best_params),
            "optimization": opt,
            "experiment": exp,
            "walkforward": wf,
            "robustness": rob,
            "bars": bars,
        })

    trn = p3_rob.run_tournament(candidates_eval, base_dir=base_dir, parent_id=obj_id)
    winner = trn.get("winner")
    paper_cand = None
    risk_verdict = "NOT_EVALUATED"
    p4_intel = None

    if winner:
        win_item = [c for c in candidates_eval if c["strategy_spec"]["strategy_id"] == winner["strategy_id"]][0]
        win_spec = win_item["strategy_spec"]
        win_params = win_item["evaluated_parameters"]
        win_wf = win_item["walkforward"]
        win_rob = win_item["robustness"]
        win_bars = win_item["bars"]
        p4_win = min(20, max(2, len(win_bars) // 3))
        p4_reg_rep = p4_reg.analyze_regime(
            win_bars, symbol=win_spec["symbols"][0], trend_window=p4_win, slow_window=p4_win, vol_window=p4_win,
        )
        trade_pnls = [
            float(tr.get("net_pnl", tr.get("pnl", 0.0)))
            for tr in (win_item["experiment"].get("trades") or [])
            if isinstance(tr, dict) and ("net_pnl" in tr or "pnl" in tr)
        ]
        p4_boot_rep = (
            p4_boot.analyze_temporal_bootstrap(
                trade_pnls, series_kind="trade_pnl", method="stationary_bootstrap",
                block_length=min(5, len(trade_pnls)) if trade_pnls else 1, n_boot=100, seed=42,
            )
            if trade_pnls
            else {"status": "INSUFFICIENT_EVIDENCE", "reason": "no_trades"}
        )
        eq_curve = win_item["experiment"].get("equity_curve") or []
        p4_dd_rep = (
            p4_risk.analyze_portfolio_drawdown(eq_curve)
            if len(eq_curve) >= 2
            else {"status": "INSUFFICIENT_EVIDENCE", "reason": "insufficient_equity_curve"}
        )
        p4_intel = {
            "phase4_regime": {
                "status": p4_reg_rep.get("status"),
                "current_regime": p4_reg_rep.get("current_regime"),
                "confidence": p4_reg_rep.get("confidence"),
            },
            "phase4_temporal_bootstrap": p4_boot_rep,
            "phase4_drawdown_risk": {
                "status": p4_dd_rep.get("status"),
                "max_drawdown": p4_dd_rep.get("max_drawdown"),
                "recovery_status": p4_dd_rep.get("recovery_status"),
            },
        }
        cfg_path = os.path.join(base_dir, "config.json")
        px_path = os.path.join(base_dir, "prices.json")
        orders_path = os.path.join(base_dir, "orders.json")
        risk_path = os.path.join(base_dir, "state", "risk.json")
        cfg = _read_json(cfg_path, {}) or {}

        if not cfg or not os.path.isfile(px_path) or cfg.get("paper") is False:
            risk_verdict = "INSUFFICIENT_EVIDENCE" if (not cfg or not os.path.isfile(px_path)) else "REJECTED"
            p3_mem.save_record(
                "rejected",
                {"strategy_id": win_spec["strategy_id"], "stage": "risk_gate", "verdict": risk_verdict, "reason": "Missing config/prices or paper=false"},
                base_dir=base_dir,
            )
        else:
            entry_px = float(win_bars[-1]["close"])
            stop_pct = float(win_params.get("stop_loss_pct", 2.0)) / 100.0
            tp_pct = float(win_params.get("take_profit_pct", 4.0)) / 100.0
            stop_px = round(entry_px * (1.0 - stop_pct), 2)
            target_px = round(entry_px * (1.0 + tp_pct), 2)
            plan = {
                "symbol": win_spec["symbols"][0],
                "side": "buy",
                "setup": win_spec["engine_strategy"],
                "entry": entry_px,
                "stop": stop_px,
                "target": target_px,
                "risk_per_share": round(entry_px - stop_px, 4),
                "reward_risk": round(tp_pct / stop_pct, 2) if stop_pct > 0 else 2.0,
                "flat_by": cfg.get("flat_by", "15:55"),
            }
            sized = size_mod.size_trade(plan, cfg, price=entry_px)
            order = size_mod.bracket_order(sized)
            size_mod.write_orders(orders_path, [order], cfg, source="marcus_phase3_loop")
            r_args = ["--orders", orders_path, "--config", cfg_path, "--prices", px_path, "--out", risk_path]
            if now_et_str:
                r_args.extend(["--now", now_et_str])
            rc = risk_mod.main(r_args)
            if rc == 0:
                risk_verdict = "APPROVED"
                paper_cand = create_paper_candidate(
                    win_spec, win_wf, win_rob, trn, order, risk_verdict,
                    eval_params=win_params, base_dir=base_dir,
                )
            else:
                risk_verdict = "REJECTED"
                p3_mem.save_record(
                    "rejected",
                    {"strategy_id": win_spec["strategy_id"], "stage": "risk_gate", "verdict": "REJECTED", "reason": "trader-risk/check.py returned {0}".format(rc)},
                    base_dir=base_dir,
                )

    return {
        "ok": bool(winner is not None),
        "objective_id": obj_id,
        "status": "CANDIDATE_QUALIFIED" if paper_cand else ("RISK_" + risk_verdict if winner else "NO_QUALIFIED_STRATEGY"),
        "hypotheses_count": len(hyps),
        "deferred_count": len(disc["deferred"]),
        "tournament": trn,
        "risk_verdict": risk_verdict,
        "paper_candidate": paper_cand,
        "phase4_intelligence": p4_intel,
    }
