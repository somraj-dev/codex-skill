#!/usr/bin/env python3
"""MARCUS Phase 10 Stage 6 — Operational Reliability, Verification & Paper-Readiness Tests.

Python 3.8+ standard-library only. Completely offline and deterministic.
"""

import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
HERMES_DIR = os.path.join(REPO_ROOT, "agents", "hermes")
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import marcus  # noqa: E402
from market_data_validation import compute_dataset_identity, validate_ohlcv_dataset  # noqa: E402
from market_monitor import MarketMonitor  # noqa: E402
from observability import assess_system_health  # noqa: E402
from paper_sim import PaperSimError, submit_orders  # noqa: E402
from research_pipeline import ResearchToBacktestPipeline  # noqa: E402
from strategy_registry import StrategyRegistry, compute_config_identity  # noqa: E402
from task_lifecycle import PersistentTaskRegistry, build_checkpoint  # noqa: E402
from verification_readiness import (  # noqa: E402
    assess_paper_readiness,
    audit_safety_invariants,
    run_resilience_diagnostics,
    verify_all,
    verify_stage,
)


def _sample_bars():
    return [
        {"timestamp_utc": "2026-01-02T09:15:00Z", "open": 100.0, "high": 102.0, "low": 99.5, "close": 101.5, "volume": 1000},
        {"timestamp_utc": "2026-01-03T09:15:00Z", "open": 101.5, "high": 103.5, "low": 101.0, "close": 103.0, "volume": 1500},
        {"timestamp_utc": "2026-01-04T09:15:00Z", "open": 103.0, "high": 105.0, "low": 102.5, "close": 104.5, "volume": 2000},
    ]


class TestMarcusPhase10Stage6Reliability(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base_dir = os.path.join(self.tmp.name, "trader")
        os.makedirs(os.path.join(self.base_dir, "state"), exist_ok=True)
        self.perms = os.path.join(HERMES_DIR, "permissions.yaml")

    def tearDown(self):
        self.tmp.cleanup()

    def test_01_system_health_structure_and_no_unknown_as_healthy(self):
        res = assess_system_health(base_dir=self.base_dir, permissions_path=self.perms, live_probe=False, full=False)
        self.assertIn(res["overall_status"], ("HEALTHY", "DEGRADED", "UNAVAILABLE", "NOT_CONFIGURED", "UNKNOWN"))
        self.assertNotEqual(res["overall_status"], "UNKNOWN")
        for key in ("core_system", "quantitative_engines", "agents_and_skills", "market_data", "research_pipeline"):
            self.assertIn(key, res["components"])
            comp = res["components"][key]
            self.assertIn("timestamp", comp)
            self.assertIn("evidence", comp)
            self.assertIn("explanation", comp)
        self.assertEqual(res["components"]["quantitative_engines"]["evidence"]["total"], 18)
        self.assertGreaterEqual(res["components"]["agents_and_skills"]["evidence"]["registered_agents"], 9)
        self.assertGreaterEqual(res["components"]["agents_and_skills"]["evidence"]["skills_total"], 18)

    def test_02_system_health_distinguishes_hermes_and_codex_states(self):
        with patch("integrations.probe_hermes_status", return_value={"installed": True, "connected": False, "state": "UNAUTHENTICATED"}), \
             patch("integrations.probe_codex_status", return_value={"installed": True, "connected": True, "state": "CONNECTED", "version": "0.174.0"}):
            res = assess_system_health(base_dir=self.base_dir, permissions_path=self.perms)
            ag = res["components"]["agents_and_skills"]
            self.assertEqual(ag["status"], "DEGRADED")
            self.assertEqual(ag["evidence"]["hermes"]["state"], "UNAUTHENTICATED")
            self.assertTrue(ag["evidence"]["codex"]["connected"])

    def test_03_system_health_unavailable_on_missing_permissions(self):
        res = assess_system_health(base_dir=self.base_dir, permissions_path=os.path.join(self.tmp.name, "missing.yaml"))
        self.assertEqual(res["components"]["core_system"]["status"], "UNAVAILABLE")
        self.assertEqual(res["overall_status"], "UNAVAILABLE")

    def test_04_monitor_distinguishes_configured_vs_active_vs_evaluated(self):
        mon = MarketMonitor(base_dir=self.base_dir)
        mon.add_target("RELIANCE.NS")
        st = mon.status()
        self.assertTrue(st["configured"])
        self.assertFalse(st["process_active"])
        self.assertFalse(st["running"])
        self.assertFalse(st["evaluation_executed"])
        self.assertFalse(st["data_fetched"])
        self.assertFalse(st["evaluation_completed"])

    def test_05_monitor_heartbeat_history_and_recovery(self):
        mon = MarketMonitor(base_dir=self.base_dir)
        mon.start(run_background=False)
        res = mon.run_once(symbols=["RELIANCE.NS"], offline_bars_map={"RELIANCE.NS": _sample_bars()})
        self.assertTrue(res["ok"])
        st = res["status"]
        self.assertTrue(st["evaluation_executed"])
        self.assertTrue(st["data_fetched"])
        self.assertTrue(st["evaluation_completed"])
        self.assertIsNotNone(st["heartbeat_at"])
        self.assertIsNotNone(st["next_scheduled_eval_at"])
        self.assertGreaterEqual(len(mon.history(limit=10)), 2)

        # Simulate interrupted process (running=True on disk without live thread)
        st["running"] = True
        st["stopped_at"] = None
        mon._save_state(st)
        rec = mon.recover()
        self.assertTrue(rec["interrupted"])
        self.assertFalse(rec["status"]["running"])
        self.assertEqual(mon.history(limit=1)[0]["event"], "RECOVERED_FROM_INTERRUPTION")

    def test_06_monitor_stop_and_pause_resume(self):
        mon = MarketMonitor(base_dir=self.base_dir)
        mon.start(run_background=False)
        pst = mon.pause()
        self.assertTrue(pst["paused"])
        skipped = mon.run_once(symbols=["RELIANCE.NS"], offline_bars_map={"RELIANCE.NS": _sample_bars()})
        self.assertTrue(skipped.get("skipped"))
        rst = mon.resume()
        self.assertFalse(rst["paused"])
        sst = mon.stop()
        self.assertFalse(sst["running"])
        self.assertIsNotNone(sst["stopped_at"])

    def test_07_independent_stage1_verification_pass_and_tamper_fail(self):
        reg = PersistentTaskRegistry(base_dir=self.base_dir)
        t, _ = reg.create_task("research", "Test task", idempotency_key="idem-1")
        cp = build_checkpoint(t["task_id"], ["step1"], "RUNNING", {"ok": True}, ["step2"])
        reg.transition(t["task_id"], "QUEUED")
        reg.transition(t["task_id"], "RUNNING")
        reg.transition(t["task_id"], "CHECKPOINTED", checkpoint=cp)
        v1 = verify_stage(1, base_dir=self.base_dir)
        self.assertEqual(v1["status"], "PASS")

        # Tamper with checkpoint integrity_hash on disk
        tasks_file = os.path.join(self.base_dir, "state", "supervisor_tasks_v10.json")
        with open(tasks_file, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        raw_tasks = data.get("tasks") if "tasks" in data else data
        if isinstance(raw_tasks, list):
            for rec in raw_tasks:
                if rec.get("task_id") == t["task_id"]:
                    rec["checkpoint"]["integrity_hash"] = "f" * 64
        else:
            raw_tasks[t["task_id"]]["checkpoint"]["integrity_hash"] = "f" * 64
        with open(tasks_file, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        v1_bad = verify_stage(1, base_dir=self.base_dir)
        self.assertEqual(v1_bad["status"], "FAIL")

    def test_08_independent_stage2_verification(self):
        v2 = verify_stage(2, base_dir=self.base_dir)
        self.assertEqual(v2["status"], "PASS")

    def test_09_independent_stage3_verification(self):
        mon = MarketMonitor(base_dir=self.base_dir)
        mon.run_once(symbols=["RELIANCE.NS"], offline_bars_map={"RELIANCE.NS": _sample_bars()})
        v3 = verify_stage(3, base_dir=self.base_dir)
        self.assertEqual(v3["status"], "PASS")

    def test_10_independent_stage4_verification_and_missing_provenance_fail(self):
        exp_path = os.path.join(self.base_dir, "state", "strategy_experiments.json")
        with open(exp_path, "w", encoding="utf-8") as fh:
            json.dump({"experiments": {"EXP-1": {"status": "COMPLETED", "dataset_identity": "DS-123"}}}, fh)
        self.assertEqual(verify_stage(4, base_dir=self.base_dir)["status"], "PASS")

        with open(exp_path, "w", encoding="utf-8") as fh:
            json.dump({"experiments": {"EXP-1": {"status": "COMPLETED"}}}, fh)
        self.assertEqual(verify_stage(4, base_dir=self.base_dir)["status"], "FAIL")

    def test_11_independent_stage5_verification_and_boundary_violation_fail(self):
        pipe_path = os.path.join(self.base_dir, "state", "research_pipelines.json")
        with open(pipe_path, "w", encoding="utf-8") as fh:
            json.dump({"pipelines": {"PIP-1": {"status": "COMPLETED", "decision": "RESEARCH_APPROVED", "order_submitted": False}}}, fh)
        self.assertEqual(verify_stage(5, base_dir=self.base_dir)["status"], "PASS")

        with open(pipe_path, "w", encoding="utf-8") as fh:
            json.dump({"pipelines": {"PIP-1": {"status": "COMPLETED", "decision": "RESEARCH_APPROVED", "order_submitted": True}}}, fh)
        self.assertEqual(verify_stage(5, base_dir=self.base_dir)["status"], "FAIL")

    def test_12_corrupt_json_triggers_fail_not_warn(self):
        with open(os.path.join(self.base_dir, "state", "supervisor_tasks_v10.json"), "w", encoding="utf-8") as fh:
            fh.write("{corrupt")
        res = verify_all(base_dir=self.base_dir, persist=True)
        self.assertEqual(res["overall_status"], "FAIL")
        self.assertTrue(os.path.isfile(res["report_path"]))

    def test_13_resilience_diagnostics_pass(self):
        res = run_resilience_diagnostics(base_dir=self.base_dir)
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(res["passed"], res["total"])

    def test_14_safety_invariant_audit_pass_and_tamper_fail(self):
        ok_res = audit_safety_invariants(permissions_path=self.perms, base_dir=self.base_dir, repo_root=REPO_ROOT)
        self.assertEqual(ok_res["status"], "PASS")
        self.assertEqual(ok_res["immutable_flags"], {
            "live_trading": False,
            "autonomous_order_execution": False,
            "modify_risk_limits": False,
            "require_explicit_user_yes": True,
            "require_sha256_risk_pass": True,
        })

        # Tamper a copy of permissions.yaml to enable live_trading
        bad_perm = os.path.join(self.tmp.name, "bad_permissions.yaml")
        with open(bad_perm, "w", encoding="utf-8") as fh:
            fh.write("live_trading: true\nautonomous_order_execution: false\nmodify_risk_limits: false\nrequire_explicit_user_yes: true\nrequire_sha256_risk_pass: true\n")
        bad_res = audit_safety_invariants(permissions_path=bad_perm, base_dir=self.base_dir, repo_root=REPO_ROOT)
        self.assertEqual(bad_res["status"], "FAIL")

    def test_15_paper_sim_rejects_unapproved_or_missing_sha256_order(self):
        orders_p = os.path.join(self.base_dir, "orders.json")
        cfg_p = os.path.join(self.base_dir, "config.json")
        with open(orders_p, "w", encoding="utf-8") as fh:
            json.dump({"orders": [{"symbol": "AAPL", "qty": 1, "side": "BUY", "limit_price": 150.0, "stop_loss": 145.0}]}, fh)
        with open(cfg_p, "w", encoding="utf-8") as fh:
            json.dump({"paper": False}, fh)
        with self.assertRaises(PaperSimError):
            submit_orders(
                orders_path=orders_p,
                risk_path=os.path.join(self.base_dir, "state", "risk.json"),
                prices_path=os.path.join(self.base_dir, "prices.json"),
                portfolio_path=os.path.join(self.base_dir, "state", "pf.json"),
                ledger_path=os.path.join(self.base_dir, "state", "ledger.json"),
                journal_path=os.path.join(self.base_dir, "state", "journal.json"),
                config_path=cfg_p,
            )

    def test_16_readiness_not_ready_on_safety_failure(self):
        bad_perm = os.path.join(self.tmp.name, "bad_permissions.yaml")
        with open(bad_perm, "w", encoding="utf-8") as fh:
            fh.write("live_trading: true\nautonomous_order_execution: false\nmodify_risk_limits: false\nrequire_explicit_user_yes: true\nrequire_sha256_risk_pass: true\n")
        rdy = assess_paper_readiness(base_dir=self.base_dir, permissions_path=bad_perm, persist=True)
        self.assertEqual(rdy["outcome"], "NOT_READY")
        self.assertFalse(rdy["live_trading_authorized"])
        self.assertFalse(rdy["auto_paper_order_authorized"])

    def test_17_readiness_conditionally_ready_with_unauth_hermes_and_immutable_reports(self):
        r1 = assess_paper_readiness(base_dir=self.base_dir, permissions_path=self.perms, persist=True)
        r2 = assess_paper_readiness(base_dir=self.base_dir, permissions_path=self.perms, persist=True)
        self.assertIn(r1["outcome"], ("CONDITIONALLY_READY", "READY_FOR_PAPER_SIMULATION"))
        self.assertNotEqual(r1["report_path"], r2["report_path"])
        self.assertTrue(os.path.isfile(r1["report_path"]))
        self.assertTrue(os.path.isfile(r2["report_path"]))

    def test_18_cli_health_diagnostics_verify_resilience_safety_readiness(self):
        parser = marcus.build_parser()
        for argv in (
            ["health", "--base-dir", self.base_dir],
            ["health", "--full", "--base-dir", self.base_dir],
            ["diagnostics", "--verify", "--base-dir", self.base_dir],
            ["monitor", "history", "--base-dir", self.base_dir],
            ["verify", "--stage", "2", "--base-dir", self.base_dir],
            ["verify", "--all", "--base-dir", self.base_dir],
            ["resilience", "--report", "--base-dir", self.base_dir],
            ["safety", "--audit", "--base-dir", self.base_dir],
            ["readiness", "--report", "--base-dir", self.base_dir],
        ):
            args = parser.parse_args(argv)
            payload, text = marcus._dispatch_command(args, None)
            self.assertIsNotNone(payload)
            self.assertTrue(bool(text.strip()))


if __name__ == "__main__":
    unittest.main()
