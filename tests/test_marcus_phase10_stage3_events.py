#!/usr/bin/env python3
"""MARCUS Phase 10 Stage 3 Tests: Event Detection, Lifecycle, Deduplication, Cooldowns, Monitor & Integration."""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERMES = os.path.join(ROOT, "agents", "hermes")
if HERMES not in sys.path:
    sys.path.insert(0, HERMES)

import marcus as marcus_cli  # noqa: E402
from alert_manager import AlertManager  # noqa: E402
from event_detector import (  # noqa: E402
    build_event_record,
    compute_confidence,
    detect_bar_events,
    evaluate_market_data_response,
)
from market_monitor import MarketMonitor  # noqa: E402
from research_orchestrator import ResearchOrchestrator  # noqa: E402
from research_reporter import build_structured_report  # noqa: E402
from task_lifecycle import PersistentTaskRegistry  # noqa: E402


def _make_bars(n=35, start=100.0):
    bars = []
    base = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    px = float(start)
    for i in range(n):
        dt = base + timedelta(days=i)
        px = px * (1.0 + (0.005 if i % 2 == 0 else -0.003))
        ts = dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        bars.append({
            "timestamp": ts,
            "timestamp_local": ts,
            "timestamp_utc": ts,
            "open": round(px * 0.995, 2),
            "high": round(px * 1.01, 2),
            "low": round(px * 0.99, 2),
            "close": round(px, 2),
            "volume": 100000,
        })
    return bars


class TestPhase10Stage3Events(unittest.TestCase):
    def test_01_event_detection_data_quality_and_confidence_separation(self):
        # Invalid/stale/disconnected responses emit DATA_QUALITY events, never normal signal events
        bad_resp = {"symbol": "RELIANCE.NS", "exchange": "NSE", "provider": "yahoo_finance", "validation_status": "INVALID", "errors": ["bad_ohlc"], "bars": []}
        evs_bad = evaluate_market_data_response(bad_resp)
        self.assertEqual(len(evs_bad), 1)
        self.assertEqual(evs_bad[0]["event_type"], "INVALID_OHLCV_DATASET")

        stale_resp = {"symbol": "RELIANCE.NS", "exchange": "NSE", "provider": "yahoo_finance", "validation_status": "VALID", "freshness_status": "STALE", "bars": _make_bars(30)}
        evs_stale = evaluate_market_data_response(stale_resp)
        self.assertEqual(evs_stale[0]["event_type"], "STALE_MARKET_DATA")

        # Severe event on DEGRADED/STALE data has LOW/MEDIUM confidence (severity != confidence)
        lvl, score, _ = compute_confidence(validation_status="DEGRADED", freshness_status="STALE", bar_count=10)
        self.assertEqual(lvl, "LOW")
        self.assertLess(score, 0.45)

        # Price, gap, volume, breakout detection on valid bars
        bars = _make_bars(30, start=100.0)
        bars[-1]["open"] = bars[-2]["close"] * 1.05
        bars[-1]["close"] = bars[-2]["close"] * 1.06
        bars[-1]["high"] = bars[-1]["close"] * 1.01
        bars[-1]["volume"] = 350000
        evs = detect_bar_events("RELIANCE.NS", bars, provider="yahoo_finance", data_status="DELAYED")
        types = {e["event_type"] for e in evs}
        self.assertTrue({"UNUSUAL_VOLUME", "PRICE_ANOMALY", "LARGE_GAP", "BREAKOUT"}.issubset(types))
        self.assertTrue(all(e["data_status"] == "DELAYED" for e in evs))

    def test_02_deduplication_cooldown_escalation_and_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            am = AlertManager(base_dir=tmp)
            ev_med = build_event_record("PRICE_ANOMALY", "RELIANCE.NS", severity="MEDIUM", description="Move +3.5%")
            a1 = am.record_events([ev_med], cooldown_seconds=300)
            self.assertEqual(len(a1), 1)

            # Same dedup_key within cooldown -> event updated, alert suppressed
            ev_med2 = dict(ev_med, description="Move +3.8%")
            a2 = am.record_events([ev_med2], cooldown_seconds=300)
            self.assertEqual(len(a2), 0)
            stored_evs = am.list_events(symbol="RELIANCE.NS")
            self.assertEqual(len(stored_evs), 1)
            self.assertEqual(stored_evs[0]["status"], "UPDATED")
            self.assertEqual(stored_evs[0]["observation_count"], 2)

            # Severity escalation (MEDIUM -> CRITICAL) bypasses cooldown
            ev_crit = dict(ev_med, severity="CRITICAL", description="Flash crash -12%")
            a3 = am.record_events([ev_crit], cooldown_seconds=300)
            self.assertEqual(len(a3), 1)
            self.assertTrue(a3[0]["escalated"])

            # Alert acknowledge, dismiss, resolve & event resolve
            aid1 = a1[0]["alert_id"]
            self.assertTrue(am.acknowledge_alert(aid1)["ok"])
            self.assertTrue(am.dismiss_alert(aid1, reason="False alarm")["ok"])
            self.assertEqual(am.list_alerts(status="DISMISSED")[0]["dismissed_reason"], "False alarm")
            self.assertTrue(am.resolve_event(stored_evs[0]["event_id"])["ok"])
            self.assertEqual(am.get_event(stored_evs[0]["event_id"])["status"], "RESOLVED")

            # Corrupted alert store quarantined safely
            with open(am.alerts_path, "w", encoding="utf-8") as fh:
                fh.write("{corrupt")
            self.assertEqual(am.list_alerts(), [])

    def test_03_market_monitor_targets_pause_overlap_and_cancellation(self):
        with tempfile.TemporaryDirectory() as tmp:
            mon = MarketMonitor(base_dir=tmp)
            self.assertTrue(mon.add_target("INFY")["added"])
            self.assertFalse(mon.add_target("INFY.NS")["added"])  # duplicate prevented
            self.assertTrue(mon.remove_target("INFY.NS")["removed"])

            mon.pause()
            paused_res = mon.run_once(offline_bars_map={"RELIANCE.NS": _make_bars(30)})
            self.assertTrue(paused_res["skipped"])
            mon.resume()

            # Overlapping evaluation prevented when _eval_lock is held
            mon._eval_lock.acquire()
            try:
                ov_res = mon.run_once(offline_bars_map={"RELIANCE.NS": _make_bars(30)})
                self.assertTrue(ov_res["skipped"])
            finally:
                mon._eval_lock.release()

            # Stage 1 task cancellation respected
            reg = PersistentTaskRegistry(base_dir=tmp)
            trec, _ = reg.create_task("monitor.scan", "Monitor scan")
            reg.request_cancel(trec["task_id"])
            canc_res = mon.run_once(offline_bars_map={"RELIANCE.NS": _make_bars(30)}, task_id=trec["task_id"])
            self.assertTrue(canc_res["cancelled"])

    def test_04_research_integration_and_cli_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            am = AlertManager(base_dir=tmp)
            ev = build_event_record("BREAKOUT", "RELIANCE.NS", severity="HIGH", description="Breakout above 20d high")
            am.record_events([ev])

            orch = ResearchOrchestrator(base_dir=tmp, permissions_path=os.path.join(ROOT, "agents", "hermes", "permissions.yaml"))
            res = orch.run_investigation("Research RELIANCE breakout", symbols=["RELIANCE.NS"], market="nse", offline_bars_map={"RELIANCE.NS": _make_bars(60, 2500.0)})
            self.assertIn(ev["event_id"], res["related_event_ids"])

            rep = build_structured_report("Research RELIANCE", res, save_files=False)
            self.assertIn(ev["event_id"], rep["report"]["3_market_context"]["related_event_ids"])

            # CLI smoke: marcus events / event / alerts / monitor status
            for argv in (
                ["events", "--json", "--base-dir", tmp],
                ["event", ev["event_id"], "--json", "--base-dir", tmp],
                ["alerts", "--json", "--base-dir", tmp],
                ["monitor", "status", "--json", "--base-dir", tmp],
            ):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = marcus_cli.main(argv)
                self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
