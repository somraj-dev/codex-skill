#!/usr/bin/env python3
"""Phase 10 Tests: Supervisor Lifecycle, Market Data, Alerts, Reproducibility, Paper & E2E Acceptance."""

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

import market_data  # noqa: E402
from alert_manager import AlertManager  # noqa: E402
from cli.phase9_2_handlers import handle_phase9_2_command, route_phase9_2_nl  # noqa: E402
from event_detector import detect_bar_events  # noqa: E402
from hermes_supervisor import HermesSupervisor  # noqa: E402
from portfolio_risk_intel import PortfolioRiskIntelligence  # noqa: E402
from research_memory import ResearchMemoryStore  # noqa: E402
from research_pipeline import ResearchToPaperPipeline  # noqa: E402
from strategy_experiment import run_strategy_experiment  # noqa: E402
from strategy_registry import StrategyRegistry  # noqa: E402


def _make_bars(n=80, start=2500.0):
    bars = []
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    px = float(start)
    for i in range(n):
        dt = base + timedelta(days=i)
        px = px * (1.0 + (0.007 if i % 3 != 0 else -0.004))
        ts = dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        bars.append({
            "timestamp": ts,
            "timestamp_local": ts,
            "timestamp_utc": ts,
            "open": round(px * 0.995, 2),
            "high": round(px * 1.012, 2),
            "low": round(px * 0.988, 2),
            "close": round(px, 2),
            "volume": 120000 + i * 200,
        })
    return bars


class TestPhase10E2E(unittest.TestCase):
    def test_01_supervisor_lifecycle_retries_cancel_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            perms = os.path.join(ROOT, "agents", "hermes", "permissions.yaml")
            sup = HermesSupervisor(base_dir=tmp, permissions_path=perms)
            bars = {"RELIANCE.NS": _make_bars(70), "TCS.NS": _make_bars(70, 3800.0)}

            calls = {"n": 0}
            def _flaky_fundamental():
                calls["n"] += 1
                if calls["n"] == 1:
                    raise RuntimeError("Transient network blip")
                return {
                    "schema": "specialist_result_v1",
                    "agent_id": "fundamental_research_agent",
                    "agent_name": "Fundamental Research Agent",
                    "status": "COMPLETED",
                    "stance": "NEUTRAL",
                    "epistemic_label": "VERIFIED",
                    "summary": "Recovered on retry.",
                    "findings": {},
                    "evidence": [],
                    "sources": ["sec_edgar"],
                    "model_used": "LOCAL_DETERMINISTIC",
                    "provider_used": "local_engine",
                    "error": None,
                    "duration_ms": 1,
                }

            res = sup.run_multi_agent_research(
                objective="Research Indian momentum",
                symbols=["RELIANCE.NS", "TCS.NS"],
                market="nse",
                offline_bars_map=bars,
                agent_overrides={"fundamental_research_agent": _flaky_fundamental},
                max_retries=1,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(calls["n"], 2)
            self.assertEqual(res["agent_results"]["fundamental_research_agent"]["status"], "COMPLETED")
            hist_states = [h["status"] for h in res["execution_history"]]
            for expected_st in ("CREATED", "PLANNING", "RUNNING", "VALIDATING", "SYNTHESIZING", "COMPLETED"):
                self.assertIn(expected_st, hist_states)

            # Cancel already-completed task should fail gracefully
            canc = sup.cancel_research_task(res["task_id"])
            self.assertFalse(canc["ok"])

    def test_02_market_data_selection_validation_and_corrupt_memory_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = market_data.ProviderRegistry(base_dir=tmp)
            pid, reason = reg.select_provider("RELIANCE.NS")
            self.assertEqual(pid, "yahoo_finance")
            self.assertIn("Yahoo Finance", reason)

            bad_bars = [
                {"timestamp": "2026-01-01T00:00:00Z", "open": 100, "high": 90, "low": 95, "close": 100, "volume": 100},
            ]
            val = reg.validate_ohlcv_series(bad_bars, "RELIANCE.NS")
            self.assertEqual(val["validation_status"], "INVALID")

            # Corrupt memory file recovers cleanly
            mem_path = os.path.join(tmp, "state", "research_memory_v2.json")
            os.makedirs(os.path.dirname(mem_path), exist_ok=True)
            with open(mem_path, "w", encoding="utf-8") as fh:
                fh.write("{corrupt json")
            store = ResearchMemoryStore(base_dir=tmp)
            self.assertEqual(store.stats()["total_records"], 0)

    def test_03_event_detection_deduplication_and_alert_lifecycle(self):
        bars = _make_bars(30)
        bars[-1]["close"] = max(b["close"] for b in bars[:-1]) * 1.05
        events = detect_bar_events("RELIANCE.NS", bars)
        self.assertTrue(any(e["event_type"] == "BREAKOUT" for e in events))
        self.assertTrue(all("event_id" in e and "recommended_action" in e for e in events))

        with tempfile.TemporaryDirectory() as tmp:
            am = AlertManager(base_dir=tmp)
            added1 = am.record_events(events, cooldown_seconds=300)
            added2 = am.record_events(events, cooldown_seconds=300)
            self.assertTrue(len(added1) >= 1)
            self.assertEqual(len(added2), 0)  # Deduplicated within cooldown
            aid = added1[0]["alert_id"]
            self.assertTrue(am.acknowledge_alert(aid)["ok"])
            self.assertTrue(am.resolve_alert(aid)["ok"])

    def test_04_reproducible_experiments_comparison_and_invalid_pipeline_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            bars = _make_bars(90)
            e1 = run_strategy_experiment("RELIANCE.NS", "nse", bars, "momentum_breakout", params={"lookback": 10, "exit_lookback": 5})
            e2 = run_strategy_experiment("RELIANCE.NS", "nse", bars, "sma_cross", params={"fast": 5, "slow": 20})
            self.assertEqual(e1["dataset_identity"]["hash"], e2["dataset_identity"]["hash"])
            reg = StrategyRegistry(base_dir=tmp)
            reg.save_experiment(e1)
            reg.save_experiment(e2)
            cmp_res = reg.compare_experiments(e1["experiment_id"], e2["experiment_id"])
            self.assertTrue(cmp_res["ok"])

            # Invalid OHLCV bars rejected before strategy evaluation in pipeline
            perms = os.path.join(ROOT, "agents", "hermes", "permissions.yaml")
            pipe = ResearchToPaperPipeline(base_dir=tmp, permissions_path=perms)
            bad = pipe.prepare_paper_experiment("Bad data", "RELIANCE.NS", "nse", offline_bars=[{"open": 10, "high": 5, "low": 8, "close": 9}])
            self.assertFalse(bad["ok"])
            self.assertEqual(bad["status"], "INVALID_DATA")

    def test_05_core_phase10_indian_market_acceptance_scenario(self):
        with tempfile.TemporaryDirectory() as tmp:
            perms = os.path.join(ROOT, "agents", "hermes", "permissions.yaml")
            bars_map = {
                "RELIANCE.NS": _make_bars(80, 2900.0),
                "TCS.NS": _make_bars(80, 3900.0),
                "INFY.NS": _make_bars(80, 1700.0),
                "HDFCBANK.NS": _make_bars(80, 1650.0),
            }
            res, txt = route_phase9_2_nl(
                "Research the Indian equity market and identify potential momentum opportunities.",
                base_dir=tmp,
                permissions_path=perms,
                offline_bars_map=bars_map,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["market"], "nse")
            self.assertIn("PHASE 10 INDIAN MARKET RESEARCH", txt)
            self.assertIn("live_trading: false", txt)

            # Portfolio exposure & config hash
            pri = PortfolioRiskIntelligence(base_dir=tmp)
            rep = pri.risk_report()
            self.assertTrue(rep["ok"])
            self.assertIn("config_sha256", rep)

            # CLI /research cancel & /agents show
            _, agent_txt = handle_phase9_2_command("/agents", ["show", "research_synthesis_agent"], base_dir=tmp, permissions_path=perms)
            self.assertIn("Research Synthesis Agent", agent_txt)


if __name__ == "__main__":
    unittest.main()
