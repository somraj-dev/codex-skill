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


if __name__ == "__main__":
    unittest.main()
