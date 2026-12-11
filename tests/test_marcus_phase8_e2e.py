import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERMES_DIR = os.path.join(ROOT, "agents", "hermes")
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import marcus
import session as session_mod
from skills.discovery import build_unified_skill_registry, discover_codex_skills


class TestMarcusPhase8E2E(unittest.TestCase):
    def setUp(self):
        self.perms_path = os.path.join(HERMES_DIR, "permissions.yaml")

    def test_01_conversational_ask_and_natural_language_workflows(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = session_mod.new_session(base_dir=tmp, mode="RESEARCH")

            # Test A: /ask hello
            r_hi = marcus.handle_shell_line("/ask hello", sess, base_dir=tmp, permissions_path=self.perms_path)
            self.assertTrue(r_hi["payload"]["ok"])
            self.assertEqual(r_hi["payload"]["status"], "CONVERSATIONAL")
            self.assertNotIn("Clarification needed", r_hi["output"])

            # Test B: /ask What is statistical arbitrage? & /ask What is quantitative trading?
            r_sa = marcus.handle_shell_line("/ask What is statistical arbitrage?", sess, base_dir=tmp, permissions_path=self.perms_path)
            self.assertTrue(r_sa["payload"]["ok"])
            self.assertEqual(r_sa["payload"]["status"], "LOCAL_KNOWLEDGE_FALLBACK")
            self.assertIn("cointegrated", r_sa["output"].lower())

            r_qt = marcus.handle_shell_line("/ask What is quantitative trading?", sess, base_dir=tmp, permissions_path=self.perms_path)
            self.assertTrue(r_qt["payload"]["ok"])
            self.assertEqual(r_qt["payload"]["status"], "LOCAL_KNOWLEDGE_FALLBACK")

            # Test D: NL without slash command
            r_in = marcus.handle_shell_line("Find opportunities in the Indian equity market.", sess, base_dir=tmp, permissions_path=self.perms_path)
            self.assertTrue(r_in["payload"]["ok"], r_in)
            self.assertEqual(r_in["payload"]["classification"]["entities"]["exchange"], "NSE")

            # Multi-agent NSE momentum research workflow (using deterministic offline fixture via query_router)
            from cli import query_router as qr
            nsei_fx = os.path.join(ROOT, "tests", "fixtures", "trader-data", "AAPL_1d.json")
            r_nse = qr.route_query(
                "Research momentum strategies for NSE equities using available data, validate the data, backtest the strategy and evaluate its risk.",
                mode="EXECUTION",
                base_dir=tmp,
                permissions_path=self.perms_path,
                offline_map={"^NSEI": nsei_fx},
            )
            self.assertTrue(r_nse["ok"], r_nse)
            self.assertIn("research_agent", r_nse["workflow_result"]["agents"])

    def test_02_codex_skill_discovery_validation_and_execution(self):
        codex_skills = discover_codex_skills(ROOT)
        self.assertEqual(len(codex_skills), 18)
        unified = build_unified_skill_registry(ROOT)
        self.assertGreaterEqual(len(unified.list_skills()), 34)

        with tempfile.TemporaryDirectory() as tmp:
            sess = session_mod.new_session(base_dir=tmp, mode="RESEARCH")
            r_list = marcus.handle_shell_line("/skills list", sess, base_dir=tmp, permissions_path=self.perms_path)
            self.assertIn("trader-nse-scanner", r_list["output"])
            self.assertIn("market-regime-analysis", r_list["output"])

            r_stat = marcus.handle_shell_line("/skills status", sess, base_dir=tmp, permissions_path=self.perms_path)
            self.assertGreaterEqual(r_stat["payload"]["total"], 34)

            r_val = marcus.handle_shell_line("/skills validate trader-data", sess, base_dir=tmp, permissions_path=self.perms_path)
            self.assertTrue(r_val["payload"]["ok"])

            r_run = marcus.handle_shell_line("/skills run trader-nse-scanner", sess, base_dir=tmp, permissions_path=self.perms_path)
            self.assertTrue(r_run["payload"]["ok"], r_run)
            self.assertEqual(r_run["payload"]["output"]["returncode"], 0)

    def test_03_agents_tools_mcp_adapters_and_paper_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = session_mod.new_session(base_dir=tmp, mode="PAPER")
            for cmd in (
                "/agents list", "/agents status", "/agents tasks",
                "/tools", "/tools search risk", "/tools info trader-risk", "/mcp status",
                "/market", "/scanner", "/strategies", "/backtest",
                "/portfolio", "/risk", "/positions", "/orders", "/ledger", "/pnl",
                "/review", "/critic", "/explain", "/attribution",
            ):
                out = marcus.handle_shell_line(cmd, sess, base_dir=tmp, permissions_path=self.perms_path)
                self.assertTrue(bool(out["output"]), cmd)

    def test_04_live_interactive_terminal_e2e_subprocess(self):
        proc = subprocess.run(
            [sys.executable, os.path.join(HERMES_DIR, "marcus.py")],
            input="/ask hello\n/skills status\n/exit\n",
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Hello! I am MARCUS", proc.stdout)
        self.assertIn("EXECUTABLE", proc.stdout)


if __name__ == "__main__":
    unittest.main()
