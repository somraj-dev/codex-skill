import random
import unittest

from _load import load

p4_boot = load("agents/hermes", "phase4_bootstrap")
p3_rob = load("agents/hermes", "phase3_robustness")


class TestMarcusPhase4Bootstrap(unittest.TestCase):
    def test_mbb_contiguous_blocks_and_no_wrap(self):
        series = list(range(10))
        rng = random.Random(123)
        for _ in range(50):
            sample = p4_boot.moving_block_sample(series, block_length=4, rng=rng, target_length=8)
            self.assertEqual(len(sample), 8)
            # First 4 elements and next 4 elements must each be contiguous in `series` (never wrapped like 8,9,0,1)
            for b_start in (0, 4):
                blk = sample[b_start:b_start + 4]
                self.assertEqual(blk, list(range(blk[0], blk[0] + 4)))
                self.assertLessEqual(blk[0], 6)

    def test_cbb_circular_wrap_correctness(self):
        series = [0, 1, 2, 3, 4]
        rng = random.Random(7)
        saw_wrap = False
        for _ in range(100):
            sample = p4_boot.circular_block_sample(series, block_length=3, rng=rng, target_length=3)
            self.assertEqual(len(sample), 3)
            if sample in ([3, 4, 0], [4, 0, 1]):
                saw_wrap = True
                break
        self.assertTrue(saw_wrap, "CBB should allow circular wrap across end->start")

    def test_sb_geometric_block_length_and_expected_average(self):
        # Use unique consecutive values 0..999; a block break occurs when s[i] != (s[i-1] + 1) % 1000
        series = list(range(1000))
        avg_l = 5.0
        rng = random.Random(42)
        sample = p4_boot.stationary_bootstrap_sample(series, avg_block_length=avg_l, rng=rng, target_length=10000)
        self.assertEqual(len(sample), 10000)
        breaks = sum(1 for i in range(1, len(sample)) if sample[i] != (sample[i - 1] + 1) % 1000)
        # Empirical average block length should be reasonably close to 5.0 (within [4.2, 5.8])
        emp_avg_l = len(sample) / float(breaks + 1)
        self.assertGreater(emp_avg_l, 4.2)
        self.assertLess(emp_avg_l, 5.8)

    def test_seed_determinism_and_seed_variation(self):
        series = [10.0, -5.0, 8.0, 12.0, -3.0] * 6
        r1 = p4_boot.analyze_temporal_bootstrap(series, series_kind="trade_pnl", method="stationary_bootstrap", block_length=4.0, n_boot=100, seed=99)
        r2 = p4_boot.analyze_temporal_bootstrap(series, series_kind="trade_pnl", method="stationary_bootstrap", block_length=4.0, n_boot=100, seed=99)
        r3 = p4_boot.analyze_temporal_bootstrap(series, series_kind="trade_pnl", method="stationary_bootstrap", block_length=4.0, n_boot=100, seed=100)
        self.assertEqual(r1, r2)
        self.assertNotEqual(r1["p5"], r3["p5"])

    def test_percentile_cumulative_drawdown_and_autocorrelation_math(self):
        vals = [10.0, 20.0, 30.0, 40.0, 50.0]
        self.assertEqual(p4_boot.percentile(vals, 0.0), 10.0)
        self.assertEqual(p4_boot.percentile(vals, 0.25), 20.0)
        self.assertEqual(p4_boot.percentile(vals, 0.50), 30.0)
        self.assertEqual(p4_boot.percentile(vals, 0.95), 48.0)

        # Arithmetic cumulative & drawdown: [100, -40, -10, 20] -> eq=[100, 60, 50, 70], peak=100, mdd=50
        self.assertAlmostEqual(p4_boot.cumulative_outcome([100.0, -40.0, -10.0, 20.0], convention="arithmetic"), 70.0)
        self.assertAlmostEqual(p4_boot.max_drawdown([100.0, -40.0, -10.0, 20.0], convention="arithmetic"), 50.0)

        # Compounded cumulative & drawdown: [0.10, -0.20] -> eq=1.1*0.8=0.88, cum=-0.12, peak=1.1, mdd=(1.1-0.88)/1.1=0.20
        self.assertAlmostEqual(p4_boot.cumulative_outcome([0.10, -0.20], convention="compounded"), -0.12, places=6)
        self.assertAlmostEqual(p4_boot.max_drawdown([0.10, -0.20], convention="compounded"), 0.20, places=6)

        # Strictly increasing linear series has lag-1 autocorrelation == 1.0
        self.assertEqual(p4_boot.lag1_autocorrelation([1.0, 2.0, 3.0, 4.0, 5.0]), 1.0)
        # Autocorrelated alternating vs persistent series
        ac_pos = p4_boot.lag1_autocorrelation([10.0, 9.0, 8.0, 7.0, -7.0, -8.0, -9.0, -10.0] * 3)
        self.assertGreater(ac_pos, 0.4)

    def test_insufficient_sample_sizes_return_insufficient_evidence(self):
        # < 20 trade observations
        res_tr = p4_boot.analyze_temporal_bootstrap([10.0] * 19, series_kind="trade_pnl", method="moving_block", block_length=3, n_boot=50)
        self.assertEqual(res_tr["status"], "INSUFFICIENT_EVIDENCE")
        self.assertIsNone(res_tr["p5"])
        self.assertIsNone(res_tr["max_drawdown_p95"])

        # < 60 portfolio return observations
        res_pf = p4_boot.analyze_temporal_bootstrap([0.005] * 59, series_kind="portfolio_return", method="circular_block", block_length=5, n_boot=50)
        self.assertEqual(res_pf["status"], "INSUFFICIENT_EVIDENCE")
        self.assertIsNone(res_pf["median"])

        # >= 60 portfolio return observations -> OK
        res_ok = p4_boot.analyze_temporal_bootstrap([0.005 if i % 3 else -0.004 for i in range(60)], series_kind="portfolio_return", method="circular_block", block_length=5, n_boot=50)
        self.assertEqual(res_ok["status"], "OK")
        self.assertEqual(res_ok["convention"], "compounded")
        self.assertIsNotNone(res_ok["p5"])

    def test_validation_and_failure_handling(self):
        valid_20 = [5.0 if i % 2 == 0 else -2.0 for i in range(20)]
        bad_calls = [
            ([], {}),  # empty
            ([1.0, float("nan")] * 10, {}),  # NaN
            ([1.0, float("inf")] * 10, {}),  # +Inf
            ([1.0, float("-inf")] * 10, {}),  # -Inf
            ([1.0, "bad"] * 10, {}),  # non-numeric
            ([1.0, True] * 10, {}),  # bool in series
            (valid_20, {"method": "invalid_method"}),
            (valid_20, {"block_length": 0}),
            (valid_20, {"block_length": 21}),
            (valid_20, {"block_length": True}),
            (valid_20, {"block_length": 2.5, "method": "moving_block"}),
            (valid_20, {"n_boot": 0}),
            (valid_20, {"n_boot": -5}),
            (valid_20, {"n_boot": True}),
            (valid_20, {"seed": True}),
            (valid_20, {"series_kind": "unknown_kind"}),
            ([-1.0] + [0.01] * 59, {"series_kind": "portfolio_return"}),  # compounded <= -1.0
        ]
        for s, kw in bad_calls:
            with self.assertRaises(ValueError, msg=repr((s[:2], kw))):
                p4_boot.analyze_temporal_bootstrap(s, **kw)

    def test_phase3_iid_bootstrap_unchanged(self):
        trades = [{"net_pnl": 50.0}, {"net_pnl": -20.0}, {"net_pnl": 30.0}, {"net_pnl": 10.0}]
        out = p3_rob._bootstrap_trades(trades, seed=42, n_boot=200)
        self.assertEqual(out["sample_trades"], 4)
        self.assertIn("positive_pct", out)
        self.assertIn("p5_pnl", out)


if __name__ == "__main__":
    unittest.main()
