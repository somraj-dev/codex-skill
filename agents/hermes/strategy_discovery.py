#!/usr/bin/env python3
"""Evidence-Driven Strategy Discovery Engine for MARCUS Phase 9.2.

Python 3.8+ standard-library only.
Generates strategy hypotheses, explores parameters across existing MARCUS
strategies, validates out-of-sample, and persists hypotheses & experiments.
"""

import uuid
from datetime import datetime, timezone

import market_data
from research_memory import ResearchMemoryStore
from strategy_experiment import run_strategy_experiment
from strategy_registry import StrategyRegistry

UTC = timezone.utc

CANDIDATE_GRID = [
    {"strategy": "momentum_breakout", "params": {"lookback": 10, "exit_lookback": 5}},
    {"strategy": "momentum_breakout", "params": {"lookback": 15, "exit_lookback": 7}},
    {"strategy": "sma_cross", "params": {"fast": 5, "slow": 20}},
    {"strategy": "mean_reversion_zscore", "params": {"lookback": 20, "entry_z": 1.5, "exit_z": 0.0}},
]


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class StrategyDiscoveryEngine(object):
    """Discovers, tests, validates, and records strategy hypotheses."""

    def __init__(self, base_dir="trader"):
        self.base_dir = base_dir
        self.registry = StrategyRegistry(base_dir=base_dir)
        self.memory = ResearchMemoryStore(base_dir=base_dir)

    def discover(self, objective="Strategy discovery", symbols=None, market="us", offline_bars_map=None):
        obj_str = str(objective or "Strategy discovery").strip()
        is_nse = ("nse" in obj_str.lower()) or ("india" in obj_str.lower()) or ("nifty" in obj_str.lower()) or (market == "nse")
        mkt = "nse" if is_nse else "us"
        syms = [market_data.normalize_market_symbol(s) for s in (symbols or (["RELIANCE.NS", "TCS.NS"] if mkt == "nse" else ["SPY", "AAPL"]))]

        bars_map = {}
        if offline_bars_map:
            for s, b in offline_bars_map.items():
                bars_map[market_data.normalize_market_symbol(s)] = b
        else:
            reg = market_data.ProviderRegistry(base_dir=self.base_dir)
            for s in syms:
                res = reg.get_ohlcv(s, timeframe="1d", range_str="1y")
                if res.get("ok") and res.get("bars"):
                    bars_map[s] = res["bars"]

        if not bars_map:
            return {
                "ok": False,
                "status": "INSUFFICIENT_DATA",
                "error": "No valid historical OHLCV bars available for discovery.",
                "strategies": [],
                "experiments": [],
            }

        discovered_strategies = []
        experiments = []
        for sym, bars in bars_map.items():
            for cand in CANDIDATE_GRID:
                exp = run_strategy_experiment(
                    symbol=sym,
                    market=mkt,
                    bars=bars,
                    strategy_name=cand["strategy"],
                    params=cand["params"],
                )
                self.registry.save_experiment(exp)
                experiments.append(exp)

                strat_id = "STR-{0}".format(uuid.uuid4().hex[:8].upper())
                status = exp.get("status", "REJECTED")
                strat_rec = {
                    "strategy_id": strat_id,
                    "epistemic_label": "VERIFIED" if status == "VALIDATED" else "HYPOTHESIS",
                    "status": status,
                    "symbol": sym,
                    "market": mkt,
                    "strategy_name": cand["strategy"],
                    "params": cand["params"],
                    "regime": exp.get("regime"),
                    "experiment_id": exp["experiment_id"],
                    "evaluation": exp.get("evaluation"),
                    "created_at": _utc_iso(),
                }
                self.registry.save_strategy(strat_rec)
                discovered_strategies.append(strat_rec)

        validated = [s for s in discovered_strategies if s["status"] == "VALIDATED"]
        rejected = [s for s in discovered_strategies if s["status"] != "VALIDATED"]

        self.memory.create_record(
            objective=obj_str,
            record_type="strategy_run",
            status="COMPLETED",
            epistemic_label="MODEL-GENERATED",
            symbols=list(bars_map.keys()),
            strategies=sorted(set(c["strategy"] for c in CANDIDATE_GRID)),
            summary="Tested {0} strategy candidates: {1} validated OOS, {2} rejected.".format(
                len(discovered_strategies), len(validated), len(rejected)
            ),
            findings={"validated_count": len(validated), "rejected_count": len(rejected), "experiments": [e["experiment_id"] for e in experiments]},
            provenance={"source": "strategy_discovery", "provider": "trader-backtest"},
        )

        return {
            "ok": True,
            "objective": obj_str,
            "market": mkt,
            "symbols": list(bars_map.keys()),
            "total_tested": len(discovered_strategies),
            "validated_count": len(validated),
            "rejected_count": len(rejected),
            "strategies": discovered_strategies,
            "experiments": experiments,
        }
