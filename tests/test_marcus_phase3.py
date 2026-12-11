import json
import os
import tempfile
import unittest
from datetime import datetime, timezone

from _load import ROOT, load

p3_mem = load("agents/hermes", "phase3_memory")
p3_disc = load("agents/hermes", "phase3_discovery")
p3_val = load("agents/hermes", "phase3_validation")
p3_rob = load("agents/hermes", "phase3_robustness")
p3_loop = load("agents/hermes", "phase3_loop")
marcus = load("agents/hermes", "marcus")
session_mod = load("agents/hermes", "session")

PERMS = os.path.join(ROOT, "agents", "hermes", "permissions.yaml")


def _write_yahoo_fixture(path, symbol, closes):
    t0 = int(datetime(2026, 7, 1, 15, 0, tzinfo=timezone.utc).timestamp())
    ts = [t0 + i * 86400 for i in range(len(closes))]
    opens = [closes[0]] + closes[:-1]
    highs = [max(o, c) * 1.008 for o, c in zip(opens, closes)]
    lows = [min(o, c) * 0.992 for o, c in zip(opens, closes)]
    doc = {
        "chart": {
            "result": [{
                "meta": {"symbol": symbol},
                "timestamp": ts,
                "indicators": {"quote": [{"open": opens, "high": highs, "low": lows, "close": closes, "volume": [150000] * len(closes)}]},
            }],
            "error": None,
        }
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def _oscillating_uptrend(n=200):
    # Deterministic oscillating uptrend that triggers multiple entries/exits in both IS and OOS windows
    closes = []
    px = 100.0
    for i in range(n):
        wave = 2.0 if (i % 12 < 8) else -1.2
        px = round(max(50.0, px + wave), 2)
        closes.append(px)
    return closes


class TestMarcusPhase3(unittest.TestCase):
    def test_discovery_missing_data_and_strategy_versioning(self):
        with tempfile.TemporaryDirectory() as tmp:
            fix = os.path.join(tmp, "fix")
            os.makedirs(fix, exist_ok=True)
            closes = _oscillating_uptrend(60)
            _write_yahoo_fixture(os.path.join(fix, "AAPL_1d.json"), "AAPL", closes)
            _write_yahoo_fixture(os.path.join(fix, "SHORT_1d.json"), "SHORT", [100.0 + i for i in range(10)])

            disc = p3_disc.discover_hypotheses(
                ["AAPL", "SHORT", "MISSING"], market="us", offline_path=fix, min_bars=30, base_dir=tmp
            )
            self.assertGreaterEqual(len(disc["hypotheses"]), 1)
            self.assertEqual(len(disc["deferred"]), 2)
            for h in disc["hypotheses"]:
                for req in ("hypothesis_id", "market", "symbols", "timeframe", "market_regime",
                            "strategy_category", "entry_conditions", "exit_conditions",
                            "expected_behavior", "supporting_evidence", "data_requirements",
                            "invalidation_conditions", "research_status"):
                    self.assertIn(req, h)

            # Strategy generation & non-overwriting versioning
            h0 = disc["hypotheses"][0]
            s1, c1 = p3_disc.generate_strategy(h0, base_dir=tmp)
            self.assertTrue(c1)
            self.assertEqual(s1["version"], "1.0.1")
            s1_dup, c1_dup = p3_disc.generate_strategy(h0, base_dir=tmp)
            self.assertFalse(c1_dup)
            self.assertEqual(s1_dup["strategy_id"], s1["strategy_id"])

            s2, c2 = p3_disc.generate_strategy(h0, params_override={"stop_loss_pct": 2.5}, base_dir=tmp)
            self.assertTrue(c2)
            self.assertEqual(s2["version"], "1.0.2")
            self.assertNotEqual(s1["strategy_id"], s2["strategy_id"])
            all_strats = p3_mem.load_records("strategies", base_dir=tmp)["records"]
            self.assertEqual(len(all_strats), 2)

    def test_optimization_walkforward_robustness_and_tournament(self):
        with tempfile.TemporaryDirectory() as tmp:
            fix = os.path.join(tmp, "fix")
            os.makedirs(fix, exist_ok=True)
            closes = _oscillating_uptrend(200)
            _write_yahoo_fixture(os.path.join(fix, "AAPL_1d.json"), "AAPL", closes)

            disc = p3_disc.discover_hypotheses(["AAPL"], market="us", offline_path=fix, min_bars=30, base_dir=tmp)
            bars = disc["series_by_symbol"]["AAPL"]["bars"]
            hyp = disc["hypotheses"][0]
            spec, _ = p3_disc.generate_strategy(hyp, base_dir=tmp)

            # Bounded optimization (grid + random)
            opt_grid = p3_val.optimize_strategy(spec, bars, method="grid", max_evals=4, base_dir=tmp)
            self.assertLessEqual(opt_grid["evaluated_count"], 4)
            self.assertGreater(opt_grid["held_out_bars"], 0)
            opt_rand = p3_val.optimize_strategy(spec, bars, method="random", max_evals=3, seed=7, base_dir=tmp)
            self.assertLessEqual(opt_rand["evaluated_count"], 3)

            # Idempotent experiment execution
            exp1, cr1 = p3_val.run_experiment(spec, bars, base_dir=tmp)
            exp2, cr2 = p3_val.run_experiment(spec, bars, base_dir=tmp)
            self.assertTrue(cr1)
            self.assertFalse(cr2)
            self.assertEqual(exp1["experiment_id"], exp2["experiment_id"])
            self.assertEqual(exp1["execution_mode"], "SIMULATED_BACKTEST")

            # Walk-forward: sufficient bars vs insufficient bars (n_windows=1 -> 50 OOS bars > slow_period=30)
            wf_ok = p3_val.walk_forward_validate(spec, bars, n_windows=1, min_bars=45, base_dir=tmp)
            self.assertIn(wf_ok["status"], ("PASSED", "FAILED"))
            self.assertGreaterEqual(len(wf_ok["windows"]), 1)

            wf_short = p3_val.walk_forward_validate(spec, bars[:20], n_windows=2, min_bars=45, base_dir=tmp)
            self.assertEqual(wf_short["status"], "INSUFFICIENT_EVIDENCE")

            # Robustness & Tournament (disqualified high-return candidate cannot win)
            rob = p3_rob.analyze_robustness(spec, bars, walkforward_doc=wf_ok, base_dir=tmp)
            self.assertIn(rob["verdict"], p3_rob.ROBUSTNESS_VERDICTS)

            fake_high_ret_rejected = {
                "strategy_spec": {"strategy_id": "STR-BAD", "version": "1.0.1", "strategy_family": "bad", "symbols": ["AAPL"]},
                "experiment": {"metrics": {"sharpe_ratio": 3.0, "total_return_pct": 99.0, "max_drawdown_pct": 40.0, "trade_count": 5}},
                "walkforward": {"oos_summary": {"avg_oos_sharpe": 2.0, "avg_oos_return_pct": 50.0, "max_oos_drawdown_pct": 40.0}},
                "robustness": {"verdict": "REJECTED", "reasons": ["Max drawdown 40% > 25%"], "measured_metrics": {"cost_2x_return_pct": 10.0}},
            }
            trn = p3_rob.run_tournament([
                {"strategy_spec": spec, "experiment": exp1, "walkforward": wf_ok, "robustness": rob},
                fake_high_ret_rejected,
            ], base_dir=tmp)
            self.assertEqual(trn["rejected_count"], 1)
            if trn["winner"]:
                self.assertNotEqual(trn["winner"]["strategy_id"], "STR-BAD")

    def test_autonomous_research_loop_risk_gate_and_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            fix = os.path.join(tmp, "fix")
            os.makedirs(fix, exist_ok=True)
            closes = _oscillating_uptrend(200)
            _write_yahoo_fixture(os.path.join(fix, "AAPL_1d.json"), "AAPL", closes)

            with open(os.path.join(ROOT, "trader-budget", "config.example.json"), encoding="utf-8") as fh:
                cfg = json.load(fh)
            with open(os.path.join(tmp, "config.json"), "w", encoding="utf-8") as fh:
                json.dump(cfg, fh)
            with open(os.path.join(tmp, "prices.json"), "w", encoding="utf-8") as fh:
                json.dump({"as_of": "2026-10-19T14:05:00Z", "prices": {"AAPL": closes[-1]}}, fh)

            # Out-of-window time -> trader-risk rejects
            res_rej = p3_loop.run_autonomous_research(
                "Research AAPL momentum", symbols=["AAPL"], market="us",
                offline_path=fix, max_evals=3, now_et_str="2026-10-19 15:50",
                base_dir=tmp, permissions_path=PERMS,
            )
            if res_rej["tournament"] and res_rej["tournament"]["winner"]:
                self.assertEqual(res_rej["risk_verdict"], "REJECTED")
                self.assertIsNone(res_rej["paper_candidate"])

            # In-window time -> risk approves & qualifies PAPER_CANDIDATE_ONLY
            res_ok = p3_loop.run_autonomous_research(
                "Research AAPL momentum", symbols=["AAPL"], market="us",
                offline_path=fix, max_evals=3, now_et_str="2026-10-19 10:15",
                base_dir=tmp, permissions_path=PERMS,
            )
            self.assertTrue(res_ok["ok"])
            lin = p3_mem.trace_research_lineage(res_ok["objective_id"], base_dir=tmp)
            self.assertTrue(lin["found"])

            # CLI & Shell commands
            for argv in (
                ["hypotheses", "--base-dir", tmp, "--json"],
                ["strategy", "list", "--base-dir", tmp, "--json"],
                ["experiments", "--base-dir", tmp, "--json"],
                ["optimize", "--base-dir", tmp, "--json"],
                ["validate", "--base-dir", tmp, "--json"],
                ["robustness", "--base-dir", tmp, "--json"],
                ["tournament", "--base-dir", tmp, "--json"],
                ["candidates", "--base-dir", tmp, "--json"],
                ["strategy-history", "--base-dir", tmp, "--json"],
            ):
                self.assertEqual(marcus.main(argv), 0)

            sess, _ = session_mod.load_or_create_session(base_dir=tmp, force_new=True)
            for sc in ("/hypotheses", "/strategies", "/experiments", "/backtest", "/optimize", "/validate", "/robustness", "/tournament", "/candidates", "/strategy-history"):
                out = marcus.handle_shell_line(sc, sess, base_dir=tmp, permissions_path=PERMS)
                self.assertFalse(out["exit_requested"])
                self.assertTrue(len(out["output"]) > 0, sc)

    def test_def001_robustness_verdict_gates_and_precedence(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            bars = []
            px = 100.0
            for i in range(60):
                wave = 2.5 if (i % 8 < 5) else -2.2
                px = max(50.0, px + 0.6 + wave)
                bars.append({
                    "timestamp_local": "2026-07-{0:02d}T09:30:00-04:00".format((i % 28) + 1),
                    "open": px - 0.5, "high": px + 1.5, "low": px - 1.5, "close": px, "volume": 100000.0,
                })
            spec = {
                "strategy_id": "STR-DEF001", "version": "1.0.1", "strategy_family": "trend_following",
                "symbols": ["TEST"], "market": "us", "timeframe": "1d", "engine_strategy": "sma_cross",
                "parameters": {"fast_period": 5, "slow_period": 15, "stop_loss_pct": 2.0, "take_profit_pct": 4.0},
            }
            good_trades = [{"net_pnl": 100.0}, {"net_pnl": 120.0}, {"net_pnl": -30.0}, {"net_pnl": 90.0}]
            base_ok = {"experiment_id": "EXP-B", "metrics": {"sharpe_ratio": 1.8, "total_return_pct": 12.0, "max_drawdown_pct": 5.0, "trade_count": 4}, "trades": good_trades}
            stress_ok = {"experiment_id": "EXP-S", "metrics": {"sharpe_ratio": 1.5, "total_return_pct": 9.0, "max_drawdown_pct": 6.0, "trade_count": 4}, "trades": good_trades}
            pert_ok = {"experiment_id": "EXP-P", "metrics": {"sharpe_ratio": 1.4, "total_return_pct": 8.0, "max_drawdown_pct": 6.0, "trade_count": 4}, "trades": good_trades}

            def _run_case(wf_doc, base_m=None, stress_m=None, pert_m=None):
                b = dict(base_ok, metrics=dict(base_ok["metrics"], **(base_m or {})))
                s = dict(stress_ok, metrics=dict(stress_ok["metrics"], **(stress_m or {})))
                p = dict(pert_ok, metrics=dict(pert_ok["metrics"], **(pert_m or {})))
                with mock.patch.object(p3_rob.p3_val, "run_experiment", side_effect=[(b, True), (s, True), (p, True)]):
                    return p3_rob.analyze_robustness(spec, bars, walkforward_doc=wf_doc, base_dir=tmp)

            # 1 & 2. Original audit reproduction: WF FAILED, 0 OOS trades, high degradation -> OVERFIT (never ROBUST)
            r1 = _run_case({"walkforward_id": "WF-1", "status": "FAILED", "oos_summary": {"avg_oos_sharpe": 0.0, "total_oos_trades": 0, "avg_sharpe_degradation": 2.5}})
            self.assertEqual(r1["verdict"], "OVERFIT")

            # 3. Failed WF with low degradation -> REJECTED
            r2 = _run_case({"walkforward_id": "WF-2", "status": "FAILED", "oos_summary": {"avg_oos_sharpe": 0.1, "avg_sharpe_degradation": 0.2}})
            self.assertEqual(r2["verdict"], "REJECTED")

            # 4. Missing WF -> CONDITIONALLY_ROBUST (never ROBUST)
            r3 = _run_case(None)
            self.assertEqual(r3["verdict"], "CONDITIONALLY_ROBUST")

            # 5. Unknown WF status -> REJECTED
            r4 = _run_case({"walkforward_id": "WF-4", "status": "MYSTERY", "oos_summary": {"avg_oos_sharpe": 1.5}})
            self.assertEqual(r4["verdict"], "REJECTED")

            # 6. 2x cost-stress collapse despite strong baseline & WF PASSED -> REJECTED
            wf_pass = {"walkforward_id": "WF-OK", "status": "PASSED", "oos_summary": {"avg_oos_sharpe": 1.2, "avg_sharpe_degradation": 0.2}}
            r5 = _run_case(wf_pass, stress_m={"total_return_pct": -12.0})
            self.assertEqual(r5["verdict"], "REJECTED")

            # 7. Parameter-perturbation collapse -> UNSTABLE
            r6 = _run_case(wf_pass, pert_m={"sharpe_ratio": -1.5})
            self.assertEqual(r6["verdict"], "UNSTABLE")

            # 8 & 9. Missing cost-stress or perturbation metrics -> INSUFFICIENT_EVIDENCE
            r7 = _run_case(wf_pass, stress_m={"total_return_pct": None})
            self.assertEqual(r7["verdict"], "INSUFFICIENT_EVIDENCE")
            r8 = _run_case(wf_pass, pert_m={"sharpe_ratio": None})
            self.assertEqual(r8["verdict"], "INSUFFICIENT_EVIDENCE")

            # 10. NaN / Inf metric values -> INSUFFICIENT_EVIDENCE
            r9 = _run_case(wf_pass, base_m={"sharpe_ratio": float("nan")})
            self.assertEqual(r9["verdict"], "INSUFFICIENT_EVIDENCE")
            r10 = _run_case(wf_pass, stress_m={"total_return_pct": float("-inf")})
            self.assertEqual(r10["verdict"], "INSUFFICIENT_EVIDENCE")

            # 11. Combined failure cannot become ROBUST or tournament winner
            r11 = _run_case(
                {"walkforward_id": "WF-BAD", "status": "FAILED", "oos_summary": {"avg_oos_sharpe": -1.0, "avg_sharpe_degradation": 3.0}},
                stress_m={"total_return_pct": -20.0},
                pert_m={"sharpe_ratio": -2.0},
            )
            self.assertNotEqual(r11["verdict"], "ROBUST")
            trn = p3_rob.run_tournament([{"strategy_spec": spec, "experiment": base_ok, "walkforward": wf_pass, "robustness": r11}], base_dir=tmp)
            self.assertIsNone(trn["winner"])

            # 12. Fully valid strategy passing all gates -> ROBUST
            r12 = _run_case(wf_pass)
            self.assertEqual(r12["verdict"], "ROBUST")

            # 13. Strong baseline with INSUFFICIENT_EVIDENCE WF -> CONDITIONALLY_ROBUST (never ROBUST)
            r13 = _run_case({"walkforward_id": "WF-INS", "status": "INSUFFICIENT_EVIDENCE", "oos_summary": {}})
            self.assertEqual(r13["verdict"], "CONDITIONALLY_ROBUST")

    def test_def002_strict_parameter_validation_and_persistence_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            hyp_tf = {"hypothesis_id": "HYP-TF", "market": "us", "symbols": ["AAPL"], "timeframe": "1d", "strategy_category": "trend_following", "research_status": "READY", "data_requirements": {}}
            hyp_mb = {"hypothesis_id": "HYP-MB", "market": "us", "symbols": ["AAPL"], "timeframe": "1d", "strategy_category": "momentum_breakout", "research_status": "READY", "data_requirements": {}}
            hyp_mr = {"hypothesis_id": "HYP-MR", "market": "us", "symbols": ["AAPL"], "timeframe": "1d", "strategy_category": "mean_reversion", "research_status": "READY", "data_requirements": {}}

            invalid_cases = [
                (hyp_tf, {"fast_period": 50, "slow_period": 10, "stop_loss_pct": -5.0}),
                (hyp_tf, {"fast_period": 20, "slow_period": 20}),
                (hyp_tf, {"fast_period": 0, "slow_period": 20}),
                (hyp_tf, {"fast_period": 5, "slow_period": -10}),
                (hyp_tf, {"stop_loss_pct": -1.0}),
                (hyp_tf, {"stop_loss_pct": 0.0}),
                (hyp_tf, {"take_profit_pct": 0.0}),
                (hyp_mb, {"lookback": 1}),
                (hyp_tf, {"fast_period": True, "slow_period": 20}),
                (hyp_tf, {"fast_period": "10", "slow_period": 20}),
                (hyp_tf, {"stop_loss_pct": float("nan")}),
                (hyp_tf, {"stop_loss_pct": float("inf")}),
                (hyp_tf, {"take_profit_pct": float("-inf")}),
                (hyp_tf, {"unknown_param": 5}),
                (hyp_tf, {"lookback": 15}),
                (hyp_mr, {"entry_z": 0.5, "exit_z": 0.0}),
                (hyp_tf, ["malformed_list"]),
            ]
            for hyp, bad_ov in invalid_cases:
                with self.assertRaises(ValueError, msg=repr(bad_ov)):
                    p3_disc.generate_strategy(hyp, params_override=bad_ov, base_dir=tmp)

            # Verify NOTHING was persisted and no lineage was created
            self.assertEqual(p3_mem.load_records("strategies", base_dir=tmp)["records"], [])
            self.assertFalse(os.path.isfile(p3_mem._lineage_path(base_dir=tmp)))

            # Valid boundary & all 3 families succeed
            s_tf, c_tf = p3_disc.generate_strategy(hyp_tf, params_override={"fast_period": 2, "slow_period": 3, "stop_loss_pct": 0.1, "take_profit_pct": 0.1}, base_dir=tmp)
            s_mb, c_mb = p3_disc.generate_strategy(hyp_mb, params_override={"lookback": 10, "exit_lookback": 5}, base_dir=tmp)
            s_mr, c_mr = p3_disc.generate_strategy(hyp_mr, params_override={"lookback": 15, "entry_z": -1.5, "exit_z": 0.0}, base_dir=tmp)
            self.assertTrue(c_tf and c_mb and c_mr)
            self.assertEqual(s_tf["version"], "1.0.1")
            self.assertEqual(len(p3_mem.load_records("strategies", base_dir=tmp)["records"]), 3)

    def test_def003_backtest_slash_command_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess, _ = session_mod.load_or_create_session(base_dir=tmp, force_new=True)
            r_slash = marcus.handle_shell_line("/backtest --no-color", sess, base_dir=tmp, permissions_path=PERMS)
            self.assertFalse(r_slash["exit_requested"])
            self.assertIn("MARCUS BACKTEST REPORT", r_slash["output"])
            self.assertIn("total_backtests", r_slash["payload"])

            r_bad = marcus.handle_shell_line("/backtest --invalid-flag", sess, base_dir=tmp, permissions_path=PERMS)
            self.assertIn("Invalid arguments for /backtest", r_bad["output"])

            r_plain = marcus.handle_shell_line("backtest --no-color", sess, base_dir=tmp, permissions_path=PERMS)
            self.assertIn("MARCUS BACKTEST REPORT", r_plain["output"])

            r_help = marcus.handle_shell_line("/help", sess, base_dir=tmp, permissions_path=PERMS)
            self.assertIn("SHELL COMMANDS", r_help["output"])

    def test_def004_downstream_candidate_eligibility_and_35bar_reproduction(self):
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Original 35-bar reproduction: discovery READY, WF INSUFFICIENT_EVIDENCE,
            #    robustness CONDITIONALLY_ROBUST -> tournament must NOT select winner, no CAND created.
            fix = os.path.join(tmp, "fix")
            os.makedirs(fix, exist_ok=True)
            closes_35 = _oscillating_uptrend(35)
            _write_yahoo_fixture(os.path.join(fix, "AAPL_1d.json"), "AAPL", closes_35)
            with open(os.path.join(ROOT, "trader-budget", "config.example.json"), encoding="utf-8") as fh:
                cfg = json.load(fh)
            with open(os.path.join(tmp, "config.json"), "w", encoding="utf-8") as fh:
                json.dump(cfg, fh)
            with open(os.path.join(tmp, "prices.json"), "w", encoding="utf-8") as fh:
                json.dump({"as_of": "2026-10-19T14:05:00Z", "prices": {"AAPL": closes_35[-1]}}, fh)

            res_35 = p3_loop.run_autonomous_research(
                "35-bar reproduction", ["AAPL"], market="us", offline_path=fix,
                max_evals=4, min_bars=30, now_et_str="2026-10-19 10:15", base_dir=tmp, permissions_path=PERMS,
            )
            self.assertFalse(res_35["ok"])
            self.assertIsNone(res_35["paper_candidate"])
            self.assertIsNone(res_35["tournament"]["winner"])
            self.assertEqual(p3_mem.load_records("candidates", base_dir=tmp)["records"], [])

            # 2. Direct tournament & candidate creation bypass checks across all ineligible verdicts
            spec_valid = {
                "strategy_id": "STR-VALID1", "version": "1.0.1", "strategy_family": "trend_following",
                "symbols": ["AAPL"], "market": "us", "timeframe": "1d", "engine_strategy": "sma_cross",
                "parameters": {"fast_period": 5, "slow_period": 15, "stop_loss_pct": 2.0, "take_profit_pct": 4.0},
            }
            p3_mem.record_lineage_link("strategy", "STR-VALID1", parent_ids=["HYP-1"], base_dir=tmp)
            wf_pass = {"walkforward_id": "WF-P1", "status": "PASSED", "windows": [{"window": 1}], "oos_summary": {"avg_oos_sharpe": 1.2, "total_oos_trades": 3}}
            rob_ok = {"robustness_id": "ROB-1", "verdict": "ROBUST", "measured_metrics": {"base_sharpe": 1.5, "base_return_pct": 10.0, "base_drawdown_pct": 5.0, "cost_2x_return_pct": 7.0, "perturb_sharpe": 1.2}}
            trn_ok = {"tournament_id": "TRN-1"}
            order_ok = {"symbol": "AAPL", "side": "buy", "qty": "5"}

            for bad_wf, bad_rob in (
                ({"walkforward_id": "WF-I", "status": "INSUFFICIENT_EVIDENCE"}, {"robustness_id": "R1", "verdict": "CONDITIONALLY_ROBUST", "measured_metrics": rob_ok["measured_metrics"]}),
                (None, {"robustness_id": "R2", "verdict": "CONDITIONALLY_ROBUST", "measured_metrics": rob_ok["measured_metrics"]}),
                (wf_pass, {"robustness_id": "R3", "verdict": "REJECTED", "measured_metrics": rob_ok["measured_metrics"]}),
                (wf_pass, {"robustness_id": "R4", "verdict": "OVERFIT", "measured_metrics": rob_ok["measured_metrics"]}),
                (wf_pass, {"robustness_id": "R5", "verdict": "UNSTABLE", "measured_metrics": rob_ok["measured_metrics"]}),
                (wf_pass, {"robustness_id": "R6", "verdict": "INSUFFICIENT_EVIDENCE", "measured_metrics": rob_ok["measured_metrics"]}),
                (wf_pass, None),
                (wf_pass, "malformed_rob"),
                ({"walkforward_id": "WF-0T", "status": "PASSED", "windows": [{"window": 1}], "oos_summary": {"total_oos_trades": 0}}, rob_ok),
            ):
                trn = p3_rob.run_tournament([{"strategy_spec": spec_valid, "experiment": {"metrics": {}}, "walkforward": bad_wf, "robustness": bad_rob}], base_dir=tmp)
                self.assertIsNone(trn["winner"])
                with self.assertRaises(ValueError):
                    p3_loop.create_paper_candidate(spec_valid, bad_wf, bad_rob, trn_ok, order_ok, "APPROVED", base_dir=tmp)

            # Missing lineage check
            spec_nolin = dict(spec_valid, strategy_id="STR-NOLINEAGE")
            with self.assertRaises(ValueError):
                p3_loop.create_paper_candidate(spec_nolin, wf_pass, rob_ok, trn_ok, order_ok, "APPROVED", base_dir=tmp)

            # Valid ROBUST + PASSED WF creates idempotent candidate & restores cleanly
            p3_mem.save_record("walkforward", wf_pass, base_dir=tmp, idempotency_key="WF-P1")
            p3_mem.save_record("robustness", rob_ok, base_dir=tmp, idempotency_key="ROB-1")
            c1 = p3_loop.create_paper_candidate(spec_valid, wf_pass, rob_ok, trn_ok, order_ok, "APPROVED", base_dir=tmp)
            c2 = p3_loop.create_paper_candidate(spec_valid, wf_pass, rob_ok, trn_ok, order_ok, "APPROVED", base_dir=tmp)
            self.assertEqual(c1["candidate_id"], c2["candidate_id"])
            self.assertEqual(len(p3_mem.load_records("candidates", base_dir=tmp)["records"]), 1)

            # Inject an ineligible historical candidate directly -> load_qualified_candidates filters it out
            p3_mem.save_record("candidates", {"candidate_id": "CAND-BAD", "robustness_id": "NOPE", "walkforward_id": "NOPE", "risk_verdict": "APPROVED"}, base_dir=tmp)
            restored = p3_loop.load_qualified_candidates(base_dir=tmp)
            self.assertEqual([c["candidate_id"] for c in restored], [c1["candidate_id"]])

    def test_def005_optimized_parameters_propagated_consistently(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            fix = os.path.join(tmp, "fix")
            os.makedirs(fix, exist_ok=True)
            closes = _oscillating_uptrend(200)
            _write_yahoo_fixture(os.path.join(fix, "AAPL_1d.json"), "AAPL", closes)
            with open(os.path.join(ROOT, "trader-budget", "config.example.json"), encoding="utf-8") as fh:
                cfg = json.load(fh)
            with open(os.path.join(tmp, "config.json"), "w", encoding="utf-8") as fh:
                json.dump(cfg, fh)
            with open(os.path.join(tmp, "prices.json"), "w", encoding="utf-8") as fh:
                json.dump({"as_of": "2026-10-19T14:05:00Z", "prices": {"AAPL": closes[-1]}}, fh)

            seen_wf_params = []
            seen_rob_params = []
            orig_wf = p3_loop.p3_val.walk_forward_validate
            orig_rob = p3_loop.p3_rob.analyze_robustness

            def spy_wf(spec, bars, **kw):
                seen_wf_params.append(dict(kw.get("params_override") or {}))
                return orig_wf(spec, bars, **kw)

            def spy_rob(spec, bars, **kw):
                seen_rob_params.append(dict(kw.get("params_override") or {}))
                return orig_rob(spec, bars, **kw)

            with mock.patch.object(p3_loop.p3_val, "walk_forward_validate", side_effect=spy_wf), \
                 mock.patch.object(p3_loop.p3_rob, "analyze_robustness", side_effect=spy_rob):
                res = p3_loop.run_autonomous_research(
                    "Param consistency", ["AAPL"], market="us", offline_path=fix,
                    max_evals=6, now_et_str="2026-10-19 10:15", base_dir=tmp, permissions_path=PERMS,
                )

            self.assertEqual(len(seen_wf_params), len(seen_rob_params))
            self.assertGreaterEqual(len(seen_wf_params), 1)
            for wp, rp in zip(seen_wf_params, seen_rob_params):
                self.assertEqual(wp, rp)
            if res["paper_candidate"]:
                self.assertIn(res["paper_candidate"]["evaluated_parameters"], seen_rob_params)

            # Original strategy specs in strategies.json remain unmutated
            strats = p3_mem.load_records("strategies", base_dir=tmp)["records"]
            self.assertGreaterEqual(len(strats), 1)

            # Missing best_params fails safely
            with mock.patch.object(p3_loop.p3_val, "optimize_strategy", return_value={"optimization_id": "OPT-EMPTY", "best_params": None}):
                res_missing = p3_loop.run_autonomous_research(
                    "Missing best_params", ["AAPL"], market="us", offline_path=fix,
                    max_evals=2, now_et_str="2026-10-19 10:15", base_dir=tmp, permissions_path=PERMS,
                )
                self.assertIsNone(res_missing["paper_candidate"])

    def test_def006_limitations_documentation_present_and_accurate(self):
        lim_path = os.path.join(ROOT, "docs", "MARCUS_PHASE3_LIMITATIONS.md")
        self.assertTrue(os.path.isfile(lim_path))
        with open(lim_path, "r", encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("Current robustness bootstrap uses i.i.d. resampling of realized trade P&Ls and does not preserve serial dependence between consecutive trades.", text)
        self.assertIn("Current Phase 3 backtesting evaluates single-symbol OHLCV strategies. It does not establish multi-asset portfolio performance, cross-asset diversification, portfolio-level capital allocation, or portfolio-level risk.", text)


if __name__ == "__main__":
    unittest.main()
