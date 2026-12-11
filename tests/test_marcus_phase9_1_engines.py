import os
import sys
import unittest

from _load import ROOT

HERMES_DIR = os.path.join(ROOT, "agents", "hermes")
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import engine_registry  # noqa: E402


class TestPhase91Engines(unittest.TestCase):
    def test_all_18_engines_cli_verified(self):
        engines = engine_registry.list_engines(repo_root=ROOT, verify_cli=True)
        self.assertEqual(len(engines), 18)
        for e in engines:
            self.assertEqual(e["execution_status"], "VERIFIED", "Engine failed CLI verify: {0}".format(e["engine_name"]))
            self.assertTrue(e["cli_verified"])


if __name__ == "__main__":
    unittest.main()
