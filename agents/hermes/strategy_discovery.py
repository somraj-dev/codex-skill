#!/usr/bin/env python3
"""MARCUS Phase 10 Stage 4 — Evidence-Driven Strategy Discovery Engine.

Python 3.8+ standard-library only.
Generates explainable strategy candidates across supported categories,
validates them against Stage 2 datasets and Stage 3 event context,
executes reproducible experiments, ranks candidates transparently, and
persists everything to StrategyRegistry & ResearchMemoryStore.
"""

from datetime import datetime, timezone

import market_data
from alert_manager import AlertManager
from market_data_validation import build_market_data_request
from research_memory import ResearchMemoryStore
from strategy_evaluation import rank_strategy_candidates
from strategy_experiment import run_strategy_experiment
from strategy_registry import (
    StrategyRegistry,
    build_strategy_candidate,
    validate_strategy_candidate,
)

UTC = timezone.utc

STRATEGY_CATALOG = [
    {
        "strategy": "momentum_breakout",
        "category": "MOMENTUM",
        "params": {"lookback": 10, "exit_lookback": 5},
        "entry": "Close breaks above 10-bar rolling high",
        "exit": "Close breaks below 5-bar rolling low",
        "indicators": ["rolling_high_10", "rolling_low_5"],
        "target_conditions": "Trending or breakout regime",
    },
    {
        "strategy": "momentum_breakout",
        "category": "MOMENTUM",
        "params": {"lookback": 15, "exit_lookback": 7},
        "entry": "Close breaks above 15-bar rolling high",
        "exit": "Close breaks below 7-bar rolling low",
        "indicators": ["rolling_high_15", "rolling_low_7"],
        "target_conditions": "Sustained directional trend",
    },
    {
        "strategy": "sma_cross",
        "category": "MARKET_REGIME",
        "params": {"fast": 5, "slow": 20},
        "entry": "5-bar SMA crosses above 20-bar SMA",
        "exit": "5-bar SMA crosses below 20-bar SMA",
        "indicators": ["sma_5", "sma_20"],
        "target_conditions": "Low-noise trend-following regime",
    },
    {
        "strategy": "mean_reversion_zscore",
        "category": "MEAN_REVERSION",
        "params": {"lookback": 20, "entry_z": 1.5, "exit_z": 0.0},
        "entry": "20-bar rolling z-score <= -1.5",
        "exit": "20-bar rolling z-score reverts >= 0.0",
        "indicators": ["zscore_20"],
        "target_conditions": "Range-bound / mean-reverting regime",
    },
]

CANDIDATE_GRID = [{"strategy": c["strategy"], "params": c["params"]} for c in STRATEGY_CATALOG]


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class StrategyDiscoveryEngine(object):
    """Discovers, validates, experiments, ranks, and records strategy candidates."""

    def __init__(self, base_dir="trader"):
        self.base_dir = base_dir
        self.registry = StrategyRegistry(base_dir=base_dir)
        self.memory = ResearchMemoryStore(base_dir=base_dir)
        self.alerts = AlertManager(base_dir=base_dir)

    def discover(self, objective="Strategy discovery", symbols=None, market="us", offline_bars_map=None, task_id=None):
        obj_str = str(objective or "Strategy discovery").strip()
        is_nse = ("nse" in obj_str.lower()) or ("india" in obj_str.lower()) or ("nifty" in obj_str.lower()) or (market == "nse")
        mkt = "nse" if is_nse else "us"
        syms = [market_data.normalize_market_symbol(s) for s in (symbols or (["RELIANCE.NS", "TCS.NS"] if mkt == "nse" else ["SPY", "AAPL"]))]

        data_map = {}
        if offline_bars_map:
            for s, b in offline_bars_map.items():
                ns = market_data.normalize_market_symbol(s)
                data_map[ns] = {"bars": b, "provider": "offline_fixture", "freshness": "HISTORICAL", "validation_status": "VALID"}
        else:
            reg = market_data.ProviderRegistry(base_dir=self.base_dir)
            for s in syms:
                resp = reg.fetch_market_data(build_market_data_request(s, timeframe="1d", range_str="1y"))
                if resp.get("ok") and resp.get("bars"):
                    data_map[s] = {
                        "bars": resp["bars"],
                        "provider": resp.get("provider", "yahoo_finance"),
                        "freshness": resp.get("freshness_status", "DELAYED"),
                        "validation_status": resp.get("validation_status", "VALID"),
                    }

        if not data_map:
            return {
                "ok": False,
                "status": "INSUFFICIENT_DATA",
                "error": "No valid historical OHLCV bars available for discovery.",
                "strategies": [],
                "experiments": [],
            }

        discovered_strategies = []
        experiments = []
        for sym, dinfo in data_map.items():
            bars = dinfo["bars"]
            rel_events = self.alerts.list_events(symbol=sym, limit=5)
            rel_event_ids = [e.get("event_id") for e in rel_events if e.get("event_id")]

            for spec in STRATEGY_CATALOG:
                cand = build_strategy_candidate(
                    strategy_name=spec["strategy"],
                    symbol=sym,
                    market=mkt,
                    category=spec["category"],
                    params=spec["params"],
                    entry_conditions=spec["entry"],
                    exit_conditions=spec["exit"],
                    required_indicators=spec["indicators"],
                    related_event_ids=rel_event_ids,
                    explanation={
                        "why_generated": "Systematic grid exploration for '{0}'".format(obj_str),
                        "target_conditions": spec["target_conditions"],
                        "supporting_events": rel_event_ids,
                        "required_data": "Daily OHLCV >= 40 bars ({0})".format(sym),
                        "assumptions": "Commission $1/trade, slippage 5 bps, long-only",
                        "invalidation": "OOS Sharpe < 0.25, MaxDD > 20%, or walk-forward overfit",
                    },
                )
                ok_val, val_reasons = validate_strategy_candidate(cand, bars=bars, dataset_validation_status=dinfo["validation_status"])
                cand["validation_status"] = "VALID" if ok_val else "REJECTED"
                cand["validation_reasons"] = val_reasons

                if not ok_val:
                    cand["status"] = "REJECTED"
                    self.registry.save_strategy(cand, prevent_duplicate_config=True)
                    discovered_strategies.append(cand)
                    continue

                exp = run_strategy_experiment(
                    symbol=sym,
                    market=mkt,
                    bars=bars,
                    strategy_name=spec["strategy"],
                    params=spec["params"],
                    strategy_id=cand["strategy_id"],
                    strategy_version=cand["version"],
                    provider=dinfo["provider"],
                    freshness=dinfo["freshness"],
                    related_event_ids=rel_event_ids,
                    task_id=task_id,
                    base_dir=self.base_dir,
                )
                self.registry.save_experiment(exp)
                experiments.append(exp)

                status = exp.get("status", "REJECTED")
                cand["epistemic_label"] = "VERIFIED" if status == "VALIDATED" else "HYPOTHESIS"
                cand["status"] = status
                cand["regime"] = exp.get("regime")
                cand["experiment_id"] = exp["experiment_id"]
                cand["evaluation"] = exp.get("evaluation")
                cand["robustness"] = exp.get("robustness")
                self.registry.save_strategy(cand, prevent_duplicate_config=True)
                discovered_strategies.append(cand)

        validated = [s for s in discovered_strategies if s["status"] == "VALIDATED"]
        rejected = [s for s in discovered_strategies if s["status"] != "VALIDATED"]
        ranking = rank_strategy_candidates(discovered_strategies)

        self.memory.create_record(
            objective=obj_str,
            record_type="strategy_run",
            status="COMPLETED",
            epistemic_label="MODEL-GENERATED",
            symbols=list(data_map.keys()),
            strategies=sorted(set(c["strategy"] for c in STRATEGY_CATALOG)),
            summary="Tested {0} strategy candidates: {1} validated OOS, {2} rejected.".format(
                len(discovered_strategies), len(validated), len(rejected)
            ),
            findings={"validated_count": len(validated), "rejected_count": len(rejected), "experiments": [e["experiment_id"] for e in experiments], "ranking": ranking},
            provenance={"source": "strategy_discovery", "provider": "trader-backtest"},
        )

        return {
            "ok": True,
            "objective": obj_str,
            "market": mkt,
            "symbols": list(data_map.keys()),
            "total_tested": len(discovered_strategies),
            "validated_count": len(validated),
            "rejected_count": len(rejected),
            "ranking": ranking,
            "strategies": discovered_strategies,
            "experiments": experiments,
        }
