import json
import os
import tempfile
import threading
import unittest

from _load import ROOT, load

bus = load("agents/hermes", "bus")
runner = load("agents/hermes", "runner")
PERMS = os.path.join(ROOT, "agents", "hermes", "permissions.yaml")
FIXTURES = os.path.join(ROOT, "tests", "fixtures", "trader-data")


class TestMarcusBus(unittest.TestCase):
    def test_policy_blocks_broker_and_unsafe_permissions(self):
        perms = bus.load_permissions(PERMS)
        self.assertFalse(perms["live_trading"])
        self.assertFalse(perms["autonomous_order_execution"])
        self.assertTrue(bus.validate_task_policy("data.overview", perms))

        for bad in ("broker.place_order", "live.execute", "order.execute", "config.modify_risk", "unknown.task"):
            with self.assertRaises(bus.PolicyViolationError):
                bus.validate_task_policy(bad, perms)

        unsafe = dict(perms, autonomous_order_execution=True)
        with self.assertRaises(bus.PolicyViolationError):
            bus.validate_task_policy("data.overview", unsafe)

    def test_file_lock_timeout_and_concurrent_enqueue(self):
        with tempfile.TemporaryDirectory() as tmp:
            qpath = os.path.join(tmp, "tasks.json")
            with bus.FileLock(qpath, timeout=0.5):
                with self.assertRaises(bus.LockTimeoutError):
                    with bus.FileLock(qpath, timeout=0.15, poll_interval=0.03):
                        pass

            # Concurrent threads enqueuing 12 tasks must not lose any
            errors = []

            def worker(idx):
                try:
                    bus.enqueue_task(
                        qpath, "data.overview", args=["--market", "us"],
                        idempotency_key="k-{0}".format(idx), permissions_path=PERMS
                    )
                except Exception as exc:
                    errors.append(exc)

            threads = [threading.Thread(target=worker, args=(i,)) for i in range(12)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(errors, [])

            with open(qpath, encoding="utf-8") as fh:
                doc = json.load(fh)
            self.assertEqual(len(doc["tasks"]), 12)

            # Duplicate idempotency key must not create a 13th task
            _, created = bus.enqueue_task(
                qpath, "data.overview", idempotency_key="k-0", permissions_path=PERMS
            )
            self.assertFalse(created)

    def test_runner_e2e_offline_task_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            qpath = os.path.join(tmp, "tasks.json")
            self.assertEqual(runner.main(["validate-policy", "--permissions", PERMS]), 0)
            self.assertEqual(runner.main([
                "enqueue", "data.overview",
                "--args", "--market us --symbols AAPL --offline " + FIXTURES.replace("\\", "/"),
                "--idempotency-key", "ov-1",
                "--queue", qpath, "--permissions", PERMS
            ]), 0)
            self.assertEqual(runner.main([
                "run-next", "--queue", qpath, "--permissions", PERMS
            ]), 0)
            self.assertEqual(runner.main([
                "status", "--queue", qpath
            ]), 0)

            with open(qpath, encoding="utf-8") as fh:
                doc = json.load(fh)
            self.assertEqual(doc["tasks"][0]["status"], "succeeded")
            self.assertEqual(doc["tasks"][0]["exit_code"], 0)

    def test_priority_assignment_retry_cancel_reject_and_reconcile(self):
        bridge = load("agents/hermes", "hermes_bridge")
        with tempfile.TemporaryDirectory() as tmp:
            qpath = os.path.join(tmp, "tasks.json")
            # Enqueue low-priority (8) then high-priority (1)
            t_low, _ = bus.enqueue_task(qpath, "data.overview", priority=8, permissions_path=PERMS)
            t_high, _ = bridge.submit_research_task("quant.pairs", ["AAPL", "MSFT"], queue_path=qpath, permissions_path=PERMS, priority=1)
            self.assertEqual(t_high["assigned_to"], "codex")
            self.assertEqual(t_high["status"], "assigned")

            # Highest priority must be claimed first
            claimed = bus.claim_next_task(qpath, worker_id="codex")
            self.assertEqual(claimed["task_id"], t_high["task_id"])

            # Retry once, then fail on second error
            r1 = bus.retry_or_fail_task(qpath, t_high["task_id"], 1, stderr_tail="transient")
            self.assertEqual(r1["status"], "pending")
            self.assertEqual(r1["retry_count"], 1)
            r2 = bus.retry_or_fail_task(qpath, t_high["task_id"], 1, stderr_tail="fatal")
            self.assertEqual(r2["status"], "failed")

            # Cancel & reject
            bus.cancel_task(qpath, t_low["task_id"], reason="user_cancel")
            t_rej, _ = bus.enqueue_task(qpath, "regime.overview", permissions_path=PERMS)
            bus.reject_task(qpath, t_rej["task_id"], reason="policy")

            rec = bus.reconcile_queue(qpath)
            self.assertEqual(rec["total"], 3)
            self.assertEqual(rec["by_status"]["failed"], 1)
            self.assertEqual(rec["by_status"]["cancelled"], 1)
            self.assertEqual(rec["by_status"]["rejected"], 1)


if __name__ == "__main__":
    unittest.main()
