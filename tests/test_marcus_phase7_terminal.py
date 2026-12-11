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
import paper_sim
import session as session_mod
from cli import interactive_shell as ishell
from cli.command_registry import build_default_registry


def _seed_yahoo_fixture(path, symbol="AAPL", n=30):
    bars = [(1700000000 + i * 86400, 100.0 + i, 101.0 + i, 99.0 + i, 100.5 + i, 50000) for i in range(n)]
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


class TestMarcusPhase7Terminal(unittest.TestCase):
    def setUp(self):
        self.perms_path = os.path.join(HERMES_DIR, "permissions.yaml")

    def test_01_terminal_header_theme_settings_and_no_arg_launch(self):
        reg = build_default_registry()
        self.assertIsNotNone(reg.resolve("/theme"))

        with tempfile.TemporaryDirectory() as tmp:
            sess = session_mod.new_session(base_dir=tmp, mode="RESEARCH")
            health = session_mod.probe_system_health(base_dir=tmp, permissions_path=self.perms_path)
            hdr = ishell.render_terminal_header(sess, health, base_dir=tmp, permissions_path=self.perms_path)
            self.assertIn("MARCUS TERMINAL", hdr)
            self.assertIn("PAPER_SIM_ONLY", hdr)
            self.assertIn("OFFLINE_READY", hdr)
            self.assertIn(sess["session_id"], hdr)

            # Theme & settings persistence
            r_th = marcus.handle_shell_line("/theme codex", sess, base_dir=tmp, permissions_path=self.perms_path)
            self.assertEqual(r_th["payload"]["theme"], "codex")
            r_bad = marcus.handle_shell_line("/theme invalid_x", sess, base_dir=tmp, permissions_path=self.perms_path)
            self.assertEqual(r_bad["payload"]["error"], "invalid_theme")

            r_ver = marcus.handle_shell_line("/version", sess, base_dir=tmp, permissions_path=self.perms_path)
            self.assertEqual(r_ver["payload"]["marcus_version"], ishell.MARCUS_VERSION)

            r_app = marcus.handle_shell_line("/approvals", sess, base_dir=tmp, permissions_path=self.perms_path)
            self.assertTrue(r_app["payload"]["permissions"]["require_explicit_user_yes"])

        # Launching marcus.py with no args enters interactive terminal cleanly
        proc = subprocess.run(
            [sys.executable, os.path.join(HERMES_DIR, "marcus.py")],
            input="/version\n/exit\n",
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("MARCUS TERMINAL", proc.stdout)
        self.assertIn(ishell.MARCUS_VERSION, proc.stdout)

    def test_02_market_quote_chart_and_unavailable_honesty(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = session_mod.new_session(base_dir=tmp, mode="RESEARCH")
            fx = os.path.join(tmp, "AAPL_1d.json")
            _seed_yahoo_fixture(fx, "AAPL")

            q_ok = marcus.handle_shell_line("/quote AAPL --offline " + fx.replace("\\", "/"), sess, base_dir=tmp, permissions_path=self.perms_path)
            self.assertEqual(q_ok["payload"]["provenance"]["provider"], "offline")

            ch_ok = marcus.handle_shell_line("/chart AAPL --offline " + fx.replace("\\", "/"), sess, base_dir=tmp, permissions_path=self.perms_path)
            self.assertTrue(len(ch_ok["payload"]["sparkline"]) > 10)

            q_miss = marcus.handle_shell_line("/quote ZZZFAKE", sess, base_dir=tmp, permissions_path=self.perms_path)
            self.assertFalse(q_miss["payload"]["ok"])

            for unavail in ("/liquidity", "/alpha"):
                u_res = marcus.handle_shell_line(unavail, sess, base_dir=tmp, permissions_path=self.perms_path)
                self.assertEqual(u_res["payload"]["status"], "UNAVAILABLE")

    def test_03_paper_cancel_confirmation_extensibility_and_devops(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = session_mod.new_session(base_dir=tmp, mode="PAPER")
            cfg = os.path.join(tmp, "config.json")
            px = os.path.join(tmp, "prices.json")
            pf = os.path.join(tmp, "state", "paper_sim_portfolio.json")
            ldg = os.path.join(tmp, "state", "paper_sim_ledger.json")
            jrn = os.path.join(tmp, "state", "journal.json")
            ordp = os.path.join(tmp, "orders.json")
            rskp = os.path.join(tmp, "state", "risk.json")

            with open(cfg, "w", encoding="utf-8") as fh:
                json.dump({"budget": 10000.0, "paper": True}, fh)
            with open(px, "w", encoding="utf-8") as fh:
                json.dump({"prices": {"AAPL": 100.0}}, fh)
            b1 = {"symbol": "AAPL", "side": "buy", "qty": "5", "type": "limit", "time_in_force": "day", "limit_price": "90.00"}
            fp = paper_sim.order_fingerprint(b1)
            with open(ordp, "w", encoding="utf-8") as fh:
                json.dump({"orders": [b1]}, fh)
            with open(rskp, "w", encoding="utf-8") as fh:
                json.dump({"date": "2026-12-10", "results": [{"symbol": "AAPL", "fingerprint": fp, "verdict": "PASS"}]}, fh)
            sub = paper_sim.submit_orders(ordp, rskp, px, pf, ldg, jrn, cfg, today_str="2026-12-10")
            oid = sub["working"][0]["order_id"]

            # /cancel without --yes requires confirmation
            c_req = marcus.handle_shell_line("/cancel " + oid, sess, base_dir=tmp, permissions_path=self.perms_path)
            self.assertEqual(c_req["payload"]["status"], "CONFIRMATION_REQUIRED")

            # /cancel with --yes executes cancellation
            c_ok = marcus.handle_shell_line("/cancel " + oid + " --yes", sess, base_dir=tmp, permissions_path=self.perms_path)
            self.assertEqual(c_ok["payload"]["status"], "CANCELLED")

            for cmd in ("/market", "/exposure", "/drawdown", "/tools", "/mcp", "/plugins", "/hooks", "/logs", "/debug", "/cost", "/diff", "/init"):
                out = marcus.handle_shell_line(cmd, sess, base_dir=tmp, permissions_path=self.perms_path)
                self.assertTrue(bool(out["output"]), cmd)


if __name__ == "__main__":
    unittest.main()
