import ast
import copy
import os
import random
import unittest

from _load import load

p4_risk = load("agents/hermes", "phase4_risk")
p4_reg = load("agents/hermes", "phase4_regime")


class TestMarcusPhase4Risk(unittest.TestCase):
    # ---- Drawdown ----
    def test_drawdown_monotonic_increasing_new_high(self):
        res = p4_risk.analyze_portfolio_drawdown([100.0, 105.0, 110.0, 120.0])
        self.assertEqual(res["status"], "OK")
        self.assertEqual(res["max_drawdown"], 0.0)
        self.assertEqual(res["current_drawdown"], 0.0)
        self.assertFalse(res["is_underwater"])
        self.assertEqual(res["recovery_status"], "NEW_HIGH")
        self.assertEqual(res["episodes"], [])

    def test_drawdown_monotonic_decreasing_unrecovered(self):
        # 100 -> 90 -> 80 -> 75: max_dd = (100 - 75) / 100 = 0.25
        res = p4_risk.analyze_portfolio_drawdown([100.0, 90.0, 80.0, 75.0])
        self.assertEqual(res["status"], "OK")
        self.assertAlmostEqual(res["max_drawdown"], 0.25, places=8)
        self.assertAlmostEqual(res["max_drawdown_pct"], 25.0, places=6)
        self.assertTrue(res["is_underwater"])
        self.assertEqual(res["recovery_status"], "ACTIVE_UNRECOVERED")
        self.assertEqual(len(res["episodes"]), 1)
        ep = res["episodes"][0]
        self.assertFalse(ep["recovered"])
        self.assertIsNone(ep["recovery_index"])
        self.assertIsNone(ep["recovery_duration_bars"])
        self.assertEqual(ep["drawdown_duration_bars"], 3)
        self.assertEqual(ep["underwater_duration_bars"], 3)

    def test_drawdown_single_and_multiple_episodes_with_recovery(self):
        # Ep 1: 100 -> 80 (t=1, dd=0.20) -> 100 (t=2, recovered)
        # Ep 2: 100 -> 90 (t=3) -> 70 (t=4, dd=0.30) -> 85 (t=5) -> 110 (t=6, recovered)
        dates = ["2025-01-01", "2025-01-02", "2025-01-03", "2025-01-04", "2025-01-05", "2025-01-06", "2025-01-07"]
        eq = [100.0, 80.0, 100.0, 90.0, 70.0, 85.0, 110.0]
        res = p4_risk.analyze_portfolio_drawdown(eq, dates=dates)
        self.assertEqual(res["recovery_status"], "RECOVERED")
        self.assertAlmostEqual(res["max_drawdown"], 0.30, places=8)
        self.assertEqual(res["max_drawdown_peak_date"], "2025-01-03")
        self.assertEqual(res["max_drawdown_trough_date"], "2025-01-05")
        self.assertEqual(len(res["episodes"]), 2)
        self.assertEqual(res["episodes"][0]["underwater_duration_bars"], 2)
        self.assertEqual(res["episodes"][0]["recovery_duration_bars"], 1)
        self.assertEqual(res["episodes"][1]["drawdown_duration_bars"], 2)
        self.assertEqual(res["episodes"][1]["recovery_duration_bars"], 2)
        self.assertEqual(res["episodes"][1]["underwater_duration_bars"], 4)
        self.assertEqual(res["longest_underwater_bars"], 4)

    def test_drawdown_insufficient_history_and_invalid_inputs(self):
        res = p4_risk.analyze_portfolio_drawdown([100.0], min_observations=2)
        self.assertEqual(res["status"], "INSUFFICIENT_EVIDENCE")
        self.assertIsNone(res["max_drawdown"])

        for bad in ([], [0.0, 100.0], [-50.0, 100.0], [True, 100.0], [float("nan"), 100.0]):
            with self.assertRaises(ValueError):
                p4_risk.analyze_portfolio_drawdown(bad)

        with self.assertRaises(ValueError):
            p4_risk.analyze_portfolio_drawdown([100.0, 101.0], dates=["2025-01-02", "2025-01-01"])

    # ---- Exposure ----
    def test_exposure_long_short_zero_net_and_leverage(self):
        # Long-only
        r_long = p4_risk.analyze_portfolio_exposure({"AAPL": 0.6, "MSFT": 0.4})
        self.assertEqual(r_long["gross_exposure"], 1.0)
        self.assertEqual(r_long["net_exposure"], 1.0)
        self.assertEqual(r_long["long_exposure"], 1.0)
        self.assertEqual(r_long["short_exposure"], 0.0)

        # Short-only
        r_short = p4_risk.analyze_portfolio_exposure({"AAPL": -0.5, "MSFT": -0.3})
        self.assertEqual(r_short["gross_exposure"], 0.8)
        self.assertEqual(r_short["net_exposure"], -0.8)
        self.assertEqual(r_short["long_exposure"], 0.0)
        self.assertEqual(r_short["short_exposure"], 0.8)

        # Zero net with positive gross & >100% gross
        r_ls = p4_risk.analyze_portfolio_exposure({"AAPL": 0.8, "MSFT": -0.8})
        self.assertEqual(r_ls["gross_exposure"], 1.6)
        self.assertEqual(r_ls["net_exposure"], 0.0)
        self.assertEqual(r_ls["long_short_balance"], 0.0)

        # Zero exposure
        r_zero = p4_risk.analyze_portfolio_exposure({"AAPL": 0.0, "MSFT": 0.0})
        self.assertEqual(r_zero["gross_exposure"], 0.0)
        self.assertIsNone(r_zero["exposure_distribution"]["long_pct_of_gross"])

    def test_exposure_history_and_invalid_weights(self):
        hist = [
            {"date": "2025-01-02", "weights": {"AAPL": 0.5, "MSFT": 0.5}},
            {"date": "2025-01-03", "weights": {"AAPL": 0.7, "MSFT": 0.3}},
        ]
        res = p4_risk.analyze_portfolio_exposure({"AAPL": 0.7, "MSFT": 0.3}, exposure_history=hist)
        self.assertEqual(len(res["exposure_changes"]), 2)
        self.assertAlmostEqual(res["exposure_changes"][1]["turnover_l1"], 0.4, places=6)

        for bad in ({}, {"": 1.0}, {"AAPL": float("inf")}, {"AAPL": False}):
            with self.assertRaises(ValueError):
                p4_risk.analyze_portfolio_exposure(bad)

    # ---- Concentration ----
    def test_concentration_hhi_effective_holdings_and_categories(self):
        # Equal weight 4 assets: HHI = 4 * (0.25^2) = 0.25, eff = 4.0
        r_eq = p4_risk.analyze_portfolio_concentration({"A": 0.25, "B": 0.25, "C": 0.25, "D": 0.25})
        self.assertAlmostEqual(r_eq["hhi"], 0.25, places=6)
        self.assertAlmostEqual(r_eq["effective_holdings"], 4.0, places=4)
        self.assertAlmostEqual(r_eq["top_3_concentration"], 0.75, places=6)
        self.assertIsNone(r_eq["top_5_concentration"])

        # Single-asset: HHI = 1.0, eff = 1.0
        r_single = p4_risk.analyze_portfolio_concentration({"A": 1.0})
        self.assertEqual(r_single["hhi"], 1.0)
        self.assertEqual(r_single["effective_holdings"], 1.0)

        # Long/short separate concentration + categories
        r_ls = p4_risk.analyze_portfolio_concentration(
            {"AAPL": 0.6, "MSFT": 0.2, "XOM": -0.2},
            categories={"AAPL": "Tech", "MSFT": "Tech"},
        )
        self.assertIsNotNone(r_ls["long_concentration"])
        self.assertIsNotNone(r_ls["short_concentration"])
        self.assertAlmostEqual(r_ls["long_concentration"]["hhi"], 0.75 ** 2 + 0.25 ** 2, places=6)
        self.assertEqual(r_ls["category_concentration"]["by_category"]["Tech"], 0.8)
        self.assertEqual(r_ls["category_concentration"]["missing_categories"], ["XOM"])

        # Zero gross exposure
        r_z = p4_risk.analyze_portfolio_concentration({"A": 0.0, "B": 0.0})
        self.assertEqual(r_z["status"], "ZERO_EXPOSURE")
        self.assertIsNone(r_z["hhi"])

    # ---- Scenarios ----
    def test_scenarios_hand_calculated_missing_extra_and_invalid(self):
        w = {"AAPL": 0.6, "MSFT": 0.4}
        snap_w = copy.deepcopy(w)
        scenarios = [
            {"name": "Crash", "shocks": {"AAPL": -0.10, "MSFT": -0.05}},
            {"name": "Rally", "shocks": {"AAPL": 0.10, "MSFT": 0.05, "EXTRA": 0.20}},
            {"name": "Partial", "shocks": {"AAPL": -0.20}},
        ]
        # Default reject policy for incomplete coverage
        res_rej = p4_risk.analyze_portfolio_scenarios(w, scenarios, missing_shock_policy="reject")
        self.assertEqual(res_rej["scenarios"][0]["status"], "OK")
        # 0.6*(-0.10) + 0.4*(-0.05) = -0.08
        self.assertAlmostEqual(res_rej["scenarios"][0]["portfolio_return"], -0.08, places=8)
        self.assertAlmostEqual(res_rej["scenarios"][0]["scenario_loss"], -0.08, places=8)
        self.assertEqual(res_rej["scenarios"][1]["extra_symbols"], ["EXTRA"])
        self.assertAlmostEqual(res_rej["scenarios"][1]["portfolio_return"], 0.08, places=8)
        self.assertEqual(res_rej["scenarios"][2]["status"], "INCOMPLETE_COVERAGE")
        self.assertIsNone(res_rej["scenarios"][2]["portfolio_return"])
        self.assertEqual(res_rej["scenarios"][2]["missing_symbols"], ["MSFT"])

        # Partial coverage policy
        res_part = p4_risk.analyze_portfolio_scenarios(w, [scenarios[2]], missing_shock_policy="partial_coverage")
        self.assertEqual(res_part["scenarios"][0]["status"], "PARTIAL_COVERAGE")
        self.assertAlmostEqual(res_part["scenarios"][0]["portfolio_return"], -0.12, places=8)

        # Invalid shocks
        with self.assertRaises(ValueError):
            p4_risk.analyze_portfolio_scenarios(w, [{"name": "Bad", "shocks": {"AAPL": -1.0, "MSFT": 0.0}}])
        with self.assertRaises(ValueError):
            p4_risk.analyze_portfolio_scenarios(w, [{"name": "Bad2", "shocks": {"AAPL": True, "MSFT": 0.0}}])

        self.assertEqual(w, snap_w)

    # ---- Integration, Determinism & Safety ----
    def test_combined_risk_integration_and_determinism(self):
        dates = [f"2025-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}" for i in range(65)]
        asset_rets = {
            "AAPL": [{"date": d, "return": 0.005 if i % 2 == 0 else -0.002} for i, d in enumerate(dates)],
            "MSFT": [{"date": d, "return": 0.003 if i % 3 == 0 else 0.001} for i, d in enumerate(dates)],
        }
        bars = {
            "AAPL": [{"date": d, "close": 100.0 + i * 0.5} for i, d in enumerate(dates)],
            "MSFT": [{"date": d, "close": 200.0 + i * 0.3} for i, d in enumerate(dates)],
        }
        reg_rep = p4_reg.analyze_multi_asset_regime(bars, weights={"AAPL": 0.6, "MSFT": 0.4}, benchmark_symbol="AAPL")
        random.seed(77)
        rng_before = random.getstate()

        r1 = p4_risk.analyze_portfolio_risk(
            weights={"AAPL": 0.6, "MSFT": 0.4},
            asset_returns=asset_rets,
            scenarios=[{"name": "Stress", "shocks": {"AAPL": -0.10, "MSFT": -0.05}}],
            run_bootstrap=True,
            bootstrap_seed=42,
            regime_report=reg_rep,
        )
        r2 = p4_risk.analyze_portfolio_risk(
            weights={"AAPL": 0.6, "MSFT": 0.4},
            asset_returns=asset_rets,
            scenarios=[{"name": "Stress", "shocks": {"AAPL": -0.10, "MSFT": -0.05}}],
            run_bootstrap=True,
            bootstrap_seed=42,
            regime_report=reg_rep,
        )
        self.assertEqual(r1, r2)
        self.assertEqual(random.getstate(), rng_before)
        self.assertEqual(r1["mode"], "RESEARCH_ONLY")
        self.assertEqual(r1["temporal_bootstrap_estimate"]["status"], "OK")
        self.assertEqual(r1["regime_attribution_summary"]["attribution_timing"], "contemporaneous")
        self.assertEqual(r1["regime_attribution_summary"]["lagged_attribution_timing"], "lagged_1_bar")

    def test_python38_compatibility_of_module(self):
        path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "agents",
            "hermes",
            "phase4_risk.py",
        )
        with open(path, "r", encoding="utf-8") as fh:
            src = fh.read()
        for forbidden in ("zoneinfo", "removeprefix", "removesuffix"):
            self.assertNotIn(forbidden, src)
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
                self.assertNotIn(node.value.id, ("list", "dict", "tuple", "set"))


if __name__ == "__main__":
    unittest.main()
