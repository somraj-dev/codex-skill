import json
import math
import os
import random
import tempfile
import unittest

from _load import ROOT, load

backtest_mod = load("trader-backtest", "backtest")
quant_mod = load("trader-quant", "quant")
regime_mod = load("trader-regime", "regime")
contracts = load("trader-data", "contracts")


def _make_bars(closes, opens=None, volume=100000):
    bars = []
    for i, c in enumerate(closes):
        o = opens[i] if opens else c
        h = max(o, c) * 1.005
        l = min(o, c) * 0.995
        day = "2026-01-{0:02d}".format((i % 28) + 1)
        bars.append({
            "timestamp_utc": "{0}T15:00:00Z".format(day),
            "timestamp_local": "2026-{0:04d}T10:00:00-05:00".format(i + 1),
            "open": round(o, 4),
            "high": round(h, 4),
            "low": round(l, 4),
            "close": round(c, 4),
            "volume": volume,
        })
    return bars


class TestBacktest(unittest.TestCase):
    def test_no_lookahead_bias_fills_next_bar_open(self):
        # Build flat bars then sudden rise so sma(3) > sma(5) at bar 6 close
        closes = [100, 100, 100, 100, 100, 100, 110, 120, 120]
        opens =  [100, 100, 100, 100, 100, 100, 101, 115, 120]
        bars = _make_bars(closes, opens=opens)
        res = backtest_mod.run_backtest_on_bars(
            bars, symbol="AAPL", market="us", interval="1d",
            strategy="sma_cross", params={"fast_period": 2, "slow_period": 5},
            assumptions={"slippage_bps": 0, "spread_bps": 0, "commission_per_share": 0, "min_commission": 0},
        )
        # Signal fires at bar 6 close (110), must fill at bar 7 OPEN (115), NOT bar 6 close (110)
        self.assertGreaterEqual(len(res["trades"]), 1)
        self.assertAlmostEqual(res["trades"][0]["entry_price"], 115.0, places=2)

    def test_slippage_and_commission_reduce_pnl(self):
        closes = [100] * 10 + [105 + i for i in range(15)]
        bars = _make_bars(closes)
        res_zero = backtest_mod.run_backtest_on_bars(
            bars, "RELIANCE.NS", "nse", "1d", "sma_cross", {"fast_period": 3, "slow_period": 8},
            assumptions={"slippage_bps": 0, "spread_bps": 0, "commission_per_share": 0, "min_commission": 0}
        )
        res_cost = backtest_mod.run_backtest_on_bars(
            bars, "RELIANCE.NS", "nse", "1d", "sma_cross", {"fast_period": 3, "slow_period": 8},
            assumptions={"slippage_bps": 10, "spread_bps": 4, "commission_per_share": 0.1, "min_commission": 20}
        )
        self.assertGreater(res_zero["metrics"]["final_equity"], res_cost["metrics"]["final_equity"])
        self.assertGreater(res_cost["metrics"]["total_commissions"], 0.0)

    def test_yaml_strategy_and_walk_forward(self):
        cfg = backtest_mod.parse_strategy_file(os.path.join(ROOT, "trader-backtest", "strategy.example.yaml"))
        self.assertEqual(cfg["market"], "nse")
        self.assertEqual(cfg["symbols"], ["RELIANCE.NS"])
        self.assertEqual(cfg["params"]["fast_period"], 10)

        closes = [100 + math.sin(i / 3.0) * 5 + i * 0.2 for i in range(120)]
        bars = _make_bars(closes)
        wf = backtest_mod.walk_forward_backtest(
            bars, "AAPL", "us", "1d", "sma_cross", {"fast_period": 5, "slow_period": 15}, {},
            train_bars=60, test_bars=30
        )
        self.assertEqual(len(wf["folds"]), 2)


class TestQuant(unittest.TestCase):
    def test_pairs_cointegration_and_zscore(self):
        rng = random.Random(123)
        x_vals = [100.0]
        for _ in range(79):
            x_vals.append(x_vals[-1] + rng.gauss(0.1, 1.0))
        # Mean-reverting spread around 2 * x + 10
        noise = 0.0
        y_vals = []
        for i, x in enumerate(x_vals):
            noise = 0.4 * noise + rng.gauss(0, 0.3)
            if i == len(x_vals) - 1:
                noise += 3.0  # spike spread positive on last bar
            y_vals.append(2.0 * x + 10.0 + noise)

        sa = contracts.make_ohlcv_series("TCS.NS", "nse", "offline", "offline_fixture", "1d", _make_bars(y_vals), {})
        sb = contracts.make_ohlcv_series("INFY.NS", "nse", "offline", "offline_fixture", "1d", _make_bars(x_vals), {})
        sig = quant_mod.analyze_pairs(sa, sb, lookback=20, entry_z=1.5)
        self.assertEqual(sig["market"], "nse")
        self.assertAlmostEqual(sig["metrics"]["hedge_ratio_beta"], 2.0, delta=0.15)
        self.assertTrue(sig["metrics"]["cointegration"]["cointegrated_5pct"])
        self.assertEqual(sig["direction"], "SHORT_SPREAD")

    def test_single_and_factors(self):
        closes_m = [100.0 + i * 0.5 for i in range(40)]
        closes_a = [200.0 + i * 1.2 for i in range(40)]
        sa = contracts.make_ohlcv_series("AAPL", "us", "offline", "offline_fixture", "1d", _make_bars(closes_a), {})
        sm = contracts.make_ohlcv_series("SPY", "us", "offline", "offline_fixture", "1d", _make_bars(closes_m), {})
        sig = quant_mod.analyze_single(sa, lookback=20)
        self.assertEqual(sig["direction"], "MOMENTUM_LONG")
        fac = quant_mod.analyze_factors(sa, sm)
        self.assertGreater(fac["beta"], 0.0)


class TestRegime(unittest.TestCase):
    def test_trending_up_and_ranging_regimes(self):
        up = [100.0 + i * 1.0 for i in range(60)]
        s_up = contracts.make_regime_state if hasattr(contracts, "make_regime_state") else None
        self.assertIsNotNone(s_up)
        ser_up = contracts.make_ohlcv_series("^NSEI", "nse", "offline", "offline_fixture", "1d", _make_bars(up), {})
        st_up = regime_mod.classify_regime(ser_up)
        self.assertEqual(st_up["trend_regime"], "TRENDING_UP")
        self.assertFalse(st_up["auto_modify_risk"])

        chop = [100.0 + (2.0 if i % 2 == 0 else -2.0) for i in range(60)]
        ser_chop = contracts.make_ohlcv_series("SPY", "us", "offline", "offline_fixture", "1d", _make_bars(chop), {})
        st_chop = regime_mod.classify_regime(ser_chop)
        self.assertEqual(st_chop["trend_regime"], "RANGING")
        self.assertFalse(st_chop["auto_modify_risk"])


if __name__ == "__main__":
    unittest.main()
