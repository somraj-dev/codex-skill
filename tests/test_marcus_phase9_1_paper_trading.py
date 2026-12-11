import os
import sys
import tempfile
import unittest

from _load import ROOT

HERMES_DIR = os.path.join(ROOT, "agents", "hermes")
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

from cli import stage3_handlers as s3_handlers  # noqa: E402


class TestPhase91PaperTrading(unittest.TestCase):
    def test_paper_order_lifecycle_duplicate_guard_and_reconcile(self):
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Requires explicit --yes
            r0, _ = s3_handlers.handle_paper_cmd("/paper", base_dir=tmp, args=["buy", "TCS", "5", "2670"])
            self.assertFalse(r0["ok"])
            self.assertEqual(r0["status"], "CONFIRMATION_REQUIRED")

            # 2. Buy with client_order_id
            r1, _ = s3_handlers.handle_paper_cmd("/paper", base_dir=tmp, args=["buy", "TCS", "5", "2670", "--client-order-id=CID-1", "--yes"])
            self.assertTrue(r1["ok"])
            self.assertEqual(r1["portfolio"]["cash"], 86650.0)

            # 3. Duplicate client_order_id rejected
            r_dup, _ = s3_handlers.handle_paper_cmd("/paper", base_dir=tmp, args=["buy", "TCS", "5", "2670", "--client-order-id=CID-1", "--yes"])
            self.assertFalse(r_dup["ok"])
            self.assertEqual(r_dup["status"], "DUPLICATE_ORDER")

            # 4. Partial sell & realized P&L
            r2, _ = s3_handlers.handle_paper_cmd("/paper", base_dir=tmp, args=["sell", "TCS", "2", "2700", "--yes"])
            self.assertTrue(r2["ok"])
            self.assertEqual(r2["fill"]["realized_pnl"], 60.0)
            self.assertEqual(r2["portfolio"]["positions"][0]["shares"], 3.0)

            # 5. Reconcile after simulated restart
            rec, _ = s3_handlers.handle_paper_cmd("/reconcile", base_dir=tmp)
            self.assertEqual(rec["fills"], 2)
            self.assertEqual(rec["positions"], 1)
            self.assertEqual(rec["status"], "RECONCILED")


if __name__ == "__main__":
    unittest.main()
