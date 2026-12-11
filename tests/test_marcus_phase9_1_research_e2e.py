import os
import sys
import tempfile
import unittest

from _load import ROOT

HERMES_DIR = os.path.join(ROOT, "agents", "hermes")
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import hermes_supervisor  # noqa: E402


from datetime import datetime, timedelta


def _make_bars(n=80, start=100.0):
    bars = []
    t0 = datetime(2026, 1, 1)
    for i in range(n):
        c = round(start + i * 0.6 + (2.0 if i % 5 == 0 else -0.4), 2)
        ts = (t0 + timedelta(days=i)).strftime("%Y-%m-%dT00:00:00Z")
        bars.append({
            "timestamp": ts, "timestamp_local": ts,
            "open": c - 0.5, "high": c + 1.2, "low": c - 1.0, "close": c, "volume": 150000,
        })
    return bars


class TestPhase91ResearchE2E(unittest.TestCase):
    def test_nse_momentum_research_workflow_e2e(self):
        with tempfile.TemporaryDirectory() as tmp:
            sup = hermes_supervisor.HermesSupervisor(base_dir=tmp)
            offline_map = {
                "RELIANCE.NS": _make_bars(80, 1200.0),
                "TCS.NS": _make_bars(80, 2600.0),
            }
            rep = sup.run_research_workflow(
                "Research NSE momentum opportunities",
                symbols=["RELIANCE.NS", "TCS.NS"],
                offline_bars_map=offline_map,
            )
            self.assertTrue(rep["ok"], rep)
            self.assertEqual(rep["market"], "nse")
            self.assertEqual(len(rep["analyses"]), 2)
            self.assertIn("portfolio_risk", rep)
            self.assertIn("critic_review", rep)
            self.assertIsNotNone(sup.load_research_memory(rep["run_id"]))
            self.assertTrue(os.path.isfile(sup.handoffs_path))


if __name__ == "__main__":
    unittest.main()
