import json
import os
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone

from _load import ROOT, load

bus = load("agents/hermes", "bus")
orchestrator = load("agents/hermes", "orchestrator")
monitor = load("agents/hermes", "monitor_loop")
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


class TestMarcusPhase2(unittest.TestCase):
    def test_stale_lock_recovery_after_dead_pid_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            qpath = os.path.join(tmp, "tasks.json")
            lock_path = qpath + ".lock"
            with open(lock_path, "w", encoding="utf-8") as fh:
                fh.write("999999:{0}\n".format(time.time() - 120.0))

            lk = bus.FileLock(qpath, timeout=1.0, poll_interval=0.02, stale_seconds=30.0)
            with lk:
                self.assertTrue(lk.recovered_stale)
                self.assertTrue(os.path.isfile(lock_path))
            self.assertFalse(os.path.isfile(lock_path))

    def test_concurrent_hermes_and_codex_workers_respect_ownership(self):
        with tempfile.TemporaryDirectory() as tmp:
            qpath = os.path.join(tmp, "tasks.json")
            for i in range(3):
                bus.enqueue_task(qpath, "data.overview", args=["--market", "us"], idempotency_key="h-{0}".format(i), permissions_path=PERMS, assigned_to="hermes")
                bus.enqueue_task(qpath, "quant.signal", args=["AAPL"], idempotency_key="c-{0}".format(i), permissions_path=PERMS, assigned_to="codex")

            claimed_by_worker = {"hermes": [], "codex": []}
            lock = threading.Lock()

            def worker(wid):
                while True:
                    t = bus.claim_next_task(qpath, worker_id=wid, match_assignee=True)
                    if t is None:
                        break
                    with lock:
                        claimed_by_worker[wid].append(t["task_id"])
                    bus.complete_task(qpath, t["task_id"], "succeeded", 0)

            t1 = threading.Thread(target=worker, args=("hermes",))
            t2 = threading.Thread(target=worker, args=("codex",))
            t1.start()
            t2.start()
            t1.join()
            t2.join()

            self.assertEqual(len(claimed_by_worker["hermes"]), 3)
            self.assertEqual(len(claimed_by_worker["codex"]), 3)
            self.assertEqual(set(claimed_by_worker["hermes"]) & set(claimed_by_worker["codex"]), set())

    def test_full_autonomous_paper_cycle_rejection_and_shadow_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            fix_dir = os.path.join(tmp, "fixtures")
            os.makedirs(fix_dir, exist_ok=True)
            # Uptrending AAPL with dip+recovery so sma_cross enters and profits
            aapl_closes = [100 - (i * 0.2) for i in range(15)] + [97 + (i * 1.5) for i in range(25)]
            # Downtrending BAD so strategy validation rejects
            bad_closes = [200 - (i * 1.2) for i in range(40)]
            _write_yahoo_fixture(os.path.join(fix_dir, "AAPL_1d.json"), "AAPL", aapl_closes)
            _write_yahoo_fixture(os.path.join(fix_dir, "BAD_1d.json"), "BAD", bad_closes)

            cfg_p = os.path.join(tmp, "config.json")
            with open(os.path.join(ROOT, "trader-budget", "config.example.json"), encoding="utf-8") as fh:
                cfg = json.load(fh)
            with open(cfg_p, "w", encoding="utf-8") as fh:
                json.dump(cfg, fh)

            q_p = os.path.join(tmp, "tasks.json")
            ord_p = os.path.join(tmp, "orders.json")
            rsk_p = os.path.join(tmp, "risk.json")
            px_p = os.path.join(tmp, "prices.json")
            pf_p = os.path.join(tmp, "paper_pf.json")
            ld_p = os.path.join(tmp, "paper_ld.json")
            j_p = os.path.join(tmp, "journal.json")
            tel_p = os.path.join(tmp, "telemetry.jsonl")

            with open(px_p, "w", encoding="utf-8") as fh:
                json.dump({"as_of": "2026-10-19T14:05:00Z", "prices": {"AAPL": aapl_closes[-1], "BAD": bad_closes[-1]}}, fh)

            res1 = orchestrator.run_autonomous_cycle(
                ["AAPL", "BAD"], market="us", offline_path=fix_dir,
                queue_path=q_p, permissions_path=PERMS, config_path=cfg_p,
                orders_path=ord_p, risk_path=rsk_p, prices_path=px_p,
                portfolio_path=pf_p, ledger_path=ld_p, journal_path=j_p,
                now_et_str="2026-10-19 10:15", min_sharpe=-1.0,
            )
            self.assertEqual(res1["discovered"], 2)
            self.assertEqual(len(res1["rejected"]), 1)
            self.assertEqual(res1["rejected"][0]["symbol"], "BAD")
            self.assertEqual(len(res1["trades"]), 1)
            self.assertEqual(res1["trades"][0]["status"], "paper_filled")

            # Second discovery pass prevents duplicate hypotheses
            res2 = orchestrator.discover_opportunities(
                ["AAPL", "BAD"], market="us", offline_path=fix_dir,
                queue_path=q_p, permissions_path=PERMS,
            )
            self.assertEqual(res2["duplicates_prevented"], 2)

            rep = orchestrator.shadow_trial_report(
                queue_path=q_p, telemetry_path=tel_p, portfolio_path=pf_p,
                ledger_path=ld_p, journal_path=j_p, risk_path=rsk_p,
                prices_path=px_p, config_path=cfg_p,
            )
            self.assertEqual(rep["research_tasks_generated"], 2)
            self.assertEqual(rep["paper_orders_simulated"], 1)
            self.assertGreaterEqual(rep["rejected_opportunities"], 1)


if __name__ == "__main__":
    unittest.main()
