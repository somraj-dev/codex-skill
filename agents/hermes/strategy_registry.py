#!/usr/bin/env python3
"""Persistent Strategy & Experiment Registry for MARCUS Phase 9.2.

Python 3.8+ standard-library only.
Stores strategy hypotheses, validated candidates, rejected strategies, and
reproducible experiment records under trader/state/phase9_2_strategies.json.
"""

import json
import os
from datetime import datetime, timezone

import bus

UTC = timezone.utc


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class StrategyRegistry(object):
    """Stores hypotheses, accepted strategies, rejected strategies, and experiments."""

    def __init__(self, base_dir="trader"):
        self.base_dir = base_dir
        self.path = os.path.join(base_dir, "state", "phase9_2_strategies.json")

    def _load(self):
        if not os.path.isfile(self.path):
            return {"strategies": [], "experiments": [], "updated_at": _utc_iso()}
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
            if isinstance(doc, dict):
                doc.setdefault("strategies", [])
                doc.setdefault("experiments", [])
                return doc
        except Exception:
            pass
        return {"strategies": [], "experiments": [], "updated_at": _utc_iso()}

    def _save(self, doc):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        doc["updated_at"] = _utc_iso()
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2)

    def save_strategy(self, record):
        with bus.FileLock(self.path):
            doc = self._load()
            sid = record.get("strategy_id")
            doc["strategies"] = [s for s in doc["strategies"] if s.get("strategy_id") != sid]
            doc["strategies"].append(record)
            self._save(doc)
        return record

    def save_experiment(self, exp_record):
        with bus.FileLock(self.path):
            doc = self._load()
            eid = exp_record.get("experiment_id")
            doc["experiments"] = [e for e in doc["experiments"] if e.get("experiment_id") != eid]
            doc["experiments"].append(exp_record)
            self._save(doc)
        return exp_record

    def list_strategies(self, status=None, limit=50):
        doc = self._load()
        items = list(doc.get("strategies") or [])
        if status:
            st_u = str(status).upper()
            items = [s for s in items if str(s.get("status", "")).upper() == st_u]
        return list(reversed(items[-limit:]))

    def get_strategy(self, strategy_id):
        for s in self._load().get("strategies") or []:
            if s.get("strategy_id") == strategy_id:
                return s
        return None

    def list_experiments(self, limit=50):
        doc = self._load()
        return list(reversed((doc.get("experiments") or [])[-limit:]))

    def get_experiment(self, experiment_id):
        for e in self._load().get("experiments") or []:
            if e.get("experiment_id") == experiment_id:
                return e
        return None

    def compare_experiments(self, id1, id2):
        e1 = self.get_experiment(id1)
        e2 = self.get_experiment(id2)
        if not e1 or not e2:
            return {"ok": False, "error": "One or both experiments not found ({0}, {1})".format(id1, id2)}
        oos1 = (e1.get("evaluation") or {}).get("out_of_sample") or {}
        oos2 = (e2.get("evaluation") or {}).get("out_of_sample") or {}
        return {
            "ok": True,
            "experiments": [id1, id2],
            "comparison": {
                id1: {"symbol": e1.get("symbol"), "strategy": e1.get("strategy"), "status": e1.get("status"), "oos_sharpe": oos1.get("sharpe_ratio"), "oos_return_pct": oos1.get("total_return_pct"), "max_dd_pct": oos1.get("max_drawdown_pct")},
                id2: {"symbol": e2.get("symbol"), "strategy": e2.get("strategy"), "status": e2.get("status"), "oos_sharpe": oos2.get("sharpe_ratio"), "oos_return_pct": oos2.get("total_return_pct"), "max_dd_pct": oos2.get("max_drawdown_pct")},
            },
        }
