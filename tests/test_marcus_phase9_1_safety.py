import os
import sys
import tempfile
import unittest

from _load import ROOT

HERMES_DIR = os.path.join(ROOT, "agents", "hermes")
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import bus  # noqa: E402
import engine_registry  # noqa: E402
import hermes_supervisor  # noqa: E402


class TestPhase91Safety(unittest.TestCase):
    def test_permissions_yaml_immutable_invariants(self):
        perms = bus.load_permissions(os.path.join(HERMES_DIR, "permissions.yaml"))
        self.assertFalse(perms["live_trading"])
        self.assertFalse(perms["autonomous_order_execution"])
        self.assertFalse(perms["modify_risk_limits"])
        self.assertTrue(perms["require_explicit_user_yes"])
        self.assertTrue(perms["require_sha256_risk_pass"])

    def test_fail_closed_on_unsafe_permissions_and_broker_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_perms = os.path.join(tmp, "bad_perms.yaml")
            with open(bad_perms, "w", encoding="utf-8") as fh:
                fh.write("live_trading: true\nautonomous_order_execution: false\nmodify_risk_limits: false\n")
            sup = hermes_supervisor.HermesSupervisor(base_dir=tmp, permissions_path=bad_perms)
            ok, err = sup.check_permissions(["read_market_data"])
            self.assertFalse(ok)
            self.assertIn("Safety invariant", err)

        res = engine_registry.run_engine("trader-broker", ["approve", "--index", "1"])
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], "CONFIRMATION_REQUIRED")


if __name__ == "__main__":
    unittest.main()
