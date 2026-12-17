#!/usr/bin/env python3
"""MARCUS Codex-Inspired Terminal UI Tests.

Python 3.8+ standard-library only. Completely offline and deterministic.
"""

import io
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
HERMES_DIR = os.path.join(REPO_ROOT, "agents", "hermes")
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import marcus  # noqa: E402
from cli import codex_ui  # noqa: E402
from cli.rendering import Palette, strip_ansi  # noqa: E402
from verification_readiness import audit_safety_invariants  # noqa: E402


class TestMarcusCodexUI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base_dir = os.path.join(self.tmp.name, "trader")
        os.makedirs(os.path.join(self.base_dir, "state"), exist_ok=True)
        self.perms = os.path.join(HERMES_DIR, "permissions.yaml")

    def tearDown(self):
        self.tmp.cleanup()

    def test_01_minimal_startup_screen_no_dashboard_clutter(self):
        screen = codex_ui.render_idle_screen(cwd=REPO_ROOT, version="10.0.0", pal=Palette(use_color=False), cols=100, rows=30)
        self.assertIn(">_ MARCUS (v10.0.0)", screen)
        self.assertIn("M  A  R  C  U  S", screen)
        self.assertIn("> Ask MARCUS anything", screen)
        self.assertIn("? for shortcuts", screen)
        for forbidden in ("ENVIRONMENT", "HERMES", "QUANT ENGINES", "LIVE EXECUTION", "PAPER P&L", "AUTH_REQUIRED"):
            self.assertNotIn(forbidden, screen)

    def test_02_centered_logo_and_terminal_resizing(self):
        wide = codex_ui.render_idle_screen(cwd=REPO_ROOT, pal=Palette(use_color=False), cols=120, rows=34)
        compact = codex_ui.render_idle_screen(cwd=REPO_ROOT, pal=Palette(use_color=False), cols=50, rows=14)
        self.assertGreater(len(wide.splitlines()), 25)
        self.assertLessEqual(len(compact.splitlines()), 16)
        self.assertIn("M A R C U S", compact)

    def test_03_ansi_and_unicode_fallback(self):
        pal_color = Palette(use_color=True)
        pal_mono = Palette(use_color=False)
        colored = codex_ui.render_idle_screen(cwd=REPO_ROOT, pal=pal_color, cols=80, rows=24)
        mono = codex_ui.render_idle_screen(cwd=REPO_ROOT, pal=pal_mono, cols=80, rows=24)
        self.assertEqual(strip_ansi(colored), mono)
        fake_cp1252 = io.StringIO()
        self.assertIsInstance(codex_ui.supports_unicode(fake_cp1252), bool)

    def test_04_processing_response_and_approval_states(self):
        proc = codex_ui.render_processing_state("Analyze NIFTY 50", pal=Palette(use_color=False))
        self.assertIn("MARCUS is analyzing...", proc)
        self.assertIn("[Research Agent]", proc)
        self.assertIn("[Quant Agent]", proc)
        self.assertIn("[Risk Agent]", proc)

        resp = codex_ui.render_response_state("NIFTY 50 summary", pal=Palette(use_color=False))
        self.assertIn("NIFTY 50 summary", resp)

        appr = codex_ui.render_approval_state(
            "Submit Paper BUY RELIANCE.NS",
            details={"Qty": 5, "Price": 2500.0},
            risk_summary="PASS (SHA-256 verified)",
            pal=Palette(use_color=False),
        )
        self.assertIn("APPROVAL REQUIRED:", appr)
        self.assertIn("Type 'yes' to approve", appr)

    def test_05_slash_commands_and_shortcuts_and_nl_handling(self):
        sess = {"session_id": "MS-UI", "mode": "RESEARCH", "status": "ACTIVE"}
        pal = Palette(use_color=False)

        sh = marcus.handle_shell_line("?", sess, base_dir=self.base_dir, permissions_path=self.perms, pal=pal)
        self.assertIn("SHORTCUTS", sh["output"])

        for cmd in ("/help", "/status", "/health", "/connections", "/market-data", "/broker", "/agents", "/skills"):
            res = marcus.handle_shell_line(cmd, sess, base_dir=self.base_dir, permissions_path=self.perms, pal=pal)
            self.assertFalse(res["exit_requested"])
            self.assertTrue(bool(res["output"].strip()), "Empty output for {0}".format(cmd))

        nl = marcus.handle_shell_line("Analyze NIFTY 50 market conditions", sess, base_dir=self.base_dir, permissions_path=self.perms, pal=pal)
        self.assertFalse(nl["exit_requested"])
        self.assertTrue(bool(nl["output"].strip()))

    def test_06_ctrl_c_handling_and_windows_powershell_launch(self):
        args = marcus.build_parser().parse_args(["shell", "--base-dir", self.base_dir])
        pal = marcus._Palette(use_color=True)
        with patch("builtins.input", side_effect=KeyboardInterrupt), patch("sys.stdout", new_callable=io.StringIO) as buf:
            rc = marcus.run_shell(args, pal)
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("MARCUS", out)
        self.assertIn("Interrupted.", out)

        proc = subprocess.run(
            [sys.executable, os.path.join(HERMES_DIR, "marcus.py"), "shell", "--base-dir", self.base_dir, "--no-color"],
            input="/exit\n",
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            check=False,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn(">_ MARCUS (v10.0.0)", proc.stdout)
        self.assertIn("> Ask MARCUS anything", proc.stdout)

    def test_07_safety_invariants_preserved(self):
        saf = audit_safety_invariants(permissions_path=self.perms, base_dir=self.base_dir, repo_root=REPO_ROOT)
        self.assertEqual(saf["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
