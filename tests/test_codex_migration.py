"""Codex CLI migration, dependency, configuration, symbol, and safety validation tests."""

import ast
import io
import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from contextlib import redirect_stderr, redirect_stdout

from _load import FIX, ROOT, load

check = load("trader-risk", "check")
exitp = load("trader-exit", "exit")
size = load("trader-budget", "size")
ticket = load("trader-broker", "ticket")
alerts = load("trader-alerts", "alerts")
tm = load("trader-timemachine", "timemachine")

SCRIPTS = [
    ("trader-scanner", "scan.py"),
    ("trader-news", "news.py"),
    ("trader-alerts", "alerts.py"),
    ("trader-analyst", "facts.py"),
    ("trader-entry", "entry.py"),
    ("trader-exit", "exit.py"),
    ("trader-timemachine", "timemachine.py"),
    ("trader-budget", "size.py"),
    ("trader-risk", "check.py"),
    ("trader-pelosi", "ptr.py"),
    ("trader-broker", "ticket.py"),
]


class ScriptExecutionAndDependencies(unittest.TestCase):
    def test_all_eleven_scripts_use_stdlib_only(self):
        stdlib = sys.stdlib_module_names
        for folder, fname in SCRIPTS:
            path = os.path.join(ROOT, folder, fname)
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), filename=path)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertIn(top, stdlib, "%s/%s imports non-stdlib %s" % (folder, fname, top))
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertIn(top, stdlib, "%s/%s imports non-stdlib %s" % (folder, fname, top))

    def test_all_eleven_scripts_execute_help(self):
        for folder, fname in SCRIPTS:
            path = os.path.join(ROOT, folder, fname)
            proc = subprocess.run([sys.executable, path, "--help"], capture_output=True, text=True, timeout=15)
            self.assertEqual(proc.returncode, 0, "%s/%s --help failed: %s" % (folder, fname, proc.stderr))
            self.assertTrue(proc.stdout.strip(), "%s/%s --help produced empty output" % (folder, fname))


class CodexConfigurationAndMcp(unittest.TestCase):
    def test_codex_config_loads_without_secrets(self):
        path = os.path.join(ROOT, ".codex", "config.toml")
        with open(path, "rb") as fh:
            cfg = tomllib.load(fh)
        self.assertEqual(cfg["approval_policy"], "on-request")
        self.assertEqual(cfg["sandbox_mode"], "workspace-write")
        self.assertTrue(cfg["sandbox_workspace_write"]["network_access"])
        self.assertNotIn("mcp_servers", cfg)

    def test_mcp_example_toml_enforces_paper_and_prompts(self):
        path = os.path.join(ROOT, "trader-broker", "codex_mcp_example.toml")
        with open(path, "rb") as fh:
            doc = tomllib.load(fh)
        alpaca = doc["mcp_servers"]["alpaca"]
        self.assertEqual(alpaca["env"]["ALPACA_PAPER_TRADE"], "true")
        self.assertEqual(alpaca["default_tools_approval_mode"], "prompt")
        for dangerous in ("place_option_order", "place_crypto_order", "close_all_positions", "cancel_all_orders"):
            self.assertIn(dangerous, alpaca["disabled_tools"])
        for mutating in ("place_stock_order", "cancel_order_by_id", "replace_order_by_id", "close_position"):
            self.assertEqual(alpaca["tools"][mutating]["approval_mode"], "prompt")

    def test_gitignore_protects_runtime_state_and_secrets(self):
        with open(os.path.join(ROOT, ".gitignore"), encoding="utf-8") as fh:
            lines = {line.strip() for line in fh if line.strip() and not line.strip().startswith("#")}
        for entry in ("trader/", ".env", "__pycache__/"):
            self.assertIn(entry, lines)


class TradingSafetyAndValidation(unittest.TestCase):
    def test_invalid_symbols_rejected_across_tools(self):
        with open(os.path.join(ROOT, "trader-budget", "config.example.json"), encoding="utf-8") as fh:
            cfg = json.load(fh)
        now_dt = check.parse_now("2026-10-19 10:15")
        bad_order = {
            "symbol": "INVALID$SYM!", "side": "buy", "qty": "1", "type": "market",
            "time_in_force": "day", "order_class": "bracket",
            "stop_loss_stop_price": "95.00", "take_profit_limit_price": "110.00",
        }
        res = check.check([bad_order], cfg, now=now_dt)
        self.assertEqual(res["block"], 1)
        self.assertEqual(res["results"][0]["verdict"], "BLOCK")

        with self.assertRaises(tm.TMError):
            tm.normalize_plan({"symbol": "123BAD", "date": "2026-10-19", "entry": 100.0,
                               "stop": 95.0, "target": 110.0, "entry_time": "10:15 AM"})

        with tempfile.TemporaryDirectory() as td:
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = exitp.main(["plan", "--symbol", "BAD/SYM", "--entry", "100", "--stop", "price:95",
                                   "--now", "2026-10-19 10:15"])
            self.assertEqual(code, 1)

    def test_live_order_cannot_bypass_risk_or_explicit_yes(self):
        with tempfile.TemporaryDirectory() as td:
            orders_path = os.path.join(td, "orders.json")
            cfg_path = os.path.join(td, "config.json")
            risk_path = os.path.join(td, "risk.json")
            state_path = os.path.join(td, "broker.json")
            with open(os.path.join(FIX, "trader-risk", "orders-tsla.json"), encoding="utf-8") as fh:
                orders = json.load(fh)
            with open(os.path.join(ROOT, "trader-budget", "config.example.json"), encoding="utf-8") as fh:
                cfg = json.load(fh)
            cfg["paper"] = False  # user flipped to live; safeguards must still hold
            with open(orders_path, "w", encoding="utf-8") as fh:
                json.dump(orders, fh)
            with open(cfg_path, "w", encoding="utf-8") as fh:
                json.dump(cfg, fh)

            # Without risk pass, approve is refused
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = ticket.main(["approve", "--index", "1", "--reply", "yes",
                                    "--orders", orders_path, "--config", cfg_path,
                                    "--risk", risk_path, "--state", state_path,
                                    "--now", "2026-10-19 10:15"])
            self.assertEqual(code, 1)
            self.assertIn("not ready", err.getvalue())

            # With risk pass, warning shows LIVE ACCOUNT, and non-yes replies are refused
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                rc = check.main(["--orders", orders_path, "--config", cfg_path, "--out", risk_path,
                                 "--state", state_path, "--now", "2026-10-19 10:15"])
            self.assertEqual(rc, 0)
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                sc = ticket.main(["show", "--orders", orders_path, "--config", cfg_path,
                                  "--risk", risk_path, "--state", state_path, "--now", "2026-10-19 10:15"])
            self.assertEqual(sc, 0)
            self.assertIn("LIVE ACCOUNT, REAL MONEY", out.getvalue())

            for bad_reply in ("ok", "yes to all", "yes buy 9 TSLA"):
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    ac = ticket.main(["approve", "--index", "1", "--reply", bad_reply,
                                        "--orders", orders_path, "--config", cfg_path,
                                        "--risk", risk_path, "--state", state_path,
                                        "--now", "2026-10-19 10:15"])
                self.assertEqual(ac, 1, bad_reply)
                self.assertIn("Not recorded", out.getvalue())

    def test_market_data_error_offline_missing_file(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = alerts.main(["check", "--offline", os.path.join(ROOT, "tests", "does-not-exist")])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
