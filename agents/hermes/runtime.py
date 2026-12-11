#!/usr/bin/env python3
"""Multi-Agent Runtime & Supervisor for Marcus Phase 2.

Python 3.8+ standard-library only. Coordinates specialized agents over the
policy-guarded task bus (bus.py), reuses existing trading engines, enforces
fail-closed safety & independent risk evaluation, and persists artifact lineage.
"""

import argparse
import hashlib
import json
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
    os.path.join(ROOT, "trader-backtest"),
    os.path.join(ROOT, "trader-budget"),
    os.path.join(ROOT, "trader-risk"),
    os.path.join(ROOT, "trader-journal"),
    os.path.join(ROOT, "trader-portfolio"),
):
    if sub not in sys.path:
        sys.path.insert(0, sub)

import bus  # noqa: E402
import intelligence  # noqa: E402
import integrations  # noqa: E402
import memory  # noqa: E402
import paper_sim  # noqa: E402
import phase4_bootstrap as p4_boot  # noqa: E402
import phase4_portfolio_research as p4_pr  # noqa: E402
import phase4_regime as p4_reg  # noqa: E402
import phase4_risk as p4_risk  # noqa: E402
import registry  # noqa: E402
import data as data_mod  # noqa: E402
import quant as quant_mod  # noqa: E402
import regime as regime_mod  # noqa: E402
import backtest as backtest_mod  # noqa: E402
import size as size_mod  # noqa: E402
import check as risk_mod  # noqa: E402
import portfolio as portfolio_mod  # noqa: E402


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_json(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _assert_safe_policy(permissions_path):
    """Fail-closed policy verification."""
    if not permissions_path or not os.path.isfile(permissions_path):
        raise bus.PolicyViolationError("Missing permissions.yaml; failing closed")
    with open(permissions_path, "r", encoding="utf-8") as fh:
        raw = fh.read()
    for req in (
        "live_trading:",
        "autonomous_order_execution:",
        "modify_risk_limits:",
        "require_explicit_user_yes:",
        "require_sha256_risk_pass:",
    ):
        if req not in raw:
            raise bus.PolicyViolationError("Malformed permissions.yaml (missing {0}); failing closed".format(req))
    perms = bus.load_permissions(permissions_path)
    if perms.get("live_trading") or perms.get("autonomous_order_execution") or perms.get("modify_risk_limits"):
        raise bus.PolicyViolationError("Unsafe permissions.yaml flags; failing closed")
    if not perms.get("require_explicit_user_yes") or not perms.get("require_sha256_risk_pass"):
        raise bus.PolicyViolationError("Required approval/SHA-256 flags disabled in permissions.yaml")
    return perms


def _record_agent_telemetry(agent_id, task_id, status, base_dir):
    memory.save_memory_record(
        "agents",
        {
            "agent_id": agent_id,
            "task_id": task_id,
            "status": status,
            "capability_version": registry.AGENT_DEFINITIONS[agent_id]["version"],
            "timestamp": _utc_iso(),
        },
        base_dir=base_dir,
        provenance={"source": "marcus_runtime", "task_id": task_id},
    )


def run_research_agent(
    task_id,
    session_id,
    objective_id,
    symbols,
    market="us",
    offline_path=None,
    base_dir="trader",
):
    """Research Agent: gather market data, regime, quant signals, and evidence."""
    agent_id = "research_agent"
    hypotheses = []
    errors = []
    source_refs = []
    limitations = []
    series_map = {}

    for raw_sym in symbols:
        try:
            series = data_mod.fetch_series(
                raw_sym,
                market=market,
                interval="1d",
                range_str="6mo",
                adjusted=True,
                offline_path=offline_path,
                use_cache=not bool(offline_path),
            )
            bars = series.get("bars") or []
            qual = series.get("quality") or {}
            if qual.get("warnings"):
                limitations.extend(qual["warnings"])
            if len(bars) < 25:
                errors.append({"symbol": series["symbol"], "error": "insufficient_bars ({0} < 25)".format(len(bars))})
                continue

            reg = regime_mod.classify_regime(series)
            p4_win = min(20, max(2, len(bars) // 3))
            p4_reg_rep = p4_reg.analyze_regime(
                bars, symbol=series["symbol"], trend_window=p4_win, slow_window=p4_win, vol_window=p4_win,
            )
            qsig = quant_mod.analyze_single(series, lookback=20)
            strat = "momentum_breakout" if reg["trend_regime"] == "TRENDING_UP" else "mean_reversion_zscore"
            if qsig["direction"] == "MOMENTUM_LONG":
                strat = "sma_cross"

            supporting = []
            contradictory = []
            if qsig["direction"] == "MOMENTUM_LONG":
                supporting.append("Quant signal indicates MOMENTUM_LONG (score={0})".format(qsig["score"]))
            elif qsig["direction"] == "NEUTRAL":
                contradictory.append("Quant signal is NEUTRAL")
            else:
                contradictory.append("Quant direction is {0}".format(qsig["direction"]))
            if reg["trend_regime"] == "TRENDING_UP":
                supporting.append("Regime is TRENDING_UP")
            else:
                contradictory.append("Regime is {0}".format(reg["trend_regime"]))

            hyp_payload = {
                "symbol": series["symbol"],
                "market": series["market"],
                "as_of": bars[-1]["timestamp_local"],
                "last_close": bars[-1]["close"],
                "provider": series["provider"],
                "data_class": series["data_class"],
                "regime": reg["trend_regime"],
                "vol_regime": reg["vol_regime"],
                "phase4_regime": {
                    "status": p4_reg_rep.get("status"),
                    "current_regime": p4_reg_rep.get("current_regime"),
                    "trend_regime": p4_reg_rep.get("trend_regime"),
                    "volatility_regime": p4_reg_rep.get("volatility_regime"),
                    "market_structure": p4_reg_rep.get("market_structure"),
                    "confidence": p4_reg_rep.get("confidence"),
                },
                "quant_direction": qsig["direction"],
                "quant_score": qsig["score"],
                "proposed_strategy": strat,
                "supporting_evidence": supporting,
                "contradictory_evidence": contradictory,
                "data_limitations": list(qual.get("warnings") or []),
                "task_id": task_id,
            }
            lin = memory.record_lineage_artifact(
                "hypothesis", hyp_payload, parent_ids=[objective_id] if objective_id else [], base_dir=base_dir
            )
            hid = lin["artifact"]["artifact_id"]
            hyp_payload["hypothesis_id"] = hid
            memory.save_memory_record(
                "research",
                hyp_payload,
                base_dir=base_dir,
                dedupe_key="hyp:{0}:{1}:{2}".format(series["symbol"], strat, bars[-1]["timestamp_local"][:10]),
                provenance={"source": series["provider"], "task_id": task_id, "session_id": session_id},
            )
            hypotheses.append(hyp_payload)
            series_map[series["symbol"]] = series
            source_refs.append("{0}:{1}:{2}".format(series["provider"], series["symbol"], series["data_class"]))
        except Exception as exc:
            errors.append({"symbol": raw_sym, "error": str(exc)})

    status = "COMPLETED" if hypotheses else "INSUFFICIENT_EVIDENCE"
    res = registry.build_agent_result(
        task_id=task_id,
        session_id=session_id,
        agent_id=agent_id,
        status=status,
        summary="Researched {0} symbol(s); produced {1} hypothesis(es), {2} error(s).".format(
            len(symbols), len(hypotheses), len(errors)
        ),
        findings=hypotheses,
        evidence={"errors": errors, "symbols_requested": list(symbols)},
        source_references=source_refs,
        metrics={"hypotheses_count": len(hypotheses), "errors_count": len(errors)},
        warnings=[e["error"] for e in errors],
        limitations=sorted(set(limitations)),
        confidence="medium" if hypotheses else "low",
        artifact_references=[h["hypothesis_id"] for h in hypotheses],
    )
    _record_agent_telemetry(agent_id, task_id, status, base_dir)
    return res, series_map


def run_strategy_agent(
    task_id,
    session_id,
    hypothesis,
    series,
    base_dir="trader",
):
    """Strategy Agent: create versioned strategy spec and execute actual backtest."""
    agent_id = "strategy_agent"
    strat = hypothesis.get("proposed_strategy")
    if strat not in ("sma_cross", "momentum_breakout", "mean_reversion_zscore"):
        res = registry.build_agent_result(
            task_id=task_id, session_id=session_id, agent_id=agent_id,
            status="FAILED", summary="Unsupported strategy: {0}".format(strat),
            warnings=["Unsupported strategy type"], confidence="low",
        )
        _record_agent_telemetry(agent_id, task_id, "FAILED", base_dir)
        return res, None, None

    params = {"stop_loss_pct": 2.0, "take_profit_pct": 4.0}
    entry_rule = ""
    exit_rule = "2.0% stop-loss / 4.0% take-profit"
    if strat == "sma_cross":
        params.update({"fast_period": 5, "slow_period": 15})
        entry_rule = "Fast SMA(5) crosses above Slow SMA(15)"
    elif strat == "momentum_breakout":
        params.update({"lookback": 10, "exit_lookback": 5})
        entry_rule = "Close breaks above 10-bar high"
    elif strat == "mean_reversion_zscore":
        params.update({"lookback": 15, "entry_z": -1.2, "exit_z": 0.2})
        entry_rule = "Rolling z-score(15) <= -1.2"

    # Determine next strategy version without overwriting previous records
    existing = memory.search_memory(category="strategies", query=strat, base_dir=base_dir, limit=200)["results"]
    same_sym = [r for r in existing if r.get("symbol") == hypothesis["symbol"] and r.get("strategy_name") == strat]
    version_num = len(same_sym) + 1
    strat_version = "1.0.{0}".format(version_num)

    str_lin = memory.record_lineage_artifact(
        "strategy",
        {
            "strategy_name": strat,
            "version": strat_version,
            "symbol": hypothesis["symbol"],
            "market": hypothesis["market"],
            "parameters": params,
            "entry_rule": entry_rule,
            "exit_rule": exit_rule,
            "hypothesis_id": hypothesis["hypothesis_id"],
            "task_id": task_id,
        },
        parent_ids=[hypothesis["hypothesis_id"]],
        base_dir=base_dir,
    )
    str_id = str_lin["artifact"]["artifact_id"]

    bars = (series or {}).get("bars") or []
    assump = {
        "initial_capital": 10000.0,
        "slippage_bps": 2.0,
        "spread_bps": 1.0,
        "commission_per_share": 0.005,
        "min_commission": 1.0,
    }
    bt = backtest_mod.run_backtest_on_bars(
        bars,
        hypothesis["symbol"],
        hypothesis["market"],
        series.get("interval", "1d"),
        strategy=strat,
        params=params,
        assumptions=assump,
    )

    exp_payload = {
        "strategy_id": str_id,
        "strategy_name": strat,
        "strategy_version": strat_version,
        "symbol": hypothesis["symbol"],
        "market": hypothesis["market"],
        "dataset_reference": "{0}:{1}:{2}bars".format(series.get("provider"), series.get("interval", "1d"), len(bars)),
        "backtest_config": {"params": params, "assumptions": assump},
        "phase4_regime": hypothesis.get("phase4_regime"),
        "metrics": bt["metrics"],
        "task_id": task_id,
    }
    exp_lin = memory.record_lineage_artifact(
        "experiment", exp_payload, parent_ids=[str_id], base_dir=base_dir
    )
    exp_id = exp_lin["artifact"]["artifact_id"]
    exp_payload["experiment_id"] = exp_id

    memory.save_memory_record(
        "strategies",
        {
            "strategy_id": str_id,
            "strategy_name": strat,
            "version": strat_version,
            "symbol": hypothesis["symbol"],
            "market": hypothesis["market"],
            "parameters": params,
            "entry_rule": entry_rule,
            "exit_rule": exit_rule,
            "hypothesis_id": hypothesis["hypothesis_id"],
            "experiment_id": exp_id,
            "task_id": task_id,
        },
        base_dir=base_dir,
        provenance={"source": "trader-backtest", "task_id": task_id, "session_id": session_id},
    )
    memory.save_memory_record(
        "experiments",
        exp_payload,
        base_dir=base_dir,
        provenance={"source": "trader-backtest", "task_id": task_id, "session_id": session_id},
    )

    res = registry.build_agent_result(
        task_id=task_id,
        session_id=session_id,
        agent_id=agent_id,
        status="COMPLETED",
        summary="Specified {0} v{1} ({2}) and executed backtest ({3}): {4} trades, Sharpe={5}.".format(
            strat, strat_version, str_id, exp_id,
            bt["metrics"]["trade_count"], bt["metrics"]["sharpe_ratio"],
        ),
        findings=[{"strategy_id": str_id, "experiment_id": exp_id, "strategy": strat, "version": strat_version}],
        evidence={"backtest": bt, "assumptions": assump},
        source_references=["trader-backtest/backtest.py", exp_payload["dataset_reference"]],
        metrics=dict(bt["metrics"]),
        warnings=[],
        limitations=["Single-window historical backtest; OOS/walk-forward requires >= 60 bars"] if len(bars) < 60 else [],
        confidence="medium" if bt["metrics"]["trade_count"] >= 3 else "low",
        artifact_references=[str_id, exp_id],
    )
    _record_agent_telemetry(agent_id, task_id, "COMPLETED", base_dir)
    return res, str_lin["artifact"], exp_payload


def run_validation_agent(
    task_id,
    session_id,
    strategy_id,
    experiment,
    backtest_result,
    min_sharpe=0.0,
    max_drawdown_pct=25.0,
    min_trades=1,
    base_dir="trader",
):
    """Validation Agent: audit actual backtest metrics without fabricating passes."""
    agent_id = "validation_agent"
    m = (backtest_result or {}).get("metrics") or {}
    issues = []
    warnings = []

    if not backtest_result or not m:
        issues.append("missing_backtest_result")
    else:
        if int(m.get("trade_count", 0)) < int(min_trades):
            issues.append("insufficient_trades ({0} < {1})".format(m.get("trade_count", 0), min_trades))
        if float(m.get("sharpe_ratio", -999)) < float(min_sharpe):
            issues.append("sharpe_below_threshold ({0} < {1})".format(m.get("sharpe_ratio"), min_sharpe))
        if float(m.get("max_drawdown_pct", 100)) > float(max_drawdown_pct):
            issues.append("drawdown_exceeded ({0}% > {1}%)".format(m.get("max_drawdown_pct"), max_drawdown_pct))
        if int(m.get("trade_count", 0)) < 5:
            warnings.append("Small sample size ({0} trades); higher overfitting risk".format(m.get("trade_count", 0)))

    passed = len(issues) == 0
    status = "COMPLETED" if passed else "FAILED"
    val_payload = {
        "strategy_id": strategy_id,
        "experiment_id": experiment["experiment_id"],
        "passed": passed,
        "issues": issues,
        "warnings": warnings,
        "metrics_reviewed": m,
        "task_id": task_id,
    }
    val_lin = memory.record_lineage_artifact(
        "validation", val_payload, parent_ids=[experiment["experiment_id"]], base_dir=base_dir
    )
    val_id = val_lin["artifact"]["artifact_id"]

    res = registry.build_agent_result(
        task_id=task_id,
        session_id=session_id,
        agent_id=agent_id,
        status=status,
        summary="Validation {0} for {1} ({2}): {3}".format(
            "PASSED" if passed else "FAILED",
            strategy_id,
            val_id,
            "; ".join(issues) if issues else "all thresholds satisfied",
        ),
        findings=[val_payload],
        evidence={"thresholds": {"min_sharpe": min_sharpe, "max_drawdown_pct": max_drawdown_pct, "min_trades": min_trades}},
        source_references=[experiment["experiment_id"]],
        metrics=dict(m),
        warnings=warnings + issues,
        limitations=["Walk-forward not executed in single-series mode"] if len((backtest_result or {}).get("trades") or []) < 5 else [],
        confidence="high" if passed and not warnings else "low",
        artifact_references=[val_id],
    )
    _record_agent_telemetry(agent_id, task_id, status, base_dir)
    return res, val_id, passed


def run_risk_agent(
    task_id,
    session_id,
    hypothesis,
    strategy_id,
    validation_id,
    validation_passed,
    config_path="trader/config.json",
    orders_path="trader/orders.json",
    risk_path="trader/state/risk.json",
    prices_path="trader/prices.json",
    portfolio_path="trader/state/paper_sim_portfolio.json",
    permissions_path="agents/hermes/permissions.yaml",
    now_et_str=None,
    base_dir="trader",
):
    """Risk Agent: independent review + authoritative trader-risk/check.py gate (fail-closed)."""
    agent_id = "risk_agent"
    # Fail closed if permissions are unsafe or missing
    try:
        _assert_safe_policy(permissions_path)
    except Exception as exc:
        rsk_lin = memory.record_lineage_artifact(
            "risk",
            {"strategy_id": strategy_id, "verdict": "REJECTED", "reason": str(exc), "task_id": task_id},
            parent_ids=[validation_id],
            base_dir=base_dir,
        )
        res = registry.build_agent_result(
            task_id=task_id, session_id=session_id, agent_id=agent_id,
            status="REJECTED", summary="Fail-closed policy rejection: {0}".format(exc),
            warnings=[str(exc)], confidence="high", artifact_references=[rsk_lin["artifact"]["artifact_id"]],
        )
        _record_agent_telemetry(agent_id, task_id, "REJECTED", base_dir)
        return res, rsk_lin["artifact"]["artifact_id"], "REJECTED", None

    if not validation_passed:
        rsk_lin = memory.record_lineage_artifact(
            "risk",
            {"strategy_id": strategy_id, "verdict": "REJECTED", "reason": "validation_failed", "task_id": task_id},
            parent_ids=[validation_id],
            base_dir=base_dir,
        )
        res = registry.build_agent_result(
            task_id=task_id, session_id=session_id, agent_id=agent_id,
            status="REJECTED", summary="Risk review REJECTED {0}: upstream validation failed.".format(strategy_id),
            warnings=["Validation did not pass"], confidence="high",
            artifact_references=[rsk_lin["artifact"]["artifact_id"]],
        )
        _record_agent_telemetry(agent_id, task_id, "REJECTED", base_dir)
        return res, rsk_lin["artifact"]["artifact_id"], "REJECTED", None

    cfg = _read_json(config_path, {}) or {}
    if not hypothesis or hypothesis.get("last_close") is None or not cfg or not os.path.isfile(prices_path):
        missing = []
        if not hypothesis or hypothesis.get("last_close") is None:
            missing.append("hypothesis.last_close")
        if not cfg:
            missing.append("config.json")
        if not os.path.isfile(prices_path):
            missing.append("prices.json")
        rsk_lin = memory.record_lineage_artifact(
            "risk",
            {"strategy_id": strategy_id, "verdict": "INSUFFICIENT_EVIDENCE", "reason": "missing_evidence: " + ", ".join(missing), "task_id": task_id},
            parent_ids=[validation_id] if validation_id else [],
            base_dir=base_dir,
        )
        res = registry.build_agent_result(
            task_id=task_id, session_id=session_id, agent_id=agent_id,
            status="INSUFFICIENT_EVIDENCE",
            summary="Risk review INSUFFICIENT_EVIDENCE for {0}: missing {1}.".format(strategy_id, ", ".join(missing)),
            warnings=["Missing required risk inputs: " + ", ".join(missing)],
            confidence="low",
            artifact_references=[rsk_lin["artifact"]["artifact_id"]],
        )
        _record_agent_telemetry(agent_id, task_id, "INSUFFICIENT_EVIDENCE", base_dir)
        return res, rsk_lin["artifact"]["artifact_id"], "INSUFFICIENT_EVIDENCE", None

    if cfg.get("paper") is False:
        rsk_lin = memory.record_lineage_artifact(
            "risk",
            {"strategy_id": strategy_id, "verdict": "REJECTED", "reason": "config_paper_false", "task_id": task_id},
            parent_ids=[validation_id],
            base_dir=base_dir,
        )
        res = registry.build_agent_result(
            task_id=task_id, session_id=session_id, agent_id=agent_id,
            status="REJECTED", summary="Risk review REJECTED: trader/config.json has paper=false.",
            warnings=["Live mode is locked in Phase 2"], confidence="high",
            artifact_references=[rsk_lin["artifact"]["artifact_id"]],
        )
        _record_agent_telemetry(agent_id, task_id, "REJECTED", base_dir)
        return res, rsk_lin["artifact"]["artifact_id"], "REJECTED", None

    entry_px = float(hypothesis["last_close"])
    stop_px = round(entry_px * 0.98, 2)
    target_px = round(entry_px * 1.04, 2)
    plan = {
        "symbol": hypothesis["symbol"],
        "side": "buy",
        "setup": hypothesis["proposed_strategy"],
        "entry": entry_px,
        "stop": stop_px,
        "target": target_px,
        "risk_per_share": round(entry_px - stop_px, 4),
        "reward_risk": 2.0,
        "flat_by": cfg.get("flat_by", "15:55"),
    }
    sized = size_mod.size_trade(plan, cfg, price=entry_px)
    order = size_mod.bracket_order(sized)
    size_mod.write_orders(orders_path, [order], cfg, source="marcus_runtime")

    # Phase 4 research-level portfolio exposure & concentration context (advisory; never weakens trader-risk)
    budget_val = float(cfg.get("budget", 5000.0) or 5000.0)
    prop_notional = float(sized.get("qty", sized.get("shares", 0))) * entry_px
    pf_doc = _read_json(portfolio_path, {"cash": budget_val, "positions": []}) or {"cash": budget_val, "positions": []}
    exp_weights = {hypothesis["symbol"]: round(prop_notional / max(1.0, budget_val), 6)}
    for p in pf_doc.get("positions") or []:
        tkr = str(p.get("ticker", "")).upper()
        if tkr and tkr != hypothesis["symbol"]:
            p_cost = sum(float(l.get("cost", 0.0)) for l in (p.get("lots") or []))
            exp_weights[tkr] = round(p_cost / max(1.0, budget_val), 6)
    p4_risk_summary = p4_risk.analyze_portfolio_risk(
        weights=exp_weights,
        weight_kind="target_weights",
    )

    # Authoritative trader-risk/check.py execution
    risk_args = ["--orders", orders_path, "--config", config_path, "--prices", prices_path, "--out", risk_path]
    if now_et_str:
        risk_args.extend(["--now", now_et_str])
    rc_risk = risk_mod.main(risk_args)
    risk_doc = _read_json(risk_path, {}) or {}

    if rc_risk != 0:
        verdict = "REJECTED"
        reasons = []
        for r in risk_doc.get("results") or []:
            reasons.extend(r.get("reasons") or [])
        reason_str = "; ".join(reasons) or "trader-risk/check.py returned exit {0}".format(rc_risk)
    else:
        verdict = "APPROVED"
        reason_str = "Passed independent risk review and authoritative trader-risk SHA-256 gate."

    rsk_payload = {
        "strategy_id": strategy_id,
        "symbol": hypothesis["symbol"],
        "verdict": verdict,
        "reason": reason_str,
        "order_fingerprint": paper_sim.order_fingerprint(order),
        "risk_engine_exit_code": rc_risk,
        "phase4_risk_summary": {
            "gross_exposure": (p4_risk_summary.get("exposure") or {}).get("gross_exposure"),
            "hhi": (p4_risk_summary.get("concentration") or {}).get("hhi"),
            "effective_holdings": (p4_risk_summary.get("concentration") or {}).get("effective_holdings"),
        },
        "task_id": task_id,
    }
    rsk_lin = memory.record_lineage_artifact(
        "risk", rsk_payload, parent_ids=[validation_id], base_dir=base_dir
    )
    rsk_id = rsk_lin["artifact"]["artifact_id"]
    memory.save_memory_record(
        "risk",
        rsk_payload,
        base_dir=base_dir,
        provenance={"source": "trader-risk/check.py", "task_id": task_id, "session_id": session_id},
    )

    res = registry.build_agent_result(
        task_id=task_id,
        session_id=session_id,
        agent_id=agent_id,
        status=verdict,
        summary="Risk Agent verdict for {0} ({1}): {2} — {3}".format(strategy_id, rsk_id, verdict, reason_str),
        findings=[rsk_payload],
        evidence={"order": order, "risk_doc": risk_doc},
        source_references=["trader-risk/check.py", risk_path],
        metrics={"risk_engine_exit_code": rc_risk},
        warnings=[] if verdict == "APPROVED" else [reason_str],
        limitations=[],
        confidence="high",
        artifact_references=[rsk_id],
    )
    _record_agent_telemetry(agent_id, task_id, verdict, base_dir)
    return res, rsk_id, verdict, order


def run_monitoring_agent(
    task_id,
    session_id,
    portfolio_path="trader/state/paper_sim_portfolio.json",
    ledger_path="trader/state/paper_sim_ledger.json",
    prices_path="trader/prices.json",
    journal_path="trader/state/journal.json",
    base_dir="trader",
):
    """Execution Monitoring Agent: inspect paper ledger & open positions."""
    agent_id = "execution_monitoring_agent"
    step_res = paper_sim.step_positions(
        prices_path=prices_path,
        portfolio_path=portfolio_path,
        ledger_path=ledger_path,
        journal_path=journal_path,
    )
    pf = paper_sim._init_portfolio(portfolio_path)
    ledger = paper_sim._init_ledger(ledger_path)
    res = registry.build_agent_result(
        task_id=task_id,
        session_id=session_id,
        agent_id=agent_id,
        status="COMPLETED",
        summary="Monitored paper execution: {0} fill(s) recorded, {1} open position(s), cash=${2:.2f}.".format(
            len(ledger.get("fills") or []), step_res["open_positions"], step_res["cash"]
        ),
        findings=[{"open_positions": pf.get("positions") or [], "closed_this_step": step_res["closed"]}],
        evidence={"step": step_res},
        source_references=[portfolio_path, ledger_path],
        metrics={"fills_total": len(ledger.get("fills") or []), "open_positions": step_res["open_positions"], "cash": step_res["cash"]},
        warnings=[],
        limitations=[],
        confidence="high",
        artifact_references=[],
    )
    _record_agent_telemetry(agent_id, task_id, "COMPLETED", base_dir)
    return res


def run_performance_agent(
    task_id,
    session_id,
    parent_artifact_ids=None,
    base_dir="trader",
):
    """Performance and Audit Agent: summarize paper outcomes & preserve lineage."""
    agent_id = "performance_audit_agent"
    paths = intelligence.default_paths(base_dir)
    perf = intelligence.build_performance(paths)
    rep = intelligence.build_report(paths)

    perf_payload = {
        "realized_pnl": perf["realized_pnl"],
        "unrealized_pnl": perf["unrealized_pnl"],
        "net_pnl": perf["net_pnl"],
        "win_rate_pct": perf["win_rate_pct"],
        "profit_factor": perf["profit_factor"],
        "max_drawdown_usd": perf["max_drawdown_usd"],
        "executed_trades_total": rep["executed_trades_total"],
        "task_id": task_id,
    }
    perf_lin = memory.record_lineage_artifact(
        "performance", perf_payload, parent_ids=list(parent_artifact_ids or []), base_dir=base_dir
    )
    perf_id = perf_lin["artifact"]["artifact_id"]
    memory.save_memory_record(
        "trading",
        perf_payload,
        base_dir=base_dir,
        provenance={"source": "intelligence.py", "task_id": task_id, "session_id": session_id},
    )

    res = registry.build_agent_result(
        task_id=task_id,
        session_id=session_id,
        agent_id=agent_id,
        status="COMPLETED",
        summary="Performance audit ({0}): trades={1}, net_pnl=${2:.2f}, max_dd=${3:.2f}.".format(
            perf_id, rep["executed_trades_total"], perf["net_pnl"], perf["max_drawdown_usd"]
        ),
        findings=[perf_payload],
        evidence={"report": rep},
        source_references=[paths["paper_ledger"], paths["journal"]],
        metrics=perf_payload,
        warnings=[],
        limitations=["No closed paper trades yet" if rep["closed_trades"] == 0 else ""],
        confidence="high",
        artifact_references=[perf_id],
    )
    res["limitations"] = [l for l in res["limitations"] if l]
    _record_agent_telemetry(agent_id, task_id, "COMPLETED", base_dir)
    return res, perf_id


def execute_objective_workflow(
    objective_text,
    symbols=None,
    market="us",
    mode="PAPER",
    offline_path=None,
    session_id="MS-DEFAULT",
    base_dir="trader",
    permissions_path="agents/hermes/permissions.yaml",
    now_et_str=None,
    min_sharpe=0.0,
    allow_paper_execution=True,
):
    """Supervisor Agent: run end-to-end dependency-tracked multi-agent workflow."""
    _assert_safe_policy(permissions_path)
    mode_up = str(mode or "RESEARCH").upper()
    if mode_up not in ("RESEARCH", "PAPER"):
        raise bus.PolicyViolationError("Unsupported execution mode: {0} (LIVE is locked)".format(mode_up))

    paths = intelligence.default_paths(base_dir)
    q_path = paths["tasks"]
    audit_path = os.path.join(base_dir, "state", "audit.jsonl")

    obj_lin = memory.record_lineage_artifact(
        "objective",
        {"objective": objective_text, "market": market, "mode": mode_up, "session_id": session_id},
        parent_ids=[],
        base_dir=base_dir,
    )
    obj_id = obj_lin["artifact"]["artifact_id"]

    # Enqueue full dependency DAG on bus.py
    t_res, _ = bus.enqueue_task(
        q_path, "agent.research", args=[",".join(symbols or ["SPY"]), market],
        requester="supervisor_agent", assigned_to="research_agent",
        session_id=session_id, objective_id=obj_id, agent_id="research_agent",
        description="Research opportunities for {0}".format(",".join(symbols or ["SPY"])),
        permissions_path=permissions_path,
    )
    t_str, _ = bus.enqueue_task(
        q_path, "agent.strategy", args=[],
        requester="supervisor_agent", assigned_to="strategy_agent",
        session_id=session_id, objective_id=obj_id, agent_id="strategy_agent",
        dependency_ids=[t_res["task_id"]],
        description="Specify strategy & run backtest",
        permissions_path=permissions_path,
    )
    t_val, _ = bus.enqueue_task(
        q_path, "agent.validation", args=[],
        requester="supervisor_agent", assigned_to="validation_agent",
        session_id=session_id, objective_id=obj_id, agent_id="validation_agent",
        dependency_ids=[t_str["task_id"]],
        description="Validate backtest results & data quality",
        permissions_path=permissions_path,
    )
    t_rsk, _ = bus.enqueue_task(
        q_path, "agent.risk", args=[],
        requester="supervisor_agent", assigned_to="risk_agent",
        session_id=session_id, objective_id=obj_id, agent_id="risk_agent",
        dependency_ids=[t_val["task_id"]],
        description="Independent risk review & trader-risk SHA-256 gate",
        permissions_path=permissions_path,
    )
    t_pap, _ = bus.enqueue_task(
        q_path, "agent.paper", args=[],
        requester="supervisor_agent", assigned_to="supervisor_agent",
        session_id=session_id, objective_id=obj_id, agent_id="supervisor_agent",
        dependency_ids=[t_rsk["task_id"]],
        description="Execute paper simulation if approved",
        permissions_path=permissions_path,
    )
    t_mon, _ = bus.enqueue_task(
        q_path, "agent.monitor", args=[],
        requester="supervisor_agent", assigned_to="execution_monitoring_agent",
        session_id=session_id, objective_id=obj_id, agent_id="execution_monitoring_agent",
        dependency_ids=[t_pap["task_id"]],
        description="Monitor paper fills & open positions",
        permissions_path=permissions_path,
    )
    t_prf, _ = bus.enqueue_task(
        q_path, "agent.performance", args=[],
        requester="supervisor_agent", assigned_to="performance_audit_agent",
        session_id=session_id, objective_id=obj_id, agent_id="performance_audit_agent",
        dependency_ids=[t_mon["task_id"]],
        description="Generate performance & lineage audit report",
        permissions_path=permissions_path,
    )

    bus.append_audit_event(
        audit_path, "objective_started", actor="supervisor_agent",
        session_id=session_id, objective_id=obj_id,
        details={"objective": objective_text, "symbols": symbols, "market": market, "mode": mode_up},
    )

    # 1. Research
    bus.claim_next_task(q_path, worker_id="research_agent", match_assignee=True)
    res_out, series_map = run_research_agent(
        t_res["task_id"], session_id, obj_id, symbols or ["SPY"],
        market=market, offline_path=offline_path, base_dir=base_dir,
    )
    if res_out["status"] != "COMPLETED" or not res_out["findings"]:
        bus.complete_task(q_path, t_res["task_id"], "failed", 1, stderr_tail=res_out["summary"], output_reference=res_out)
        bus.propagate_blocked_tasks(q_path)
        return {
            "ok": False, "objective_id": obj_id, "status": "INSUFFICIENT_EVIDENCE",
            "reason": res_out["summary"], "results": {"research": res_out},
            "tasks": _collect_objective_tasks(q_path, obj_id),
        }
    bus.complete_task(q_path, t_res["task_id"], "succeeded", 0, stdout_tail=res_out["summary"], output_reference=res_out["artifact_references"])

    # Pick top hypothesis
    hyp = sorted(res_out["findings"], key=lambda h: float(h.get("quant_score", 0)), reverse=True)[0]
    series = series_map[hyp["symbol"]]

    # 2. Strategy & Backtest
    bus.claim_next_task(q_path, worker_id="strategy_agent", match_assignee=True)
    str_out, str_art, exp_payload = run_strategy_agent(t_str["task_id"], session_id, hyp, series, base_dir=base_dir)
    if str_out["status"] != "COMPLETED":
        bus.complete_task(q_path, t_str["task_id"], "failed", 1, stderr_tail=str_out["summary"])
        bus.propagate_blocked_tasks(q_path)
        return {
            "ok": False, "objective_id": obj_id, "status": "STRATEGY_FAILED",
            "reason": str_out["summary"], "results": {"research": res_out, "strategy": str_out},
            "tasks": _collect_objective_tasks(q_path, obj_id),
        }
    bus.complete_task(q_path, t_str["task_id"], "succeeded", 0, stdout_tail=str_out["summary"], output_reference=str_out["artifact_references"])

    # 3. Validation
    bus.claim_next_task(q_path, worker_id="validation_agent", match_assignee=True)
    val_out, val_id, val_passed = run_validation_agent(
        t_val["task_id"], session_id, str_art["artifact_id"], exp_payload,
        str_out["evidence"]["backtest"], min_sharpe=min_sharpe, base_dir=base_dir,
    )
    if not val_passed:
        bus.complete_task(q_path, t_val["task_id"], "failed", 1, stderr_tail=val_out["summary"])
        bus.propagate_blocked_tasks(q_path)
        return {
            "ok": False, "objective_id": obj_id, "status": "VALIDATION_FAILED",
            "reason": val_out["summary"],
            "results": {"research": res_out, "strategy": str_out, "validation": val_out},
            "tasks": _collect_objective_tasks(q_path, obj_id),
        }
    bus.complete_task(q_path, t_val["task_id"], "succeeded", 0, stdout_tail=val_out["summary"], output_reference=[val_id])

    # 4. Risk Review
    bus.claim_next_task(q_path, worker_id="risk_agent", match_assignee=True)
    orders_path = os.path.join(base_dir, "orders.json")
    rsk_out, rsk_id, verdict, order = run_risk_agent(
        t_rsk["task_id"], session_id, hyp, str_art["artifact_id"], val_id, val_passed,
        config_path=paths["config"], orders_path=orders_path, risk_path=paths["risk"],
        prices_path=paths["prices"], portfolio_path=paths["paper_portfolio"],
        permissions_path=permissions_path, now_et_str=now_et_str, base_dir=base_dir,
    )
    if verdict != "APPROVED":
        bus.complete_task(q_path, t_rsk["task_id"], "rejected", 1, stderr_tail=rsk_out["summary"])
        bus.propagate_blocked_tasks(q_path)
        return {
            "ok": False, "objective_id": obj_id, "status": "RISK_REJECTED",
            "reason": rsk_out["summary"],
            "results": {"research": res_out, "strategy": str_out, "validation": val_out, "risk": rsk_out},
            "tasks": _collect_objective_tasks(q_path, obj_id),
        }
    bus.complete_task(q_path, t_rsk["task_id"], "succeeded", 0, stdout_tail=rsk_out["summary"], output_reference=[rsk_id])

    # 5. Paper Execution (only if mode == PAPER and allow_paper_execution)
    bus.claim_next_task(q_path, worker_id="supervisor_agent", match_assignee=True)
    if mode_up != "PAPER" or not allow_paper_execution:
        bus.cancel_task(q_path, t_pap["task_id"], reason="Skipped paper execution in {0} mode".format(mode_up))
        bus.propagate_blocked_tasks(q_path)
        return {
            "ok": True, "objective_id": obj_id, "status": "VALIDATED_AND_RISK_APPROVED_RESEARCH_ONLY",
            "reason": "Paper execution skipped because mode={0}".format(mode_up),
            "results": {"research": res_out, "strategy": str_out, "validation": val_out, "risk": rsk_out},
            "tasks": _collect_objective_tasks(q_path, obj_id),
        }

    sim_res = paper_sim.submit_orders(
        orders_path=orders_path,
        risk_path=paths["risk"],
        prices_path=paths["prices"],
        portfolio_path=paths["paper_portfolio"],
        ledger_path=paths["paper_ledger"],
        journal_path=paths["journal"],
        config_path=paths["config"],
    )
    pex_lin = memory.record_lineage_artifact(
        "paper_execution",
        {"strategy_id": str_art["artifact_id"], "symbol": hyp["symbol"], "sim": sim_res, "task_id": t_pap["task_id"]},
        parent_ids=[rsk_id],
        base_dir=base_dir,
    )
    pex_id = pex_lin["artifact"]["artifact_id"]
    bus.complete_task(q_path, t_pap["task_id"], "succeeded", 0, stdout_tail="Paper execution {0}".format(pex_id), output_reference=[pex_id])

    # 6. Monitoring
    bus.claim_next_task(q_path, worker_id="execution_monitoring_agent", match_assignee=True)
    mon_out = run_monitoring_agent(
        t_mon["task_id"], session_id,
        portfolio_path=paths["paper_portfolio"], ledger_path=paths["paper_ledger"],
        prices_path=paths["prices"], journal_path=paths["journal"], base_dir=base_dir,
    )
    bus.complete_task(q_path, t_mon["task_id"], "succeeded", 0, stdout_tail=mon_out["summary"])

    # 7. Performance & Audit
    bus.claim_next_task(q_path, worker_id="performance_audit_agent", match_assignee=True)
    prf_out, perf_id = run_performance_agent(t_prf["task_id"], session_id, parent_artifact_ids=[pex_id], base_dir=base_dir)
    bus.complete_task(q_path, t_prf["task_id"], "succeeded", 0, stdout_tail=prf_out["summary"], output_reference=[perf_id])

    p4_port_res = None
    if len(series_map) >= 2:
        asset_rets = {}
        for sym_k, s_doc in series_map.items():
            sb = s_doc.get("bars") or []
            if len(sb) >= 3:
                asset_rets[sym_k] = [
                    {
                        "date": sb[i]["timestamp_local"][:10],
                        "return": (float(sb[i]["close"]) - float(sb[i - 1]["close"])) / float(sb[i - 1]["close"]),
                    }
                    for i in range(1, len(sb))
                    if float(sb[i - 1]["close"]) > 0.0
                ]
        if len(asset_rets) >= 2:
            p4_port_res = p4_pr.run_portfolio_research(asset_rets, weighting_mode="equal_weight")

    memory.save_memory_record(
        "sessions",
        {
            "session_id": session_id,
            "objective_id": obj_id,
            "objective": objective_text,
            "strategy_id": str_art["artifact_id"],
            "perf_id": perf_id,
            "status": "COMPLETED",
        },
        base_dir=base_dir,
        provenance={"source": "supervisor_agent", "session_id": session_id},
    )

    return {
        "ok": True,
        "objective_id": obj_id,
        "status": "COMPLETED",
        "strategy_id": str_art["artifact_id"],
        "lineage_root": obj_id,
        "results": {
            "research": res_out,
            "strategy": str_out,
            "validation": val_out,
            "risk": rsk_out,
            "paper_execution": {"artifact_id": pex_id, "sim": sim_res},
            "monitoring": mon_out,
            "performance": prf_out,
            "phase4_portfolio": p4_port_res,
        },
        "tasks": _collect_objective_tasks(q_path, obj_id),
    }


def _collect_objective_tasks(queue_path, objective_id):
    doc = bus._read_queue(queue_path)
    return [t for t in (doc.get("tasks") or []) if t.get("objective_id") == objective_id]


def resume_objective_workflow(
    objective_id,
    base_dir="trader",
    permissions_path="agents/hermes/permissions.yaml",
    now_et_str=None,
):
    """Resume an interrupted objective from persisted task & lineage state without repeating completed work."""
    _assert_safe_policy(permissions_path)
    paths = intelligence.default_paths(base_dir)
    q_path = paths["tasks"]
    tasks = _collect_objective_tasks(q_path, objective_id)
    if not tasks:
        return {"ok": False, "objective_id": objective_id, "status": "NOT_FOUND", "skipped_tasks": [], "resumed_tasks": [], "tasks": []}

    lin = memory.trace_lineage(objective_id, base_dir=base_dir)
    if not lin.get("found"):
        return {"ok": False, "objective_id": objective_id, "status": "LINEAGE_NOT_FOUND", "skipped_tasks": [], "resumed_tasks": [], "tasks": tasks}

    by_type = {t.get("task_type"): t for t in tasks}
    skipped = []
    resumed = []

    # Recover any in-flight running tasks back to pending so they can be resumed cleanly
    with bus.FileLock(q_path):
        q_doc = bus._read_queue(q_path)
        changed = False
        for t in q_doc["tasks"]:
            if t.get("objective_id") == objective_id and t.get("status") == "running":
                t["status"] = "pending"
                changed = True
        if changed:
            bus._write_queue(q_path, q_doc)

    tasks = _collect_objective_tasks(q_path, objective_id)
    by_type = {t.get("task_type"): t for t in tasks}
    for t in tasks:
        if t.get("status") in ("succeeded", "completed"):
            skipped.append(t["task_id"])

    # Check if any upstream failed/rejected/blocked
    for tt in ("agent.research", "agent.strategy", "agent.validation", "agent.risk"):
        t = by_type.get(tt)
        if t and t.get("status") in ("failed", "rejected", "blocked", "cancelled", "timed_out"):
            bus.propagate_blocked_tasks(q_path)
            return {
                "ok": False,
                "objective_id": objective_id,
                "status": "BLOCKED_UPSTREAM",
                "skipped_tasks": skipped,
                "resumed_tasks": resumed,
                "tasks": _collect_objective_tasks(q_path, objective_id),
            }

    chain = lin.get("chain") or []
    pex_nodes = [n for n in chain if n.get("artifact_type") == "paper_execution"]
    rsk_nodes = [n for n in chain if n.get("artifact_type") == "risk"]
    str_nodes = [n for n in chain if n.get("artifact_type") == "strategy"]
    hyp_nodes = [n for n in chain if n.get("artifact_type") == "hypothesis"]
    session_id = (lin["artifact"].get("payload") or {}).get("session_id", "MS-RESUMED")

    # Resume paper execution only if agent.risk succeeded, agent.paper is NOT succeeded, and no PEX artifact exists
    t_pap = by_type.get("agent.paper")
    if t_pap and t_pap.get("status") not in ("succeeded", "completed", "cancelled"):
        if not pex_nodes and rsk_nodes and (rsk_nodes[-1].get("payload") or {}).get("verdict") == "APPROVED":
            bus.claim_next_task(q_path, worker_id="supervisor_agent", match_assignee=True)
            orders_path = os.path.join(base_dir, "orders.json")
            sim_res = paper_sim.submit_orders(
                orders_path=orders_path,
                risk_path=paths["risk"],
                prices_path=paths["prices"],
                portfolio_path=paths["paper_portfolio"],
                ledger_path=paths["paper_ledger"],
                journal_path=paths["journal"],
                config_path=paths["config"],
            )
            sym = (hyp_nodes[-1].get("payload") or {}).get("symbol", "") if hyp_nodes else ""
            sid = str_nodes[-1]["artifact_id"] if str_nodes else ""
            pex_lin = memory.record_lineage_artifact(
                "paper_execution",
                {"strategy_id": sid, "symbol": sym, "sim": sim_res, "task_id": t_pap["task_id"]},
                parent_ids=[rsk_nodes[-1]["artifact_id"]],
                base_dir=base_dir,
            )
            pex_nodes.append(pex_lin["artifact"])
            bus.complete_task(q_path, t_pap["task_id"], "succeeded", 0, stdout_tail="Resumed paper execution", output_reference=[pex_lin["artifact"]["artifact_id"]])
            resumed.append(t_pap["task_id"])

    # Resume monitoring if incomplete
    t_mon = by_type.get("agent.monitor")
    if t_mon and t_mon.get("status") not in ("succeeded", "completed", "cancelled"):
        bus.claim_next_task(q_path, worker_id="execution_monitoring_agent", match_assignee=True)
        mon_out = run_monitoring_agent(
            t_mon["task_id"], session_id,
            portfolio_path=paths["paper_portfolio"], ledger_path=paths["paper_ledger"],
            prices_path=paths["prices"], journal_path=paths["journal"], base_dir=base_dir,
        )
        bus.complete_task(q_path, t_mon["task_id"], "succeeded", 0, stdout_tail=mon_out["summary"])
        resumed.append(t_mon["task_id"])

    # Resume performance audit if incomplete
    t_prf = by_type.get("agent.performance")
    if t_prf and t_prf.get("status") not in ("succeeded", "completed", "cancelled"):
        bus.claim_next_task(q_path, worker_id="performance_audit_agent", match_assignee=True)
        parent_ids = [pex_nodes[-1]["artifact_id"]] if pex_nodes else []
        prf_out, perf_id = run_performance_agent(t_prf["task_id"], session_id, parent_artifact_ids=parent_ids, base_dir=base_dir)
        bus.complete_task(q_path, t_prf["task_id"], "succeeded", 0, stdout_tail=prf_out["summary"], output_reference=[perf_id])
        resumed.append(t_prf["task_id"])

    return {
        "ok": True,
        "objective_id": objective_id,
        "status": "COMPLETED",
        "skipped_tasks": skipped,
        "resumed_tasks": resumed,
        "tasks": _collect_objective_tasks(q_path, objective_id),
    }


def main(argv=None):
    p = argparse.ArgumentParser(description="Marcus Phase 2 Multi-Agent Runtime")
    sub = p.add_subparsers(dest="command", required=True)
    rt = sub.add_parser("run-task")
    rt.add_argument("--role", required=True)
    args = p.parse_args(argv)
    print(json.dumps({"role": args.role, "status": "ready"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
