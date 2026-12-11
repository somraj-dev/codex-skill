import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERMES_DIR = os.path.join(ROOT, "agents", "hermes")
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import marcus
import session as session_mod
from cli import stage2_handlers
from cli.command_registry import build_default_registry
from skills.builtins import build_default_skill_registry
from skills.registry import SkillRegistry, SkillSpec


class TestMarcusPhase6AStage2(unittest.TestCase):
    def test_01_empty_registry_duplicates_invalid_ids_and_missing_handlers(self):
        empty = SkillRegistry(repo_root=ROOT)
        self.assertEqual(empty.list_skills(), [])
        data, txt = stage2_handlers.handle_skills(["list"], skill_reg=empty)
        self.assertEqual(data["skills"], [])
        self.assertIn("No skills registered", txt)

        # Invalid identifier
        with self.assertRaises(ValueError):
            SkillSpec("BAD_SKILL_ID", "Bad", "Invalid uppercase/underscore")

        # Missing handler -> effective_availability is UNAVAILABLE even if declared EXECUTABLE
        no_handler = SkillSpec("no-handler-skill", "No Handler", "Missing callable", availability="EXECUTABLE", handler=None)
        empty.register(no_handler)
        self.assertEqual(no_handler.effective_availability(ROOT), "UNAVAILABLE")
        res = empty.run("no-handler-skill", permissions_dict={"permissions": {"read_market_data": True}})
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], "UNAVAILABLE")

        # Duplicate registration rejected
        with self.assertRaises(ValueError):
            empty.register(SkillSpec("no-handler-skill", "Dup", "Dup"))

        # Missing dependency file -> UNAVAILABLE
        bad_dep = SkillSpec(
            "bad-dep-skill", "Bad Dep", "Missing file",
            dependencies=["nonexistent/engine.py"],
            handler=lambda x: x,
        )
        empty.register(bad_dep)
        self.assertEqual(bad_dep.effective_availability(ROOT), "UNAVAILABLE")

    def test_02_builtin_skills_permissions_and_untrusted_blocking(self):
        reg = build_default_skill_registry(repo_root=ROOT)
        self.assertEqual(len(reg.list_skills()), 16)
        self.assertEqual(reg.get("statistical-arbitrage").effective_availability(ROOT), "EXECUTABLE")
        self.assertEqual(reg.get("market-regime-analysis").effective_availability(ROOT), "EXECUTABLE")

        # Missing permission
        res_perm = reg.run(
            "portfolio-risk-analysis",
            inputs={"weights": {"AAPL": 0.6, "MSFT": 0.4}},
            permissions_dict={"permissions": {"run_quant_research": False}},
        )
        self.assertFalse(res_perm["ok"])
        self.assertEqual(res_perm["status"], "PERMISSION_DENIED")

        # Safety invariant violation rejected
        res_unsafe = reg.run(
            "portfolio-risk-analysis",
            inputs={"weights": {"AAPL": 0.6, "MSFT": 0.4}},
            permissions_dict={"permissions": {"run_quant_research": True, "live_trading": True}},
        )
        self.assertFalse(res_unsafe["ok"])
        self.assertEqual(res_unsafe["status"], "PERMISSION_DENIED")

        # Untrusted third-party skill blocked
        reg.register(
            SkillSpec(
                "third-party-alpha", "Third Party", "Untrusted",
                trust_level="UNTRUSTED_THIRD_PARTY", handler=lambda x: {"ok": True},
            )
        )
        res_untrusted = reg.run("third-party-alpha", permissions_dict={"permissions": {}})
        self.assertFalse(res_untrusted["ok"])
        self.assertEqual(res_untrusted["status"], "UNTRUSTED")

    def test_03_real_skill_execution_via_existing_engines(self):
        reg = build_default_skill_registry(repo_root=ROOT)
        perms = stage2_handlers._load_permissions_safe(os.path.join(HERMES_DIR, "permissions.yaml"))
        self.assertIsNotNone(perms)

        res_risk = reg.run(
            "portfolio-risk-analysis",
            inputs={"weights": {"AAPL": 0.6, "MSFT": 0.4}},
            permissions_dict=perms,
        )
        self.assertTrue(res_risk["ok"], res_risk)
        self.assertEqual(res_risk["output"]["concentration"]["hhi"], 0.52)

        res_boot = reg.run(
            "monte-carlo-validation",
            inputs={"series": [10.0, -5.0, 12.0, 8.0, -3.0, 15.0, 7.0, -2.0, 9.0, -4.0, 11.0, 6.0, -1.0, 14.0, 5.0, 3.0, -2.0, 8.0, 4.0, -1.0, 6.0, 2.0, -3.0, 7.0, 5.0], "block_length": 3, "n_boot": 50},
            permissions_dict=perms,
        )
        self.assertTrue(res_boot["ok"], res_boot)
        self.assertEqual(res_boot["output"]["status"], "OK")

    def test_04_marcus_shell_skills_and_agents_handlers(self):
        cmd_reg = build_default_registry()
        self.assertEqual(cmd_reg.resolve("/skills").availability, "AVAILABLE")
        self.assertEqual(cmd_reg.resolve("/agents").availability, "AVAILABLE")

        with tempfile.TemporaryDirectory() as tmp:
            sess = session_mod.new_session(base_dir=tmp, mode="RESEARCH")
            perms_path = os.path.join(HERMES_DIR, "permissions.yaml")

            r_list = marcus.handle_shell_line("/skills list", sess, base_dir=tmp, permissions_path=perms_path)
            self.assertIn("market-regime-analysis", r_list["output"])
            self.assertIn("EXECUTABLE", r_list["output"])
            self.assertIn("statistical-arbitrage", r_list["output"])

            r_search = marcus.handle_shell_line("/skills search drawdown", sess, base_dir=tmp, permissions_path=perms_path)
            self.assertIn("drawdown-analysis", r_search["output"])

            r_info = marcus.handle_shell_line("/skills info portfolio-risk-analysis", sess, base_dir=tmp, permissions_path=perms_path)
            self.assertIn("EXECUTABLE", r_info["output"])

            in_json = os.path.join(tmp, "risk_in.json")
            with open(in_json, "w", encoding="utf-8") as fh:
                json.dump({"weights": {"AAPL": 0.5, "MSFT": 0.5}}, fh)
            r_run = marcus.handle_shell_line("/skills run portfolio-risk-analysis --input " + in_json.replace("\\", "/"), sess, base_dir=tmp, permissions_path=perms_path)
            self.assertTrue(r_run["payload"]["ok"], r_run)

            # /agents unified handler
            a_list = marcus.handle_shell_line("/agents list", sess, base_dir=tmp, permissions_path=perms_path)
            self.assertIn("research_agent", a_list["output"])
            a_info = marcus.handle_shell_line("/agents info risk_agent", sess, base_dir=tmp, permissions_path=perms_path)
            self.assertIn("AVAILABLE", a_info["output"])
            a_run = marcus.handle_shell_line("/agents run risk_agent", sess, base_dir=tmp, permissions_path=perms_path)
            self.assertEqual(a_run["payload"]["status"], "REQUIRES_OBJECTIVE")

    def test_05_hermes_independence_subprocess(self):
        code = (
            "import sys; sys.path.insert(0, r'{0}'); "
            "from skills.builtins import build_default_skill_registry; "
            "from cli import stage2_handlers; "
            "reg = build_default_skill_registry(); "
            "assert len(reg.list_skills()) == 16; "
            "assert 'hermes_bridge' not in sys.modules"
        ).format(HERMES_DIR)
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
