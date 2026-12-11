import ast
import math
import os
import unittest

from _load import load

p4_pr = load("agents/hermes", "phase4_portfolio_research")


def _make_series(dates, returns):
    return [{"date": d, "return": r} for d, r in zip(dates, returns)]


class TestMarcusPhase4PortfolioResearch(unittest.TestCase):
    def test_two_asset_hand_calculated_returns_and_equity(self):
        dates = ["2025-01-02", "2025-01-03", "2025-01-06"]
        data = {
            "AAPL": _make_series(dates, [0.10, -0.05, 0.02]),
            "MSFT": _make_series(dates, [0.00, 0.05, 0.04]),
        }
        res = p4_pr.run_portfolio_research(
            data,
            weights={"AAPL": 0.6, "MSFT": 0.4},
            initial_capital=10000.0,
        )
        self.assertEqual(res["status"], "OK")
        self.assertEqual(res["mode"], "SIMULATED_PORTFOLIO_RESEARCH")
        self.assertEqual(res["sample_size"], 3)
        # Expected portfolio returns:
        # t0: 0.6*0.10 + 0.4*0.00 = 0.06
        # t1: 0.6*(-0.05) + 0.4*0.05 = -0.01
        # t2: 0.6*0.02 + 0.4*0.04 = 0.028
        expected_rets = [0.06, -0.01, 0.028]
        for got, exp in zip(res["portfolio_returns"], expected_rets):
            self.assertAlmostEqual(got, exp, places=10)
        # Equity: 10000 * 1.06 * 0.99 * 1.028 = 10787.832
        expected_final = 10000.0 * 1.06 * 0.99 * 1.028
        self.assertAlmostEqual(res["final_equity"], expected_final, places=6)
        self.assertAlmostEqual(res["total_return"], expected_final / 10000.0 - 1.0, places=10)
        # Positive periods: 2 of 3 -> 66.67%
        self.assertAlmostEqual(res["positive_period_pct"], 200.0 / 3.0, places=2)

    def test_three_asset_hand_calculated_returns(self):
        dates = ["2025-02-03", "2025-02-04"]
        data = {
            "A": _make_series(dates, [0.04, -0.02]),
            "B": _make_series(dates, [0.02, 0.06]),
            "C": _make_series(dates, [-0.01, 0.03]),
        }
        res = p4_pr.run_portfolio_research(
            data,
            weights={"A": 0.5, "B": 0.3, "C": 0.2},
            initial_capital=1000.0,
        )
        self.assertEqual(res["status"], "OK")
        # t0: 0.5*0.04 + 0.3*0.02 + 0.2*(-0.01) = 0.024
        # t1: 0.5*(-0.02) + 0.3*0.06 + 0.2*0.03 = 0.014
        self.assertAlmostEqual(res["portfolio_returns"][0], 0.024, places=10)
        self.assertAlmostEqual(res["portfolio_returns"][1], 0.014, places=10)
        self.assertAlmostEqual(res["total_return"], 1.024 * 1.014 - 1.0, places=10)

    def test_equal_weight_explicit_mode_and_missing_weights_rejected(self):
        dates = ["2025-01-02", "2025-01-03"]
        data = {
            "AAPL": _make_series(dates, [0.02, 0.04]),
            "MSFT": _make_series(dates, [0.00, 0.02]),
        }
        # Explicit mode with weights=None must fail
        with self.assertRaises(ValueError):
            p4_pr.run_portfolio_research(data, weights=None, weighting_mode="explicit")

        # Equal weight mode must succeed with 0.5 / 0.5
        res = p4_pr.run_portfolio_research(data, weights=None, weighting_mode="equal_weight")
        self.assertEqual(res["status"], "OK")
        self.assertAlmostEqual(res["weights"]["values"]["AAPL"], 0.5, places=10)
        self.assertAlmostEqual(res["weights"]["values"]["MSFT"], 0.5, places=10)
        self.assertAlmostEqual(res["portfolio_returns"][0], 0.01, places=10)
        self.assertAlmostEqual(res["portfolio_returns"][1], 0.03, places=10)

    def test_invalid_weights_rejected(self):
        dates = ["2025-01-02", "2025-01-03"]
        data = {
            "AAPL": _make_series(dates, [0.01, 0.02]),
            "MSFT": _make_series(dates, [0.01, 0.02]),
        }
        # Sum != 1 without normalize_weights
        with self.assertRaises(ValueError):
            p4_pr.run_portfolio_research(data, weights={"AAPL": 0.4, "MSFT": 0.4})
        # Negative weight without allow_short
        with self.assertRaises(ValueError):
            p4_pr.run_portfolio_research(data, weights={"AAPL": 1.2, "MSFT": -0.2})
        # Symbol mismatch
        with self.assertRaises(ValueError):
            p4_pr.run_portfolio_research(data, weights={"AAPL": 1.0})
        # Boolean weight
        with self.assertRaises(ValueError):
            p4_pr.run_portfolio_research(data, weights={"AAPL": True, "MSFT": 0.0})
        # Non-finite weight
        with self.assertRaises(ValueError):
            p4_pr.run_portfolio_research(data, weights={"AAPL": float("nan"), "MSFT": 1.0})

    def test_weight_normalization(self):
        dates = ["2025-01-02", "2025-01-03"]
        data = {
            "AAPL": _make_series(dates, [0.02, 0.02]),
            "MSFT": _make_series(dates, [0.00, 0.00]),
        }
        res = p4_pr.run_portfolio_research(
            data,
            weights={"AAPL": 3.0, "MSFT": 1.0},
            normalize_weights=True,
        )
        self.assertTrue(res["weights"]["normalized"])
        self.assertAlmostEqual(res["weights"]["values"]["AAPL"], 0.75, places=10)
        self.assertAlmostEqual(res["weights"]["values"]["MSFT"], 0.25, places=10)

    def test_duplicate_and_unsorted_dates_rejected(self):
        data_dup = {
            "AAPL": _make_series(["2025-01-02", "2025-01-02"], [0.01, 0.02]),
            "MSFT": _make_series(["2025-01-02", "2025-01-03"], [0.01, 0.02]),
        }
        with self.assertRaises(ValueError):
            p4_pr.run_portfolio_research(data_dup, weighting_mode="equal_weight")

        data_unsorted = {
            "AAPL": _make_series(["2025-01-03", "2025-01-02"], [0.01, 0.02]),
            "MSFT": _make_series(["2025-01-02", "2025-01-03"], [0.01, 0.02]),
        }
        with self.assertRaises(ValueError):
            p4_pr.run_portfolio_research(data_unsorted, weighting_mode="equal_weight")

    def test_alignment_inner_join_and_strict_complete_no_fill(self):
        data = {
            "AAPL": _make_series(["2025-01-02", "2025-01-03", "2025-01-06"], [0.01, 0.02, 0.03]),
            "MSFT": _make_series(["2025-01-02", "2025-01-06"], [0.04, -0.01]),
        }
        # inner_join: retains 2 dates, discards 1, reports missing_by_symbol, never forward/zero-fills
        res = p4_pr.run_portfolio_research(data, weighting_mode="equal_weight", alignment_policy="inner_join")
        self.assertEqual(res["status"], "OK")
        self.assertFalse(res["alignment"]["forward_fill"])
        self.assertFalse(res["alignment"]["zero_fill"])
        self.assertEqual(res["alignment"]["total_union_dates"], 3)
        self.assertEqual(res["alignment"]["retained_count"], 2)
        self.assertEqual(res["alignment"]["discarded_count"], 1)
        self.assertEqual(res["alignment"]["missing_by_symbol"]["MSFT"], ["2025-01-03"])
        self.assertNotIn("AAPL", res["alignment"]["missing_by_symbol"])
        self.assertEqual([e["date"] for e in res["equity_curve"]], ["2025-01-02", "2025-01-06"])

        # strict_complete: returns INSUFFICIENT_DATA when any date is missing
        res_strict = p4_pr.run_portfolio_research(
            data, weighting_mode="equal_weight", alignment_policy="strict_complete"
        )
        self.assertEqual(res_strict["status"], "INSUFFICIENT_DATA")
        self.assertEqual(res_strict["reason"], "strict_complete_missing_observations")
        self.assertEqual(res_strict["alignment"]["missing_by_symbol"]["MSFT"], ["2025-01-03"])

    def test_drawdown_peak_trough_and_duration(self):
        dates = ["2025-01-02", "2025-01-03", "2025-01-06", "2025-01-07"]
        # Portfolio returns: +10%, -20%, -10%, +50%
        # Equity: 1.10 -> 0.88 -> 0.792 -> 1.188
        # Max drawdown at 2025-01-06: (1.10 - 0.792) / 1.10 = 0.28 (28%)
        data = {
            "AAPL": _make_series(dates, [0.10, -0.20, -0.10, 0.50]),
            "MSFT": _make_series(dates, [0.10, -0.20, -0.10, 0.50]),
        }
        res = p4_pr.run_portfolio_research(data, weighting_mode="equal_weight", initial_capital=100.0)
        self.assertEqual(res["status"], "OK")
        self.assertAlmostEqual(res["max_drawdown"], 0.28, places=10)
        self.assertEqual(res["drawdown_detail"]["peak_date"], "2025-01-02")
        self.assertEqual(res["drawdown_detail"]["trough_date"], "2025-01-06")
        self.assertEqual(res["drawdown_detail"]["max_duration_bars"], 2)

    def test_annualized_metrics_none_when_omitted_and_computed_when_provided(self):
        dates = ["2025-01-02", "2025-01-03", "2025-01-06", "2025-01-07"]
        data = {
            "AAPL": _make_series(dates, [0.01, 0.02, -0.01, 0.03]),
            "MSFT": _make_series(dates, [0.02, 0.00, 0.01, 0.01]),
        }
        res_no_freq = p4_pr.run_portfolio_research(data, weighting_mode="equal_weight")
        self.assertIsNone(res_no_freq["annualized_return"])
        self.assertIsNone(res_no_freq["volatility"])
        self.assertIsNone(res_no_freq["sharpe_ratio"])
        self.assertIsNotNone(res_no_freq["period_volatility"])

        res_freq_no_rf = p4_pr.run_portfolio_research(
            data, weighting_mode="equal_weight", periods_per_year=252
        )
        self.assertIsNotNone(res_freq_no_rf["annualized_return"])
        self.assertIsNotNone(res_freq_no_rf["volatility"])
        self.assertIsNone(res_freq_no_rf["sharpe_ratio"])

        res_full = p4_pr.run_portfolio_research(
            data, weighting_mode="equal_weight", periods_per_year=252, risk_free_rate=0.04
        )
        self.assertIsNotNone(res_full["annualized_return"])
        self.assertIsNotNone(res_full["volatility"])
        self.assertIsNotNone(res_full["sharpe_ratio"])
        self.assertTrue(math.isfinite(res_full["sharpe_ratio"]))

    def test_insufficient_data_and_fewer_than_two_symbols(self):
        with self.assertRaises(ValueError):
            p4_pr.run_portfolio_research(
                {"AAPL": _make_series(["2025-01-02", "2025-01-03"], [0.01, 0.02])},
                weights={"AAPL": 1.0},
            )

        data = {
            "AAPL": _make_series(["2025-01-02"], [0.01]),
            "MSFT": _make_series(["2025-01-02"], [0.02]),
        }
        res = p4_pr.run_portfolio_research(data, weighting_mode="equal_weight", min_observations=2)
        self.assertEqual(res["status"], "INSUFFICIENT_DATA")
        self.assertIn("insufficient_aligned_observations", res["reason"])

    def test_symbol_contribution_reconciles_with_total_return(self):
        dates = ["2025-01-02", "2025-01-03", "2025-01-06", "2025-01-07"]
        data = {
            "AAPL": _make_series(dates, [0.05, -0.03, 0.04, 0.02]),
            "MSFT": _make_series(dates, [-0.02, 0.01, -0.01, 0.03]),
            "NVDA": _make_series(dates, [0.08, 0.02, -0.05, 0.01]),
        }
        res = p4_pr.run_portfolio_research(
            data,
            weights={"AAPL": 0.4, "MSFT": 0.35, "NVDA": 0.25},
            initial_capital=50000.0,
        )
        self.assertEqual(res["status"], "OK")
        contrib_sum = sum(c["weighted_return_contribution"] for c in res["symbol_contributions"])
        self.assertAlmostEqual(contrib_sum, res["total_return"], places=10)
        pct_sum = sum(c["contribution_pct"] for c in res["symbol_contributions"])
        self.assertAlmostEqual(pct_sum, 100.0, places=8)

    def test_exposure_and_hhi_concentration(self):
        dates = ["2025-01-02", "2025-01-03"]
        data = {
            "AAPL": _make_series(dates, [0.01, 0.02]),
            "MSFT": _make_series(dates, [0.01, 0.02]),
        }
        res = p4_pr.run_portfolio_research(data, weights={"AAPL": 0.8, "MSFT": 0.2})
        self.assertAlmostEqual(res["exposures"]["gross_exposure"], 1.0, places=10)
        self.assertAlmostEqual(res["exposures"]["net_exposure"], 1.0, places=10)
        self.assertAlmostEqual(res["exposures"]["largest_abs_weight"], 0.8, places=10)
        # HHI = 0.8^2 + 0.2^2 = 0.64 + 0.04 = 0.68
        self.assertAlmostEqual(res["concentration"]["hhi"], 0.68, places=10)
        self.assertAlmostEqual(res["concentration"]["effective_positions"], 1.0 / 0.68, places=4)

    def test_pairwise_correlation_symmetry_and_zero_variance(self):
        dates = ["2025-01-02", "2025-01-03", "2025-01-06", "2025-01-07"]
        data = {
            "AAPL": _make_series(dates, [0.01, 0.02, 0.03, 0.04]),
            "MSFT": _make_series(dates, [-0.01, -0.02, -0.03, -0.04]),
            "FLAT": _make_series(dates, [0.01, 0.01, 0.01, 0.01]),
        }
        res = p4_pr.run_portfolio_research(
            data, weights={"AAPL": 0.4, "MSFT": 0.4, "FLAT": 0.2}
        )
        corr = res["correlation_matrix"]
        self.assertAlmostEqual(corr["AAPL"]["AAPL"], 1.0, places=10)
        self.assertAlmostEqual(corr["MSFT"]["MSFT"], 1.0, places=10)
        self.assertAlmostEqual(corr["AAPL"]["MSFT"], -1.0, places=10)
        self.assertAlmostEqual(corr["MSFT"]["AAPL"], -1.0, places=10)
        self.assertIsNone(corr["FLAT"]["FLAT"])
        self.assertIsNone(corr["AAPL"]["FLAT"])
        self.assertIsNone(corr["FLAT"]["AAPL"])

    def test_temporal_bootstrap_integration_and_insufficient_evidence_propagation(self):
        # 10 bars -> < 60 required by phase4_bootstrap for portfolio_return
        dates_short = [f"2025-01-{i + 1:02d}" for i in range(10)]
        data_short = {
            "AAPL": _make_series(dates_short, [0.01] * 10),
            "MSFT": _make_series(dates_short, [0.02] * 10),
        }
        res_short = p4_pr.run_portfolio_research(data_short, weighting_mode="equal_weight")
        self.assertEqual(res_short["status"], "OK")
        self.assertEqual(res_short["temporal_robustness"]["status"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(res_short["temporal_robustness"]["series_kind"], "portfolio_return")

        # 65 bars -> >= 60, should return OK from phase4_bootstrap
        dates_long = [f"2025-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}" for i in range(65)]
        r1 = [0.005 if i % 2 == 0 else -0.002 for i in range(65)]
        r2 = [0.003 if i % 3 == 0 else 0.001 for i in range(65)]
        data_long = {
            "AAPL": _make_series(dates_long, r1),
            "MSFT": _make_series(dates_long, r2),
        }
        res_long = p4_pr.run_portfolio_research(
            data_long,
            weighting_mode="equal_weight",
            bootstrap_method="stationary_bootstrap",
            bootstrap_block_length=5,
            bootstrap_n_boot=100,
            bootstrap_seed=77,
        )
        self.assertEqual(res_long["status"], "OK")
        tb = res_long["temporal_robustness"]
        self.assertEqual(tb["status"], "OK")
        self.assertEqual(tb["method"], "stationary_bootstrap")
        self.assertEqual(tb["seed"], 77)
        self.assertEqual(tb["sample_size"], 65)
        self.assertEqual(tb["convention"], "compounded")
        self.assertTrue(math.isfinite(tb["median"]))

    def test_determinism_same_inputs_and_seed(self):
        dates = [f"2025-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}" for i in range(65)]
        data = {
            "AAPL": _make_series(dates, [0.004 * ((i % 5) - 2) for i in range(65)]),
            "MSFT": _make_series(dates, [0.003 * ((i % 4) - 1) for i in range(65)]),
        }
        r1 = p4_pr.run_portfolio_research(data, weighting_mode="equal_weight", bootstrap_seed=19)
        r2 = p4_pr.run_portfolio_research(data, weighting_mode="equal_weight", bootstrap_seed=19)
        self.assertEqual(r1, r2)

    def test_invalid_numeric_inputs_rejected(self):
        dates = ["2025-01-02", "2025-01-03"]
        for bad in (float("nan"), float("inf"), float("-inf"), True, "0.01", -1.0, -1.5):
            data = {
                "AAPL": _make_series(dates, [0.01, bad]),
                "MSFT": _make_series(dates, [0.01, 0.02]),
            }
            with self.assertRaises(ValueError):
                p4_pr.run_portfolio_research(data, weighting_mode="equal_weight")

    def test_no_lookahead_when_future_bars_added(self):
        dates_full = ["2025-01-02", "2025-01-03", "2025-01-06", "2025-01-07"]
        data_full = {
            "AAPL": _make_series(dates_full, [0.02, -0.01, 0.05, -0.25]),
            "MSFT": _make_series(dates_full, [0.01, 0.03, -0.02, 0.30]),
        }
        dates_trunc = dates_full[:2]
        data_trunc = {
            "AAPL": _make_series(dates_trunc, [0.02, -0.01]),
            "MSFT": _make_series(dates_trunc, [0.01, 0.03]),
        }
        res_full = p4_pr.run_portfolio_research(data_full, weights={"AAPL": 0.6, "MSFT": 0.4})
        res_trunc = p4_pr.run_portfolio_research(data_trunc, weights={"AAPL": 0.6, "MSFT": 0.4})
        self.assertEqual(res_full["portfolio_returns"][:2], res_trunc["portfolio_returns"])
        self.assertEqual(res_full["equity_curve"][:2], res_trunc["equity_curve"])

    def test_python38_compatibility_of_module(self):
        path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "agents",
            "hermes",
            "phase4_portfolio_research.py",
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
