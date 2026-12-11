import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERMES_DIR = os.path.join(REPO_ROOT, "agents", "hermes")
TESTS_DIR = os.path.join(REPO_ROOT, "tests")
for p in (HERMES_DIR, TESTS_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import bus  # noqa: E402
import marcus  # noqa: E402
import nl_router  # noqa: E402
import session as session_mod  # noqa: E402
import test_marcus_intelligence as tmi  # noqa: E402


class TestMarcusShellPhase1(unittest.TestCase):
    def test_session_creation_persistence_and_restoration(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmi._seed_sample_workspace(tmp)
            s1, w1 = session_mod.load_or_create_session(base_dir=tmp, force_new=True)
            self.assertEqual(w1, [])
            self.assertTrue(s1["session_id"].startswith("MS-"))
            self.assertEqual(s1["mode"], "RESEARCH")
            session_mod.record_history(s1, "/status", route_type="slash", status="ok", base_dir=tmp)
            session_mod.close_session(s1, status="closed", base_dir=tmp)

            s2, w2 = session_mod.load_or_create_session(base_dir=tmp, resume=True)
            self.assertEqual(w2, [])
            self.assertEqual(s2["session_id"], s1["session_id"])
            self.assertEqual(len(s2["history"]), 1)
            self.assertEqual(s2["history"][0]["input"], "/status")

    def test_interrupted_session_and_task_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            s1 = session_mod.new_session(base_dir=tmp)
            # Simulate an active crash with an in-flight running task
            session_mod.record_task(s1, "tsk_inflight", "quant.signal SPY", status="running", base_dir=tmp)

            s2, warnings = session_mod.load_or_create_session(base_dir=tmp, resume=True)
            self.assertTrue(any("interrupted" in w.lower() for w in warnings))
            self.assertEqual(s2["tasks"][0]["status"], "interrupted")

    def test_corrupted_session_file_recovers_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            s1 = session_mod.new_session(base_dir=tmp)
            s_path = session_mod._session_file_path(s1["session_id"], base_dir=tmp)
            with open(s_path, "w", encoding="utf-8") as fh:
                fh.write("{corrupt json")
            s2, warnings = session_mod.load_or_create_session(base_dir=tmp, resume=True)
            self.assertTrue(any("corrupted" in w.lower() for w in warnings))
            self.assertNotEqual(s2["session_id"], s1["session_id"])

    def test_nl_router_supported_intents_and_execution_plans(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmi._seed_sample_workspace(tmp)
            perms_path = os.path.join(HERMES_DIR, "permissions.yaml")
            prompts = [
                ("Research momentum strategies for NIFTY.", "research_momentum"),
                ("Find the best-performing strategies.", "best_strategies"),
                ("Backtest the top three strategies.", "backtest_strategies"),
                ("Compare risk-adjusted returns.", "risk_adjusted_comparison"),
                ("Run Monte Carlo stress tests.", "monte_carlo_stress"),
                ("Show my trading performance.", "performance"),
                ("Show all paper trades.", "paper_trades"),
                ("Analyze my losing trades.", "analyze_losing_trades"),
                ("Check current portfolio risk.", "portfolio_risk"),
                ("Show what the agents are doing.", "agents_activity"),
            ]
            for prompt, expected_intent in prompts:
                plan = nl_router.analyze_intent(prompt, mode="RESEARCH", base_dir=tmp)
                self.assertTrue(plan["supported"], msg=prompt)
                self.assertEqual(plan["intent"], expected_intent)
                self.assertGreater(len(plan["plan_steps"]), 0)
                res = nl_router.execute_intent(plan, base_dir=tmp, permissions_path=perms_path)
                self.assertTrue(res["ok"], msg=prompt)

                if expected_intent == "analyze_losing_trades":
                    self.assertEqual(res["data"]["losing_trades_count"], 2)

    def test_unsupported_and_safety_blocked_requests(self):
        with tempfile.TemporaryDirectory() as tmp:
            perms_path = os.path.join(HERMES_DIR, "permissions.yaml")
            blocked = [
                "Place live order to buy 100 AAPL now",
                "Modify risk limit to 5000",
                "Show candlestick footprint dashboard",
                "Predict tomorrow lottery numbers",
            ]
            for prompt in blocked:
                plan = nl_router.analyze_intent(prompt, mode="RESEARCH", base_dir=tmp)
                self.assertFalse(plan["supported"], msg=prompt)
                res = nl_router.execute_intent(plan, base_dir=tmp, permissions_path=perms_path)
                self.assertFalse(res["ok"])
                self.assertIn("[UNSUPPORTED]", res["message"])

    def test_shell_slash_commands_mode_isolation_and_task_cancel(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmi._seed_sample_workspace(tmp)
            perms_path = os.path.join(HERMES_DIR, "permissions.yaml")
            sess, _ = session_mod.load_or_create_session(base_dir=tmp, force_new=True)

            # Mode switching: RESEARCH <-> PAPER ok, LIVE rejected
            r_paper = marcus.handle_shell_line("/mode PAPER", sess, base_dir=tmp, permissions_path=perms_path)
            self.assertIn("PAPER", r_paper["output"])
            r_live = marcus.handle_shell_line("/mode LIVE", sess, base_dir=tmp, permissions_path=perms_path)
            self.assertIn("Unsupported mode", r_live["output"])
            self.assertEqual(sess["mode"], "PAPER")

            # Existing CLI command inside shell
            r_rep = marcus.handle_shell_line("report --no-color", sess, base_dir=tmp, permissions_path=perms_path)
            self.assertIn("MARCUS CONSOLIDATED REPORT", r_rep["output"])

            # Enqueue pending task via NL research, list via /tasks, then cancel it cleanly via /tasks cancel
            r_nl = marcus.handle_shell_line("Research momentum strategies for NIFTY.", sess, base_dir=tmp, permissions_path=perms_path)
            tid = r_nl["payload"]["result"]["task_ref"]["task_id"]
            r_list = marcus.handle_shell_line("/tasks", sess, base_dir=tmp, permissions_path=perms_path)
            self.assertIn(tid, r_list["output"])
            r_can = marcus.handle_shell_line("/tasks cancel " + tid, sess, base_dir=tmp, permissions_path=perms_path)
            self.assertIn("Cancelled pending task", r_can["output"])

            health = session_mod.probe_system_health(base_dir=tmp, permissions_path=perms_path)
            self.assertTrue(health["policy_safe"])
            self.assertEqual(health["risk_engine"], "ACTIVE (SAFE)")
            self.assertEqual(health["execution"], "PAPER ONLY (LIVE LOCKED)")

            # /history and /session and /exit
            r_hist = marcus.handle_shell_line("/history", sess, base_dir=tmp, permissions_path=perms_path)
            self.assertIn("/mode PAPER", r_hist["output"])
            r_exit = marcus.handle_shell_line("/exit", sess, base_dir=tmp, permissions_path=perms_path)
            self.assertTrue(r_exit["exit_requested"])
            self.assertEqual(sess["status"], "closed")

    def test_missing_malformed_and_unsafe_permissions_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Missing permissions file -> fail closed warning
            h_missing = session_mod.probe_system_health(base_dir=tmp, permissions_path=os.path.join(tmp, "missing.yaml"))
            self.assertFalse(h_missing["policy_safe"])
            self.assertIn("MISSING", h_missing["risk_engine"])
            self.assertIn("FAIL CLOSED", h_missing["execution"])

            # 2. Malformed permissions file -> fail closed warning
            malformed = os.path.join(tmp, "malformed.yaml")
            with open(malformed, "w", encoding="utf-8") as fh:
                fh.write("invalid_content_without_keys\n")
            h_mal = session_mod.probe_system_health(base_dir=tmp, permissions_path=malformed)
            self.assertFalse(h_mal["policy_safe"])
            self.assertIn("MALFORMED", h_mal["risk_engine"])
            self.assertIn("FAIL CLOSED", h_mal["execution"])

            # 3. Unsafe permissions file -> fail closed warning
            unsafe = os.path.join(tmp, "unsafe.yaml")
            with open(unsafe, "w", encoding="utf-8") as fh:
                fh.write(
                    "live_trading: true\n"
                    "autonomous_order_execution: false\n"
                    "modify_risk_limits: false\n"
                    "require_explicit_user_yes: true\n"
                    "require_sha256_risk_pass: true\n"
                )
            h_uns = session_mod.probe_system_health(base_dir=tmp, permissions_path=unsafe)
            self.assertFalse(h_uns["policy_safe"])
            self.assertIn("UNSAFE", h_uns["risk_engine"])
            self.assertIn("FAIL CLOSED", h_uns["execution"])

    def test_shell_subprocess_json_and_permissions_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmi._seed_sample_workspace(tmp)
            perms_path = os.path.join(HERMES_DIR, "permissions.yaml")
            perms_before = bus.load_permissions(perms_path)
            self.assertFalse(perms_before["live_trading"])
            self.assertFalse(perms_before["autonomous_order_execution"])
            self.assertFalse(perms_before["modify_risk_limits"])
            self.assertTrue(perms_before["require_explicit_user_yes"])
            self.assertTrue(perms_before["require_sha256_risk_pass"])

            proc = subprocess.run(
                [sys.executable, os.path.join(HERMES_DIR, "marcus.py"), "shell", "--new-session", "--base-dir", tmp, "--json"],
                input="/status\nShow all paper trades.\n/exit\n",
                capture_output=True,
                text=True,
                check=True,
            )
            events = [json.loads(ln) for ln in proc.stdout.strip().splitlines() if ln.strip()]
            self.assertEqual(events[0]["event"], "session_start")
            self.assertEqual(events[1]["event"], "turn")
            self.assertEqual(events[2]["event"], "turn")
            self.assertEqual(events[2]["payload"]["result"]["intent"], "paper_trades")
            self.assertEqual(events[3]["payload"]["status"], "closed")

            perms_after = bus.load_permissions(perms_path)
            self.assertEqual(perms_before, perms_after)


if __name__ == "__main__":
    unittest.main()
