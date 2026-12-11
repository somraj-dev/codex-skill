import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERMES_DIR = os.path.join(ROOT, "agents", "hermes")
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

from cli.command_registry import CommandRegistry, CommandSpec, build_default_registry
from cli.completion import CompletionEngine
from cli.help_system import format_command_help, format_commands_table, format_help
from cli.parser import parse_input, tokenize_line
from cli.rendering import (
    Palette,
    format_message,
    format_progress,
    render_kv_block,
    render_table,
    strip_ansi,
    visible_len,
)


class TestMarcusPhase6AStage1(unittest.TestCase):
    def setUp(self):
        self.reg = build_default_registry()

    def test_01_registry_specs_aliases_and_duplicates(self):
        self.assertGreaterEqual(len(self.reg.list_commands()), 60)
        # Canonical & alias resolution
        self.assertEqual(self.reg.resolve("/help").name, "/help")
        self.assertEqual(self.reg.resolve("/?").name, "/help")
        self.assertEqual(self.reg.resolve("/bt").name, "/backtest")
        self.assertEqual(self.reg.resolve("/pos").name, "/positions")

        # Truthful availability on unimplemented / external commands
        self.assertEqual(self.reg.resolve("/liquidity").availability, "UNAVAILABLE")
        self.assertEqual(self.reg.resolve("/alpha").availability, "UNAVAILABLE")
        self.assertEqual(self.reg.resolve("/think").availability, "EXTERNAL")
        self.assertEqual(self.reg.resolve("/mcp").availability, "EXTERNAL")

        # Duplicate name or alias rejection
        with self.assertRaises(ValueError):
            self.reg.register(CommandSpec("/help", "Core", "Dup"))
        with self.assertRaises(ValueError):
            self.reg.register(CommandSpec("/custom", "Core", "Alias dup", aliases=["/bt"]))
        with self.assertRaises(ValueError):
            CommandSpec("noslash", "Core", "Bad")

    def test_02_nested_commands_and_permissions(self):
        spec, sub, meta, rest = self.reg.resolve_nested(["/skills", "run", "market-regime-analysis"])
        self.assertEqual(spec.name, "/skills")
        self.assertEqual(sub, "run")
        self.assertIn("desc", meta)
        self.assertEqual(rest, ["market-regime-analysis"])

        ok, missing = self.reg.check_permissions(
            self.reg.resolve("/backtest"),
            {"permissions": {"run_backtests": True}},
        )
        self.assertTrue(ok)
        self.assertEqual(missing, [])

        ok2, missing2 = self.reg.check_permissions(
            self.reg.resolve("/backtest"),
            {"permissions": {"run_backtests": False}},
        )
        self.assertFalse(ok2)
        self.assertEqual(missing2, ["run_backtests"])

    def test_03_parser_slash_direct_nl_and_errors(self):
        p_empty = parse_input("   ", self.reg)
        self.assertEqual(p_empty.kind, "empty")

        # Phase 7+ intentionally evolved /market subcommands to global/india/us
        p_slash = parse_input('/market india --tz "Asia/Kolkata"', self.reg)
        self.assertEqual(p_slash.kind, "slash")
        self.assertEqual(p_slash.command_spec.name, "/market")
        self.assertEqual(p_slash.subcommand, "india")
        self.assertEqual(p_slash.args, ["--tz", "Asia/Kolkata"])

        p_dir = parse_input("backtest --strategy sma_cross", self.reg, direct_cli_names=["backtest"])
        self.assertEqual(p_dir.kind, "direct_cli")
        self.assertEqual(p_dir.command_spec.name, "/backtest")

        p_nl = parse_input("What is the current market regime?", self.reg)
        self.assertEqual(p_nl.kind, "natural_language")

        p_unk = parse_input("/nonexistent_cmd foo", self.reg)
        self.assertEqual(p_unk.kind, "unknown_slash")

        p_err = parse_input('/quote "unterminated', self.reg)
        self.assertEqual(p_err.kind, "parse_error")
        self.assertIsNotNone(p_err.error)

        # Windows unquoted backslash preservation on nt
        toks = tokenize_line(r"C:\Users\HP\data.json")
        if os.name == "nt":
            self.assertEqual(toks, [r"C:\Users\HP\data.json"])

    def test_04_help_system_derives_from_registry(self):
        pal = Palette(use_color=False)
        general = format_help(self.reg, pal=pal)
        self.assertIn("MARCUS QUANT TERMINAL", general)
        self.assertIn("/skills", general)

        cmd_h = format_command_help(self.reg, "/skills", pal=pal)
        self.assertIn("SUBCOMMANDS", cmd_h)
        self.assertIn("run", cmd_h)

        cat_h = format_help(self.reg, topic="Core", pal=pal)
        self.assertIn("/doctor", cat_h)

        tbl = format_commands_table(self.reg, category="Paper Trading", pal=pal)
        self.assertIn("/orders", tbl)
        self.assertIn("/reconcile", tbl)

        missing_h = format_help(self.reg, topic="/does_not_exist", pal=pal)
        self.assertIn("No help entry found", missing_h)

    def test_05_autocomplete_and_unknown_suggestions(self):
        comp = CompletionEngine(
            self.reg,
            symbols_provider=lambda: ["AAPL", "RELIANCE.NS", "^NSEI"],
            strategies_provider=lambda: ["sma_cross", "momentum_breakout"],
            skills_provider=lambda: ["market-regime-analysis", "portfolio-risk-analysis"],
            agents_provider=lambda: ["research_agent", "risk_agent"],
        )
        self.assertEqual(comp.complete("/str"), ["/strategies", "/strategy"])
        # Phase 7+ /market subcommands are global, india, us
        self.assertEqual(comp.complete("/market "), ["global", "india", "us"])
        self.assertEqual(comp.complete("/skills "), ["info", "list", "run", "search", "status", "validate"])
        self.assertEqual(comp.complete("/skills run p"), ["portfolio-risk-analysis"])
        self.assertEqual(comp.complete("/agents info r"), ["research_agent", "risk_agent"])
        self.assertEqual(comp.complete("/quote RE"), ["RELIANCE.NS"])
        self.assertEqual(comp.complete("/backtest sm"), ["sma_cross"])

        sugg = comp.suggest_unknown("/backtst")
        self.assertIn("/backtest", sugg)

    def test_06_rendering_and_hermes_independence(self):
        pal = Palette(use_color=True)
        pal.use_color = True
        colored = pal.green("OK")
        self.assertEqual(strip_ansi(colored), "OK")
        self.assertEqual(visible_len(colored), 2)

        tbl = render_table(["COL", "VAL"], [["A", colored]], ["left", "right"], totals_row=["TOTAL", "1"])
        self.assertIn("+-------+", tbl)
        self.assertIn("TOTAL", tbl)

        kv = render_kv_block("SUMMARY", [("MODE", "PAPER")])
        self.assertIn("MODE = PAPER", kv)
        self.assertIn("50%", format_progress("Loading", 1, 2))
        self.assertIn("[ERROR]", format_message("ERROR", "Blocked"))

        # Verify cli package does not import hermes_bridge or require hermes binary in a fresh process
        code = (
            "import sys; sys.path.insert(0, r'{0}'); "
            "import cli.command_registry, cli.parser, cli.help_system, cli.completion, cli.rendering; "
            "assert 'hermes_bridge' not in sys.modules"
        ).format(HERMES_DIR)
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
