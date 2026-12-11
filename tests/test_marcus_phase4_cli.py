import json
import os
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERMES_DIR = os.path.join(REPO_ROOT, "agents", "hermes")
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import marcus  # noqa: E402
import session as session_mod  # noqa: E402


class TestMarcusPhase4CLI(unittest.TestCase):
    def test_01_help_lists_all_phase4_commands(self):
        help_txt = marcus._help_text()
        for cmd in ("block-bootstrap", "portfolio-research", "regime-report", "portfolio-risk"):
            self.assertIn(cmd, help_txt)
        parser = marcus.build_parser()
        # Verify subparsers parse --help or valid args without error
        args = parser.parse_args(["block-bootstrap", "--returns", "0.01,0.02"])
        self.assertEqual(args.command, "block-bootstrap")

    def test_02_block_bootstrap_cli_and_shell_routing(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = session_mod.new_session(base_dir=tmp)
            # 60 observations -> OK
            series = [0.002 if i % 2 == 0 else -0.001 for i in range(60)]
            path = os.path.join(tmp, "boot.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"series": series}, fh)

            p_arg = path.replace("\\", "/")
            res = marcus.handle_shell_line(
                f"/block-bootstrap --input {p_arg} --method stationary_bootstrap --block-length 5 --n-boot 50 --seed 11",
                sess,
                base_dir=tmp,
            )
            self.assertEqual(res["payload"]["status"], "OK")
            self.assertEqual(res["payload"]["method"], "stationary_bootstrap")
            self.assertEqual(res["payload"]["seed"], 11)
            self.assertIn("PHASE 4 BLOCK BOOTSTRAP", res["output"])

            # Short series -> INSUFFICIENT_EVIDENCE preserved (not 0.0)
            res_short = marcus.handle_shell_line(
                "block-bootstrap --returns 0.01,0.02,0.03 --block-length 2",
                sess,
                base_dir=tmp,
            )
            self.assertEqual(res_short["payload"]["status"], "INSUFFICIENT_EVIDENCE")
            self.assertNotIn("0.0%", res_short["output"])

    def test_03_portfolio_research_cli_and_alignment(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = session_mod.new_session(base_dir=tmp)
            dates = ["2025-01-02", "2025-01-03", "2025-01-06"]
            doc = {
                "asset_returns": {
                    "AAPL": [{"date": d, "return": r} for d, r in zip(dates, [0.02, -0.01, 0.03])],
                    "MSFT": [{"date": d, "return": r} for d, r in zip(dates, [0.01, 0.02, 0.01])],
                },
                "weights": {"AAPL": 0.6, "MSFT": 0.4},
            }
            path = os.path.join(tmp, "pr.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(doc, fh)

            p_arg = path.replace("\\", "/")
            res = marcus.handle_shell_line(
                f"/portfolio-research --input {p_arg} --alignment inner_join",
                sess,
                base_dir=tmp,
            )
            self.assertEqual(res["payload"]["status"], "OK")
            self.assertEqual(res["payload"]["alignment"]["policy"], "inner_join")
            self.assertIn("N/A (unavailable)", res["output"])  # annualized_return omitted -> N/A, not 0

    def test_04_regime_report_single_and_multi_asset(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = session_mod.new_session(base_dir=tmp)
            bars = [{"date": f"2025-01-{i + 1:02d}", "close": 100.0 * (1.02 ** i)} for i in range(10)]
            s_path = os.path.join(tmp, "reg_single.json")
            with open(s_path, "w", encoding="utf-8") as fh:
                json.dump(bars, fh)

            s_arg = s_path.replace("\\", "/")
            r_single = marcus.handle_shell_line(
                f"/regime-report --input {s_arg} --symbol SPY --trend-window 4 --vol-window 4",
                sess,
                base_dir=tmp,
            )
            self.assertEqual(r_single["payload"]["status"], "OK")
            self.assertEqual(r_single["payload"]["trend_regime"], "BULLISH")

            m_path = os.path.join(tmp, "reg_multi.json")
            with open(m_path, "w", encoding="utf-8") as fh:
                json.dump({"asset_bars": {"SPY": bars, "QQQ": bars}, "weights": {"SPY": 0.5, "QQQ": 0.5}}, fh)
            m_arg = m_path.replace("\\", "/")
            r_multi = marcus.handle_shell_line(
                f"regime-report --input {m_arg} --benchmark SPY --trend-window 4 --vol-window 4",
                sess,
                base_dir=tmp,
            )
            self.assertEqual(r_multi["payload"]["status"], "OK")
            self.assertEqual(r_multi["payload"]["benchmark_selection_policy"], "explicit")
            self.assertEqual(r_multi["payload"]["portfolio_regime_analysis"]["attribution_timing"], "contemporaneous")
            self.assertEqual(r_multi["payload"]["portfolio_regime_analysis"]["lagged_attribution_timing"], "lagged_1_bar")

    def test_05_portfolio_risk_cli_and_missing_shock_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = session_mod.new_session(base_dir=tmp)
            doc = {
                "weights": {"AAPL": 0.6, "MSFT": 0.4},
                "equity_curve": [100.0, 90.0, 105.0],
                "scenarios": [{"name": "Partial", "shocks": {"AAPL": -0.10}}],
            }
            path = os.path.join(tmp, "risk.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(doc, fh)

            p_arg = path.replace("\\", "/")
            r_rej = marcus.handle_shell_line(
                f"/portfolio-risk --input {p_arg} --missing-shock-policy reject",
                sess,
                base_dir=tmp,
            )
            self.assertEqual(r_rej["payload"]["status"], "OK")
            self.assertEqual(r_rej["payload"]["scenarios"]["scenarios"][0]["status"], "INCOMPLETE_COVERAGE")
            self.assertIsNone(r_rej["payload"]["scenarios"]["scenarios"][0]["portfolio_return"])

    def test_06_error_handling_missing_file_malformed_json_invalid_args(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = session_mod.new_session(base_dir=tmp)
            # Missing file -> no crash
            r_miss = marcus.handle_shell_line(
                f"/portfolio-research --input {os.path.join(tmp, 'missing.json')} --equal-weight",
                sess,
                base_dir=tmp,
            )
            self.assertEqual(r_miss["payload"]["status"], "ERROR")

            # Malformed JSON -> no crash
            bad_json = os.path.join(tmp, "bad.json")
            with open(bad_json, "w", encoding="utf-8") as fh:
                fh.write("{not valid json")
            r_bad = marcus.handle_shell_line(f"/portfolio-risk --input {bad_json}", sess, base_dir=tmp)
            self.assertEqual(r_bad["payload"]["status"], "ERROR")

            # CLI exit code 1 on error
            rc = marcus.main(["block-bootstrap", "--returns", "bad_num"])
            self.assertEqual(rc, 1)

    def test_07_existing_slash_commands_and_mode_isolation_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = session_mod.new_session(base_dir=tmp)
            r_help = marcus.handle_shell_line("/help", sess, base_dir=tmp)
            self.assertIn("SHELL COMMANDS:", r_help["output"])
            with self.assertRaises(ValueError):
                session_mod.set_mode(sess, "LIVE", base_dir=tmp)
            r_mode = marcus.handle_shell_line("/mode PAPER", sess, base_dir=tmp)
            self.assertEqual(r_mode["payload"]["mode"], "PAPER")


if __name__ == "__main__":
    unittest.main()
