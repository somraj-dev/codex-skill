import ast
import os
import unittest

from _load import load

p4_reg = load("agents/hermes", "phase4_regime")


def _bars(closes, start_idx=0, highs=None, lows=None):
    out = []
    for i, c in enumerate(closes):
        idx = start_idx + i
        d = f"2025-{(idx // 28) + 1:02d}-{(idx % 28) + 1:02d}"
        item = {"date": d, "close": c}
        if highs is not None and lows is not None:
            item["high"] = highs[i]
            item["low"] = lows[i]
        out.append(item)
    return out


class TestMarcusPhase4Regime(unittest.TestCase):
    def test_01_strictly_increasing_prices_bullish_trending(self):
        # 15 bars: +2% every bar -> ER == 1.0 >= 0.30, close > sma_fast, momentum > 0
        closes = [100.0 * (1.02 ** i) for i in range(15)]
        res = p4_reg.analyze_regime(
            _bars(closes), symbol="SPY", trend_window=5, slow_window=10, vol_window=5
        )
        self.assertEqual(res["status"], "OK")
        self.assertEqual(res["trend_regime"], "BULLISH")
        self.assertEqual(res["market_structure"], "TRENDING")
        self.assertAlmostEqual(res["indicators"]["kaufman_er"], 1.0, places=6)
        self.assertGreater(res["indicators"]["momentum"], 0.0)

    def test_02_strictly_decreasing_prices_bearish_trending(self):
        closes = [100.0 * (0.98 ** i) for i in range(15)]
        res = p4_reg.analyze_regime(
            _bars(closes), symbol="SPY", trend_window=5, slow_window=10, vol_window=5
        )
        self.assertEqual(res["status"], "OK")
        self.assertEqual(res["trend_regime"], "BEARISH")
        self.assertEqual(res["market_structure"], "TRENDING")
        self.assertAlmostEqual(res["indicators"]["kaufman_er"], 1.0, places=6)
        self.assertLess(res["indicators"]["momentum"], 0.0)

    def test_03_sideways_oscillating_prices_mean_reverting(self):
        # Alternating 100, 102, 100, 102... -> net change ~ 0, ER ~ 0 < 0.30*0.75
        closes = [100.0 if i % 2 == 0 else 102.0 for i in range(15)]
        res = p4_reg.analyze_regime(
            _bars(closes), symbol="SPY", trend_window=4, slow_window=8, vol_window=4
        )
        self.assertEqual(res["status"], "OK")
        self.assertEqual(res["trend_regime"], "SIDEWAYS")
        self.assertEqual(res["market_structure"], "MEAN_REVERTING")
        self.assertAlmostEqual(res["indicators"]["kaufman_er"], 0.0, places=6)

    def test_04_and_05_low_and_high_volatility_regimes(self):
        # Start with moderate vol, then drop to tiny vol -> LOW_VOLATILITY
        rets_low = [0.02, -0.02, 0.02, -0.02, 0.02] * 2 + [0.001, -0.001, 0.001, -0.001, 0.001]
        c_low = [100.0]
        for r in rets_low:
            c_low.append(c_low[-1] * (1.0 + r))
        res_low = p4_reg.analyze_regime(_bars(c_low), trend_window=4, slow_window=8, vol_window=4)
        self.assertEqual(res_low["volatility_regime"], "LOW_VOLATILITY")

        # Start with tiny vol, then spike to large vol -> HIGH_VOLATILITY
        rets_high = [0.001, -0.001, 0.001, -0.001, 0.001] * 2 + [0.05, -0.05, 0.05, -0.05, 0.05]
        c_high = [100.0]
        for r in rets_high:
            c_high.append(c_high[-1] * (1.0 + r))
        res_high = p4_reg.analyze_regime(_bars(c_high), trend_window=4, slow_window=8, vol_window=4)
        self.assertEqual(res_high["volatility_regime"], "HIGH_VOLATILITY")

    def test_06_and_07_volatility_expansion_and_contraction(self):
        rets_exp = [0.002, -0.002] * 5 + [0.03, -0.03, 0.03, -0.03]
        c_exp = [100.0]
        for r in rets_exp:
            c_exp.append(c_exp[-1] * (1.0 + r))
        res_exp = p4_reg.analyze_regime(_bars(c_exp), trend_window=4, slow_window=8, vol_window=4)
        self.assertEqual(res_exp["indicators"]["volatility_state"], "EXPANDING")

        rets_con = [0.03, -0.03] * 5 + [0.002, -0.002, 0.002, -0.002]
        c_con = [100.0]
        for r in rets_con:
            c_con.append(c_con[-1] * (1.0 + r))
        res_con = p4_reg.analyze_regime(_bars(c_con), trend_window=4, slow_window=8, vol_window=4)
        self.assertEqual(res_con["indicators"]["volatility_state"], "CONTRACTING")

    def test_08_and_09_regime_transitions_and_duration(self):
        # Bullish run then sideways oscillation -> must detect transition(s) and duration
        closes = [100.0 + i * 2.0 for i in range(10)] + [118.0, 116.0, 118.0, 116.0, 118.0, 116.0]
        res = p4_reg.analyze_regime(_bars(closes), trend_window=4, slow_window=8, vol_window=4)
        self.assertEqual(res["status"], "OK")
        self.assertGreaterEqual(res["regime_duration"]["transition_count"], 1)
        self.assertGreaterEqual(res["regime_duration"]["current_duration_bars"], 1)
        self.assertIsNotNone(res["regime_duration"]["previous_regime"])
        self.assertIsNotNone(res["regime_duration"]["last_transition_timestamp"])

    def test_10_insufficient_historical_observations(self):
        closes = [100.0, 101.0, 102.0]
        res = p4_reg.analyze_regime(_bars(closes), trend_window=5, slow_window=10, vol_window=5)
        self.assertEqual(res["status"], "INSUFFICIENT_EVIDENCE")
        self.assertIsNone(res["current_regime"])
        self.assertIsNone(res["confidence"])
        self.assertEqual(res["sample_size"], 3)
        self.assertEqual(res["required_history"], 6)

    def test_11_zero_variance_data(self):
        closes = [100.0] * 12
        res = p4_reg.analyze_regime(_bars(closes), trend_window=4, slow_window=8, vol_window=4)
        self.assertEqual(res["status"], "OK")
        self.assertEqual(res["trend_regime"], "SIDEWAYS")
        self.assertEqual(res["volatility_regime"], "LOW_VOLATILITY")
        self.assertEqual(res["indicators"]["rolling_volatility"], 0.0)

    def test_12_and_21_multi_asset_alignment_and_missing_observations(self):
        b1 = _bars([100.0 + i for i in range(12)])
        # Drop index 5 from b2
        b2 = _bars([200.0 - i for i in range(12)])
        dropped_date = b2[5]["date"]
        del b2[5]

        res_ij = p4_reg.analyze_multi_asset_regime(
            {"AAPL": b1, "MSFT": b2},
            alignment_policy="inner_join",
            trend_window=4,
            slow_window=8,
            vol_window=4,
        )
        self.assertEqual(res_ij["status"], "OK")
        self.assertFalse(res_ij["alignment"]["forward_fill"])
        self.assertFalse(res_ij["alignment"]["zero_fill"])
        self.assertEqual(res_ij["alignment"]["discarded_count"], 1)
        self.assertEqual(res_ij["alignment"]["missing_by_symbol"]["MSFT"], [dropped_date])

        res_sc = p4_reg.analyze_multi_asset_regime(
            {"AAPL": b1, "MSFT": b2},
            alignment_policy="strict_complete",
            trend_window=4,
            slow_window=8,
            vol_window=4,
        )
        self.assertEqual(res_sc["status"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(res_sc["reason"], "strict_complete_missing_observations")

    def test_13_and_14_unsorted_and_duplicate_timestamps_rejected(self):
        with self.assertRaises(ValueError):
            p4_reg.analyze_regime([
                {"date": "2025-01-03", "close": 101.0},
                {"date": "2025-01-02", "close": 100.0},
            ])
        with self.assertRaises(ValueError):
            p4_reg.analyze_regime([
                {"date": "2025-01-02", "close": 100.0},
                {"date": "2025-01-02", "close": 101.0},
            ])

    def test_15_invalid_numeric_inputs_rejected(self):
        for bad in (float("nan"), float("inf"), float("-inf"), True, "100", 0.0, -5.0):
            with self.assertRaises(ValueError):
                p4_reg.analyze_regime([
                    {"date": "2025-01-02", "close": 100.0},
                    {"date": "2025-01-03", "close": bad},
                ])

    def test_16_invalid_rolling_window_config_rejected(self):
        b = _bars([100.0 + i for i in range(10)])
        for kw in ({"trend_window": 1}, {"vol_window": 0}, {"slow_window": True}, {"er_threshold": 1.5}):
            with self.assertRaises(ValueError):
                p4_reg.analyze_regime(b, **kw)

    def test_17_and_18_causal_future_append_and_mutation_invariance(self):
        base_closes = [100.0 + i * 1.5 + (0.5 if i % 2 else -0.5) for i in range(20)]
        ext_a = base_closes + [150.0, 90.0, 200.0, 80.0, 220.0]
        ext_b = base_closes + [50.0, 40.0, 30.0, 20.0, 10.0]

        r_base = p4_reg.analyze_regime(_bars(base_closes), trend_window=5, slow_window=10, vol_window=5)
        r_a = p4_reg.analyze_regime(_bars(ext_a), trend_window=5, slow_window=10, vol_window=5)
        r_b = p4_reg.analyze_regime(_bars(ext_b), trend_window=5, slow_window=10, vol_window=5)

        n_base = len(r_base["regime_history"])
        self.assertEqual(r_a["regime_history"][:n_base], r_base["regime_history"])
        self.assertEqual(r_b["regime_history"][:n_base], r_base["regime_history"])
        self.assertEqual(r_a["rolling_metrics"][:n_base], r_base["rolling_metrics"])

    def test_19_rolling_window_boundary_and_hl_range(self):
        # Exact minimum required history: trend_window=4, vol_window=4 -> req_hist = 5 -> 1 classified bar
        closes = [100.0, 102.0, 104.0, 106.0, 108.0]
        highs = [c + 1.0 for c in closes]
        lows = [c - 1.0 for c in closes]
        res = p4_reg.analyze_regime(
            _bars(closes, highs=highs, lows=lows), trend_window=4, slow_window=4, vol_window=4
        )
        self.assertEqual(res["status"], "OK")
        self.assertEqual(len(res["regime_history"]), 1)
        self.assertIsNotNone(res["indicators"]["rolling_hl_range"])

    def test_20_deterministic_repeated_execution(self):
        b = _bars([100.0 + i * 0.8 for i in range(15)])
        r1 = p4_reg.analyze_regime(b, trend_window=4, slow_window=8, vol_window=4)
        r2 = p4_reg.analyze_regime(b, trend_window=4, slow_window=8, vol_window=4)
        self.assertEqual(r1, r2)

    def test_22_and_23_different_regimes_and_portfolio_attribution(self):
        bull = _bars([100.0 * (1.02 ** i) for i in range(15)])
        bear = _bars([100.0 * (0.98 ** i) for i in range(15)])
        res = p4_reg.analyze_multi_asset_regime(
            {"BULL": bull, "BEAR": bear},
            weights={"BULL": 0.6, "BEAR": 0.4},
            benchmark_symbol="BULL",
            trend_window=4,
            slow_window=8,
            vol_window=4,
        )
        self.assertEqual(res["status"], "OK")
        self.assertEqual(res["symbol_regimes"]["BULL"]["trend_regime"], "BULLISH")
        self.assertEqual(res["symbol_regimes"]["BEAR"]["trend_regime"], "BEARISH")
        attr = res["portfolio_regime_analysis"]
        self.assertEqual(attr["status"], "OK")
        self.assertGreaterEqual(len(attr["by_regime"]), 1)

    def test_24_insufficient_portfolio_regime_observations(self):
        b1 = _bars([100.0, 101.0, 102.0])
        b2 = _bars([200.0, 201.0, 202.0])
        res = p4_reg.analyze_multi_asset_regime(
            {"A": b1, "B": b2}, trend_window=5, slow_window=10, vol_window=5
        )
        self.assertEqual(res["status"], "INSUFFICIENT_EVIDENCE")
        self.assertIsNone(res["portfolio_regime_analysis"])

    def test_25_python38_compatibility_of_module(self):
        path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "agents",
            "hermes",
            "phase4_regime.py",
        )
        with open(path, "r", encoding="utf-8") as fh:
            src = fh.read()
        for forbidden in ("zoneinfo", "removeprefix", "removesuffix"):
            self.assertNotIn(forbidden, src)
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
                self.assertNotIn(node.value.id, ("list", "dict", "tuple", "set"))

    def test_26_lagged_vs_contemporaneous_attribution_and_timing_metadata(self):
        # Hand-worked fixture: 7 bars, trend_window=3, vol_window=3 -> req_hist=4
        # Dates d0..d6; regime_history starts at d3 (t=3..6): 4 classified bars
        # d0..d4: strictly up (+10% per bar) -> BULLISH at d3, d4
        # d5, d6: drop (-10%) then flat -> SIDEWAYS/BEARISH at d5, d6
        b1 = _bars([100.0, 110.0, 121.0, 133.1, 146.41, 131.769, 131.769])
        b2 = _bars([100.0, 110.0, 121.0, 133.1, 146.41, 131.769, 131.769])
        res = p4_reg.analyze_multi_asset_regime(
            {"B1": b1, "B2": b2},
            benchmark_symbol="B1",
            trend_window=3,
            slow_window=3,
            vol_window=3,
        )
        attr = res["portfolio_regime_analysis"]
        self.assertEqual(attr["attribution_timing"], "contemporaneous")
        self.assertEqual(attr["lagged_attribution_timing"], "lagged_1_bar")
        self.assertEqual(attr["lagged_status"], "OK")
        # Contemporaneous has 4 observations (d3, d4, d5, d6); lagged has 3 (d3->d4, d4->d5, d5->d6)
        contemp_obs = sum(v["observation_count"] for v in attr["by_regime"].values())
        lagged_obs = sum(v["observation_count"] for v in attr["lagged_by_regime"].values())
        self.assertEqual(contemp_obs, 4)
        self.assertEqual(lagged_obs, 3)

        # Single-bar regime_history -> lagged_status must be INSUFFICIENT_EVIDENCE
        res_1 = p4_reg.analyze_multi_asset_regime(
            {"B1": _bars([100.0, 102.0, 104.0, 106.0]), "B2": _bars([100.0, 102.0, 104.0, 106.0])},
            benchmark_symbol="B1",
            trend_window=3,
            slow_window=3,
            vol_window=3,
        )
        self.assertEqual(res_1["portfolio_regime_analysis"]["lagged_status"], "INSUFFICIENT_EVIDENCE")

    def test_27_expanding_drawdown_and_benchmark_selection_policy(self):
        b1 = _bars([100.0 + i for i in range(8)])
        b2 = _bars([200.0 - i for i in range(8)])
        res_default = p4_reg.analyze_multi_asset_regime(
            {"FIRST": b1, "SECOND": b2}, trend_window=3, slow_window=3, vol_window=3
        )
        self.assertEqual(res_default["benchmark_symbol"], "FIRST")
        self.assertEqual(res_default["benchmark_selection_policy"], "first_input_symbol")
        ind = res_default["symbol_regimes"]["FIRST"]["indicators"]
        self.assertEqual(ind["expanding_drawdown"], ind["rolling_drawdown"])

        res_explicit = p4_reg.analyze_multi_asset_regime(
            {"FIRST": b1, "SECOND": b2}, benchmark_symbol="SECOND", trend_window=3, slow_window=3, vol_window=3
        )
        self.assertEqual(res_explicit["benchmark_symbol"], "SECOND")
        self.assertEqual(res_explicit["benchmark_selection_policy"], "explicit")

    def test_28_exact_vol_percentile_ties_and_zero_prior_vol(self):
        # Zero prior vol followed by non-zero vol -> vol_exp_ratio is None, vol_state == UNKNOWN
        closes = [100.0] * 8 + [102.0, 99.0, 103.0]
        res = p4_reg.analyze_regime(_bars(closes), trend_window=3, slow_window=3, vol_window=3)
        self.assertIsNone(res["indicators"]["volatility_expansion_ratio"])
        self.assertEqual(res["indicators"]["volatility_state"], "UNKNOWN")

    def test_29_expansion_contraction_threshold_equality(self):
        # Directly verify exact 1.15 and 0.85 boundaries in _compute_causal_bar_indicators
        # Build 4 bars whose vol_window=3 sample std * sqrt(252) = 1.0, and test prior_vol = 1.0/1.15 and 1.0/0.85
        closes = [100.0, 101.0, 100.0, 101.0]
        cleaned = [{"date": f"2025-01-0{i + 1}", "close": c, "high": None, "low": None} for i, c in enumerate(closes)]
        rets = [(closes[i] - closes[i - 1]) / closes[i - 1] for i in range(1, 4)]
        curr_vol = p4_reg._sample_std(rets) * (252.0 ** 0.5)
        ind_hi = p4_reg._compute_causal_bar_indicators(
            cleaned, 3, rets, [curr_vol / 1.15, 0.0, 0.0], 101.0, 3, 3, 3, 252
        )
        self.assertEqual(ind_hi["volatility_state"], "STABLE")
        ind_lo = p4_reg._compute_causal_bar_indicators(
            cleaned, 3, rets, [curr_vol / 0.85, 0.0, 0.0], 101.0, 3, 3, 3, 252
        )
        self.assertEqual(ind_lo["volatility_state"], "STABLE")

    def test_30_ohlc_validation_and_missing_hl_observations(self):
        # Invalid OHLC: high < low, negative/NaN/bool high or low
        with self.assertRaises(ValueError):
            p4_reg.analyze_regime([
                {"date": "2025-01-01", "close": 100.0, "high": 99.0, "low": 101.0},
                {"date": "2025-01-02", "close": 101.0, "high": 102.0, "low": 100.0},
            ])
        for bad in (0.0, -1.0, float("nan"), True):
            with self.assertRaises(ValueError):
                p4_reg.analyze_regime([
                    {"date": "2025-01-01", "close": 100.0, "high": bad, "low": 99.0},
                    {"date": "2025-01-02", "close": 101.0},
                ])
        # Missing high/low -> rolling_hl_range is None
        res = p4_reg.analyze_regime(_bars([100.0, 101.0, 102.0, 103.0, 104.0]), trend_window=3, slow_window=3, vol_window=3)
        self.assertIsNone(res["indicators"]["rolling_hl_range"])

    def test_31_symbol_order_invariance_and_input_immutability(self):
        import copy
        b1 = _bars([100.0 * (1.01 ** i) for i in range(10)])
        b2 = _bars([100.0 * (0.99 ** i) for i in range(10)])
        snap1 = copy.deepcopy(b1)
        snap2 = copy.deepcopy(b2)
        r1 = p4_reg.analyze_multi_asset_regime(
            {"A": b1, "B": b2}, weights={"A": 0.6, "B": 0.4}, benchmark_symbol="A",
            trend_window=3, slow_window=3, vol_window=3,
        )
        r2 = p4_reg.analyze_multi_asset_regime(
            {"B": b2, "A": b1}, weights={"B": 0.4, "A": 0.6}, benchmark_symbol="A",
            trend_window=3, slow_window=3, vol_window=3,
        )
        self.assertEqual(r1["portfolio_regime_analysis"], r2["portfolio_regime_analysis"])
        self.assertEqual(b1, snap1)
        self.assertEqual(b2, snap2)


if __name__ == "__main__":
    unittest.main()
