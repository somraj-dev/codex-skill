#!/usr/bin/env python3
"""MARCUS Phase 10 Stage 1 Tests: Unified Supervisor, Lifecycle, Persistence, Retries, Checkpoints & Security."""

import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERMES = os.path.join(ROOT, "agents", "hermes")
if HERMES not in sys.path:
    sys.path.insert(0, HERMES)

import bus  # noqa: E402
from cli.phase9_2_handlers import handle_phase9_2_command  # noqa: E402
from hermes_supervisor import HermesSupervisor  # noqa: E402
from research_orchestrator import SPECIALIST_AGENTS  # noqa: E402
from task_lifecycle import (  # noqa: E402
    PersistentTaskRegistry,
    RetryPolicy,
    build_checkpoint,
    validate_checkpoint,
)


def _make_bars(n=70, start=2500.0):
    bars = []
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    px = float(start)
    for i in range(n):
        dt = base + timedelta(days=i)
        px = px * (1.0 + (0.006 if i % 3 != 0 else -0.004))
        ts = dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        bars.append({
            "timestamp": ts,
            "timestamp_local": ts,
            "timestamp_utc": ts,
            "open": round(px * 0.995, 2),
            "high": round(px * 1.01, 2),
            "low": round(px * 0.99, 2),
            "close": round(px, 2),
            "volume": 100000 + i * 200,
        })
    return bars


class TestPhase10Stage1Supervisor(unittest.TestCase):
    def test_01_task_lifecycle_valid_and_invalid_transitions(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = PersistentTaskRegistry(base_dir=tmp)
            rec, created = reg.create_task("research.investigation", "Test lifecycle", idempotency_key="idem-1")
            self.assertTrue(created)
            tid = rec["task_id"]
            self.assertEqual(rec["status"], "CREATED")

            # Duplicate idempotency key returns existing task
            rec2, created2 = reg.create_task("research.investigation", "Test lifecycle", idempotency_key="idem-1")
            self.assertFalse(created2)
            self.assertEqual(rec2["task_id"], tid)

            reg.transition(tid, "QUEUED", step="queued")
            reg.transition(tid, "RUNNING", step="stage1")
            cp = build_checkpoint(tid, ["stage1"], "stage2", {"a": 1}, ["stage2"])
            reg.transition(tid, "CHECKPOINTED", step="stage1", checkpoint=cp)
            reg.transition(tid, "RUNNING", step="stage2")
            done = reg.transition(tid, "COMPLETED", step="done")
            self.assertEqual(done["status"], "COMPLETED")
            self.assertTrue(len(done["history"]) >= 6)

            # Invalid transition from COMPLETED -> RUNNING must fail
            with self.assertRaises(ValueError):
                reg.transition(tid, "RUNNING")

    def test_02_persistence_corruption_and_incomplete_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = PersistentTaskRegistry(base_dir=tmp)
            os.makedirs(os.path.dirname(reg.path), exist_ok=True)
            with open(reg.path, "w", encoding="utf-8") as fh:
                fh.write("{broken json")
            # Should quarantine and not crash
            self.assertEqual(reg.list_tasks(), [])

            ok_bad, err_bad = validate_checkpoint({"schema_version": "1.0", "task_id": "X"})
            self.assertFalse(ok_bad)

            cp = build_checkpoint("TSK-1", ["stage1"], "stage2", {"k": "v"}, ["stage2"])
            self.assertTrue(validate_checkpoint(cp, expected_task_id="TSK-1")[0])
            # Tamper with checkpoint data
            cp["completed_results"]["k"] = "tampered"
            ok_tamper, err_tamper = validate_checkpoint(cp, expected_task_id="TSK-1")
            self.assertFalse(ok_tamper)
            self.assertIn("integrity_hash", err_tamper)

    def test_03_retry_policy_transient_vs_permanent_and_backoff(self):
        policy = RetryPolicy(max_retries=2, base_delay_s=0.05, max_delay_s=0.1)
        self.assertEqual(policy.delay_for_attempt(1), 0.05)
        self.assertEqual(policy.delay_for_attempt(2), 0.1)
        self.assertEqual(policy.delay_for_attempt(3), 0.1)  # bounded

        # Transient failure then success
        state = {"n": 0}
        def _transient():
            state["n"] += 1
            if state["n"] < 2:
                raise RuntimeError("Temporary timeout")
            return "OK"
        res, hist = policy.execute(_transient, sleep_fn=lambda _: None)
        self.assertEqual(res, "OK")
        self.assertEqual(len(hist), 2)

        # Permanent validation failure must NOT retry
        perm_calls = {"n": 0}
        def _perm():
            perm_calls["n"] += 1
            raise ValueError("Invalid argument")
        res2, hist2 = policy.execute(_perm, sleep_fn=lambda _: None)
        self.assertIsNone(res2)
        self.assertEqual(perm_calls["n"], 1)
        self.assertFalse(hist2[0]["retryable"])

        # Retry exhaustion
        ex_calls = {"n": 0}
        def _always_fail():
            ex_calls["n"] += 1
            raise RuntimeError("Down")
        res3, hist3 = policy.execute(_always_fail, sleep_fn=lambda _: None)
        self.assertIsNone(res3)
        self.assertEqual(ex_calls["n"], 3)

    def test_04_cancellation_survives_restart_and_checkpoint_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            perms = os.path.join(ROOT, "agents", "hermes", "permissions.yaml")
            sup1 = HermesSupervisor(base_dir=tmp, permissions_path=perms)

            # Queued task cancelled before execution
            q = sup1.submit_research_task("Queued task", execute=False)
            tid_q = q["task"]["task_id"]
            canc = sup1.cancel_research_task(tid_q, reason="User aborted")
            self.assertTrue(canc["ok"])
            self.assertEqual(canc["task"]["status"], "CANCELLED")

            # Simulate restart with new supervisor instance
            sup2 = HermesSupervisor(base_dir=tmp, permissions_path=perms)
            self.assertEqual(sup2.get_research_task(tid_q)["status"], "CANCELLED")

            # Simulated interrupted RUNNING task with valid checkpoint
            reg = sup2.get_task_registry()
            rec, _ = reg.create_task("research.investigation", "Interrupted NSE", metadata={"market": "nse", "symbols": ["RELIANCE.NS", "TCS.NS"]})
            tid_int = rec["task_id"]
            reg.transition(tid_int, "QUEUED", step="queued")
            reg.transition(tid_int, "RUNNING", step="stage1")
            cp = build_checkpoint(tid_int, ["stage1"], "stage2", {"market_intelligence_agent": {"status": "COMPLETED"}}, ["stage2"])
            reg.transition(tid_int, "CHECKPOINTED", step="stage1", checkpoint=cp)

            # Simulated interrupted RUNNING task with NO checkpoint -> marked FAILED on recover
            rec_bad, _ = reg.create_task("research.investigation", "No checkpoint")
            reg.transition(rec_bad["task_id"], "RUNNING", step="stage1")

            bars = {"RELIANCE.NS": _make_bars(70), "TCS.NS": _make_bars(70, 3800.0)}
            rec_res = sup2.recover_interrupted_tasks(execute=True, offline_bars_map=bars)
            self.assertEqual(rec_res["discovered"], 2)
            self.assertEqual(len(rec_res["marked_failed"]), 1)
            self.assertEqual(rec_res["marked_failed"][0]["task_id"], rec_bad["task_id"])
            self.assertEqual(len(rec_res["recovered"]), 1)
            self.assertIn(rec_res["recovered"][0]["status"], ("COMPLETED", "PARTIALLY_COMPLETED"))

            # Resuming an already completed task does not re-execute
            again = sup2.run_multi_agent_research("Interrupted NSE", offline_bars_map=bars, resume_task_id=tid_int)
            self.assertIn(again["status"], ("COMPLETED", "PARTIALLY_COMPLETED"))
            self.assertTrue(again.get("already_completed"))

    def test_05_agent_coordination_partial_results_and_cli_commands(self):
        self.assertEqual(len(SPECIALIST_AGENTS), 9)
        with tempfile.TemporaryDirectory() as tmp:
            perms = os.path.join(ROOT, "agents", "hermes", "permissions.yaml")
            sup = HermesSupervisor(base_dir=tmp, permissions_path=perms)
            bars = {"RELIANCE.NS": _make_bars(70), "TCS.NS": _make_bars(70, 3800.0)}

            def _perm_fail():
                raise ValueError("Invalid fundamental schema")

            res = sup.run_multi_agent_research(
                "Coordinate 9 agents",
                symbols=["RELIANCE.NS", "TCS.NS"],
                market="nse",
                offline_bars_map=bars,
                agent_overrides={"fundamental_research_agent": _perm_fail},
                max_retries=2,
            )
            self.assertEqual(res["status"], "PARTIALLY_COMPLETED")
            self.assertEqual(res["agent_results"]["fundamental_research_agent"]["attempts"], 1)  # ValueError not retried

            # CLI handlers
            st_data, st_txt = handle_phase9_2_command("/supervisor", ["status"], base_dir=tmp, permissions_path=perms)
            self.assertIn("HERMES SUPERVISOR STATUS", st_txt)
            self.assertTrue(st_data["tasks_total"] >= 1)

            _, hist_txt = handle_phase9_2_command("/tasks", ["history", res["task_id"]], base_dir=tmp, permissions_path=perms)
            self.assertIn("COMPLETED", hist_txt)

            # Verify marcus tasks CLI via marcus.py main()
            import contextlib
            import io
            import marcus as marcus_cli

            buf_empty = io.StringIO()
            with contextlib.redirect_stdout(buf_empty):
                rc_empty = marcus_cli.main(["tasks", "--json", "--base-dir", os.path.join(tmp, "empty_dir")])
            self.assertEqual(rc_empty, 0)
            d_empty = json.loads(buf_empty.getvalue())
            self.assertEqual(d_empty["tasks"], [])

            buf_list = io.StringIO()
            with contextlib.redirect_stdout(buf_list):
                rc_list = marcus_cli.main(["tasks", "--json", "--status", "PARTIALLY_COMPLETED", "--base-dir", tmp])
            self.assertEqual(rc_list, 0)
            d_list = json.loads(buf_list.getvalue())
            self.assertTrue(len(d_list["tasks"]) >= 1)
            self.assertTrue(any(t["task_id"] == res["task_id"] for t in d_list["tasks"]))

    def test_06_security_permissions_and_secret_redaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_perms = os.path.join(tmp, "permissions.yaml")
            with open(bad_perms, "w", encoding="utf-8") as fh:
                fh.write("live_trading: true\nautonomous_order_execution: false\nmodify_risk_limits: false\n")
            sup = HermesSupervisor(base_dir=tmp, permissions_path=bad_perms)
            blocked = sup.submit_research_task("Should be blocked", execute=True)
            self.assertFalse(blocked["ok"])
            self.assertEqual(blocked["status"], "BLOCKED")

            # Secret redaction in checkpoint metadata
            cp = build_checkpoint("TSK-SEC", ["stage1"], "stage2", {}, [], metadata={"api_key": "sk-secret1234567890"})
            self.assertNotIn("sk-secret1234567890", json.dumps(cp))

            # Repo permissions.yaml remains locked
            perms = bus.load_permissions(os.path.join(ROOT, "agents", "hermes", "permissions.yaml"))
            self.assertFalse(perms["live_trading"])
            self.assertFalse(perms["autonomous_order_execution"])
            self.assertFalse(perms["modify_risk_limits"])
            self.assertTrue(perms["require_explicit_user_yes"])
            self.assertTrue(perms["require_sha256_risk_pass"])


if __name__ == "__main__":
    unittest.main()
