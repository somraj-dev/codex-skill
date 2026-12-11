#!/usr/bin/env python3
"""Phase 9.2 Tests: Market Intel, Strategy Discovery, Portfolio Risk, Paper Pipeline & CLI (Categories A, D, E)."""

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

import paper_sim  # noqa: E402
from cli.command_registry import build_default_registry  # noqa: E402
from cli.phase9_2_handlers import handle_phase9_2_command  # noqa: E402
from cli.query_router import route_query  # noqa: E402
from event_detector import detect_bar_events  # noqa: E402
from market_intelligence import MarketIntelligenceService  # noqa: E402
from observability import probe_all_health  # noqa: E402
from portfolio_risk_intel import PortfolioRiskIntelligence  # noqa: E402
from research_pipeline import ResearchToPaperPipeline  # noqa: E402
from strategy_discovery import StrategyDiscoveryEngine  # noqa: E402
from strategy_experiment import run_strategy_experiment  # noqa: E402


def _make_bars(n=80, start=100.0):
    bars = []
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    px = float(start)
    for i in range(n):
        dt = base + timedelta(days=i)
        px = px * (1.0 + (0.008 if i % 3 != 0 else -0.005))
        bars.append({
            "timestamp": dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "open": round(px * 0.995, 2),
            "high": round(px * 1.012, 2),
            "low": round(px * 0.988, 2),
            "close": round(px, 2),
            "volume": 100000 if i < n - 1 else 350000,
        })
    return bars


class TestPhase92IntelStrategyPaper(unittest.TestCase):
    def test_01_market_intelligence_and_event_detection(self):
        bars = _make_bars(40)
        events = detect_bar_events("RELIANCE.NS", bars, provider="offline_fixture", data_status="HISTORICAL")
        types = [e["event_type"] for e in events]
        self.assertIn("UNUSUAL_VOLUME", types)

        with tempfile.TemporaryDirectory() as tmp:
            svc = MarketIntelligenceService(base_dir=tmp)
            res = svc.scan_events(offline_bars_map={"RELIANCE.NS": bars})
            self.assertTrue(res["ok"])
            self.assertEqual(res["status"]["trading_enabled"], False)
            self.assertTrue(len(svc.alerts.list_alerts()) >= 1)

    def test_02_strategy_discovery_oos_and_insufficient_data_rejection(self):
        short_exp = run_strategy_experiment("AAPL", "us", _make_bars(15), "momentum_breakout")
        self.assertFalse(short_exp["ok"])
        self.assertEqual(short_exp["status"], "REJECTED")

        with tempfile.TemporaryDirectory() as tmp:
            eng = StrategyDiscoveryEngine(base_dir=tmp)
            res = eng.discover(objective="Discover US momentum", offline_bars_map={"AAPL": _make_bars(90)})
            self.assertTrue(res["ok"])
            self.assertEqual(res["total_tested"], 4)
            self.assertEqual(len(eng.registry.list_experiments()), 4)

    def test_03_portfolio_risk_intelligence_and_research_to_paper_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "state"), exist_ok=True)
            with open(os.path.join(tmp, "config.json"), "w", encoding="utf-8") as fh:
                json.dump({"paper": True, "max_loss_per_trade": 50, "daily_loss_limit": 150, "max_position_pct": 25.0}, fh)
            with open(os.path.join(tmp, "state", "paper_sim_portfolio.json"), "w", encoding="utf-8") as fh:
                json.dump({"cash": 8000.0, "positions": {"AAPL": {"qty": 10, "avg_price": 200.0}}}, fh)

            pri = PortfolioRiskIntelligence(base_dir=tmp)
            rep = pri.risk_report(return_series=[-0.02, 0.01, -0.015, 0.02, -0.03, 0.005, 0.01, -0.01, 0.015, -0.005, 0.008])
            self.assertTrue(rep["ok"])
            self.assertIsNotNone(rep["stress"]["var_es_95"]["var_pct"])

            perms_path = os.path.join(ROOT, "agents", "hermes", "permissions.yaml")
            pipe = ResearchToPaperPipeline(base_dir=tmp, permissions_path=perms_path)
            prep = pipe.prepare_paper_experiment("Test AAPL momentum", "AAPL", "us", offline_bars=_make_bars(80))
            self.assertTrue(prep["ok"])
            pexp_id = prep["experiment"]["paper_exp_id"]
            self.assertTrue(os.path.isfile(prep["experiment"]["report_paths"]["markdown_path"]))

            order = {"symbol": "AAPL", "side": "buy", "qty": 5, "type": "limit", "limit_price": 200.0}
            # Must refuse without explicit_yes
            no_yes = pipe.execute_approved_paper_experiment(pexp_id, order, explicit_yes=False, today_str="2026-12-11")
            self.assertEqual(no_yes["status"], "APPROVAL_REQUIRED")

            # Must refuse without matching SHA-256 risk pass
            no_risk = pipe.execute_approved_paper_experiment(pexp_id, order, explicit_yes=True, today_str="2026-12-11")
            self.assertEqual(no_risk["status"], "RISK_BLOCKED")

            # Provide valid SHA-256 PASS risk.json and prices.json
            fp = paper_sim.order_fingerprint(order)
            with open(os.path.join(tmp, "prices.json"), "w", encoding="utf-8") as fh:
                json.dump({"prices": {"AAPL": 200.0}}, fh)
            with open(os.path.join(tmp, "state", "risk.json"), "w", encoding="utf-8") as fh:
                json.dump({"date": "2026-12-11", "results": [{"symbol": "AAPL", "fingerprint": fp, "verdict": "PASS"}]}, fh)

            exec_res = pipe.execute_approved_paper_experiment(pexp_id, order, explicit_yes=True, today_str="2026-12-11")
            self.assertTrue(exec_res["ok"])
            self.assertEqual(exec_res["status"], "EXECUTED")

            # Duplicate protection
            dup_res = pipe.execute_approved_paper_experiment(pexp_id, order, explicit_yes=True, today_str="2026-12-11")
            self.assertEqual(dup_res["status"], "DUPLICATE_BLOCKED")

    def test_04_commands_observability_and_nl_routing(self):
        reg = build_default_registry()
        for cmd in ("/memory", "/nse", "/monitor", "/alerts", "/discover", "/experiments", "/intelligence", "/diagnostics"):
            self.assertIsNotNone(reg.resolve(cmd), "Missing command: " + cmd)

        with tempfile.TemporaryDirectory() as tmp:
            perms_path = os.path.join(ROOT, "agents", "hermes", "permissions.yaml")
            hc = probe_all_health(base_dir=tmp, permissions_path=perms_path, live_probe=False)
            self.assertEqual(hc["overall_status"], "OPERATIONAL")

            _, txt = handle_phase9_2_command("/agents", [], base_dir=tmp, permissions_path=perms_path)
            self.assertIn("research_synthesis_agent", txt)

            nl = route_query("Review my paper portfolio", mode="EXECUTION", base_dir=tmp, permissions_path=perms_path)
            self.assertTrue(nl["ok"])


if __name__ == "__main__":
    unittest.main()
