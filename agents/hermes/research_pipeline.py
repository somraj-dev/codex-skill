#!/usr/bin/env python3
"""Controlled Research-to-Paper-Trading Pipeline for MARCUS Phase 9.2.

Python 3.8+ standard-library only.
Connects research -> strategy validation -> risk & critic review -> structured
report -> EXPLICIT user approval -> existing paper_sim.py + trader-risk/check.py
-> P&L reconciliation -> persistent research memory.

NEVER executes live orders. NEVER bypasses explicit approval or SHA-256 risk gates.
"""

import json
import os
import tempfile
import uuid
from datetime import datetime, timezone

import bus
import market_data
import paper_sim
from alert_manager import AlertManager
from market_data_validation import (
    build_market_data_request,
    compute_dataset_identity,
    evaluate_data_freshness,
    validate_ohlcv_dataset,
)
from nse_mcp_models import sanitize_untrusted_payload
from portfolio_risk_intel import PortfolioRiskIntelligence
from research_memory import ResearchMemoryStore
from research_orchestrator import ResearchOrchestrator
from research_reporter import build_structured_report
from strategy_discovery import STRATEGY_CATALOG
from strategy_experiment import run_strategy_experiment
from strategy_registry import (
    StrategyRegistry,
    build_strategy_candidate,
    validate_strategy_candidate,
)
from task_lifecycle import PersistentTaskRegistry

UTC = timezone.utc
PIPELINE_VERSION = "10.5.0"

PIPELINE_STATES = (
    "RESEARCH_REQUESTED",
    "RESEARCHING",
    "CANDIDATES_GENERATED",
    "CANDIDATES_VALIDATED",
    "DATA_VALIDATED",
    "BACKTESTING",
    "ROBUSTNESS_TESTING",
    "RISK_REVIEW",
    "COMPLETED",
    "REJECTED",
    "FAILED",
    "CANCELLED",
)

RESEARCH_DECISIONS = (
    "RESEARCH_APPROVED",
    "RESEARCH_CONDITIONAL",
    "RESEARCH_REJECTED",
    "INSUFFICIENT_EVIDENCE",
)


def _atomic_write_json(path, payload):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".p10_pip_", suffix=".json", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def evaluate_research_risk(experiment_doc, data_freshness="DELAYED", data_validation="VALID", conflicts=None):
    """Deterministic research risk-review gate (never grants trade execution permission)."""
    if not experiment_doc or not experiment_doc.get("ok"):
        return {
            "decision": "INSUFFICIENT_EVIDENCE",
            "research_only": True,
            "execution_authorized": False,
            "reasons": ["Experiment failed or lacked valid data"],
            "warnings": [],
        }

    ev = experiment_doc.get("evaluation") or {}
    oos = ev.get("out_of_sample") or {}
    rob = experiment_doc.get("robustness") or {}
    tstats = oos.get("trade_stats") or {}

    dd = oos.get("max_drawdown_pct")
    consec = int(tstats.get("max_consecutive_losses") or 0)
    trades = int(oos.get("trades") or 0)
    sharpe = oos.get("sharpe_ratio")
    cost_fragile = bool((rob.get("execution_sensitivity") or {}).get("cost_fragile"))
    param_unstable = bool((rob.get("parameter_sensitivity") or {}).get("unstable"))

    reasons = []
    warnings = list(ev.get("warnings") or [])

    if trades < 3:
        reasons.append("Insufficient out-of-sample trade count ({0} < 3)".format(trades))
    if dd is not None and float(dd) > 20.0:
        reasons.append("Out-of-sample max drawdown {0}% > 20%".format(dd))
    if sharpe is None or float(sharpe) < 0.25:
        reasons.append("Out-of-sample Sharpe {0} < 0.25".format(sharpe))
    if consec >= 5:
        warnings.append("Elevated consecutive losses ({0})".format(consec))
    if cost_fragile:
        warnings.append("Strategy turns negative under 3x transaction costs")
    if param_unstable:
        warnings.append("Parameter sensitivity unstable (Sharpe spread > 1.5)")
    if str(data_freshness).upper() in ("STALE", "UNKNOWN"):
        warnings.append("Data freshness is {0}".format(data_freshness))
    if str(data_validation).upper() == "DEGRADED":
        warnings.append("Dataset quality is DEGRADED")
    if conflicts:
        warnings.append("{0} agent contradiction(s) detected".format(len(conflicts)))

    if trades < 3:
        decision = "INSUFFICIENT_EVIDENCE"
    elif reasons:
        decision = "RESEARCH_REJECTED"
    elif warnings:
        decision = "RESEARCH_CONDITIONAL"
    else:
        decision = "RESEARCH_APPROVED"

    return {
        "decision": decision,
        "research_only": True,
        "execution_authorized": False,
        "reasons": reasons,
        "warnings": warnings,
        "metrics_reviewed": {
            "oos_sharpe": sharpe,
            "oos_max_drawdown_pct": dd,
            "oos_trades": trades,
            "max_consecutive_losses": consec,
            "cost_fragile": cost_fragile,
            "param_unstable": param_unstable,
        },
    }


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class ResearchToPaperPipeline(object):
    """End-to-end research-to-paper-experiment coordinator."""

    def __init__(self, base_dir="trader", permissions_path="agents/hermes/permissions.yaml"):
        self.base_dir = base_dir
        self.permissions_path = permissions_path
        self.experiments_path = os.path.join(base_dir, "state", "paper_experiments.json")
        self.orchestrator = ResearchOrchestrator(base_dir=base_dir, permissions_path=permissions_path)
        self.memory = ResearchMemoryStore(base_dir=base_dir)
        self.risk_intel = PortfolioRiskIntelligence(base_dir=base_dir)

    def _load_experiments(self):
        if not os.path.isfile(self.experiments_path):
            return {"experiments": []}
        try:
            with open(self.experiments_path, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
            if isinstance(doc, dict) and isinstance(doc.get("experiments"), list):
                return doc
        except Exception:
            pass
        return {"experiments": []}

    def _save_experiment(self, rec):
        os.makedirs(os.path.dirname(self.experiments_path), exist_ok=True)
        with bus.FileLock(self.experiments_path):
            doc = self._load_experiments()
            doc["experiments"] = [e for e in doc["experiments"] if e.get("paper_exp_id") != rec.get("paper_exp_id")]
            doc["experiments"].append(rec)
            doc["updated_at"] = _utc_iso()
            with open(self.experiments_path, "w", encoding="utf-8") as fh:
                json.dump(doc, fh, indent=2)

    def _check_safety_invariants(self):
        if not os.path.isfile(self.permissions_path):
            return False, "Missing permissions.yaml"
        perms = bus.load_permissions(self.permissions_path)
        if perms.get("live_trading") is True or perms.get("autonomous_order_execution") is True or perms.get("modify_risk_limits") is True:
            return False, "Safety invariant violation in permissions.yaml"
        return True, None

    def prepare_paper_experiment(self, objective, symbol, market="us", strategy="momentum_breakout", offline_bars=None):
        """Run stages 1-8 of the pipeline and await explicit user approval."""
        ok, err = self._check_safety_invariants()
        if not ok:
            return {"ok": False, "status": "BLOCKED", "error": err}

        # Enforce data validation before strategy evaluation
        data_validation = None
        if offline_bars:
            reg = market_data.ProviderRegistry(base_dir=self.base_dir)
            data_validation = reg.validate_ohlcv_series(offline_bars, symbol)
            if data_validation.get("validation_status") == "INVALID":
                return {"ok": False, "status": "INVALID_DATA", "error": "Input bars failed OHLCV validation.", "data_validation": data_validation}

        bars_map = {symbol: offline_bars} if offline_bars else None
        task_doc = self.orchestrator.run_investigation(
            objective=objective,
            symbols=[symbol],
            market=market,
            strategy=strategy,
            offline_bars_map=bars_map,
        )

        strat_eval = None
        if offline_bars:
            exp = run_strategy_experiment(symbol, market, offline_bars, strategy)
            strat_eval = exp.get("evaluation")

        port_risk = self.risk_intel.risk_report()
        rep = build_structured_report(
            objective=objective,
            task_doc=task_doc,
            strategy_eval=strat_eval,
            portfolio_risk=port_risk,
            report_dir=os.path.join(self.base_dir, "reports"),
            save_files=True,
        )

        paper_exp_id = "PEXP-{0}".format(uuid.uuid4().hex[:8].upper())
        exp_rec = {
            "paper_exp_id": paper_exp_id,
            "order_id": "PORD-{0}".format(uuid.uuid4().hex[:8].upper()),
            "client_order_id": "marcus-{0}".format(paper_exp_id.lower()),
            "research_task_id": task_doc["task_id"],
            "memory_record_id": task_doc.get("memory_record_id"),
            "objective": objective,
            "symbol": symbol,
            "market": market,
            "strategy": strategy,
            "status": "AWAITING_USER_APPROVAL",
            "lifecycle_state": "AWAITING_APPROVAL",
            "lifecycle_history": [
                {"state": "PROPOSED", "timestamp": _utc_iso()},
                {"state": "AWAITING_APPROVAL", "timestamp": _utc_iso()},
            ],
            "data_validation": data_validation,
            "report_paths": rep["paths"],
            "strategy_evaluation": strat_eval,
            "created_at": _utc_iso(),
        }
        self._save_experiment(exp_rec)
        return {"ok": True, "experiment": exp_rec, "report": rep["report"]}

    def execute_approved_paper_experiment(self, paper_exp_id, order, explicit_yes=False, today_str=None):
        """Execute a prepared paper experiment ONLY after explicit user 'yes' and SHA-256 risk pass."""
        ok, err = self._check_safety_invariants()
        if not ok:
            return {"ok": False, "status": "BLOCKED", "error": err}
        if explicit_yes is not True:
            return {
                "ok": False,
                "status": "APPROVAL_REQUIRED",
                "error": "Explicit user approval (explicit_yes=True) is required before paper execution.",
            }

        doc = self._load_experiments()
        target = None
        for e in doc["experiments"]:
            if e.get("paper_exp_id") == paper_exp_id:
                target = e
                break
        if target is None:
            return {"ok": False, "status": "NOT_FOUND", "error": "Paper experiment not found: {0}".format(paper_exp_id)}
        if target.get("status") == "EXECUTED":
            return {"ok": False, "status": "DUPLICATE_BLOCKED", "error": "Experiment {0} already executed (duplicate protection).".format(paper_exp_id)}

        # Delegate to existing paper_sim.submit_orders (enforces risk.json SHA-256 PASS)
        orders_path = os.path.join(self.base_dir, "orders.json")
        os.makedirs(os.path.dirname(orders_path), exist_ok=True)
        with open(orders_path, "w", encoding="utf-8") as fh:
            json.dump({"orders": [order], "paper_exp_id": paper_exp_id}, fh, indent=2)
        try:
            sim_res = paper_sim.submit_orders(
                orders_path=orders_path,
                risk_path=os.path.join(self.base_dir, "state", "risk.json"),
                prices_path=os.path.join(self.base_dir, "prices.json"),
                portfolio_path=os.path.join(self.base_dir, "state", "paper_sim_portfolio.json"),
                ledger_path=os.path.join(self.base_dir, "state", "paper_sim_ledger.json"),
                journal_path=os.path.join(self.base_dir, "state", "journal.json"),
                config_path=os.path.join(self.base_dir, "config.json"),
                today_str=today_str,
            )
        except Exception as exc:
            target["status"] = "RISK_BLOCKED"
            target["error"] = str(exc)
            self._save_experiment(target)
            return {"ok": False, "status": "RISK_BLOCKED", "error": str(exc)}

        target["status"] = "EXECUTED"
        target["lifecycle_state"] = "FILLED" if (sim_res.get("filled_count") or sim_res.get("executed")) else "SUBMITTED"
        target.setdefault("lifecycle_history", []).extend([
            {"state": "APPROVED", "timestamp": _utc_iso(), "explicit_yes": True},
            {"state": "RISK_CHECK", "timestamp": _utc_iso(), "verdict": "PASS"},
            {"state": "SUBMITTED", "timestamp": _utc_iso()},
            {"state": target["lifecycle_state"], "timestamp": _utc_iso()},
        ])
        target["approval_record"] = {"explicit_yes": True, "approved_at": _utc_iso()}
        target["paper_sim_result"] = sim_res
        target["executed_at"] = _utc_iso()
        self._save_experiment(target)

        self.memory.create_record(
            objective="Paper experiment {0}: {1}".format(paper_exp_id, target["objective"]),
            record_type="paper_experiment",
            status="COMPLETED",
            epistemic_label="VERIFIED",
            symbols=[target["symbol"]],
            strategies=[target["strategy"]],
            strategy_run_refs=[paper_exp_id],
            summary="Executed approved paper experiment {0} via paper_sim.".format(paper_exp_id),
            findings={"order": order, "paper_sim_result": sim_res},
            provenance={"source": "research_pipeline", "run_id": paper_exp_id, "provider": "paper_sim"},
        )
        return {"ok": True, "status": "EXECUTED", "experiment": target, "paper_sim_result": sim_res}



class ResearchToBacktestPipeline(object):
    """Stage 5 controlled, reproducible Research-to-Backtest Validation Gate."""

    def __init__(self, base_dir="trader", permissions_path="agents/hermes/permissions.yaml"):
        self.base_dir = base_dir
        self.permissions_path = permissions_path
        self.pipelines_path = os.path.join(base_dir, "state", "research_pipelines.json")
        self.orchestrator = ResearchOrchestrator(base_dir=base_dir, permissions_path=permissions_path)
        self.memory = ResearchMemoryStore(base_dir=base_dir)
        self.alerts = AlertManager(base_dir=base_dir)
        self.strategy_reg = StrategyRegistry(base_dir=base_dir)
        self.task_reg = PersistentTaskRegistry(base_dir=base_dir)

    def _load_doc(self):
        if not os.path.isfile(self.pipelines_path):
            return {"pipelines": []}
        try:
            with open(self.pipelines_path, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
            if isinstance(doc, dict) and isinstance(doc.get("pipelines"), list):
                return doc
        except Exception:
            corrupt = "{0}.corrupt.{1}".format(self.pipelines_path, datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"))
            try:
                os.replace(self.pipelines_path, corrupt)
            except OSError:
                pass
        return {"pipelines": []}

    def _save_pipeline(self, rec):
        with bus.FileLock(self.pipelines_path):
            doc = self._load_doc()
            pid = rec.get("pipeline_id")
            doc["pipelines"] = [p for p in doc["pipelines"] if p.get("pipeline_id") != pid]
            doc["pipelines"].append(rec)
            doc["pipelines"] = doc["pipelines"][-100:]
            doc["updated_at"] = _utc_iso()
            _atomic_write_json(self.pipelines_path, doc)

    def list_pipelines(self, limit=25):
        with bus.FileLock(self.pipelines_path):
            doc = self._load_doc()
        return list(reversed((doc.get("pipelines") or [])[-max(1, int(limit)):]))

    def get_pipeline(self, pipeline_id):
        for p in self.list_pipelines(limit=100):
            if p.get("pipeline_id") == pipeline_id:
                return p
        return None

    def cancel_pipeline(self, pipeline_id, reason="Cancelled by user"):
        p = self.get_pipeline(pipeline_id)
        if not p:
            return {"ok": False, "error": "Pipeline not found: {0}".format(pipeline_id)}
        if p.get("status") in ("COMPLETED", "CANCELLED", "REJECTED"):
            return {"ok": False, "error": "Pipeline {0} is already {1}".format(pipeline_id, p.get("status"))}
        if p.get("task_id"):
            self.task_reg.request_cancel(p["task_id"], reason=reason)
        p["cancel_requested"] = True
        p["status"] = "CANCELLED"
        p["completed_at"] = _utc_iso()
        p["failure_reason"] = reason
        p.setdefault("stage_history", []).append({"state": "CANCELLED", "timestamp": _utc_iso(), "note": reason})
        self._save_pipeline(p)
        return {"ok": True, "pipeline": p}

    def _transition(self, rec, state, note=""):
        rec["status"] = state
        rec["updated_at"] = _utc_iso()
        rec.setdefault("stage_history", []).append({"state": state, "timestamp": rec["updated_at"], "note": note})
        self._save_pipeline(rec)

    def _check_cancelled(self, rec):
        cur = self.get_pipeline(rec["pipeline_id"])
        if cur and (cur.get("cancel_requested") or cur.get("status") == "CANCELLED"):
            return True
        if rec.get("task_id") and self.task_reg.is_cancel_requested(rec["task_id"]):
            return True
        return False

    def run(
        self,
        objective,
        symbol,
        market="us",
        timeframe="1d",
        strategy_name="momentum_breakout",
        params=None,
        offline_bars=None,
        idempotency_key=None,
        reject_stale=True,
    ):
        """Execute full Stage 5 Research-to-Backtest Validation Gate."""
        if not os.path.isfile(self.permissions_path):
            return {"ok": False, "status": "FAILED", "error": "Missing permissions.yaml"}
        perms = bus.load_permissions(self.permissions_path)
        if perms.get("live_trading") or perms.get("autonomous_order_execution") or perms.get("modify_risk_limits"):
            return {"ok": False, "status": "FAILED", "error": "Safety invariant violation in permissions.yaml"}

        if idempotency_key:
            for existing in self.list_pipelines(limit=100):
                if existing.get("idempotency_key") == idempotency_key:
                    return existing

        sym = market_data.normalize_market_symbol(symbol)
        pid = "PIP-{0}".format(uuid.uuid4().hex[:8].upper())
        trec, _ = self.task_reg.create_task("research.pipeline", str(objective), metadata={"pipeline_id": pid, "symbol": sym})
        tid = trec["task_id"]

        rec = {
            "ok": False,
            "pipeline_version": PIPELINE_VERSION,
            "pipeline_id": pid,
            "idempotency_key": idempotency_key,
            "task_id": tid,
            "objective": sanitize_untrusted_payload(str(objective or "")),
            "symbol": sym,
            "market": str(market or "us").lower(),
            "timeframe": str(timeframe or "1d"),
            "strategy_name": str(strategy_name),
            "params": dict(params or {}),
            "status": "RESEARCH_REQUESTED",
            "cancel_requested": False,
            "created_at": _utc_iso(),
            "updated_at": _utc_iso(),
            "completed_at": None,
            "stage_history": [{"state": "RESEARCH_REQUESTED", "timestamp": _utc_iso(), "note": "Pipeline created"}],
            "memory_hits": [],
            "related_event_ids": [],
            "candidate": None,
            "dataset_identity": None,
            "provider": None,
            "freshness": None,
            "experiment_id": None,
            "risk_review": None,
            "decision": None,
            "failure_reason": None,
            "report_paths": {},
        }
        self._save_pipeline(rec)

        # 1. RESEARCHING
        self._transition(rec, "RESEARCHING", "Retrieving memory, events, and running research orchestrator")
        mem_hits = self.memory.search(symbol=sym, limit=5)
        rec["memory_hits"] = [h["record"]["record_id"] for h in mem_hits]
        rel_events = self.alerts.list_events(symbol=sym, limit=10)
        rec["related_event_ids"] = [e.get("event_id") for e in rel_events if e.get("event_id")]

        if self._check_cancelled(rec):
            return self.cancel_pipeline(pid, "Cancelled during RESEARCHING")["pipeline"]

        # 2. CANDIDATES_GENERATED & CANDIDATES_VALIDATED
        spec = next((c for c in STRATEGY_CATALOG if c["strategy"] == strategy_name), STRATEGY_CATALOG[0])
        cand = build_strategy_candidate(
            strategy_name=strategy_name,
            symbol=sym,
            market=rec["market"],
            category=spec["category"],
            timeframe=rec["timeframe"],
            params=rec["params"] or spec["params"],
            entry_conditions=spec["entry"],
            exit_conditions=spec["exit"],
            required_indicators=spec["indicators"],
            related_event_ids=rec["related_event_ids"],
        )
        rec["candidate"] = cand
        self._transition(rec, "CANDIDATES_GENERATED", "Generated candidate {0}".format(cand["strategy_id"]))

        # 3. DATA_VALIDATED (Stage 2 Gate)
        if offline_bars is not None:
            val_res = validate_ohlcv_dataset(offline_bars, sym, interval=rec["timeframe"])
            bars = val_res.get("clean_bars") or []
            latest_ts = (bars[-1].get("timestamp_utc") or bars[-1].get("timestamp")) if bars else None
            fresh_res = evaluate_data_freshness(latest_ts, rec["market"], data_status="HISTORICAL")
            provider_used = "offline_fixture"
            fresh_status = fresh_res.get("freshness_status", "HISTORICAL")
            ds_id = compute_dataset_identity(bars, provider=provider_used, symbol=sym, exchange=rec["market"].upper(), timeframe=rec["timeframe"])
        else:
            mreg = market_data.ProviderRegistry(base_dir=self.base_dir)
            md_resp = mreg.fetch_market_data(build_market_data_request(sym, timeframe=rec["timeframe"], range_str="1y"))
            val_res = {"validation_status": md_resp.get("validation_status", "INVALID"), "errors": md_resp.get("errors", [])}
            bars = md_resp.get("bars") or []
            provider_used = md_resp.get("provider", "NONE")
            fresh_status = md_resp.get("freshness_status", "UNKNOWN")
            ds_id = md_resp.get("dataset_identity")

        rec["provider"] = provider_used
        rec["freshness"] = fresh_status
        rec["dataset_identity"] = ds_id

        ok_cand, cand_reasons = validate_strategy_candidate(cand, bars=bars, dataset_validation_status=val_res.get("validation_status"))
        if not ok_cand:
            rec["failure_reason"] = "; ".join(cand_reasons)
            rec["decision"] = "INSUFFICIENT_EVIDENCE" if any("Insufficient" in r for r in cand_reasons) else "RESEARCH_REJECTED"
            rec["completed_at"] = _utc_iso()
            self._transition(rec, "REJECTED", rec["failure_reason"])
            return rec
        self._transition(rec, "CANDIDATES_VALIDATED", "Candidate {0} validated".format(cand["strategy_id"]))

        if val_res.get("validation_status") in ("INVALID", "INSUFFICIENT_DATA") or (reject_stale and fresh_status == "STALE"):
            rec["failure_reason"] = "Data validation gate rejected dataset (val={0}, freshness={1})".format(val_res.get("validation_status"), fresh_status)
            rec["decision"] = "RESEARCH_REJECTED"
            rec["completed_at"] = _utc_iso()
            self._transition(rec, "REJECTED", rec["failure_reason"])
            return rec
        self._transition(rec, "DATA_VALIDATED", "Stage 2 dataset validated ({0})".format((ds_id or {}).get("dataset_id", "")))

        if self._check_cancelled(rec):
            return self.cancel_pipeline(pid, "Cancelled before BACKTESTING")["pipeline"]

        # 4. BACKTESTING & ROBUSTNESS_TESTING
        self._transition(rec, "BACKTESTING", "Running IS/OOS backtest & Stage 3-4 orchestrator")
        task_doc = self.orchestrator.run_investigation(
            objective=rec["objective"],
            symbols=[sym],
            market=rec["market"],
            strategy=strategy_name,
            offline_bars_map={sym: bars},
        )
        exp = run_strategy_experiment(
            symbol=sym,
            market=rec["market"],
            bars=bars,
            strategy_name=strategy_name,
            params=rec["params"] or spec["params"],
            strategy_id=cand["strategy_id"],
            strategy_version=cand["version"],
            provider=provider_used,
            freshness=fresh_status,
            related_event_ids=rec["related_event_ids"],
            task_id=tid,
            base_dir=self.base_dir,
        )
        self.strategy_reg.save_experiment(exp)
        rec["experiment_id"] = exp.get("experiment_id")
        self._transition(rec, "ROBUSTNESS_TESTING", "Walk-forward, parameter & execution sensitivity complete")

        # 5. RISK_REVIEW
        risk_rev = evaluate_research_risk(
            exp,
            data_freshness=fresh_status,
            data_validation=val_res.get("validation_status"),
            conflicts=task_doc.get("conflicts"),
        )
        rec["risk_review"] = risk_rev
        rec["decision"] = risk_rev["decision"]
        self._transition(rec, "RISK_REVIEW", "Decision: {0}".format(risk_rev["decision"]))

        # 6. COMPLETED + Report + Memory
        rep = build_structured_report(
            objective=rec["objective"],
            task_doc=task_doc,
            strategy_eval=exp.get("evaluation"),
            report_dir=os.path.join(self.base_dir, "reports"),
            save_files=True,
        )
        rec["report_paths"] = rep["paths"]
        rec["ok"] = True
        rec["completed_at"] = _utc_iso()
        self._transition(rec, "COMPLETED", "Pipeline completed with decision {0}".format(rec["decision"]))

        self.memory.create_record(
            objective=rec["objective"],
            record_type="conclusion",
            status="COMPLETED",
            epistemic_label="MODEL-GENERATED",
            symbols=[sym],
            strategies=[strategy_name],
            strategy_run_refs=[pid, rec["experiment_id"]],
            summary="Pipeline {0} -> {1} (experiment={2})".format(pid, rec["decision"], rec["experiment_id"]),
            findings={"pipeline_id": pid, "decision": rec["decision"], "risk_review": risk_rev},
            provenance={"source": "research_pipeline_v10", "run_id": pid, "provider": provider_used},
        )
        return rec
