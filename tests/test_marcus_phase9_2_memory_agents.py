#!/usr/bin/env python3
"""Phase 9.2 Tests: Research Memory & Multi-Agent Orchestration (Categories A, D, E)."""

import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERMES = os.path.join(ROOT, "agents", "hermes")
if HERMES not in sys.path:
    sys.path.insert(0, HERMES)

from hermes_supervisor import HermesSupervisor  # noqa: E402
from research_memory import ResearchMemoryStore  # noqa: E402
from research_orchestrator import SPECIALIST_AGENTS, ResearchOrchestrator  # noqa: E402


def _make_bars(n=70, start=100.0):
    bars = []
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    px = float(start)
    for i in range(n):
        dt = base + timedelta(days=i)
        px = px * (1.0 + (0.006 if i % 3 != 0 else -0.004))
        bars.append({
            "timestamp": dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "open": round(px * 0.995, 2),
            "high": round(px * 1.01, 2),
            "low": round(px * 0.99, 2),
            "close": round(px, 2),
            "volume": 100000 + i * 500,
        })
    return bars


class TestPhase92MemoryAndAgents(unittest.TestCase):
    def test_01_research_memory_persistence_versioning_and_retrieval(self):
        with tempfile.TemporaryDirectory() as tmp:
            store1 = ResearchMemoryStore(base_dir=tmp)
            res = store1.create_record(
                objective="Investigate RELIANCE.NS momentum breakout",
                record_type="investigation",
                status="COMPLETED",
                epistemic_label="MODEL-GENERATED",
                symbols=["RELIANCE.NS"],
                strategies=["momentum_breakout"],
                sectors=["Energy"],
                events=["EARNINGS"],
                agents=["quantitative_research_agent"],
                summary="Initial momentum breakout backtest on RELIANCE.NS.",
                findings={"sharpe": 1.1},
                provenance={"source": "test_suite", "provider": "offline_fixture"},
            )
            rid = res["record"]["record_id"]

            # Update without overwriting history
            updated = store1.update_record(
                rid,
                {"summary": "Updated after OOS walk-forward.", "epistemic_label": "VERIFIED"},
                provenance={"source": "walkforward_validator"},
            )
            self.assertEqual(updated["version"], 2)
            self.assertEqual(len(updated["history"]), 1)
            self.assertEqual(updated["history"][0]["summary"], "Initial momentum breakout backtest on RELIANCE.NS.")

            # Simulate restart by creating a new store instance
            store2 = ResearchMemoryStore(base_dir=tmp)
            hits = store2.search(query="momentum", symbol="RELIANCE.NS")
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["record"]["record_id"], rid)

            # Overlap detection
            overlaps = store2.find_overlapping("Investigate RELIANCE.NS momentum breakout", symbols=["RELIANCE.NS"], threshold=0.5)
            self.assertTrue(len(overlaps) >= 1)

            # Retention / expiration
            exp_res = store2.create_record(
                objective="Expired note",
                provenance={"source": "test_suite"},
                retention_days=0,
            )
            exp_id = exp_res["record"]["record_id"]
            store2.update_record(exp_id, {"summary": "still valid"}, provenance={"source": "test_suite"})
            stats = store2.stats()
            self.assertEqual(stats["total_records"], 2)

    def test_02_multi_agent_orchestration_and_failure_recovery(self):
        self.assertEqual(len(SPECIALIST_AGENTS), 9)
        with tempfile.TemporaryDirectory() as tmp:
            bars_map = {
                "RELIANCE.NS": _make_bars(70, 2500.0),
                "TCS.NS": _make_bars(70, 3800.0),
            }

            def _failing_fundamental():
                raise RuntimeError("Simulated fundamental feed outage")

            def _bearish_critic():
                return {
                    "schema": "specialist_result_v1",
                    "agent_id": "strategy_critic_agent",
                    "agent_name": "Strategy Critic Agent",
                    "status": "COMPLETED",
                    "stance": "REJECT",
                    "epistemic_label": "MODEL-GENERATED",
                    "summary": "Rejected due to simulated regime instability.",
                    "findings": {"warnings": ["Simulated regime instability"]},
                    "evidence": [],
                    "sources": ["critic"],
                    "model_used": "LOCAL_DETERMINISTIC",
                    "provider_used": "local_engine",
                    "error": None,
                    "duration_ms": 1,
                }

            sup = HermesSupervisor(base_dir=tmp, permissions_path=os.path.join(ROOT, "agents", "hermes", "permissions.yaml"))
            res = sup.run_multi_agent_research(
                objective="Research NSE momentum strategies",
                symbols=["RELIANCE.NS", "TCS.NS"],
                market="nse",
                offline_bars_map=bars_map,
                agent_overrides={
                    "fundamental_research_agent": _failing_fundamental,
                    "strategy_critic_agent": _bearish_critic,
                },
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["agent_results"]["fundamental_research_agent"]["status"], "FAILED")
            self.assertEqual(res["agent_results"]["quantitative_research_agent"]["status"], "COMPLETED")
            self.assertEqual(res["agent_results"]["research_synthesis_agent"]["status"], "COMPLETED")
            # Contradiction between bullish quant/tech and bearish critic should be detected
            self.assertTrue(len(res["conflicts"]) >= 1)
            # Persisted in research memory
            mem_rec = sup.get_research_memory().get_record(res["memory_record_id"])
            self.assertIsNotNone(mem_rec)


if __name__ == "__main__":
    unittest.main()
