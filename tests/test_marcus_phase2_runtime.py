import json
import os
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock

from _load import ROOT, load

bus = load("agents/hermes", "bus")
integrations = load("agents/hermes", "integrations")
memory = load("agents/hermes", "memory")
registry = load("agents/hermes", "registry")
runtime = load("agents/hermes", "runtime")
marcus = load("agents/hermes", "marcus")
session_mod = load("agents/hermes", "session")

PERMS = os.path.join(ROOT, "agents", "hermes", "permissions.yaml")


def _write_yahoo_fixture(path, symbol, closes):
    t0 = int(datetime(2026, 9, 1, 15, 0, tzinfo=timezone.utc).timestamp())
    ts = [t0 + i * 86400 for i in range(len(closes))]
    opens = [closes[0]] + closes[:-1]
    highs = [max(o, c) * 1.005 for o, c in zip(opens, closes)]
    lows = [min(o, c) * 0.995 for o, c in zip(opens, closes)]
    doc = {
        "chart": {
            "result": [{
                "meta": {"symbol": symbol},
                "timestamp": ts,
                "indicators": {"quote": [{"open": opens, "high": highs, "low": lows, "close": closes, "volume": [100000] * len(closes)}]},
            }],
            "error": None,
        }
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def _seed_config_and_prices(tmp, prices_map):
    with open(os.path.join(ROOT, "trader-budget", "config.example.json"), encoding="utf-8") as fh:
        cfg = json.load(fh)
    cfg_p = os.path.join(tmp, "config.json")
    with open(cfg_p, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh)
    px_p = os.path.join(tmp, "prices.json")
    with open(px_p, "w", encoding="utf-8") as fh:
        json.dump({"as_of": "2026-10-19T14:05:00Z", "prices": prices_map}, fh)
    return cfg_p, px_p


class TestMarcusPhase2Runtime(unittest.TestCase):
    def test_capability_registry_discovery_and_fail_closed_policy(self):
        agents = registry.list_agents(repo_root=ROOT, permissions_path=PERMS)
        self.assertEqual(len(agents), 7)
        ids = {a["agent_id"] for a in agents}
        self.assertEqual(ids, {
            "supervisor_agent", "research_agent", "strategy_agent",
            "validation_agent", "risk_agent", "execution_monitoring_agent",
            "performance_audit_agent",
        })
        for a in agents:
            self.assertEqual(a["availability"], "AVAILABLE")
            self.assertEqual(a["missing_engines"], [])

        caps = registry.discover_capabilities("independent_risk_review", repo_root=ROOT, permissions_path=PERMS)
        self.assertEqual([c["agent_id"] for c in caps], ["risk_agent"])

        with tempfile.TemporaryDirectory() as tmp:
            bad_perms = os.path.join(tmp, "permissions.yaml")
            with open(bad_perms, "w", encoding="utf-8") as fh:
                fh.write("live_trading: true\nautonomous_order_execution: false\nmodify_risk_limits: false\nrequire_explicit_user_yes: true\nrequire_sha256_risk_pass: true\n")
            locked = registry.list_agents(repo_root=ROOT, permissions_path=bad_perms)
            self.assertTrue(all(a["availability"] == "LOCKED" for a in locked))

        res = registry.build_agent_result("tsk_1", "MS-1", "research_agent", "COMPLETED", "ok", findings=[{"a": 1}])
        ok, errs = registry.validate_agent_result(res)
        self.assertTrue(ok, errs)

    def test_task_dependencies_cycle_detection_blocked_propagation_and_stale_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            qpath = os.path.join(tmp, "tasks.json")
            t1, _ = bus.enqueue_task(qpath, "agent.research", assigned_to="research_agent", permissions_path=PERMS)
            t2, _ = bus.enqueue_task(qpath, "agent.strategy", assigned_to="strategy_agent", dependency_ids=[t1["task_id"]], permissions_path=PERMS)
            t3, _ = bus.enqueue_task(qpath, "agent.validation", assigned_to="validation_agent", dependency_ids=[t2["task_id"]], permissions_path=PERMS)

            # Cannot claim t2 or t3 before t1 completes
            self.assertIsNone(bus.claim_next_task(qpath, worker_id="strategy_agent", match_assignee=True))
            claimed1 = bus.claim_next_task(qpath, worker_id="research_agent", match_assignee=True)
            self.assertEqual(claimed1["task_id"], t1["task_id"])

            # Invalid transition check: completed -> running must fail
            bus.complete_task(qpath, t1["task_id"], "succeeded", 0)
            with self.assertRaises(ValueError):
                bus.validate_transition("succeeded", "running")

            # Now t2 can be claimed; if t2 fails, t3 becomes BLOCKED
            claimed2 = bus.claim_next_task(qpath, worker_id="strategy_agent", match_assignee=True)
            self.assertEqual(claimed2["task_id"], t2["task_id"])
            bus.complete_task(qpath, t2["task_id"], "failed", 1, stderr_tail="boom")
            doc = bus._read_queue(qpath)
            t3_after = [t for t in doc["tasks"] if t["task_id"] == t3["task_id"]][0]
            self.assertEqual(t3_after["status"], "blocked")

            # Circular dependency detection
            self.assertTrue(bus._has_dependency_cycle(doc["tasks"], "tsk_loop", ["tsk_loop"]))
            # Multi-hop cycle A -> B -> A
            sim_tasks = [
                {"task_id": "tsk_a", "dependency_ids": ["tsk_b"]},
            ]
            self.assertTrue(bus._has_dependency_cycle(sim_tasks, "tsk_b", ["tsk_a"]))

            # Stale running task recovery
            t4, _ = bus.enqueue_task(qpath, "agent.monitor", assigned_to="execution_monitoring_agent", timeout_seconds=1, permissions_path=PERMS)
            bus.claim_next_task(qpath, worker_id="execution_monitoring_agent", match_assignee=True)
            with bus.FileLock(qpath):
                d = bus._read_queue(qpath)
                for t in d["tasks"]:
                    if t["task_id"] == t4["task_id"]:
                        t["started_at"] = "2020-01-01T00:00:00Z"
                bus._write_queue(qpath, d)
            rec = bus.recover_stale_tasks(qpath, default_stale_seconds=5.0)
            self.assertIn(t4["task_id"], rec)

    def test_external_integrations_truthful_states_and_timeouts(self):
        class _Proc(object):
            def __init__(self, rc, stdout="", stderr=""):
                self.returncode = rc
                self.stdout = stdout
                self.stderr = stderr

        # Configured but binary missing -> CONFIGURED (never CONNECTED)
        with mock.patch("shutil.which", return_value=None):
            st = integrations.probe_codex_status(repo_root=ROOT)
            self.assertEqual(st["state"], "CONFIGURED")
            self.assertFalse(st["connected"])

        # Binary present and --version succeeds -> CONNECTED / BUSY
        with mock.patch("shutil.which", return_value="codex.exe"):
            st_conn = integrations.probe_codex_status(repo_root=ROOT, runner_fn=lambda *a, **kw: _Proc(0, "codex 1.2.3"))
            self.assertEqual(st_conn["state"], "CONNECTED")
            self.assertTrue(st_conn["connected"])

            st_busy = integrations.probe_codex_status(repo_root=ROOT, runner_fn=lambda *a, **kw: _Proc(0, "codex 1.2.3"), active_tasks=2)
            self.assertEqual(st_busy["state"], "BUSY")

            # Process failure -> FAILED
            st_fail = integrations.probe_codex_status(repo_root=ROOT, runner_fn=lambda *a, **kw: _Proc(1, "", "err"))
            self.assertEqual(st_fail["state"], "FAILED")
            self.assertFalse(st_fail["connected"])

            # Timeout -> FAILED
            def _timeout(*a, **kw):
                raise subprocess.TimeoutExpired(cmd="codex", timeout=5)
            st_to = integrations.probe_codex_status(repo_root=ROOT, runner_fn=_timeout)
            self.assertEqual(st_to["state"], "FAILED")
            self.assertIn("Timed out", st_to["error"])

        # Hermes unavailable when binary missing
        with mock.patch.object(integrations, "find_hermes_binary", return_value=None):
            hst = integrations.probe_hermes_status(repo_root=ROOT)
            self.assertEqual(hst["state"], "CONFIGURED")
            self.assertFalse(hst["connected"])

            sub = integrations.submit_external_task("hermes", ["run"], audit_path=None)
            self.assertFalse(sub["ok"])
            self.assertEqual(sub["state"], "CONFIGURED")

    def test_persistent_memory_versioning_corruption_archival_and_secret_exclusion(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Secret exclusion
            res = memory.save_memory_record(
                "research",
                {
                    "strategy_name": "momentum_breakout",
                    "api_key": "SUPER_SECRET_KEY",
                    "note": "token sk-1234567890abcdef1234567890",
                },
                base_dir=tmp,
                dedupe_key="k1",
            )
            self.assertTrue(res["created"])
            loaded = memory.load_memory_category("research", base_dir=tmp)
            rec = loaded["records"][0]
            self.assertEqual(rec["api_key"], "[REDACTED_SECRET]")
            self.assertNotIn("sk-1234567890", rec["note"])

            # Duplicate prevention
            dup = memory.save_memory_record("research", {"strategy_name": "dup"}, base_dir=tmp, dedupe_key="k1")
            self.assertFalse(dup["created"])

            # Search
            srch = memory.search_memory(query="momentum_breakout", base_dir=tmp)
            self.assertEqual(srch["count"], 1)

            # Bounded retention & archival
            for i in range(5):
                memory.save_memory_record("experiments", {"experiment_id": "EXP-{0}".format(i)}, base_dir=tmp, max_records=3)
            exp_loaded = memory.load_memory_category("experiments", base_dir=tmp)
            self.assertEqual(len(exp_loaded["records"]), 3)
            arch_dir = os.path.join(tmp, "state", "memory", "archive")
            self.assertTrue(os.path.isdir(arch_dir))
            self.assertGreaterEqual(len(os.listdir(arch_dir)), 1)

            # Corruption recovery
            r_path = memory._category_path("research", base_dir=tmp)
            with open(r_path, "w", encoding="utf-8") as fh:
                fh.write("{broken json")
            rec_loaded = memory.load_memory_category("research", base_dir=tmp)
            self.assertIsNotNone(rec_loaded["warning"])
            self.assertEqual(rec_loaded["records"], [])

    def test_end_to_end_objective_workflow_lineage_and_safety_gates(self):
        with tempfile.TemporaryDirectory() as tmp:
            fix_dir = os.path.join(tmp, "fixtures")
            os.makedirs(fix_dir, exist_ok=True)
            aapl_closes = [100 - (i * 0.2) for i in range(15)] + [97 + (i * 1.5) for i in range(25)]
            bad_closes = [200 - (i * 1.2) for i in range(40)]
            _write_yahoo_fixture(os.path.join(fix_dir, "AAPL_1d.json"), "AAPL", aapl_closes)
            _write_yahoo_fixture(os.path.join(fix_dir, "BAD_1d.json"), "BAD", bad_closes)
            cfg_p, px_p = _seed_config_and_prices(tmp, {"AAPL": aapl_closes[-1], "BAD": bad_closes[-1]})

            # 1. Passing workflow in PAPER mode executes paper_sim and builds full lineage
            wf_ok = runtime.execute_objective_workflow(
                "Research AAPL momentum, validate, check risk, and paper trade",
                symbols=["AAPL"], market="us", mode="PAPER",
                offline_path=fix_dir, session_id="MS-TEST1", base_dir=tmp,
                permissions_path=PERMS, now_et_str="2026-10-19 10:15", min_sharpe=-1.0,
            )
            self.assertTrue(wf_ok["ok"])
            self.assertEqual(wf_ok["status"], "COMPLETED")
            str_id = wf_ok["strategy_id"]
            lin = memory.trace_lineage(str_id, base_dir=tmp)
            self.assertTrue(lin["found"])
            types = [n["artifact_type"] for n in lin["chain"]]
            self.assertEqual(types, ["objective", "hypothesis", "strategy", "experiment", "validation", "risk", "paper_execution", "performance"])

            # 1b. Restart recovery: interrupt monitoring & performance, then resume without duplicating paper fill
            q_path = os.path.join(tmp, "state", "tasks.json")
            with bus.FileLock(q_path):
                qd = bus._read_queue(q_path)
                for t in qd["tasks"]:
                    if t["objective_id"] == wf_ok["objective_id"] and t["task_type"] in ("agent.monitor", "agent.performance"):
                        t["status"] = "running"
                bus._write_queue(q_path, qd)
            resumed = runtime.resume_objective_workflow(wf_ok["objective_id"], base_dir=tmp, permissions_path=PERMS)
            self.assertTrue(resumed["ok"])
            self.assertEqual(len(resumed["skipped_tasks"]), 5)
            self.assertEqual(len(resumed["resumed_tasks"]), 2)
            ledger_doc = json.load(open(os.path.join(tmp, "state", "paper_sim_ledger.json"), encoding="utf-8"))
            self.assertEqual(len(ledger_doc["fills"]), 1)

            # 1c. Risk Agent returns INSUFFICIENT_EVIDENCE when required inputs are missing
            _, _, r_ins, _ = runtime.run_risk_agent(
                "tsk_ins", "MS-TEST1", {"symbol": "AAPL", "proposed_strategy": "sma_cross"},
                str_id, "VAL-0001", True, config_path=cfg_p, prices_path=px_p, permissions_path=PERMS, base_dir=tmp
            )
            self.assertEqual(r_ins, "INSUFFICIENT_EVIDENCE")

            # 2. Failing validation stops downstream & marks paper task BLOCKED
            wf_bad = runtime.execute_objective_workflow(
                "Research BAD stock",
                symbols=["BAD"], market="us", mode="PAPER",
                offline_path=fix_dir, session_id="MS-TEST2", base_dir=tmp,
                permissions_path=PERMS, now_et_str="2026-10-19 10:15", min_sharpe=0.5,
            )
            self.assertFalse(wf_bad["ok"])
            self.assertEqual(wf_bad["status"], "VALIDATION_FAILED")
            blocked_tasks = [t for t in wf_bad["tasks"] if t["status"] == "blocked"]
            self.assertGreaterEqual(len(blocked_tasks), 2)

            # 3. CLI & Shell Phase 2 commands
            sess, _ = session_mod.load_or_create_session(base_dir=tmp, force_new=True)
            for cmd in (
                "/agents status",
                "/agents capabilities",
                "/tasks",
                "/memory strategies",
                "/objectives",
                "/lineage " + str_id,
                "/audit",
            ):
                out = marcus.handle_shell_line(cmd, sess, base_dir=tmp, permissions_path=PERMS)
                self.assertFalse(out["exit_requested"])
                self.assertTrue(len(out["output"]) > 0, cmd)

            # CLI subcommands
            for argv in (
                ["agents", "--status", "--base-dir", tmp, "--json"],
                ["tasks", "--base-dir", tmp, "--json"],
                ["memory", "--strategies", "--base-dir", tmp, "--json"],
                ["objective", "--status", "--base-dir", tmp, "--json"],
                ["lineage", str_id, "--base-dir", tmp, "--json"],
                ["audit", "--base-dir", tmp, "--json"],
                ["system", "--agents", "--base-dir", tmp, "--json"],
            ):
                rc = marcus.main(argv)
                self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
