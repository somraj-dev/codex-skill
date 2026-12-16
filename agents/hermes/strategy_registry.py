#!/usr/bin/env python3
"""MARCUS Phase 10 Stage 4 — Persistent Strategy & Experiment Registry.

Python 3.8+ standard-library only.
Stores versioned strategy candidates, lifecycle transitions, and reproducible
experiment records under trader/state/phase9_2_strategies.json with FileLock
and atomic writes.
"""

import hashlib
import json
import os
import tempfile
import uuid
from datetime import datetime, timezone

import bus

UTC = timezone.utc

STRATEGY_CATEGORIES = (
    "MOMENTUM",
    "MEAN_REVERSION",
    "VOLATILITY",
    "STATISTICAL",
    "MARKET_REGIME",
)

STRATEGY_LIFECYCLE = (
    "DISCOVERED",
    "VALIDATED",
    "UNDER_EVALUATION",
    "RESEARCH_ACCEPTED",
    "REJECTED",
    "DEPRECATED",
    "ARCHIVED",
)

SUPPORTED_TIMEFRAMES = ("1d", "1wk", "5m", "15m", "1h")
SUPPORTED_MARKETS = ("us", "nse", "bse")


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def compute_config_identity(strategy_name, params, symbol, timeframe="1d"):
    raw = json.dumps(
        {"strategy": str(strategy_name), "params": dict(params or {}), "symbol": str(symbol).upper(), "timeframe": str(timeframe)},
        sort_keys=True, separators=(",", ":"),
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _atomic_write_json(path, payload):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".p10_str_", suffix=".json", dir=parent)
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


def build_strategy_candidate(
    strategy_name,
    symbol,
    market="us",
    category="MOMENTUM",
    timeframe="1d",
    params=None,
    description="",
    entry_conditions="",
    exit_conditions="",
    required_indicators=None,
    min_bars=40,
    discovery_source="strategy_discovery",
    explanation=None,
    related_event_ids=None,
    version="1.0.0",
    strategy_id=None,
):
    now = _utc_iso()
    cat = str(category or "MOMENTUM").upper()
    if cat not in STRATEGY_CATEGORIES:
        cat = "MOMENTUM"
    sym_u = str(symbol or "").strip().upper()
    exch = "NSE" if (sym_u.endswith(".NS") or sym_u.startswith("^NSE") or market == "nse") else "US_EQUITIES"
    cfg_id = compute_config_identity(strategy_name, params, sym_u, timeframe)
    return {
        "strategy_id": strategy_id or "STR-{0}".format(uuid.uuid4().hex[:8].upper()),
        "strategy_name": str(strategy_name),
        "category": cat,
        "description": str(description or "{0} on {1}".format(strategy_name, sym_u)),
        "market": str(market or "us").lower(),
        "exchange": exch,
        "symbol": sym_u,
        "supported_instruments": [sym_u],
        "timeframe": str(timeframe or "1d"),
        "supported_timeframes": list(SUPPORTED_TIMEFRAMES),
        "min_bars": int(min_bars),
        "entry_conditions": str(entry_conditions or "Rule-based signal entry"),
        "exit_conditions": str(exit_conditions or "Rule-based signal exit / stop"),
        "position_sizing": {"method": "fixed_fractional", "max_position_pct": 25.0},
        "required_indicators": list(required_indicators or []),
        "params": dict(params or {}),
        "risk_assumptions": {"commission_per_trade": 1.0, "slippage_bps": 5.0, "long_only": True},
        "version": str(version),
        "config_identity": cfg_id,
        "created_at": now,
        "updated_at": now,
        "discovery_source": str(discovery_source),
        "explanation": dict(explanation or {}),
        "related_event_ids": list(related_event_ids or []),
        "validation_status": "PENDING",
        "status": "DISCOVERED",
        "epistemic_label": "HYPOTHESIS",
        "history": [{"status": "DISCOVERED", "version": str(version), "timestamp": now, "note": "Candidate discovered"}],
    }


def validate_strategy_candidate(candidate, bars=None, dataset_validation_status=None):
    """Validate strategy compatibility, parameters, timeframe, and data requirements."""
    reasons = []
    if not isinstance(candidate, dict):
        return False, ["Candidate must be a dict"]
    sym = str(candidate.get("symbol") or "").strip().upper()
    if not sym or len(sym) > 24:
        reasons.append("Invalid or missing symbol")
    mkt = str(candidate.get("market") or "").lower()
    if mkt not in SUPPORTED_MARKETS:
        reasons.append("Unsupported market: {0}".format(mkt))
    tf = str(candidate.get("timeframe") or "1d")
    if tf not in SUPPORTED_TIMEFRAMES:
        reasons.append("Unsupported timeframe: {0}".format(tf))
    exch = str(candidate.get("exchange") or "").upper()
    if mkt == "nse" and exch not in ("NSE", "BSE"):
        reasons.append("Incompatible exchange '{0}' for NSE market".format(exch))
    params = candidate.get("params") or {}
    for k, v in params.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            if "lookback" in k and v <= 0:
                reasons.append("Invalid parameter {0}={1} (must be > 0)".format(k, v))
            if k == "fast" and "slow" in params and v >= params["slow"]:
                reasons.append("Invalid SMA parameters: fast ({0}) >= slow ({1})".format(v, params["slow"]))
    if dataset_validation_status and str(dataset_validation_status).upper() in ("INVALID", "INSUFFICIENT_DATA"):
        reasons.append("Dataset validation failed: {0}".format(dataset_validation_status))
    min_b = int(candidate.get("min_bars", 40))
    if bars is not None and len(bars) < min_b:
        reasons.append("Insufficient historical bars ({0} < {1})".format(len(bars), min_b))
    return (len(reasons) == 0), reasons


class StrategyRegistry(object):
    """Stores versioned strategy candidates, lifecycle history, and reproducible experiments."""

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
        doc["updated_at"] = _utc_iso()
        _atomic_write_json(self.path, doc)

    def save_strategy(self, record, prevent_duplicate_config=False):
        with bus.FileLock(self.path):
            doc = self._load()
            sid = record.get("strategy_id")
            cfg_id = record.get("config_identity")
            if prevent_duplicate_config and cfg_id:
                for ex in doc["strategies"]:
                    if ex.get("config_identity") == cfg_id and ex.get("strategy_id") != sid:
                        return ex
            doc["strategies"] = [s for s in doc["strategies"] if s.get("strategy_id") != sid]
            doc["strategies"].append(record)
            self._save(doc)
        return record

    def update_strategy_status(self, strategy_id, new_status, note="", new_version=None):
        with bus.FileLock(self.path):
            doc = self._load()
            target = None
            for s in doc["strategies"]:
                if s.get("strategy_id") == strategy_id:
                    target = s
                    break
            if target is None:
                return {"ok": False, "error": "Strategy not found: {0}".format(strategy_id)}
            now = _utc_iso()
            if new_version:
                target["version"] = str(new_version)
            target["status"] = str(new_status).upper()
            target["updated_at"] = now
            target.setdefault("history", []).append({
                "status": target["status"],
                "version": target.get("version", "1.0.0"),
                "timestamp": now,
                "note": str(note or ""),
            })
            self._save(doc)
            return {"ok": True, "strategy": target}

    def save_experiment(self, exp_record):
        with bus.FileLock(self.path):
            doc = self._load()
            idem = exp_record.get("idempotency_key")
            if idem:
                for ex in doc["experiments"]:
                    if ex.get("idempotency_key") == idem:
                        return ex
            eid = exp_record.get("experiment_id")
            doc["experiments"] = [e for e in doc["experiments"] if e.get("experiment_id") != eid]
            doc["experiments"].append(exp_record)
            self._save(doc)
        return exp_record

    def list_strategies(self, status=None, category=None, limit=50):
        doc = self._load()
        items = list(doc.get("strategies") or [])
        if status:
            st_u = str(status).upper()
            items = [s for s in items if str(s.get("status", "")).upper() == st_u]
        if category:
            cat_u = str(category).upper()
            items = [s for s in items if str(s.get("category", "")).upper() == cat_u]
        return list(reversed(items[-limit:]))

    def get_strategy(self, strategy_id):
        for s in self._load().get("strategies") or []:
            if s.get("strategy_id") == strategy_id:
                return s
        return None

    def list_experiments(self, strategy_id=None, symbol=None, limit=50):
        doc = self._load()
        items = list(doc.get("experiments") or [])
        if strategy_id:
            items = [e for e in items if e.get("strategy_id") == strategy_id]
        if symbol:
            sym_u = str(symbol).upper()
            items = [e for e in items if str(e.get("symbol", "")).upper() == sym_u]
        return list(reversed(items[-limit:]))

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
        ds1 = (e1.get("dataset_identity") or {}).get("sha256")
        ds2 = (e2.get("dataset_identity") or {}).get("sha256")
        comparable_dataset = bool(ds1 and ds2 and ds1 == ds2)
        comparable_assumptions = (e1.get("assumptions") == e2.get("assumptions"))
        warnings = []
        if not comparable_dataset:
            warnings.append("Datasets differ materially (different SHA-256 dataset identity); comparison is not apples-to-apples.")
        if not comparable_assumptions:
            warnings.append("Execution/cost assumptions differ between experiments.")
        return {
            "ok": True,
            "experiments": [id1, id2],
            "comparable_dataset": comparable_dataset,
            "comparable_assumptions": comparable_assumptions,
            "warnings": warnings,
            "comparison": {
                id1: {
                    "symbol": e1.get("symbol"), "strategy": e1.get("strategy"), "status": e1.get("status"),
                    "oos_sharpe": oos1.get("sharpe_ratio"), "oos_sortino": oos1.get("sortino_ratio"),
                    "oos_calmar": oos1.get("calmar_ratio"), "oos_return_pct": oos1.get("total_return_pct"),
                    "max_dd_pct": oos1.get("max_drawdown_pct"), "trades": oos1.get("trades"),
                },
                id2: {
                    "symbol": e2.get("symbol"), "strategy": e2.get("strategy"), "status": e2.get("status"),
                    "oos_sharpe": oos2.get("sharpe_ratio"), "oos_sortino": oos2.get("sortino_ratio"),
                    "oos_calmar": oos2.get("calmar_ratio"), "oos_return_pct": oos2.get("total_return_pct"),
                    "max_dd_pct": oos2.get("max_drawdown_pct"), "trades": oos2.get("trades"),
                },
            },
        }
