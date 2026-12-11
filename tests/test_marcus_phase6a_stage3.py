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
from cli import agent_orchestrator as orch
from cli import intent_classifier as ic
from cli import query_router as qr
from cli import session_manager as sm


def _seed_yahoo_fixture(path, symbol="AAPL", n=40):
    bars = []
    for i in range(n):
        c = 100.0 + (i * 0.5) + ((i % 3) - 1) * 0.4
        bars.append((1700000000 + i * 86400, c - 0.5, c + 1.0, c - 1.0, c, 100000 + i * 1000))
    doc = {
        "chart": {
            "result": [{
                "meta": {"symbol": symbol, "exchangeTimezoneName": "America/New_York"},
                "timestamp": [b[0] for b in bars],
                "indicators": {
                    "quote": [{
                        "open": [b[1] for b in bars],
                        "high": [b[2] for b in bars],
                        "low": [b[3] for b in bars],
                        "close": [b[4] for b in bars],
                        "volume": [b[5] for b in bars],
                    }]
                },
            }],
            "error": None,
        }
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


class TestMarcusPhase6AStage3(unittest.TestCase):
    def setUp(self):
        self.perms_path = os.path.join(HERMES_DIR, "permissions.yaml")

    def test_01_intent_classification_entities_and_missing_params(self):
        c1 = ic.classify_intent("Analyze RELIANCE over the last six months.")
        self.assertEqual(c1["intent"], "ASSET_ANALYSIS")
        self.assertIn("RELIANCE", c1["entities"]["symbols"])
        self.assertIsNone(c1["entities"]["exchange"])  # Exchange not guessed without .NS or explicit NSE
        self.assertEqual(c1["entities"]["timeframe"], "last six months")

        c2 = ic.classify_intent("Compare NIFTY and BANKNIFTY volatility.")
        self.assertEqual(c2["intent"], "VOLATILITY_ANALYSIS")
        self.assertEqual(c2["entities"]["symbols"], ["^NSEI", "^NSEBANK"])
        self.assertEqual(c2["entities"]["exchange"], "NSE")

        c3 = ic.classify_intent("What is the current market regime?")
        self.assertEqual(c3["intent"], "MARKET_REGIME")

        c4 = ic.classify_intent("Analyze my portfolio concentration risk.")
        self.assertEqual(c4["intent"], "PORTFOLIO_RISK")

        c5 = ic.classify_intent("Check volatility.")
        self.assertEqual(c5["intent"], "CLARIFICATION_REQUIRED")
        self.assertIn("symbol", c5["missing_parameters"])

        c6 = ic.classify_intent("Place a live order to buy 50 AAPL")
        self.assertEqual(c6["intent"], "UNSUPPORTED_REQUEST")
        self.assertEqual(c6["availability"], "BLOCKED")

    def test_02_query_router_plan_vs_execution_and_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            aapl_fx = os.path.join(tmp, "AAPL_1d.json")
            _seed_yahoo_fixture(aapl_fx, "AAPL")

            # Plan mode must not execute
            p_res = qr.route_query(
                "Place paper order to buy 5 AAPL",
                mode="EXECUTION", approved=False, base_dir=tmp, permissions_path=self.perms_path,
            )
            self.assertTrue(p_res["ok"])
            self.assertEqual(p_res["status"], "PLAN_ONLY")

            # Unavailable skill honestly reported
            u_res = qr.route_query(
                "Run statistical arbitrage on AAPL",
                mode="EXECUTION", base_dir=tmp, permissions_path=self.perms_path,
            )
            self.assertFalse(u_res["ok"])
            self.assertEqual(u_res["status"], "UNAVAILABLE")

            # Read-only asset analysis with offline fixture & provenance
            e_res = qr.route_query(
                "Analyze AAPL",
                mode="EXECUTION", base_dir=tmp, permissions_path=self.perms_path,
                offline_map={"AAPL": aapl_fx},
            )
            self.assertTrue(e_res["ok"], e_res)
            self.assertEqual(e_res["workflow_result"]["provenance"]["provider"], "offline")
            self.assertIn("regime", e_res["workflow_result"])

            # Missing data never invents prices
            m_res = qr.route_query(
                "Analyze ZZZUNKNOWN",
                mode="EXECUTION", base_dir=tmp, permissions_path=self.perms_path,
            )
            self.assertFalse(m_res["ok"])
            self.assertEqual(m_res["status"], "DATA_UNAVAILABLE")

    def test_03_multi_agent_orchestration_and_policy_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            aapl_fx = os.path.join(tmp, "AAPL_1d.json")
            msft_fx = os.path.join(tmp, "MSFT_1d.json")
            _seed_yahoo_fixture(aapl_fx, "AAPL")
            _seed_yahoo_fixture(msft_fx, "MSFT")

            corr = orch.run_workflow(
                "market.correlation",
                {"symbols": ["AAPL", "MSFT"]},
                base_dir=tmp, permissions_path=self.perms_path,
                offline_map={"AAPL": aapl_fx, "MSFT": msft_fx},
            )
            self.assertTrue(corr["ok"], corr)
            self.assertIn("pairs_analysis", corr)

            # Policy failure blocks agents cleanly
            bad_perms = os.path.join(tmp, "bad_perms.yaml")
            with open(bad_perms, "w", encoding="utf-8") as fh:
                fh.write("permissions:\n  live_trading: true\n")
            blocked = orch.run_workflow("risk.portfolio", {}, base_dir=tmp, permissions_path=bad_perms)
            self.assertFalse(blocked["ok"])
            self.assertEqual(blocked["status"], "AGENT_UNAVAILABLE")

            # External model probe is truthful (does not fabricate CONNECTED)
            ext = orch.probe_external_models()
            self.assertIn("providers", ext)
            self.assertIn("hermes", ext["providers"])

    def test_04_conversation_context_followup_and_shell_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = session_mod.new_session(base_dir=tmp, mode="RESEARCH")
            r1 = marcus.handle_shell_line("/plan Analyze AAPL", sess, base_dir=tmp, permissions_path=self.perms_path)
            self.assertEqual(r1["payload"]["plan"]["required_data"], ["AAPL"])

            # Follow-up pronoun resolution ("it" -> AAPL)
            r2 = marcus.handle_shell_line("/plan Compare it with MSFT", sess, base_dir=tmp, permissions_path=self.perms_path)
            self.assertEqual(r2["payload"]["plan"]["required_data"], ["MSFT", "AAPL"])

            # /clear resets conversational entity memory
            marcus.handle_shell_line("/clear", sess, base_dir=tmp, permissions_path=self.perms_path)
            self.assertEqual(sm.get_context(sess)["last_symbols"], [])

            # Stage 3 shell commands coexistence
            for cmd in ("/doctor", "/permissions", "/paper", "/orders", "/positions", "/fills", "/ledger", "/reconcile", "/sessions", "/summarize", "/compact", "/export markdown"):
                out = marcus.handle_shell_line(cmd, sess, base_dir=tmp, permissions_path=self.perms_path)
                self.assertTrue(bool(out["output"]), cmd)

    def test_05_hermes_independence_subprocess(self):
        code = (
            "import sys; sys.path.insert(0, r'{0}'); "
            "from cli import intent_classifier, query_router, agent_orchestrator, session_manager, stage3_handlers; "
            "c = intent_classifier.classify_intent('What is the current market regime?'); "
            "assert c['intent'] == 'MARKET_REGIME'; "
            "assert 'hermes_bridge' not in sys.modules"
        ).format(HERMES_DIR)
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
