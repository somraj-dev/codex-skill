import json
import os
import tempfile
import unittest
from unittest import mock

from _load import ROOT, load

exit_mod = load("trader-exit", "exit")
size_mod = load("trader-budget", "size")
risk_mod = load("trader-risk", "check")
broker_mod = load("trader-broker", "ticket")
portfolio_mod = load("trader-portfolio", "portfolio")
journal_mod = load("trader-journal", "journal")
backtest_mod = load("trader-backtest", "backtest")
data_mod = load("trader-data", "data")


class TestPhase9EndToEnd(unittest.TestCase):
    def test_e2e_us_pipeline_reconciles_portfolio_and_journal(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_p = os.path.join(tmp, "config.json")
            plan_p = os.path.join(tmp, "plan.json")
            orders_p = os.path.join(tmp, "orders.json")
            prices_p = os.path.join(tmp, "prices.json")
            port_p = os.path.join(tmp, "portfolio.json")
            risk_p = os.path.join(tmp, "risk.json")
            broker_p = os.path.join(tmp, "broker.json")
            journal_p = os.path.join(tmp, "journal.json")

            with open(os.path.join(ROOT, "trader-budget", "config.example.json"), encoding="utf-8") as fh:
                cfg = json.load(fh)
            with open(cfg_p, "w", encoding="utf-8") as fh:
                json.dump(cfg, fh)

            # 1. Plan (trader-exit)
            with open(plan_p, "w", encoding="utf-8") as fh:
                json.dump({
                    "symbol": "TSLA", "side": "buy", "setup": "orb",
                    "entry": 400.0, "stop": 392.0, "target": 416.0,
                    "risk_per_share": 8.0, "reward_risk": 2.0,
                    "flat_by": "15:55", "created_at": "2026-10-19T14:00:00Z",
                }, fh)

            # 2. Fresh prices (alerts.py format)
            with open(prices_p, "w", encoding="utf-8") as fh:
                json.dump({
                    "as_of": "2026-10-19T14:05:00Z",
                    "prices": {"TSLA": 400.0},
                    "detail": {"TSLA": {"price": 400.0, "time": "2026-10-19T14:05:00Z"}},
                }, fh)

            # 3. Position sizing (trader-budget)
            with open(plan_p, encoding="utf-8") as fh:
                plan_doc = json.load(fh)
            sized = size_mod.size_trade(plan_doc, cfg, price=400.0)
            order_doc = size_mod.bracket_order(sized)
            size_mod.write_orders(orders_p, [order_doc], cfg, source="test")

            # 4. Pre-trade risk check (trader-risk)
            rc_rk = risk_mod.main([
                "--orders", orders_p, "--config", cfg_p, "--prices", prices_p,
                "--state", broker_p, "--out", risk_p, "--now", "2026-10-19 10:07"
            ])
            self.assertEqual(rc_rk, 0)

            # 5. Broker show, explicit "yes" approval, and placed fill (trader-broker)
            rc_sh = broker_mod.main([
                "show", "--orders", orders_p, "--config", cfg_p,
                "--risk", risk_p, "--state", broker_p, "--now", "2026-10-19 10:08"
            ])
            self.assertEqual(rc_sh, 0)

            # Non-"yes" must be refused
            rc_bad = broker_mod.main([
                "approve", "--index", "1", "--reply", "ok",
                "--orders", orders_p, "--config", cfg_p,
                "--risk", risk_p, "--state", broker_p, "--now", "2026-10-19 10:08"
            ])
            self.assertEqual(rc_bad, 1)

            rc_yes = broker_mod.main([
                "approve", "--index", "1", "--reply", "yes",
                "--orders", orders_p, "--config", cfg_p,
                "--risk", risk_p, "--state", broker_p, "--now", "2026-10-19 10:08"
            ])
            self.assertEqual(rc_yes, 0)

            qty = order_doc["qty"]
            rc_res = broker_mod.main([
                "result", "--index", "1", "--status", "placed",
                "--filled-qty", str(qty), "--filled-price", "400.0",
                "--orders", orders_p, "--config", cfg_p,
                "--risk", risk_p, "--state", broker_p, "--portfolio", port_p,
                "--now", "2026-10-19 10:09"
            ])
            self.assertEqual(rc_res, 0)

            # 6. Portfolio reconciliation (trader-portfolio reads ticket.py's portfolio.json & prices.json)
            with open(prices_p, "w", encoding="utf-8") as fh:
                json.dump({"as_of": "2026-10-19T15:00:00Z", "prices": {"TSLA": 410.0}}, fh)
            snap = portfolio_mod.analyze_portfolio(
                portfolio_path=port_p, prices_path=prices_p, broker_path=broker_p,
                trader_config_path=cfg_p, data_dir=tmp
            )
            self.assertEqual(snap["metrics"]["position_count"], 1)
            self.assertEqual(snap["positions"][0]["symbol"], "TSLA")
            self.assertAlmostEqual(snap["positions"][0]["qty"], float(qty), places=4)
            self.assertAlmostEqual(snap["positions"][0]["avg_cost"], 400.0, places=2)
            self.assertAlmostEqual(snap["metrics"]["unrealized_pnl"], float(qty) * 10.0, places=2)

            # 7. Journal sync & deduplication (trader-journal reads risk.json results & broker.json at)
            added1 = journal_mod.sync_from_workspace(journal_p, plan_p, orders_p, risk_p, broker_p)
            added2 = journal_mod.sync_from_workspace(journal_p, plan_p, orders_p, risk_p, broker_p)
            self.assertGreaterEqual(added1, 4)  # plan + order + risk + placed/fill
            self.assertEqual(added2, 0)         # idempotent


class TestPhase9SecurityAndBacktest(unittest.TestCase):
    def test_tampered_order_fingerprint_blocks_broker_and_rejected_order_not_filled(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_p = os.path.join(tmp, "config.json")
            orders_p = os.path.join(tmp, "orders.json")
            risk_p = os.path.join(tmp, "risk.json")
            broker_p = os.path.join(tmp, "broker.json")
            port_p = os.path.join(tmp, "portfolio.json")

            with open(os.path.join(ROOT, "trader-budget", "config.example.json"), encoding="utf-8") as fh:
                cfg = json.load(fh)
            with open(cfg_p, "w", encoding="utf-8") as fh:
                json.dump(cfg, fh)

            order = {
                "symbol": "AAPL", "side": "buy", "type": "limit", "qty": "5",
                "limit_price": "200.0", "stop_loss_stop_price": "195.0",
                "take_profit_limit_price": "210.0",
                "time_in_force": "day", "order_class": "bracket",
            }
            with open(orders_p, "w", encoding="utf-8") as fh:
                json.dump({"orders": [order]}, fh)

            self.assertEqual(risk_mod.main([
                "--orders", orders_p, "--config", cfg_p, "--state", broker_p,
                "--out", risk_p, "--now", "2026-10-19 10:15"
            ]), 0)

            # Tamper order qty after risk PASS -> broker approve must refuse
            order["qty"] = "10"
            with open(orders_p, "w", encoding="utf-8") as fh:
                json.dump({"orders": [order]}, fh)
            self.assertEqual(broker_mod.main([
                "approve", "--index", "1", "--reply", "yes",
                "--orders", orders_p, "--config", cfg_p,
                "--risk", risk_p, "--state", broker_p, "--now", "2026-10-19 10:16"
            ]), 1)
            self.assertFalse(os.path.exists(port_p))

    def test_backtest_stop_loss_sortino_and_reproducibility(self):
        bars = []
        closes = [100, 100, 100, 100, 100, 105, 110, 95, 96, 97]
        opens =  [100, 100, 100, 100, 100, 101, 108, 108, 95, 96]
        lows =   [99,  99,  99,  99,  99,  100, 107, 94,  94, 95]
        highs =  [101, 101, 101, 101, 101, 106, 111, 109, 97, 98]
        for i in range(len(closes)):
            bars.append({
                "timestamp_utc": "2026-01-{0:02d}T15:00:00Z".format(i + 1),
                "timestamp_local": "2026-01-{0:02d}T10:00:00-05:00".format(i + 1),
                "open": opens[i], "high": highs[i], "low": lows[i], "close": closes[i], "volume": 100000
            })
        r1 = backtest_mod.run_backtest_on_bars(
            bars, "AAPL", "us", "1d", "sma_cross",
            {"fast_period": 2, "slow_period": 4, "stop_loss_pct": 5.0},
            {"slippage_bps": 0, "spread_bps": 0, "commission_per_share": 0, "min_commission": 0},
        )
        r2 = backtest_mod.run_backtest_on_bars(
            bars, "AAPL", "us", "1d", "sma_cross",
            {"fast_period": 2, "slow_period": 4, "stop_loss_pct": 5.0},
            {"slippage_bps": 0, "spread_bps": 0, "commission_per_share": 0, "min_commission": 0},
        )
        self.assertEqual(r1, r2)
        self.assertIn("sortino_ratio", r1["metrics"])
        self.assertTrue(any(t.get("exit_reason") == "stop_loss" for t in r1["trades"]))

    def test_data_provider_outage_fails_cleanly_without_fabricating(self):
        with mock.patch.object(data_mod, "_yahoo_fetch_raw", side_effect=data_mod.ProviderError("429")):
            with mock.patch.object(data_mod, "_stooq_fetch", side_effect=data_mod.ProviderError("503")):
                with self.assertRaises(data_mod.ProviderError):
                    data_mod.fetch_series("AAPL", market="us", provider="auto")


if __name__ == "__main__":
    unittest.main()
