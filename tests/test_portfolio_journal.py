import json
import os
import tempfile
import unittest

from _load import load

contracts = load("trader-data", "contracts")
portfolio_mod = load("trader-portfolio", "portfolio")
journal_mod = load("trader-journal", "journal")


class TestPortfolio(unittest.TestCase):
    def test_portfolio_overview_exposure_and_stress(self):
        with tempfile.TemporaryDirectory() as tmp:
            port_p = os.path.join(tmp, "portfolio.json")
            prices_p = os.path.join(tmp, "prices.json")
            broker_p = os.path.join(tmp, "broker.json")
            cfg_p = os.path.join(tmp, "config.json")
            data_dir = os.path.join(tmp, "data")
            os.makedirs(data_dir, exist_ok=True)

            with open(cfg_p, "w", encoding="utf-8") as fh:
                json.dump({"budget": 10000, "max_position_pct": 50, "cash_buffer_pct": 10}, fh)
            with open(port_p, "w", encoding="utf-8") as fh:
                json.dump({
                    "cash": 2000.0,
                    "positions": [
                        {"symbol": "AAPL", "qty": 20, "avg_cost": 180.0},
                        {"symbol": "RELIANCE.NS", "qty": 2, "avg_cost": 2900.0},
                    ],
                }, fh)
            with open(prices_p, "w", encoding="utf-8") as fh:
                json.dump({"AAPL": {"price": 200.0}, "RELIANCE.NS": {"price": 3000.0}}, fh)
            with open(broker_p, "w", encoding="utf-8") as fh:
                json.dump({"orders": [{"symbol": "AAPL", "realized_pnl": 120.5}]}, fh)

            # Save minimal daily ohlcv_series for AAPL & SPY to verify beta/vol/drawdown
            for sym, closes in (("AAPL", [190, 195, 192, 200]), ("SPY", [500, 505, 502, 510])):
                bars = [
                    {"timestamp_utc": "2026-12-0{0}T21:00:00Z".format(i + 1),
                     "timestamp_local": "2026-12-0{0}T16:00:00-05:00".format(i + 1),
                     "open": c, "high": c + 1, "low": c - 1, "close": c, "volume": 1000}
                    for i, c in enumerate(closes)
                ]
                sdoc = contracts.make_ohlcv_series(
                    symbol=sym, market="us", provider="offline", data_class="offline_fixture",
                    interval="1d", bars=bars, quality={}
                )
                with open(os.path.join(data_dir, "us_{0}_1d.json".format(sym)), "w", encoding="utf-8") as fh:
                    json.dump(sdoc, fh)

            snap = portfolio_mod.analyze_portfolio(
                portfolio_path=port_p, prices_path=prices_p, broker_path=broker_p,
                trader_config_path=cfg_p, data_dir=data_dir, market="all"
            )
            # Cash 2000 + AAPL (20*200=4000) + RELIANCE.NS (2*3000=6000) = 12000
            self.assertAlmostEqual(snap["equity"], 12000.0, places=2)
            self.assertAlmostEqual(snap["metrics"]["unrealized_pnl"], 600.0, places=2)
            self.assertAlmostEqual(snap["metrics"]["realized_pnl"], 120.5, places=2)
            self.assertEqual(snap["metrics"]["market_exposure_pct"]["us"], 33.33)
            self.assertEqual(snap["metrics"]["market_exposure_pct"]["nse"], 50.0)
            self.assertIsNotNone(snap["metrics"]["annualized_vol_pct"])
            self.assertIsNotNone(snap["metrics"]["beta"])
            self.assertEqual(len(snap["metrics"]["stress_scenarios"]), 4)
            # CLI smoke
            self.assertEqual(portfolio_mod.main(["overview", "--portfolio", port_p, "--prices", prices_p]), 0)
            self.assertEqual(portfolio_mod.main(["exposure", "--portfolio", port_p, "--prices", prices_p]), 0)
            self.assertEqual(portfolio_mod.main(["stress-test", "--portfolio", port_p, "--prices", prices_p]), 0)


class TestJournal(unittest.TestCase):
    def test_journal_sync_record_and_performance(self):
        with tempfile.TemporaryDirectory() as tmp:
            jpath = os.path.join(tmp, "journal.json")
            plan_p = os.path.join(tmp, "plan.json")
            orders_p = os.path.join(tmp, "orders.json")
            risk_p = os.path.join(tmp, "risk.json")
            broker_p = os.path.join(tmp, "broker.json")

            with open(plan_p, "w", encoding="utf-8") as fh:
                json.dump({"symbol": "TSLA", "setup": "orb", "entry": 400.0, "stop": 392.0, "created_at": "2026-12-01T15:00:00Z"}, fh)
            with open(orders_p, "w", encoding="utf-8") as fh:
                json.dump({"created_at": "2026-12-01T15:01:00Z", "orders": [{"symbol": "TSLA", "qty": 6}]}, fh)
            with open(risk_p, "w", encoding="utf-8") as fh:
                json.dump({"checked_at": "2026-12-01T15:02:00Z", "verdicts": [{"symbol": "TSLA", "verdict": "PASS"}]}, fh)
            with open(broker_p, "w", encoding="utf-8") as fh:
                json.dump({"orders": []}, fh)

            added1 = journal_mod.sync_from_workspace(jpath, plan_p, orders_p, risk_p, broker_p)
            added2 = journal_mod.sync_from_workspace(jpath, plan_p, orders_p, risk_p, broker_p)
            self.assertEqual(added1, 3)
            self.assertEqual(added2, 0)  # deduplicated

            # Record 3 trade outcomes: 2 wins, 1 loss (US + NSE)
            journal_mod.main([
                "record", "TSLA", "--market", "us", "--stage", "outcome", "--strategy", "orb",
                "--qty", "10", "--entry-price", "400", "--exit-price", "416",
                "--risk-usd", "80", "--commission", "2", "--slippage", "3",
                "--timestamp", "2026-12-01T19:00:00Z", "--journal", jpath
            ])
            journal_mod.main([
                "record", "RELIANCE", "--market", "nse", "--stage", "outcome", "--strategy", "orb",
                "--qty", "10", "--entry-price", "2900", "--exit-price", "2880",
                "--risk-usd", "200", "--commission", "20", "--slippage", "0",
                "--timestamp", "2026-12-02T09:00:00Z", "--journal", jpath
            ])
            journal_mod.main([
                "record", "TCS", "--market", "nse", "--stage", "outcome", "--strategy", "momentum",
                "--qty", "5", "--entry-price", "4000", "--exit-price", "4060",
                "--risk-usd", "100", "--commission", "15", "--slippage", "5",
                "--timestamp", "2026-12-03T09:00:00Z", "--journal", jpath
            ])

            perf = journal_mod.compute_performance(jpath)
            ov = perf["overall"]
            # Trade 1: +160 - 5 = +155; Trade 2: -200 - 20 = -220; Trade 3: +300 - 20 = +280
            # Net = +215, Costs = 45, MaxDD = 220, PF = (155+280)/220 = 1.9773
            self.assertEqual(ov["trades"], 3)
            self.assertEqual(ov["wins"], 2)
            self.assertEqual(ov["losses"], 1)
            self.assertAlmostEqual(ov["net_pnl"], 215.0, places=2)
            self.assertAlmostEqual(ov["transaction_costs"], 45.0, places=2)
            self.assertAlmostEqual(ov["max_drawdown_usd"], 220.0, places=2)
            self.assertAlmostEqual(ov["profit_factor"], 1.9773, places=3)
            self.assertIn("orb", perf["by_strategy"])
            self.assertIn("momentum", perf["by_strategy"])
            self.assertIn("nse", perf["by_market"])
            self.assertIn("us", perf["by_market"])
            self.assertEqual(journal_mod.main(["performance", "--journal", jpath]), 0)


if __name__ == "__main__":
    unittest.main()
