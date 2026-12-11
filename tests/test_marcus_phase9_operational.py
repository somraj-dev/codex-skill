import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from _load import ROOT

HERMES_DIR = os.path.join(ROOT, "agents", "hermes")
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import engine_registry  # noqa: E402
import hermes_supervisor  # noqa: E402
import integrations  # noqa: E402
import llm_runtime  # noqa: E402
import marcus  # noqa: E402
import market_data  # noqa: E402
from cli import interactive_shell as ishell  # noqa: E402
from cli import phase7_handlers as p7_handlers  # noqa: E402
from cli import query_router  # noqa: E402
from cli import stage2_handlers as s2_handlers  # noqa: E402
from cli import stage3_handlers as s3_handlers  # noqa: E402
from skills.discovery import build_unified_skill_registry, validate_skill  # noqa: E402


class TestPhase9OfflineAndUnit(unittest.TestCase):
    def test_01_all_18_engines_registered_and_present(self):
        engines = engine_registry.list_engines(verify_cli=False)
        self.assertEqual(len(engines), 18)
        for e in engines:
            self.assertTrue(e["exists"], "Missing engine script: {0}".format(e["script"]))
            self.assertTrue(e["operations"])
            self.assertTrue(e["output_schema"])

    def test_02_all_34_skills_discovered_and_validated(self):
        reg = build_unified_skill_registry()
        skills = reg.list_skills()
        self.assertEqual(len(skills), 34)
        exec_cnt = 0
        for s in skills:
            v = validate_skill(s.skill_id, reg)
            self.assertTrue(v["ok"], "Skill validation failed for {0}: {1}".format(s.skill_id, v["issues"]))
            self.assertEqual(v["availability"], "EXECUTABLE")
            exec_cnt += 1
        self.assertEqual(exec_cnt, 34)

        data, txt = s2_handlers.handle_skills(["validate", "all"])
        self.assertEqual(data["total"], 34)
        self.assertEqual(data["valid"], 34)
        self.assertIn("SKILL ID", txt)

    def test_03_hermes_supervisor_permissions_and_async_bus_task(self):
        with tempfile.TemporaryDirectory() as tmp:
            sup = hermes_supervisor.HermesSupervisor(base_dir=tmp)
            hc = sup.health_check(runner_fn=lambda *a, **kw: mock.Mock(returncode=0, stdout="ok", stderr=""))
            self.assertTrue(hc["permissions_ok"])
            self.assertEqual(hc["total_agents"], 7)

            # Submit real async bus task (data.overview --help or paper.status)
            res = sup.submit_async_task("paper.status", args=["--base-dir", tmp])
            self.assertTrue(res["ok"])
            task_res = sup.wait_task(res["task_id"], timeout=15.0)
            self.assertIsNotNone(task_res)

            # Persistence of research memory & handoffs
            sup.save_research_memory("nse_stat_arb", {"cointegrated": False}, source_agent="quantitative_research_agent")
            loaded = sup.load_research_memory("nse_stat_arb")
            self.assertEqual(loaded["value"]["cointegrated"], False)
            self.assertTrue(os.path.isfile(sup.handoffs_path))

    def test_04_llm_runtime_codex_parser_and_no_fabrication(self):
        sample = (
            "OpenAI Codex v0.174.0\n"
            "model: gpt-6-luna\n"
            "provider: openai\n"
            "session id: abc-123\n"
            "user\nHello\n"
            "codex\nCODEX_OK\n"
            "tokens used\n100\n"
        )
        parsed = llm_runtime._parse_codex_exec_output(sample)
        self.assertEqual(parsed["answer"], "CODEX_OK")
        self.assertEqual(parsed["model"], "gpt-6-luna")
        self.assertEqual(parsed["session_id"], "abc-123")

        with mock.patch.object(llm_runtime, "probe_llm_providers", return_value={"connected": False, "setup_instructions": "set key"}):
            res = llm_runtime.infer("test")
            self.assertFalse(res["ok"])
            self.assertFalse(res["is_external_llm"])
            self.assertEqual(res["provider"], "LOCAL_DETERMINISTIC")

    def test_05_market_data_provenance_ttl_cache_and_disconnected_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = market_data.ProviderRegistry(base_dir=tmp, quote_ttl_seconds=60)
            fake_quote = {
                "ok": True,
                "provider": "yahoo_finance",
                "instrument": "RELIANCE.NS",
                "exchange": "NSI",
                "market": "nse",
                "currency": "INR",
                "price": 1300.5,
                "prev_close": 1290.0,
                "change": 10.5,
                "change_pct": 0.81,
                "timestamp": "2026-12-11T03:00:00Z",
                "retrieved_at": "2026-12-11T03:15:00Z",
                "data_status": "DELAYED",
                "freshness_seconds": 900.0,
                "market_open": True,
                "market_session_state": "NSE_REGULAR_OPEN",
            }
            with mock.patch.object(reg.providers["yahoo_finance"], "get_quote", return_value=fake_quote):
                q1 = reg.get_quote("RELIANCE", allow_cache=False)
                self.assertTrue(q1["ok"])
                self.assertEqual(q1["instrument"], "RELIANCE.NS")
                self.assertEqual(q1["data_status"], "DELAYED")

            # Explicit cache retrieval marks data_status=CACHED
            q_cached = reg.get_quote("RELIANCE", allow_cache=True)
            self.assertEqual(q_cached["data_status"], "CACHED")

            # When provider fails and allow_cache=False, never fabricate or silently substitute cache
            with mock.patch.object(reg.providers["yahoo_finance"], "get_quote", side_effect=RuntimeError("network down")):
                q_fail = reg.get_quote("RELIANCE", allow_cache=False)
                self.assertFalse(q_fail["ok"])
                self.assertEqual(q_fail["data_status"], "DISCONNECTED")

    def test_06_paper_buy_sell_lifecycle_and_ledger_reconciliation(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Without --yes, must require confirmation
            res0, txt0 = s3_handlers.handle_paper_cmd("/paper", base_dir=tmp, args=["buy", "RELIANCE", "10", "1300"])
            self.assertFalse(res0["ok"])
            self.assertEqual(res0["status"], "CONFIRMATION_REQUIRED")
            self.assertIn("CONFIRMATION REQUIRED", txt0)

            # With --yes, executes paper buy & updates cash + position + ledger
            res1, txt1 = s3_handlers.handle_paper_cmd("/paper", base_dir=tmp, args=["buy", "RELIANCE", "10", "1300", "--yes"])
            self.assertTrue(res1["ok"])
            self.assertEqual(res1["portfolio"]["cash"], 87000.0)
            self.assertEqual(len(res1["portfolio"]["positions"]), 1)

            # Paper sell partial with profit
            res2, txt2 = s3_handlers.handle_paper_cmd("/paper", base_dir=tmp, args=["sell", "RELIANCE", "4", "1350", "--yes"])
            self.assertTrue(res2["ok"])
            self.assertEqual(res2["fill"]["realized_pnl"], 200.0)
            self.assertEqual(res2["portfolio"]["cash"], 92400.0)
            self.assertEqual(res2["portfolio"]["positions"][0]["shares"], 6.0)

            # Reconcile
            rec, _ = s3_handlers.handle_paper_cmd("/reconcile", base_dir=tmp)
            self.assertEqual(rec["fills"], 2)
            self.assertEqual(rec["positions"], 1)
            self.assertEqual(rec["status"], "RECONCILED")

    def test_07_terminal_header_and_safety_invariants(self):
        with tempfile.TemporaryDirectory() as tmp:
            hdr = ishell.render_terminal_header(
                {"session_id": "MS-P9", "status": "ACTIVE", "mode": "RESEARCH"},
                {"policy_safe": True},
                base_dir=tmp,
                probe_models=False,
            )
            self.assertIn("QUANTITATIVE TRADING INTELLIGENCE", hdr)
            self.assertIn("LIVE EXECUTION", hdr)
            self.assertIn("LOCKED (live_trading: false)", hdr)
            self.assertIn("18/18 VERIFIED", hdr)
            self.assertIn("34/34 EXECUTABLE", hdr)

    def test_08_nl_routing_and_engines_command(self):
        res_nl = query_router.route_query("Good morning Marcus", mode="EXECUTION")
        self.assertTrue(res_nl["ok"])
        data, txt = p7_handlers.handle_phase7_command("/engines", ["list"], {"session_id": "S1"})
        self.assertEqual(data["total"], 18)
        self.assertIn("trader-backtest", txt)

    def test_09_windows_powershell_startup_help(self):
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "agents", "hermes", "marcus.py"), "--help"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("Marcus", proc.stdout)


if __name__ == "__main__":
    unittest.main()
