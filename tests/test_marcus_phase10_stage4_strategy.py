#!/usr/bin/env python3
"""MARCUS Phase 10 Stage 4 Tests: Strategy Discovery, Validation, Metrics, Robustness & Reproducibility."""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERMES = os.path.join(ROOT, "agents", "hermes")
if HERMES not in sys.path:
    sys.path.insert(0, HERMES)

import marcus as marcus_cli  # noqa: E402
from alert_manager import AlertManager  # noqa: E402
from cli.phase9_2_handlers import handle_phase9_2_command  # noqa: E402
from event_detector import build_event_record  # noqa: E402
from strategy_discovery import StrategyDiscoveryEngine  # noqa: E402
from strategy_evaluation import (  # noqa: E402
    compute_annualized_volatility,
    compute_sortino_ratio,
    evaluate_strategy_candidate,
    rank_strategy_candidates,
)
from strategy_experiment import run_strategy_experiment  # noqa: E402
from strategy_registry import (  # noqa: E402
    StrategyRegistry,
    build_strategy_candidate,
    validate_strategy_candidate,
)
from task_lifecycle import PersistentTaskRegistry  # noqa: E402


def _make_bars(n=90, start=2500.0):
    bars = []
    base = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    px = float(start)
    for i in range(n):
        dt = base + timedelta(days=i)
        px = px * (1.0 + (0.008 if i % 3 != 0 else -0.005))
        ts = dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        bars.append({
            "timestamp": ts,
            "timestamp_local": ts,
            "timestamp_utc": ts,
            "open": round(px * 0.995, 2),
            "high": round(px * 1.012, 2),
            "low": round(px * 0.988, 2),
            "close": round(px, 2),
            "volume": 120000 + i * 250,
        })
    return bars


class TestPhase10Stage4Strategy(unittest.TestCase):
    def test_01_candidate_validation_and_duplicate_prevention(self):
        cand_bad = build_strategy_candidate("sma_cross", "RELIANCE.NS", market="nse", timeframe="99m", params={"fast": 20, "slow": 10})
        ok, reasons = validate_strategy_candidate(cand_bad, bars=_make_bars(10))
        self.assertFalse(ok)
        self.assertTrue(any("Unsupported timeframe" in r for r in reasons))
        self.assertTrue(any("fast (20) >= slow (10)" in r for r in reasons))
        self.assertTrue(any("Insufficient historical bars" in r for r in reasons))

        with tempfile.TemporaryDirectory() as tmp:
            reg = StrategyRegistry(base_dir=tmp)
            c1 = build_strategy_candidate("momentum_breakout", "RELIANCE.NS", market="nse", params={"lookback": 10, "exit_lookback": 5})
            c2 = build_strategy_candidate("momentum_breakout", "RELIANCE.NS", market="nse", params={"lookback": 10, "exit_lookback": 5})
            reg.save_strategy(c1, prevent_duplicate_config=True)
            saved2 = reg.save_strategy(c2, prevent_duplicate_config=True)
            self.assertEqual(saved2["strategy_id"], c1["strategy_id"])
            self.assertEqual(len(reg.list_strategies()), 1)

            upd = reg.update_strategy_status(c1["strategy_id"], "RESEARCH_ACCEPTED", note="OOS passed", new_version="1.1.0")
            self.assertTrue(upd["ok"])
            self.assertEqual(upd["strategy"]["version"], "1.1.0")
            self.assertEqual(len(upd["strategy"]["history"]), 2)

    def test_02_performance_edge_cases_zero_trades_and_zero_vol(self):
        self.assertEqual(compute_annualized_volatility([0.0, 0.0, 0.0]), 0.0)
        self.assertIsNone(compute_sortino_ratio([0.0, 0.0, 0.0]))
        ev = evaluate_strategy_candidate(
            {"metrics": {"sharpe_ratio": 0.0, "total_return_pct": 0.0, "max_drawdown_pct": 0.0, "total_trades": 0}},
            {"metrics": {"sharpe_ratio": None, "total_return_pct": 0.0, "max_drawdown_pct": 0.0, "total_trades": 0}, "equity_curve": [{"equity": 10000.0}, {"equity": 10000.0}]},
        )
        self.assertEqual(ev["status"], "REJECTED")
        self.assertTrue(any("Zero trades" in w for w in ev["warnings"]))

    def test_03_reproducibility_robustness_cancellation_and_comparison(self):
        bars = _make_bars(90, start=2500.0)
        e1 = run_strategy_experiment("RELIANCE.NS", "nse", bars, "momentum_breakout", params={"lookback": 10, "exit_lookback": 5})
        e2 = run_strategy_experiment("RELIANCE.NS", "nse", bars, "momentum_breakout", params={"lookback": 10, "exit_lookback": 5})
        self.assertTrue(e1["ok"])
        self.assertEqual(e1["dataset_identity"]["sha256"], e2["dataset_identity"]["sha256"])
        self.assertEqual(e1["config_identity"], e2["config_identity"])
        self.assertIn("parameter_sensitivity", e1["robustness"])
        self.assertIn("execution_sensitivity", e1["robustness"])

        # Changed candle alters dataset identity
        mod_bars = [dict(bars[0], close=9999.0)] + bars[1:]
        e_mod = run_strategy_experiment("RELIANCE.NS", "nse", mod_bars, "momentum_breakout", params={"lookback": 10, "exit_lookback": 5})
        self.assertNotEqual(e1["dataset_identity"]["sha256"], e_mod["dataset_identity"]["sha256"])

        with tempfile.TemporaryDirectory() as tmp:
            reg = StrategyRegistry(base_dir=tmp)
            reg.save_experiment(e1)
            reg.save_experiment(e_mod)
            cmp_res = reg.compare_experiments(e1["experiment_id"], e_mod["experiment_id"])
            self.assertTrue(cmp_res["ok"])
            self.assertFalse(cmp_res["comparable_dataset"])

            # Stage 1 cancellation respected
            treg = PersistentTaskRegistry(base_dir=tmp)
            trec, _ = treg.create_task("strategy.experiment", "Cancel test")
            treg.request_cancel(trec["task_id"])
            canc_exp = run_strategy_experiment("RELIANCE.NS", "nse", bars, "momentum_breakout", task_id=trec["task_id"], base_dir=tmp)
            self.assertEqual(canc_exp["status"], "CANCELLED")

    def test_04_discovery_event_context_ranking_and_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            am = AlertManager(base_dir=tmp)
            ev = build_event_record("BREAKOUT", "RELIANCE.NS", severity="HIGH", description="Breakout")
            am.record_events([ev])

            eng = StrategyDiscoveryEngine(base_dir=tmp)
            res = eng.discover(objective="NSE momentum discovery", symbols=["RELIANCE.NS"], market="nse", offline_bars_map={"RELIANCE.NS": _make_bars(90, 2500.0)})
            self.assertTrue(res["ok"])
            self.assertEqual(res["total_tested"], 4)
            self.assertTrue(len(res["ranking"]["ranked"]) == 4)
            self.assertIn(ev["event_id"], res["strategies"][0]["related_event_ids"])

            # CLI handlers & marcus.py commands
            sid = res["strategies"][0]["strategy_id"]
            eid = res["experiments"][0]["experiment_id"]
            _, p_txt = handle_phase9_2_command("/strategies", ["performance", sid], base_dir=tmp)
            self.assertIn("out_of_sample", p_txt)
            _, r_txt = handle_phase9_2_command("/strategies", ["robustness", sid], base_dir=tmp)
            self.assertIn("parameter_sensitivity", r_txt)

            for argv in (
                ["experiments", "--json", "--base-dir", tmp],
                ["experiment", eid, "--json", "--base-dir", tmp],
                ["experiment", "report", eid, "--base-dir", tmp],
            ):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = marcus_cli.main(argv)
                self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
