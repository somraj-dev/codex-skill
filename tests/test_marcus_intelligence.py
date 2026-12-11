import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERMES_DIR = os.path.join(REPO_ROOT, "agents", "hermes")
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import intelligence  # noqa: E402
import marcus  # noqa: E402


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)


def _write_jsonl(path, items):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        for item in items:
            fh.write(json.dumps(item) + "\n")


def _snapshot_tree(root):
    hashes = {}
    for dirpath, _, filenames in os.walk(root):
        for fn in sorted(filenames):
            full = os.path.join(dirpath, fn)
            with open(full, "rb") as fh:
                hashes[os.path.relpath(full, root)] = hashlib.sha256(fh.read()).hexdigest()
    return hashes


def _seed_sample_workspace(base):
    _write_json(
        os.path.join(base, "config.json"),
        {"paper": True, "budget_usd": 5000.0, "max_loss_per_trade_usd": 50.0, "max_daily_loss_usd": 150.0, "max_position_pct": 75.0},
    )
    _write_json(
        os.path.join(base, "prices.json"),
        {"MSFT": {"last": 420.0}},
    )
    _write_json(
        os.path.join(base, "state", "paper_sim_portfolio.json"),
        {
            "mode": "PAPER_SIM_ONLY",
            "cash": 3980.0,
            "positions": {
                "MSFT": {
                    "ticker": "MSFT",
                    "shares": 2.0,
                    "avg_entry": 400.0,
                    "stop_loss": 390.0,
                    "take_profit": 430.0,
                    "strategy": "orb_5m",
                    "agent": "hermes",
                }
            },
        },
    )
    _write_json(
        os.path.join(base, "state", "paper_sim_ledger.json"),
        {
            "mode": "PAPER_SIM_ONLY",
            "fills": [
                # Trade 1: Win (+100.0 gross, 1.0 fee -> +99.0 net), duplicated once to test dedup
                {
                    "execution_id": "exec_1",
                    "symbol": "AAPL",
                    "side": "sell",
                    "qty": 10,
                    "entry_price": 190.0,
                    "fill_price": 200.0,
                    "commission": 1.0,
                    "slippage_bps": 2.0,
                    "net_pnl": 99.0,
                    "r_multiple": 2.0,
                    "strategy": "orb_5m",
                    "agent": "codex",
                    "filled_at": "2026-12-08T14:35:00Z",
                    "exited_at": "2026-12-08T15:10:00Z",
                },
                {
                    "execution_id": "exec_1",
                    "symbol": "AAPL",
                    "side": "sell",
                    "qty": 10,
                    "entry_price": 190.0,
                    "fill_price": 200.0,
                    "commission": 1.0,
                    "slippage_bps": 2.0,
                    "net_pnl": 99.0,
                    "r_multiple": 2.0,
                    "strategy": "orb_5m",
                    "agent": "codex",
                    "filled_at": "2026-12-08T14:35:00Z",
                    "exited_at": "2026-12-08T15:10:00Z",
                },
                # Trade 2: Loss (-40.0 net, 1.5 fee)
                {
                    "execution_id": "exec_2",
                    "symbol": "NVDA",
                    "side": "sell",
                    "qty": 5,
                    "entry_price": 140.0,
                    "fill_price": 132.3,
                    "commission": 1.5,
                    "slippage_bps": 2.0,
                    "net_pnl": -40.0,
                    "r_multiple": -1.0,
                    "strategy": "mean_rev",
                    "agent": "hermes",
                    "filled_at": "2026-12-09T14:40:00Z",
                    "exited_at": "2026-12-09T15:20:00Z",
                },
                # Trade 3: Loss (-30.0 net, 1.0 fee) -> consecutive drawdown = 70.0
                {
                    "execution_id": "exec_3",
                    "symbol": "TSLA",
                    "side": "sell",
                    "qty": 2,
                    "entry_price": 400.0,
                    "fill_price": 385.5,
                    "commission": 1.0,
                    "slippage_bps": 2.0,
                    "net_pnl": -30.0,
                    "r_multiple": -0.75,
                    "strategy": "orb_5m",
                    "agent": "codex",
                    "filled_at": "2026-12-09T16:00:00Z",
                    "exited_at": "2026-12-09T16:30:00Z",
                },
            ],
            "working_orders": [],
        },
    )
    _write_json(
        os.path.join(base, "state", "risk.json"),
        {
            "pass": 3,
            "block": 1,
            "results": [{"symbol": "AMC", "verdict": "BLOCK", "reason": "max_loss_exceeded"}],
        },
    )
    _write_json(
        os.path.join(base, "state", "tasks.json"),
        {
            "tasks": [
                {
                    "task_id": "tsk_1",
                    "task_type": "scan.daily",
                    "requester": "hermes",
                    "assigned_to": "hermes",
                    "status": "succeeded",
                    "idempotency_key": "hyp_orb_1",
                    "retry_count": 0,
                },
                {
                    "task_id": "tsk_2",
                    "task_type": "backtest.run",
                    "requester": "hermes",
                    "assigned_to": "codex",
                    "status": "succeeded",
                    "idempotency_key": "hyp_orb_1_bt",
                    "retry_count": 1,
                },
                {
                    "task_id": "tsk_3",
                    "task_type": "paper.execute",
                    "requester": "marcus",
                    "assigned_to": "marcus",
                    "status": "rejected",
                    "symbol": "AMC",
                    "strategy": "orb_5m",
                    "payload": {"validation": "BLOCK: max_loss_exceeded"},
                    "timestamp": "2026-12-09T15:00:00Z",
                },
            ]
        },
    )
    _write_jsonl(
        os.path.join(base, "state", "marcus_telemetry.jsonl"),
        [
            {"cycle": 1, "event": "heartbeat"},
            {"cycle": 2, "event": "stress_test_completed"},
        ],
    )
    _write_json(
        os.path.join(base, "state", "journal.json"),
        {
            "entries": [
                {
                    "stage": "signal",
                    "symbol": "AMC",
                    "strategy": "orb_5m",
                    "timestamp": "2026-12-09T15:00:00Z",
                    "payload": {"status": "rejected", "validation": "BLOCK: max_loss_exceeded"},
                }
            ]
        },
    )


class TestMarcusIntelligence(unittest.TestCase):
    def test_empty_ledger_reports_cleanly_with_na(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = intelligence.default_paths(tmp)
            rep = intelligence.build_report(paths)
            self.assertEqual(rep["account_mode"], "PAPER")
            self.assertEqual(rep["executed_trades_total"], 0)
            self.assertEqual(rep["realized_pnl"], 0.0)
            self.assertEqual(rep["unrealized_pnl"], 0.0)
            self.assertIsNone(rep["win_rate_pct"])
            self.assertIsNone(rep["profit_factor"])

            bt = intelligence.build_backtest_report(paths)
            self.assertEqual(bt["total_backtests"], 0)

            rk = intelligence.build_risk_report(paths)
            self.assertTrue(str(rk["var_95_trade_usd"]).startswith("N/A"))
            self.assertTrue(str(rk["expected_shortfall_95_usd"]).startswith("N/A"))

            ss = intelligence.build_stress_test_report(paths, seed=42, simulations=100)
            self.assertTrue(ss["monte_carlo"]["status"].startswith("INSUFFICIENT_DATA"))

    def test_ledger_reconciliation_dedup_pnl_drawdown_and_attribution(self):
        with tempfile.TemporaryDirectory() as tmp:
            _seed_sample_workspace(tmp)
            paths = intelligence.default_paths(tmp)

            rep = intelligence.build_report(paths)
            self.assertEqual(rep["account_mode"], "PAPER")
            self.assertEqual(rep["duplicate_fills_ignored"], 1)
            self.assertEqual(rep["closed_trades"], 3)
            self.assertEqual(rep["open_trades"], 1)
            self.assertEqual(rep["executed_trades_total"], 4)
            self.assertEqual(rep["winning_trades"], 1)
            self.assertEqual(rep["losing_trades"], 2)
            # Realized = 99 - 40 - 30 = 29.0; Unrealized on MSFT = (420 - 400)*2 = 40.0
            self.assertAlmostEqual(rep["realized_pnl"], 29.0, places=2)
            self.assertAlmostEqual(rep["unrealized_pnl"], 40.0, places=2)
            self.assertAlmostEqual(rep["net_pnl"], 69.0, places=2)
            # Profit factor = 99 / 70 = 1.4143
            self.assertAlmostEqual(rep["profit_factor"], 1.4143, places=4)
            # Max drawdown on ordered equity: peak after +99, then -40 and -30 = 70.0
            self.assertAlmostEqual(rep["max_drawdown_usd"], 70.0, places=2)
            self.assertEqual(rep["risk_violations"], 1)

            perf = intelligence.build_performance(paths)
            self.assertIn("orb_5m", perf["by_strategy"])
            self.assertIn("mean_rev", perf["by_strategy"])
            self.assertIn("codex", perf["by_agent"])
            self.assertIn("hermes", perf["by_agent"])
            self.assertAlmostEqual(perf["by_strategy"]["orb_5m"]["net_pnl"], 69.0, places=2)
            self.assertAlmostEqual(perf["by_strategy"]["mean_rev"]["net_pnl"], -40.0, places=2)

            tr = intelligence.build_trades_summary(paths)
            self.assertEqual(tr["rejected_opportunities_count"], 1)
            self.assertEqual(tr["closed_count"], 3)
            self.assertEqual(tr["open_count"], 1)
            total_fees = sum(t["fees"] for t in tr["closed_trades"])
            self.assertAlmostEqual(total_fees, 3.5, places=2)
            self.assertTrue(all(t["slippage_est"] > 0 for t in tr["closed_trades"]))

    def test_strategy_warnings_and_backtest_separation(self):
        with tempfile.TemporaryDirectory() as tmp:
            _seed_sample_workspace(tmp)
            # Add a backtest record with huge return; must NOT pollute paper P&L
            _write_json(
                os.path.join(tmp, "state", "marcus_backtests.json"),
                {
                    "results": [
                        {
                            "strategy": "orb_5m",
                            "version": "1.2.0",
                            "status": "passed",
                            "sample_size": 120,
                            "in_sample_return_pct": 85.0,
                            "oos_return_pct": 42.0,
                            "oos_status": "passed",
                            "walk_forward_status": "passed",
                            "slippage_bps": 2.0,
                            "commission": 1.0,
                            "net_pnl": 99999.0,
                        }
                    ]
                },
            )
            paths = intelligence.default_paths(tmp)
            rep = intelligence.build_report(paths)
            self.assertAlmostEqual(rep["realized_pnl"], 29.0, places=2)

            st = intelligence.build_strategies_performance(paths)
            orb = [r for r in st["leaderboard"] if r["strategy_id"] == "orb_5m"][0]
            self.assertTrue(any("insufficient_sample" in w for w in orb["warnings"]))
            self.assertEqual(orb["backtest_status"], "passed")

            bt = intelligence.build_backtest_report(paths)
            self.assertEqual(bt["total_backtests"], 1)
            self.assertEqual(bt["passed_count"], 1)
            self.assertIn("separate", bt["note"].lower())

    def test_stress_test_deterministic_and_survival_rate(self):
        with tempfile.TemporaryDirectory() as tmp:
            _seed_sample_workspace(tmp)
            paths = intelligence.default_paths(tmp)
            s1 = intelligence.build_stress_test_report(paths, seed=42, simulations=200)
            s2 = intelligence.build_stress_test_report(paths, seed=42, simulations=200)
            self.assertEqual(s1["monte_carlo"], s2["monte_carlo"])
            self.assertEqual(s1["monte_carlo"]["status"], "OK")
            self.assertGreaterEqual(s1["monte_carlo"]["survival_rate_pct"], 0.0)
            self.assertLessEqual(s1["monte_carlo"]["survival_rate_pct"], 100.0)

    def test_cli_all_8_commands_json_and_ascii_and_readonly(self):
        with tempfile.TemporaryDirectory() as tmp:
            _seed_sample_workspace(tmp)
            before = _snapshot_tree(tmp)

            cmds = [
                ["report", "--base-dir", tmp, "--json"],
                ["performance", "--period", "7d", "--base-dir", tmp, "--json"],
                ["trades", "--summary", "--base-dir", tmp, "--json"],
                ["strategies", "--performance", "--base-dir", tmp, "--json"],
                ["backtest", "--report", "--base-dir", tmp, "--json"],
                ["risk", "--report", "--base-dir", tmp, "--json"],
                ["stress-test", "--report", "--seed", "42", "--simulations", "100", "--base-dir", tmp, "--json"],
                ["agents", "--activity", "--base-dir", tmp, "--json"],
                ["trades", "--agent", "hermes", "--base-dir", tmp, "--json"],
                ["portfolio", "--base-dir", tmp, "--json"],
                ["journal", "--base-dir", tmp, "--json"],
            ]
            for c in cmds:
                proc = subprocess.run(
                    [sys.executable, os.path.join(HERMES_DIR, "marcus.py")] + c,
                    capture_output=True,
                    text=True,
                    check=True,
                )
                parsed = json.loads(proc.stdout)
                self.assertIsInstance(parsed, dict)

            tr_hermes = intelligence.build_trades_summary(intelligence.default_paths(tmp), agent="hermes")
            self.assertEqual(tr_hermes["closed_count"], 1)
            self.assertEqual(tr_hermes["open_count"], 1)
            self.assertEqual(tr_hermes["agent_filter"], "hermes")

            tr_codex = intelligence.build_trades_summary(intelligence.default_paths(tmp), agent="codex")
            self.assertEqual(tr_codex["closed_count"], 2)
            self.assertEqual(tr_codex["open_count"], 0)

            pf_view = intelligence.build_portfolio_view(intelligence.default_paths(tmp))
            self.assertEqual(pf_view["open_positions_count"], 1)

            jr_view = intelligence.build_journal_view(intelligence.default_paths(tmp))
            self.assertEqual(jr_view["total_entries"], 1)

            # Also verify compact ASCII +---+---+ table output (no-color for clean assertion)
            ascii_proc = subprocess.run(
                [sys.executable, os.path.join(HERMES_DIR, "marcus.py"), "report", "--base-dir", tmp, "--no-color"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("+", ascii_proc.stdout)
            self.assertIn("|", ascii_proc.stdout)
            self.assertIn("PAPER", ascii_proc.stdout)

            after = _snapshot_tree(tmp)
            self.assertEqual(before, after, "Marcus Phase 3 CLI must be strictly read-only")


if __name__ == "__main__":
    unittest.main()
