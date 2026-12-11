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
import uuid
from datetime import datetime, timezone

import bus
import market_data
import paper_sim
from portfolio_risk_intel import PortfolioRiskIntelligence
from research_memory import ResearchMemoryStore
from research_orchestrator import ResearchOrchestrator
from research_reporter import build_structured_report
from strategy_experiment import run_strategy_experiment

UTC = timezone.utc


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
