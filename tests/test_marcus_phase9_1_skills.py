import os
import sys
import unittest

from _load import ROOT

HERMES_DIR = os.path.join(ROOT, "agents", "hermes")
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

from skills.discovery import build_unified_skill_registry, validate_skill  # noqa: E402


from datetime import datetime, timedelta


def _make_bars(n=80, start=100.0, step=0.4):
    bars = []
    t0 = datetime(2026, 1, 1)
    for i in range(n):
        c = round(start + i * step + (1.5 if i % 3 == 0 else -0.5), 2)
        ts = (t0 + timedelta(days=i)).strftime("%Y-%m-%dT00:00:00Z")
        bars.append({"timestamp": ts, "timestamp_local": ts, "open": c - 0.5, "high": c + 1.0, "low": c - 1.0, "close": c, "volume": 100000})
    return bars


class TestPhase91Skills(unittest.TestCase):
    def test_all_34_skills_executable_and_validated(self):
        reg = build_unified_skill_registry(repo_root=ROOT)
        skills = reg.list_skills()
        self.assertEqual(len(skills), 34)
        for sp in skills:
            v = validate_skill(sp.skill_id, reg)
            self.assertTrue(v["ok"], "Skill {0} failed validation: {1}".format(sp.skill_id, v["issues"]))
            self.assertEqual(v["availability"], "EXECUTABLE")

    def test_statistical_arbitrage_skill_execution(self):
        reg = build_unified_skill_registry(repo_root=ROOT)
        perms = {"permissions": {"read_market_data": True, "run_quant_research": True}}
        b1 = _make_bars(80, 100.0, 0.5)
        b2 = _make_bars(80, 200.0, 1.0)
        b3 = _make_bars(80, 50.0, 0.2)
        res = reg.run(
            "statistical-arbitrage",
            inputs={"universe": ["SYM_A", "SYM_B", "SYM_C"], "series_map": {"SYM_A": {"bars": b1}, "SYM_B": {"bars": b2}, "SYM_C": {"bars": b3}}},
            permissions_dict=perms,
        )
        self.assertTrue(res["ok"], res)
        out = res["output"]
        self.assertEqual(out["pairs_evaluated"], 3)
        self.assertEqual(len(out["pairs"]), 3)


if __name__ == "__main__":
    unittest.main()
