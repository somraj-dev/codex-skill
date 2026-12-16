#!/usr/bin/env python3
"""MARCUS Phase 10 Stage 7 — Paper Execution, Accounting, Risk & Attribution Tests.

Python 3.8+ standard-library only. Completely offline and deterministic.
"""

import json
import os
import sys
import tempfile
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
HERMES_DIR = os.path.join(REPO_ROOT, "agents", "hermes")
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import marcus  # noqa: E402
from paper_execution import (  # noqa: E402
    PaperExecutionEngine,
    PaperExecutionError,
    compute_transaction_costs,
)
from verification_readiness import audit_safety_invariants, verify_all  # noqa: E402


class TestMarcusPhase10Stage7PaperExecution(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base_dir = os.path.join(self.tmp.name, "trader")
        os.makedirs(os.path.join(self.base_dir, "state"), exist_ok=True)
        self.perms = os.path.join(HERMES_DIR, "permissions.yaml")
        self.eng = PaperExecutionEngine(base_dir=self.base_dir, permissions_path=self.perms, starting_capital=100000.0)

    def tearDown(self):
        self.tmp.cleanup()

    def test_01_order_lifecycle_idempotency_and_invalid_transitions(self):
        o1, created1 = self.eng.create_order("RELIANCE.NS", "BUY", 10, 1000.0, idempotency_key="ord-k1")
        o2, created2 = self.eng.create_order("RELIANCE.NS", "BUY", 10, 1000.0, idempotency_key="ord-k1")
        self.assertTrue(created1)
        self.assertFalse(created2)
        self.assertEqual(o1["order_id"], o2["order_id"])
        self.assertEqual(o1["status"], "PENDING_APPROVAL")

        # Cannot execute unapproved order
        with self.assertRaises(PaperExecutionError):
            self.eng.execute_order(o1["order_id"], market_price=1000.0)

        # Cannot approve without explicit user yes or risk_pass
        with self.assertRaises(PaperExecutionError):
            self.eng.approve_order(o1["order_id"], explicit_user_yes=False, risk_pass=True)
        with self.assertRaises(PaperExecutionError):
            self.eng.approve_order(o1["order_id"], explicit_user_yes=True, risk_pass=False)

        app = self.eng.approve_order(o1["order_id"], explicit_user_yes=True, risk_pass=True)
        self.assertEqual(app["status"], "APPROVED")
        self.assertGreater(app["reserved_amount"], 10000.0)

    def test_02_partial_fill_full_fill_and_restart_persistence(self):
        o, _ = self.eng.create_order("TCS.NS", "BUY", 10, 1000.0, execution_profile="normal")
        self.eng.approve_order(o["order_id"], explicit_user_yes=True, risk_pass=True)
        r1 = self.eng.execute_order(o["order_id"], market_price=1000.0, fill_qty_override=4)
        self.assertEqual(r1["order"]["status"], "PARTIALLY_FILLED")
        self.assertEqual(r1["order"]["filled_qty"], 4.0)
        self.assertEqual(r1["order"]["remaining_qty"], 6.0)

        # Simulate restart with new engine instance
        eng2 = PaperExecutionEngine(base_dir=self.base_dir, permissions_path=self.perms, starting_capital=100000.0)
        r2 = eng2.execute_order(o["order_id"], market_price=1000.0, fill_qty_override=6)
        self.assertEqual(r2["order"]["status"], "FILLED")
        self.assertEqual(r2["order"]["remaining_qty"], 0.0)
        summary = eng2.portfolio_summary(prices={"TCS.NS": 1020.0})
        self.assertEqual(summary["positions"]["TCS.NS"]["qty"], 10.0)
        self.assertGreater(summary["unrealized_pnl"], 0.0)
        self.assertEqual(summary["reserved_capital"], 0.0)

    def test_03_cancel_expire_reject_release_reserved_capital(self):
        o_can, _ = self.eng.create_order("INFY.NS", "BUY", 10, 500.0)
        self.eng.approve_order(o_can["order_id"], explicit_user_yes=True, risk_pass=True)
        self.assertGreater(self.eng.portfolio_summary()["reserved_capital"], 0.0)
        c_res = self.eng.cancel_order(o_can["order_id"])
        self.assertEqual(c_res["status"], "CANCELLED")
        self.assertEqual(self.eng.portfolio_summary()["reserved_capital"], 0.0)
        self.assertAlmostEqual(self.eng.portfolio_summary()["available_cash"], 100000.0, places=2)

        o_exp, _ = self.eng.create_order("INFY.NS", "BUY", 5, 500.0)
        self.eng.approve_order(o_exp["order_id"], explicit_user_yes=True, risk_pass=True)
        e_res = self.eng.expire_order(o_exp["order_id"])
        self.assertEqual(e_res["status"], "EXPIRED")
        self.assertEqual(self.eng.portfolio_summary()["reserved_capital"], 0.0)

        o_rej, _ = self.eng.create_order("INFY.NS", "BUY", 5, 500.0)
        r_res = self.eng.reject_order(o_rej["order_id"])
        self.assertEqual(r_res["status"], "REJECTED")

    def test_04_multiple_entries_partial_and_full_exits_accounting_and_attribution(self):
        # Two strategies buying & selling without double-counting costs
        b1, _ = self.eng.create_order("AAPL", "BUY", 10, 100.0, strategy_id="strat_mom", cost_profile="US_EQUITY_PAPER", market_segment="US_EQ")
        self.eng.approve_order(b1["order_id"], explicit_user_yes=True, risk_pass=True)
        self.eng.execute_order(b1["order_id"], market_price=100.0)

        b2, _ = self.eng.create_order("AAPL", "BUY", 10, 110.0, strategy_id="strat_mom", cost_profile="US_EQUITY_PAPER", market_segment="US_EQ")
        self.eng.approve_order(b2["order_id"], explicit_user_yes=True, risk_pass=True)
        self.eng.execute_order(b2["order_id"], market_price=110.0)

        # Partial exit 10 shares at 120
        s1, _ = self.eng.create_order("AAPL", "SELL", 10, 120.0, strategy_id="strat_mom", cost_profile="US_EQUITY_PAPER", market_segment="US_EQ")
        self.eng.approve_order(s1["order_id"], explicit_user_yes=True, risk_pass=True)
        self.eng.execute_order(s1["order_id"], market_price=120.0)

        # Full exit remaining 10 shares at 125
        s2, _ = self.eng.create_order("AAPL", "SELL", 10, 125.0, strategy_id="strat_mom", cost_profile="US_EQUITY_PAPER", market_segment="US_EQ")
        self.eng.approve_order(s2["order_id"], explicit_user_yes=True, risk_pass=True)
        self.eng.execute_order(s2["order_id"], market_price=125.0)

        attr = self.eng.attribution_report()
        self.assertEqual(attr["portfolio"]["open_positions_count"] if "open_positions_count" in attr["portfolio"] else len(self.eng.portfolio_summary()["positions"]), 0)
        self.assertEqual(attr["portfolio"]["closed_trades"], 2)
        self.assertGreater(attr["portfolio"]["realized_pnl"], 0.0)
        self.assertIn("strat_mom", attr["strategies"])
        self.assertEqual(attr["portfolio"]["win_rate"], 1.0)

    def test_05_transaction_cost_profiles_and_illiquid_rejection(self):
        c_del = compute_transaction_costs(100000.0, "BUY", "INDIA_EQUITY_DELIVERY")
        self.assertTrue(c_del["is_estimated"])
        self.assertGreater(c_del["total_cost"], 0.0)
        self.assertGreater(c_del["stt"], 0.0)

        o, _ = self.eng.create_order("SMALLCAP.NS", "BUY", 100, 100.0, execution_profile="conservative")
        self.eng.approve_order(o["order_id"], explicit_user_yes=True, risk_pass=True)
        res = self.eng.execute_order(o["order_id"], market_price=100.0, available_bar_volume=0.0)
        self.assertTrue(res["rejected"])
        self.assertEqual(res["order"]["status"], "REJECTED")
        self.assertEqual(self.eng.portfolio_summary()["reserved_capital"], 0.0)

    def test_06_capital_allocation_and_portfolio_risk_limits(self):
        alloc = self.eng.allocate_capital(
            [{"symbol": "RELIANCE.NS", "price": 1000.0, "risk_pct": 0.02}, {"symbol": "TCS.NS", "price": 2000.0, "risk_pct": 0.04}],
            method="risk_based",
            max_position_pct=0.25,
            cash_reserve_pct=0.15,
        )
        self.assertEqual(len(alloc["allocated"]), 2)
        for item in alloc["allocated"]:
            self.assertLessEqual(item["allocated_capital"], 25000.0)

        rk = self.eng.portfolio_risk()
        self.assertIn("missing_data", rk)
        self.assertFalse(rk["daily_loss_limit_breached"])

        # Insufficient cash rejection
        o_big, _ = self.eng.create_order("RELIANCE.NS", "BUY", 1000, 1000.0)
        with self.assertRaises(PaperExecutionError):
            self.eng.approve_order(o_big["order_id"], explicit_user_yes=True, risk_pass=True)

    def test_07_reconciliation_detection_read_only_and_explicit_repair(self):
        o, _ = self.eng.create_order("HDFCBANK.NS", "BUY", 10, 1500.0)
        self.eng.approve_order(o["order_id"], explicit_user_yes=True, risk_pass=True)
        self.eng.execute_order(o["order_id"], market_price=1500.0)
        self.assertEqual(self.eng.reconcile_portfolio()["status"], "CONSISTENT")

        # Inject reserved_capital drift & position mismatch on disk
        with open(self.eng.ledger_path, "r", encoding="utf-8") as fh:
            ledger = json.load(fh)
        ledger["reserved_capital"] = 999.0
        ledger["positions"]["HDFCBANK.NS"]["qty"] = 99.0
        with open(self.eng.ledger_path, "w", encoding="utf-8") as fh:
            json.dump(ledger, fh)

        rec = self.eng.reconcile_portfolio()
        self.assertEqual(rec["status"], "INCONSISTENT")
        types = {i["type"] for i in rec["issues"]}
        self.assertIn("RESERVED_CAPITAL_MISMATCH", types)
        self.assertIn("POSITION_MISMATCH", types)
        self.assertTrue(rec["read_only"])

        # Repair refuses without confirm=True
        with self.assertRaises(PaperExecutionError):
            self.eng.repair_portfolio(confirm=False)
        rep = self.eng.repair_portfolio(confirm=True)
        self.assertEqual(rep["before"]["status"], "INCONSISTENT")

    def test_08_corrupted_ledger_fails_closed(self):
        with open(self.eng.ledger_path, "w", encoding="utf-8") as fh:
            fh.write("{corrupt")
        with self.assertRaises(PaperExecutionError):
            self.eng.portfolio_summary()

    def test_09_stress_test_and_stage5_research_proposal_integration(self):
        st = self.eng.run_execution_stress_test(notional=100000.0)
        self.assertTrue(st["is_assumption_not_prediction"])
        self.assertEqual(len(st["scenarios"]), 4)

        pipe_path = os.path.join(self.base_dir, "state", "research_pipelines.json")
        with open(pipe_path, "w", encoding="utf-8") as fh:
            json.dump({
                "pipelines": [
                    {
                        "pipeline_id": "PIP-OK",
                        "status": "COMPLETED",
                        "decision": "RESEARCH_APPROVED",
                        "selected_strategy_id": "STR-MOM-1",
                        "dataset_identity": "DS-ABC123",
                        "config_hash": "CFG-999",
                    },
                    {
                        "pipeline_id": "PIP-REJ",
                        "status": "COMPLETED",
                        "decision": "RESEARCH_REJECTED",
                    },
                ]
            }, fh)

        with self.assertRaises(PaperExecutionError):
            self.eng.propose_from_research("PIP-REJ", "RELIANCE.NS", "BUY", 5, 2500.0)

        prop = self.eng.propose_from_research("PIP-OK", "RELIANCE.NS", "BUY", 5, 2500.0)
        self.assertTrue(prop["requires_explicit_user_yes"])
        self.assertEqual(prop["proposal"]["status"], "PENDING_APPROVAL")
        self.assertEqual(prop["proposal"]["pipeline_id"], "PIP-OK")
        self.assertEqual(prop["proposal"]["dataset_identity"], "DS-ABC123")

    def test_10_safety_fail_closed_and_cli_integration(self):
        bad_perm = os.path.join(self.tmp.name, "bad_perm.yaml")
        with open(bad_perm, "w", encoding="utf-8") as fh:
            fh.write("live_trading: true\nautonomous_order_execution: false\nmodify_risk_limits: false\nrequire_explicit_user_yes: true\nrequire_sha256_risk_pass: true\n")
        bad_eng = PaperExecutionEngine(base_dir=self.base_dir, permissions_path=bad_perm)
        with self.assertRaises(PaperExecutionError):
            bad_eng.create_order("AAPL", "BUY", 1, 100.0)

        # Stage 6 safety & verification still pass
        self.assertEqual(audit_safety_invariants(permissions_path=self.perms, base_dir=self.base_dir, repo_root=REPO_ROOT)["status"], "PASS")
        self.assertNotEqual(verify_all(base_dir=self.base_dir, persist=False)["overall_status"], "FAIL")

        parser = marcus.build_parser()
        for argv in (
            ["paper", "portfolio", "--base-dir", self.base_dir],
            ["paper", "orders", "--status", "pending", "--base-dir", self.base_dir],
            ["paper", "fills", "--base-dir", self.base_dir],
            ["paper", "positions", "--base-dir", self.base_dir],
            ["paper", "execution", "--report", "--base-dir", self.base_dir],
            ["paper", "costs", "--report", "--base-dir", self.base_dir],
            ["paper", "--audit", "--base-dir", self.base_dir],
            ["portfolio", "--performance", "--base-dir", self.base_dir],
            ["portfolio", "--exposure", "--base-dir", self.base_dir],
            ["portfolio", "--allocation", "--base-dir", self.base_dir],
            ["portfolio", "--attribution", "--base-dir", self.base_dir],
            ["portfolio", "--reconcile", "--base-dir", self.base_dir],
            ["execution", "--profiles", "--base-dir", self.base_dir],
            ["execution", "--profile", "conservative", "--base-dir", self.base_dir],
            ["execution", "--stress-test", "--report", "--base-dir", self.base_dir],
            ["strategies", "--paper-performance", "--base-dir", self.base_dir],
            ["trades", "--attribution", "--base-dir", self.base_dir],
            ["risk", "--portfolio", "--base-dir", self.base_dir],
        ):
            args = parser.parse_args(argv)
            payload, text = marcus._dispatch_command(args, None)
            self.assertIsNotNone(payload)
            self.assertTrue(bool(text.strip()))


if __name__ == "__main__":
    unittest.main()
