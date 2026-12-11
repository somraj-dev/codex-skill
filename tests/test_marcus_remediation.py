import json
import os
import tempfile
import unittest
from datetime import datetime, timezone

from _load import ROOT, load

paper_sim = load("agents/hermes", "paper_sim")
runtime = load("agents/hermes", "runtime")
risk_mod = load("trader-risk", "check")
size_mod = load("trader-budget", "size")
journal_mod = load("trader-journal", "journal")
PERMS = os.path.join(ROOT, "agents", "hermes", "permissions.yaml")


def _write_cfg_and_prices(tmp, prices_map, budget=10000.0):
    cfg_p = os.path.join(tmp, "config.json")
    px_p = os.path.join(tmp, "prices.json")
    with open(os.path.join(ROOT, "trader-budget", "config.example.json"), encoding="utf-8") as fh:
        cfg = json.load(fh)
    cfg["budget"] = budget
    cfg["max_order_dollars"] = budget
    cfg["max_position_pct"] = 50.0
    cfg["max_loss_per_trade"] = 200.0
    with open(cfg_p, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh)
    with open(px_p, "w", encoding="utf-8") as fh:
        json.dump({"as_of": "2026-10-19T14:05:00Z", "prices": prices_map}, fh)
    return cfg, cfg_p, px_p


def _pass_risk(orders, cfg, cfg_p, orders_p, px_p, risk_p, pf_p=None):
    size_mod.write_orders(orders_p, orders, cfg, source="remediation_test")
    args = [
        "--orders", orders_p, "--config", cfg_p, "--prices", px_p,
        "--out", risk_p, "--now", "2026-10-19 10:15",
    ]
    if pf_p:
        args.extend(["--portfolio", pf_p])
    return risk_mod.main(args)


class TestMarcusRemediation(unittest.TestCase):
    def test_sys_def_01_sell_side_full_partial_sequential_and_rejections(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg, cfg_p, px_p = _write_cfg_and_prices(tmp, {"AAPL": 100.0})
            orders_p = os.path.join(tmp, "orders.json")
            risk_p = os.path.join(tmp, "risk.json")
            pf_p = os.path.join(tmp, "portfolio.json")
            ld_p = os.path.join(tmp, "ledger.json")
            j_p = os.path.join(tmp, "journal.json")

            # Buy 10 AAPL @ 100.0 (zero slippage/spread for exact hand calculation)
            buy_ord = {"symbol": "AAPL", "side": "buy", "qty": "10", "type": "market", "time_in_force": "day",
                       "stop_loss_stop_price": "95.00", "take_profit_limit_price": "110.00"}
            self.assertEqual(_pass_risk([buy_ord], cfg, cfg_p, orders_p, px_p, risk_p), 0)
            b_res = paper_sim.submit_orders(
                orders_path=orders_p, risk_path=risk_p, prices_path=px_p,
                portfolio_path=pf_p, ledger_path=ld_p, journal_path=j_p, config_path=cfg_p,
                slippage_bps=0.0, spread_bps=0.0,
            )
            # Buy outlay: 10 * 100.0 = 1000.0 + comm 1.0 = 1001.0 -> cash = 8999.0
            self.assertAlmostEqual(b_res["cash"], 8999.0, places=2)

            # Partial sell 4 AAPL @ 110.0 (+10 profit/share)
            with open(px_p, "w", encoding="utf-8") as fh:
                json.dump({"as_of": "2026-10-19T14:20:00Z", "prices": {"AAPL": 110.0}}, fh)
            sell_4 = {"symbol": "AAPL", "side": "sell", "qty": "4", "type": "market", "time_in_force": "day"}
            self.assertEqual(_pass_risk([sell_4], cfg, cfg_p, orders_p, px_p, risk_p, pf_p=pf_p), 0)
            s1_res = paper_sim.submit_orders(
                orders_path=orders_p, risk_path=risk_p, prices_path=px_p,
                portfolio_path=pf_p, ledger_path=ld_p, journal_path=j_p, config_path=cfg_p,
                slippage_bps=0.0, spread_bps=0.0,
            )
            # Proceeds: 4*110 - 1.0 = 439.0 -> cash = 8999 + 439 = 9438.0
            # Realized PnL: (110 - 100)*4 - 0.40 (entry comm) - 1.0 (exit comm) = 38.60
            self.assertAlmostEqual(s1_res["cash"], 9438.0, places=2)
            self.assertAlmostEqual(s1_res["executed"][0]["realized_pnl"], 38.60, places=2)

            # Duplicate sell attempt must be skipped
            s1_dup = paper_sim.submit_orders(
                orders_path=orders_p, risk_path=risk_p, prices_path=px_p,
                portfolio_path=pf_p, ledger_path=ld_p, journal_path=j_p, config_path=cfg_p,
                slippage_bps=0.0, spread_bps=0.0,
            )
            self.assertEqual(s1_dup["executed"], [])

            # Oversell (10 > 6 remaining) must raise PaperSimError
            sell_10 = {"symbol": "AAPL", "side": "sell", "qty": "10", "type": "market", "time_in_force": "day", "limit_price": "110"}
            size_mod.write_orders(orders_p, [sell_10], cfg, source="test")
            risk_mod.main(["--orders", orders_p, "--config", cfg_p, "--prices", px_p, "--out", risk_p, "--now", "2026-10-19 10:25"])
            with self.assertRaises(paper_sim.PaperSimError):
                paper_sim.submit_orders(
                    orders_path=orders_p, risk_path=risk_p, prices_path=px_p,
                    portfolio_path=pf_p, ledger_path=ld_p, journal_path=j_p, config_path=cfg_p,
                )

            # Second sequential sell: remaining 6 AAPL @ 90.0 (realized loss)
            with open(px_p, "w", encoding="utf-8") as fh:
                json.dump({"as_of": "2026-10-19T14:30:00Z", "prices": {"AAPL": 90.0}}, fh)
            sell_6 = {"symbol": "AAPL", "side": "sell", "qty": "6", "type": "market", "time_in_force": "day"}
            self.assertEqual(_pass_risk([sell_6], cfg, cfg_p, orders_p, px_p, risk_p, pf_p=pf_p), 0)
            s2_res = paper_sim.submit_orders(
                orders_path=orders_p, risk_path=risk_p, prices_path=px_p,
                portfolio_path=pf_p, ledger_path=ld_p, journal_path=j_p, config_path=cfg_p,
                slippage_bps=0.0, spread_bps=0.0,
            )
            # Proceeds: 6*90 - 1.0 = 539.0 -> cash = 9438 + 539 = 9977.0
            self.assertAlmostEqual(s2_res["cash"], 9977.0, places=2)
            self.assertLess(s2_res["executed"][0]["realized_pnl"], 0.0)
            pf_doc = paper_sim._init_portfolio(pf_p)
            self.assertEqual(pf_doc["positions"], [])

            # Invalid quantity (0, -3) and invalid price (0, -5) must raise PaperSimError
            for bad_qty in ("0", "-3"):
                bad_ord = {"symbol": "AAPL", "side": "buy", "qty": bad_qty, "type": "market", "limit_price": "100"}
                size_mod.write_orders(orders_p, [bad_ord], cfg, source="test")
                with open(risk_p, "w", encoding="utf-8") as fh:
                    json.dump({"date": "2026-10-19", "results": [{"symbol": "AAPL", "verdict": "PASS", "fingerprint": paper_sim.order_fingerprint(bad_ord)}]}, fh)
                with self.assertRaises(paper_sim.PaperSimError):
                    paper_sim.submit_orders(
                        orders_path=orders_p, risk_path=risk_p, prices_path=px_p,
                        portfolio_path=pf_p, ledger_path=ld_p, journal_path=j_p, config_path=cfg_p,
                    )
            with open(px_p, "w", encoding="utf-8") as fh:
                json.dump({"as_of": "2026-10-19T14:35:00Z", "prices": {"AAPL": -5.0}}, fh)
            bad_px_ord = {"symbol": "AAPL", "side": "buy", "qty": "2", "type": "market"}
            size_mod.write_orders(orders_p, [bad_px_ord], cfg, source="test")
            with open(risk_p, "w", encoding="utf-8") as fh:
                json.dump({"date": "2026-10-19", "results": [{"symbol": "AAPL", "verdict": "PASS", "fingerprint": paper_sim.order_fingerprint(bad_px_ord)}]}, fh)
            with self.assertRaises(paper_sim.PaperSimError):
                paper_sim.submit_orders(
                    orders_path=orders_p, risk_path=risk_p, prices_path=px_p,
                    portfolio_path=pf_p, ledger_path=ld_p, journal_path=j_p, config_path=cfg_p,
                )

    def test_sys_def_02_working_orders_partial_fills_and_cancellation(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg, cfg_p, px_p = _write_cfg_and_prices(tmp, {"MSFT": 205.0})
            orders_p = os.path.join(tmp, "orders.json")
            risk_p = os.path.join(tmp, "risk.json")
            pf_p = os.path.join(tmp, "portfolio.json")
            ld_p = os.path.join(tmp, "ledger.json")
            j_p = os.path.join(tmp, "journal.json")

            # Buy limit 10 MSFT @ 200 while market is 205 -> WORKING (0 filled)
            lim_ord = {
                "symbol": "MSFT", "side": "buy", "qty": "10", "type": "limit",
                "limit_price": "200.00", "time_in_force": "day",
                "stop_loss_stop_price": "196.00", "take_profit_limit_price": "210.00",
            }
            self.assertEqual(_pass_risk([lim_ord], cfg, cfg_p, orders_p, px_p, risk_p), 0)
            sub = paper_sim.submit_orders(
                orders_path=orders_p, risk_path=risk_p, prices_path=px_p,
                portfolio_path=pf_p, ledger_path=ld_p, journal_path=j_p, config_path=cfg_p,
                slippage_bps=0.0, spread_bps=0.0,
            )
            self.assertEqual(sub["executed"], [])
            self.assertEqual(len(sub["working"]), 1)
            self.assertEqual(sub["working"][0]["status"], "WORKING")
            oid = sub["working"][0]["order_id"]

            # Price drops to 199 -> step_positions with max_fill_qty=4 -> PARTIALLY_FILLED (4 filled, 6 remaining)
            with open(px_p, "w", encoding="utf-8") as fh:
                json.dump({"as_of": "2026-10-19T14:25:00Z", "prices": {"MSFT": 199.0}}, fh)
            st1 = paper_sim.step_positions(
                prices_path=px_p, portfolio_path=pf_p, ledger_path=ld_p, journal_path=j_p,
                slippage_bps=0.0, spread_bps=0.0, max_fill_qty=4,
            )
            self.assertEqual(len(st1["progressed_fills"]), 1)
            self.assertEqual(st1["progressed_fills"][0]["qty"], 4.0)
            ld_doc = paper_sim._init_ledger(ld_p)
            self.assertEqual(ld_doc["working_orders"][0]["status"], "PARTIALLY_FILLED")
            self.assertEqual(ld_doc["working_orders"][0]["remaining_qty"], 6.0)

            # Cancel remaining 6 shares -> CANCELLED
            c_res = paper_sim.cancel_working_order(oid, ledger_path=ld_p)
            self.assertEqual(c_res["status"], "CANCELLED")
            self.assertEqual(c_res["filled_qty"], 4.0)

            # Subsequent step_positions must NOT fill cancelled order
            st2 = paper_sim.step_positions(
                prices_path=px_p, portfolio_path=pf_p, ledger_path=ld_p, journal_path=j_p,
                slippage_bps=0.0, spread_bps=0.0,
            )
            self.assertEqual(st2["progressed_fills"], [])

    def test_sys_def_03_and_e2e_phase4_runtime_and_paper_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Seed offline Yahoo chart fixtures & runtime state
            off_dir = os.path.join(tmp, "offline")
            os.makedirs(off_dir, exist_ok=True)
            aapl_closes = [100.0 - (i * 0.2) for i in range(15)] + [97.0 + (i * 1.5) for i in range(25)]
            msft_closes = [200.0 - (i * 0.3) for i in range(15)] + [195.0 + (i * 1.2) for i in range(25)]
            t0 = int(datetime(2026, 9, 1, 15, 0, tzinfo=timezone.utc).timestamp())
            for sym, closes in (("AAPL", aapl_closes), ("MSFT", msft_closes)):
                ts = [t0 + i * 86400 for i in range(len(closes))]
                opens = [closes[0]] + closes[:-1]
                highs = [max(o, c) * 1.005 for o, c in zip(opens, closes)]
                lows = [min(o, c) * 0.995 for o, c in zip(opens, closes)]
                doc = {
                    "chart": {
                        "result": [{
                            "meta": {"symbol": sym},
                            "timestamp": ts,
                            "indicators": {"quote": [{"open": opens, "high": highs, "low": lows, "close": closes, "volume": [100000] * len(closes)}]},
                        }],
                        "error": None,
                    }
                }
                with open(os.path.join(off_dir, f"{sym}_1d.json"), "w", encoding="utf-8") as fh:
                    json.dump(doc, fh)

            _, cfg_p, px_p = _write_cfg_and_prices(tmp, {"AAPL": aapl_closes[-1], "MSFT": msft_closes[-1]})
            out = runtime.execute_objective_workflow(
                "Evaluate AAPL and MSFT with Phase 4 intelligence and paper execute",
                symbols=["AAPL", "MSFT"],
                market="us",
                mode="PAPER",
                offline_path=off_dir,
                session_id="MS-E2E",
                base_dir=tmp,
                permissions_path=PERMS,
                now_et_str="2026-10-19 10:15",
                min_sharpe=-1.0,
            )
            self.assertTrue(out["ok"], out)
            self.assertEqual(out["status"], "COMPLETED")
            # Verify Phase 4 intelligence was actually computed & consumed downstream
            hyp = out["results"]["research"]["findings"][0]
            self.assertEqual(hyp["phase4_regime"]["status"], "OK")
            self.assertIsNotNone(out["results"]["risk"]["findings"][0]["phase4_risk_summary"]["hhi"])
            self.assertEqual(out["results"]["phase4_portfolio"]["status"], "OK")


if __name__ == "__main__":
    unittest.main()
