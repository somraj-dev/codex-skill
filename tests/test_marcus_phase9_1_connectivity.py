import os
import sys
import tempfile
import unittest
from unittest import mock

from _load import ROOT

HERMES_DIR = os.path.join(ROOT, "agents", "hermes")
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import hermes_supervisor  # noqa: E402
import integrations  # noqa: E402
import llm_runtime  # noqa: E402


class TestPhase91Connectivity(unittest.TestCase):
    def test_hermes_binary_and_truthful_auth_probe(self):
        exe = integrations.find_hermes_binary()
        self.assertTrue(exe is None or os.path.isfile(exe))
        st = integrations.probe_hermes_status(repo_root=ROOT)
        self.assertIn(st["state"], ("UNAUTHENTICATED", "AVAILABLE", "CONNECTED", "CONFIGURED", "NOT_CONFIGURED", "UNAVAILABLE"))
        # Must never claim connected=True if auth_configured is False
        if not st.get("auth_configured"):
            self.assertFalse(st["connected"])
            self.assertNotEqual(st["state"], "CONNECTED")

        # Verify distinct states via deterministic runner_fn without faking live connectivity
        class _Proc(object):
            def __init__(self, rc, out=""):
                self.returncode = rc
                self.stdout = out
                self.stderr = ""

        with mock.patch.object(integrations, "find_hermes_binary", return_value="hermes.exe"):
            with mock.patch.object(integrations, "_check_hermes_auth", return_value=(False, None)):
                st_unauth = integrations.probe_hermes_status(repo_root=ROOT, runner_fn=lambda cmd, **kw: _Proc(0, "Hermes v1.0"))
                self.assertEqual(st_unauth["state"], "UNAUTHENTICATED")
                self.assertFalse(st_unauth["connected"])

            with mock.patch.object(integrations, "_check_hermes_auth", return_value=(True, "env:OPENAI_API_KEY")):
                st_conn = integrations.probe_hermes_status(repo_root=ROOT, runner_fn=lambda cmd, **kw: _Proc(0, "OK"))
                self.assertEqual(st_conn["state"], "CONNECTED")
                self.assertTrue(st_conn["connected"])

            st_fail = integrations.probe_hermes_status(repo_root=ROOT, runner_fn=lambda cmd, **kw: _Proc(1, "boom"))
            self.assertEqual(st_fail["state"], "FAILED")
            self.assertFalse(st_fail["connected"])

    def test_codex_binary_and_llm_probe(self):
        st = integrations.probe_codex_status(repo_root=ROOT)
        self.assertIn("installed", st)
        llm_st = llm_runtime.probe_llm_providers(repo_root=ROOT)
        self.assertIn("connected", llm_st)
        self.assertIn("providers", llm_st)

    def test_hermes_supervisor_handoff_and_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            sup = hermes_supervisor.HermesSupervisor(base_dir=tmp)
            with mock.patch.object(llm_runtime, "_infer_via_codex", return_value={"ok": True, "provider": "codex (openai)", "model": "gpt-6-luna", "response": "OK", "is_external_llm": True}):
                res = sup.delegate_to_codex("ping")
                self.assertTrue(res["ok"])
                self.assertEqual(res["response"], "OK")
            self.assertTrue(os.path.isfile(sup.handoffs_path))
            sup.save_research_memory("k1", {"v": 42})
            self.assertEqual(sup.load_research_memory("k1")["value"]["v"], 42)


if __name__ == "__main__":
    unittest.main()
