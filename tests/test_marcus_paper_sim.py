import json
import os
import tempfile
import unittest

from _load import ROOT, load

paper_sim = load("agents/hermes", "paper_sim")
runner = load("agents/hermes", "runner")
risk_mod = load("trader-risk", "check")
size_mod = load("trader-budget", "size")
portfolio_mod = load("trader-portfolio", "portfolio")
journal_mod = load("trader-journal", "journal")
PERMS = os.path.join(ROOT, "agents", "hermes", "permissions.yaml")


class TestMarcusPaperSim(unittest.TestCase):
    def test_refuses_without_valid_risk_pass_or_if_live_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            orders_p = os.path.join(tmp, "orders.json")
            risk_p = os.path.join(tmp, "risk.json")
            cfg_p = os.path.join(tmp, "config.json")
            with open(orders_p, "w", encoding="utf-8") as fh:
                json.dump({"orders": [{"symbol": "AAPL", "side": "buy", "qty": "5", "limit_price": "200"}]}, fh)
            with open(cfg_p, "w", encoding="utf-8") as fh:
                json.dump({"paper": True, "budget": 5000}, fh)

            # Missing risk.json
            with self.assertRaises(paper_sim.PaperSimError):
                paper_sim.submit_orders(orders_path=orders_p, risk_path=risk_p, config_path=cfg_p)

            # paper=false in config
            with open(cfg_p, "w", encoding="utf-8") as fh:
                json.dump({"paper": False, "budget": 5000}, fh)
            with self.assertRaises(paper_sim.PaperSimError):
                paper_sim.submit_orders(orders_path=orders_p, risk_path=risk_p, config_path=cfg_p)

    def test_us_full_paper_sim_cycle_with_risk_portfolio_and_journal(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_p = os.path.join(tmp, "config.json")
            orders_p = os.path.join(tmp, "orders.json")
            prices_p = os.path.join(tmp, "prices.json")
            risk_p = os.path.join(tmp, "risk.json")
            pf_p = os.path.join(tmp, "paper_pf.json")
            ledger_p = os.path.join(tmp, "paper_ledger.json")
            j_p = os.path.join(tmp, "journal.json")

            with open(os.path.join(ROOT, "trader-budget", "config.example.json"), encoding="utf-8") as fh:
                cfg = json.load(fh)
            with open(cfg_p, "w", encoding="utf-8") as fh:
                json.dump(cfg, fh)

            plan = {
                "symbol": "TSLA", "side": "buy", "setup": "orb",
                "entry": 400.0, "stop": 392.0, "target": 416.0,
                "risk_per_share": 8.0, "reward_risk": 2.0, "flat_by": "15:55",
            }
            sized = size_mod.size_trade(plan, cfg, price=400.0)
            order = size_mod.bracket_order(sized)
            size_mod.write_orders(orders_p, [order], cfg, source="test")

            with open(prices_p, "w", encoding="utf-8") as fh:
                json.dump({"as_of": "2026-10-19T14:05:00Z", "prices": {"TSLA": 400.0}}, fh)

            # Risk check MUST pass first
            rc = risk_mod.main([
                "--orders", orders_p, "--config", cfg_p, "--prices", prices_p,
                "--out", risk_p, "--now", "2026-10-19 10:07"
            ])
            self.assertEqual(rc, 0)

            # Submit paper fill
            res = paper_sim.submit_orders(
                orders_path=orders_p, risk_path=risk_p, prices_path=prices_p,
                portfolio_path=pf_p, ledger_path=ledger_p, journal_path=j_p, config_path=cfg_p,
            )
            self.assertEqual(len(res["executed"]), 1)
            self.assertEqual(res["executed"][0]["symbol"], "TSLA")

            # Portfolio recognizes paper_sim_portfolio.json seamlessly
            snap = portfolio_mod.analyze_portfolio(
                portfolio_path=pf_p, prices_path=prices_p, trader_config_path=cfg_p, data_dir=tmp
            )
            self.assertEqual(snap["metrics"]["position_count"], 1)
            self.assertEqual(snap["positions"][0]["symbol"], "TSLA")

            # Price hits take-profit (416.0) -> step closes position & logs outcome
            with open(prices_p, "w", encoding="utf-8") as fh:
                json.dump({"as_of": "2026-10-19T15:00:00Z", "prices": {"TSLA": 417.0}}, fh)
            step_res = paper_sim.step_positions(
                prices_path=prices_p, portfolio_path=pf_p, ledger_path=ledger_p, journal_path=j_p,
            )
            self.assertEqual(len(step_res["closed"]), 1)
            self.assertEqual(step_res["closed"][0]["exit_reason"], "take_profit")
            self.assertGreater(step_res["closed"][0]["net_pnl"], 0.0)
            self.assertEqual(step_res["open_positions"], 0)

            perf = journal_mod.compute_performance(j_p)
            self.assertEqual(perf["overall"]["trades"], 1)
            self.assertEqual(perf["overall"]["wins"], 1)

    def test_runner_executes_paper_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            qpath = os.path.join(tmp, "tasks.json")
            pf_p = os.path.join(tmp, "pf.json")
            ld_p = os.path.join(tmp, "ld.json")
            self.assertEqual(runner.main([
                "enqueue", "paper.status",
                "--args", "--portfolio {0} --ledger {1}".format(pf_p.replace("\\", "/"), ld_p.replace("\\", "/")),
                "--queue", qpath, "--permissions", PERMS
            ]), 0)
            self.assertEqual(runner.main(["run-next", "--queue", qpath, "--permissions", PERMS]), 0)


if __name__ == "__main__":
    unittest.main()
