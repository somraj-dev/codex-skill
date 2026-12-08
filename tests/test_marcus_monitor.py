import json
import os
import tempfile
import unittest

from _load import ROOT, load

bus = load("agents/hermes", "bus")
monitor = load("agents/hermes", "monitor_loop")
PERMS = os.path.join(ROOT, "agents", "hermes", "permissions.yaml")
DEFAULT_SCHED = os.path.join(ROOT, "agents", "hermes", "schedules", "default_paper_schedule.json")


class TestMarcusMonitor(unittest.TestCase):
    def test_default_schedule_is_policy_valid_and_blocks_broker(self):
        doc = monitor.load_schedule(DEFAULT_SCHED, permissions_path=PERMS)
        self.assertEqual(doc["mode"], "PAPER_AND_RESEARCH_ONLY")
        self.assertGreaterEqual(len(doc["tasks"]), 3)

        with tempfile.TemporaryDirectory() as tmp:
            bad_sched = os.path.join(tmp, "bad.json")
            with open(bad_sched, "w", encoding="utf-8") as fh:
                json.dump({"tasks": [{"name": "bad", "task_type": "broker.place_order", "enabled": True}]}, fh)
            with self.assertRaises(monitor.bus.PolicyViolationError):
                monitor.load_schedule(bad_sched, permissions_path=PERMS)

    def test_monitor_cycle_interval_gating_and_telemetry(self):
        with tempfile.TemporaryDirectory() as tmp:
            sched_p = os.path.join(tmp, "sched.json")
            q_p = os.path.join(tmp, "tasks.json")
            tel_p = os.path.join(tmp, "telemetry.jsonl")
            pf_p = os.path.join(tmp, "paper_pf.json")
            ld_p = os.path.join(tmp, "paper_ld.json")

            with open(sched_p, "w", encoding="utf-8") as fh:
                json.dump({
                    "tasks": [{
                        "name": "paper_status",
                        "task_type": "paper.status",
                        "args": ["--portfolio", pf_p.replace("\\", "/"), "--ledger", ld_p.replace("\\", "/")],
                        "every_seconds": 60,
                        "enabled": True,
                    }]
                }, fh)

            last_runs = {}
            ev1 = monitor.run_cycle(
                schedule_path=sched_p, queue_path=q_p, permissions_path=PERMS,
                telemetry_path=tel_p, portfolio_path=pf_p, last_run_map=last_runs, now_mono=100.0
            )
            self.assertEqual(ev1["tasks_executed"], 1)
            self.assertEqual(ev1["succeeded"], 1)
            self.assertEqual(ev1["failed"], 0)

            # Second cycle 10s later -> task not due yet (0 tasks executed)
            ev2 = monitor.run_cycle(
                schedule_path=sched_p, queue_path=q_p, permissions_path=PERMS,
                telemetry_path=tel_p, portfolio_path=pf_p, last_run_map=last_runs, now_mono=110.0
            )
            self.assertEqual(ev2["tasks_executed"], 0)

            summary = monitor.summarize_telemetry(tel_p)
            self.assertEqual(summary["cycles"], 2)
            self.assertEqual(summary["total_tasks"], 1)
            self.assertEqual(summary["succeeded"], 1)
            self.assertEqual(monitor.main(["summary", "--telemetry", tel_p]), 0)


if __name__ == "__main__":
    unittest.main()
